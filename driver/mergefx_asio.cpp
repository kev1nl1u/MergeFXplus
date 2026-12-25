// Driver audio "MergeFX+" (ASIO, 64 bit) per rekordbox: quattro uscite, Master L/R e Headphones L/R.
//
//   rekordbox -> questo driver (dentro il processo di rekordbox) -> memoria condivisa -> app MergeFX+ -> scheda audio
//
// Il driver non apre nessuna scheda. Il tempo lo dà l'uscita audio dell'app, che chiede un blocco ogni volta che le
// serve: c'è un clock solo, quindi niente deriva e niente campioni da buttare. Quando l'app non c'è il driver va avanti
// da solo, in silenzio, così rekordbox non si ferma; e se l'app è chiusa la apre lui.
//
// Fatto e provato per rekordbox, che è un programma JUCE: riempie il blocco dentro buffer_switch() e chiama
// outputReady(). Il diario delle chiamate è in %APPDATA%\MergeFX+\driver.log.
#include "asio_abi.h"

#include <avrt.h>
#include <malloc.h>
#include <mmsystem.h>
#include <sddl.h>
#include <userenv.h>

#include <algorithm>
#include <atomic>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <new>

using namespace asio_abi;

namespace {

// {93881513-DEF2-4BF4-8587-8D7DB1025985}: la stessa in packaging/MergeFX+.iss
constexpr GUID kClsid = {0x93881513, 0xDEF2, 0x4BF4, {0x85, 0x87, 0x8D, 0x7D, 0xB1, 0x02, 0x59, 0x85}};
constexpr char kName[] = "MergeFX+";
constexpr long kVersion = 1;
constexpr long kChannels = 4;
constexpr const char* kChannelNames[kChannels] = {"Master L", "Master R", "Headphones L", "Headphones R"};
// rekordbox parte chiedendo 1024: fuori da questi limiti JUCE prende la misura preferita, e la latenza resta bassa
constexpr long kMinBlock = 64, kMaxBlock = 512, kPreferredBlock = 256;
constexpr long kRate = 44100;       // una sola, quella della FLX6: in rekordbox non c'è una frequenza da sbagliare
constexpr DWORD kStopMs = 200;      // attesa massima in stop(): JUCE lo chiama tenendo il lock che il callback aspetta
constexpr int64_t kAliveMs = 150;   // l'app non legge da così tanto: il driver va avanti da solo
constexpr uint64_t kLaunchMs = 20000;

HMODULE g_module;
std::atomic<long> g_objects{0};

// ----------------------------------------------------------------------------------------------- memoria condivisa
// La stessa disposizione è in fx_asio.py. Un campo lo scrive uno solo dei due lati; write e read non tornano mai
// indietro, e la loro differenza è quanto suono c'è in attesa.

constexpr wchar_t kMapName[] = L"Local\\MergeFXplus.asio.v1";
constexpr wchar_t kNeedName[] = L"Local\\MergeFXplus.asio.v1.need";
// l'utente collegato, livello medio: va anche se uno solo dei due programmi è aperto come amministratore
constexpr wchar_t kAccess[] = L"D:(A;;GA;;;SY)(A;;GA;;;BA)(A;;GA;;;IU)S:(ML;;NW;;;ME)";
constexpr uint32_t kMagic = 0x2B58464D;   // "MFX+"
constexpr uint32_t kRing = 16384;         // frame

struct Shared {
    std::atomic<uint32_t> magic, version;
    uint32_t reserved0[14];
    // 64: driver
    std::atomic<uint32_t> session;       // +1 a ogni avvio: l'ultimo avviato è quello che scrive
    std::atomic<uint32_t> running, rate, block;
    std::atomic<uint64_t> write;
    std::atomic<uint32_t> beats;         // cambia di continuo finché il driver è vivo
    std::atomic<uint32_t> host_pid;
    uint32_t reserved1[8];
    // 128: app
    std::atomic<uint32_t> attached;
    std::atomic<uint32_t> target;        // frame da tenere pronti
    std::atomic<uint64_t> read;
    std::atomic<uint32_t> latency;       // dell'uscita, in frame: solo per getLatencies()
    std::atomic<uint32_t> app_pid;
    uint32_t reserved2[986];
    // 4096
    float ring[kRing][kChannels];
};
static_assert(offsetof(Shared, session) == 64 && offsetof(Shared, write) == 80 && offsetof(Shared, beats) == 88, "");
static_assert(offsetof(Shared, attached) == 128 && offsetof(Shared, read) == 136 && offsetof(Shared, latency) == 144, "");
static_assert(offsetof(Shared, ring) == 4096 && std::atomic<uint64_t>::is_always_lock_free, "");

// ------------------------------------------------------------------------------------------------------- attrezzi

struct Guard {
    explicit Guard(CRITICAL_SECTION& c) : cs(c) { EnterCriticalSection(&cs); }
    ~Guard() { LeaveCriticalSection(&cs); }
    CRITICAL_SECTION& cs;
};

int64_t qpc() {
    LARGE_INTEGER v;
    QueryPerformanceCounter(&v);
    return v.QuadPart;
}

int64_t qpc_hz() {
    LARGE_INTEGER v;
    QueryPerformanceFrequency(&v);
    return v.QuadPart;
}

// Diario per capire da lontano cosa chiede rekordbox. Ricomincia a ogni avvio; mai dal thread audio mentre suona.
void note(const char* format, ...) {
    static std::atomic<HANDLE> file{nullptr};
    static std::atomic<int> lines{0};
    if (lines++ > 4000) return;
    HANDLE f = file;
    if (!f) {
        wchar_t path[MAX_PATH + 32];
        const DWORD n = GetEnvironmentVariableW(L"APPDATA", path, MAX_PATH);
        if (!n || n >= MAX_PATH) return;
        wcscat(path, L"\\MergeFX+");
        CreateDirectoryW(path, nullptr);
        wcscat(path, L"\\driver.log");
        f = CreateFileW(path, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr,
                        CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
        if (f == INVALID_HANDLE_VALUE) return;
        HANDLE none = nullptr;
        if (!file.compare_exchange_strong(none, f)) {
            CloseHandle(f);
            f = none;
        }
    }
    char text[600];
    SYSTEMTIME t;
    GetLocalTime(&t);
    int n = snprintf(text, sizeof text, "%02d:%02d:%02d.%03d [%lu] ", t.wHour, t.wMinute, t.wSecond, t.wMilliseconds,
                     GetCurrentThreadId());
    va_list args;
    va_start(args, format);
    const int m = vsnprintf(text + n, sizeof text - n - 2, format, args);
    va_end(args);
    n = std::min<int>(n + std::max(m, 0), int(sizeof text) - 3);
    text[n++] = '\r';
    text[n++] = '\n';
    DWORD done;
    WriteFile(f, text, DWORD(n), &done, nullptr);
}

// Thread che tiene caricata la DLL finché non ha finito, anche se nel frattempo rekordbox l'ha lasciata andare.
struct Job {
    void (*run)(void*);
    void* arg;
    HMODULE module;
};

DWORD WINAPI job_main(void* p) {
    const Job job = *static_cast<Job*>(p);
    delete static_cast<Job*>(p);
    job.run(job.arg);
    FreeLibraryAndExitThread(job.module, 0);
}

HANDLE spawn(void (*run)(void*), void* arg, DWORD* id = nullptr) {
    Job* job = new (std::nothrow) Job{run, arg, nullptr};
    if (!job) return nullptr;
    HANDLE thread = nullptr;
    if (GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS, reinterpret_cast<LPCWSTR>(&job_main), &job->module))
        thread = CreateThread(nullptr, 4 << 20, job_main, job, STACK_SIZE_PARAM_IS_A_RESERVATION, id);
    if (!thread) {
        if (job->module) FreeLibrary(job->module);
        delete job;
    }
    return thread;
}

// Apre l'app se è chiusa; con show la porta anche davanti (pulsante delle impostazioni ASIO).
void open_app(void* show) {
    if (HWND w = FindWindowW(L"TkTopLevel", L"MergeFX+")) {
        if (show) {
            if (IsIconic(w)) ShowWindowAsync(w, SW_RESTORE);
            SetForegroundWindow(w);
        }
        return;
    }
    if (HANDLE m = OpenMutexW(SYNCHRONIZE, FALSE, L"kev1nl1u.MergeFX+")) {     // si sta già aprendo
        CloseHandle(m);
        return;
    }
    static std::atomic<uint64_t> last{0};
    const uint64_t now = GetTickCount64(), before = last.exchange(now);
    if (before && now - before < kLaunchMs) return;

    wchar_t dir[MAX_PATH], exe[MAX_PATH + 16];                                 // {app}\driver\xxxxxxxx\mergefx_asio.dll
    const DWORD n = GetModuleFileNameW(g_module, dir, MAX_PATH);
    if (!n || n >= MAX_PATH) return;
    for (int i = 0; i < 3; i++) {
        wchar_t* cut = wcsrchr(dir, L'\\');
        if (!cut) return;
        *cut = 0;
    }
    wcscpy(exe, dir);
    wcscat(exe, L"\\MergeFX+.exe");
    if (GetFileAttributesW(exe) == INVALID_FILE_ATTRIBUTES) {
        note("app not found next to the driver");
        return;
    }
    // Ambiente pulito: se rekordbox è stato aperto da MergeFX+ ha addosso le variabili interne del suo exe.
    void* env = nullptr;
    HANDLE token = nullptr;
    if (OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY | TOKEN_DUPLICATE, &token)) {
        if (!CreateEnvironmentBlock(&env, token, FALSE)) env = nullptr;
        CloseHandle(token);
    }
    STARTUPINFOW si = {};
    si.cb = sizeof si;
    PROCESS_INFORMATION pi = {};
    if (CreateProcessW(exe, nullptr, nullptr, nullptr, FALSE, CREATE_UNICODE_ENVIRONMENT, env, dir, &si, &pi)) {
        note("app started (pid %lu)", pi.dwProcessId);
        CloseHandle(pi.hThread);
        CloseHandle(pi.hProcess);
    } else {
        note("app not started: error %lu", GetLastError());
    }
    if (env) DestroyEnvironmentBlock(env);
}

void open_app_soon(bool show) {
    if (HANDLE t = spawn(open_app, show ? &g_module : nullptr)) CloseHandle(t);
}

// Per Windows un programma che non suona su una scheda, se è coperto o ridotto a icona, si può rallentare: con questo
// driver sarebbe proprio il caso di rekordbox.
void full_speed(bool on) {
    constexpr ULONG kSpeed = 0x1, kTimer = 0x4;           // EXECUTION_SPEED, IGNORE_TIMER_RESOLUTION (solo Windows 11)
    for (ULONG mask : {kSpeed | kTimer, kSpeed}) {
        PROCESS_POWER_THROTTLING_STATE s = {};
        s.Version = 1;
        s.ControlMask = on ? mask : 0;                    // 0 = torna a decidere Windows
        if (SetProcessInformation(GetCurrentProcess(), ProcessPowerThrottling, &s, sizeof s)) return;
    }
}

// Un numero non valido in arrivo resterebbe per sempre nei filtri e nei riverberi dell'app.
inline float tame(float x) { return x == x ? std::min(std::max(x, -8.f), 8.f) : 0.f; }

// -------------------------------------------------------------------------------------------------------- driver

// Memoria dei blocchi e funzioni del programma. Resta valida finché la usa qualcuno: un callback rimasto indietro può
// scriverci dopo disposeBuffers().
struct Buffers {
    static Buffers* create(long block, const Callbacks& cb) {
        Buffers* b = new (std::nothrow) Buffers;
        if (!b) return nullptr;
        b->block = block;
        b->callbacks = cb;
        const size_t size = sizeof(float) * 2 * kChannels * block;
        b->memory = static_cast<float*>(_aligned_malloc(size, 64));
        if (!b->memory) {
            delete b;
            return nullptr;
        }
        memset(b->memory, 0, size);
        return b;
    }
    void release() {
        if (--refs) return;
        _aligned_free(memory);
        delete this;
    }
    float* half(long h, long channel) { return memory + (h * kChannels + channel) * block; }

    std::atomic<long> refs{1};
    long block = 0;
    bool active[kChannels] = {};
    Callbacks callbacks = {};
    float* memory = nullptr;
};

class MergeFX;

// Da uno start() al suo stop(). Appartiene al driver e al suo thread.
struct Run {
    void release();

    std::atomic<long> refs{2};
    std::atomic<bool> stopped{false};
    MergeFX* driver = nullptr;
    Buffers* buffers = nullptr;
    HANDLE stop = nullptr, thread = nullptr;
    DWORD thread_id = 0;
    std::atomic<uint32_t> session{0};
    // solo thread audio
    long half = 0;
    bool pending = false;                // la metà precedente è ancora da prendere
    uint64_t position = 0, read = 0;
    int64_t moved = 0;                   // ultima volta che l'app ha letto (0 = non collegata)
    // per il diario
    uint64_t switches = 0, pushed = 0, free = 0;
    int64_t longest = 0;
};

class MergeFX final : public Driver {
public:
    MergeFX() {
        InitializeCriticalSection(&lock_);
        InitializeSRWLock(&clock_lock_);
        g_objects++;
    }

    // ---- COM. Il programma chiede l'interfaccia usando come IID il CLSID stesso.
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid, void** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        if (iid != IID_IUnknown && iid != kClsid) return E_NOINTERFACE;
        AddRef();
        *out = static_cast<Driver*>(this);
        return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return ULONG(++refs_); }
    ULONG STDMETHODCALLTYPE Release() override {
        const long n = --refs_;
        if (n == 0) {
            note("Release");
            disposeBuffers();
            settle();
            unhold();
        }
        return ULONG(n);
    }
    void hold() { ++holds_; }
    void unhold() {                      // l'ultimo può essere il thread audio, se il suo callback è finito tardi
        if (--holds_ == 0) delete this;
    }

    // ---- informazioni
    long init(void*) override {
        Guard g(lock_);
        char host[MAX_PATH * 3] = "?";
        wchar_t path[MAX_PATH] = L"";
        if (GetModuleFileNameW(nullptr, path, MAX_PATH))
            WideCharToMultiByte(CP_UTF8, 0, path, -1, host, sizeof host, nullptr, nullptr);
        const bool ok = shared_ || open_shared();
        note("init: driver %ld in %s (pid %lu) -> %s", kVersion, host, GetCurrentProcessId(), ok ? "ok" : error_);
        return ok;
    }
    void getDriverName(char* name) override { strcpy(name, kName); }
    long getDriverVersion() override { return kVersion; }
    void getErrorMessage(char* text) override { strcpy(text, error_); }

    long getChannels(long* inputs, long* outputs) override {
        if (!inputs || !outputs) return InvalidParameter;
        *inputs = 0;
        *outputs = kChannels;
        return Ok;
    }
    long getChannelInfo(ChannelInfo* info) override {
        if (!info || info->is_input || info->channel < 0 || info->channel >= kChannels) return InvalidParameter;
        Guard g(lock_);
        info->active = buffers_ && buffers_->active[info->channel];
        info->group = 0;
        info->type = Float32LSB;
        strcpy(info->name, kChannelNames[info->channel]);
        return Ok;
    }
    long getBufferSize(long* min, long* max, long* preferred, long* granularity) override {
        if (!min || !max || !preferred || !granularity) return InvalidParameter;
        *min = kMinBlock;
        *max = kMaxBlock;
        *preferred = kPreferredBlock;
        *granularity = -1;               // potenze di due
        return Ok;
    }
    long getLatencies(long* input, long* output) override {
        if (!input || !output) return InvalidParameter;
        Guard g(lock_);
        long after = shared_ ? long(shared_->target + shared_->latency) : 0;   // quello che aggiunge l'app
        if (after <= 0 || after > kRate) after = kRate / 30;                   // (mai aperta: un valore probabile)
        *input = 0;
        *output = (buffers_ ? buffers_->block : kPreferredBlock) + after;
        note("getLatencies -> %ld", *output);
        return Ok;
    }

    long canSampleRate(double rate) override { return rate == kRate ? Ok : NoClock; }
    long getSampleRate(double* rate) override {
        if (!rate) return InvalidParameter;
        *rate = kRate;
        return Ok;
    }
    long setSampleRate(double rate) override {
        note("setSampleRate %.0f", rate);
        return canSampleRate(rate);
    }
    long getClockSources(ClockSource* clocks, long* count) override {
        if (!clocks || !count || *count < 1) return InvalidParameter;
        clocks[0] = {0, -1, -1, 1, {}};
        strcpy(clocks[0].name, kName);
        *count = 1;
        return Ok;
    }
    long setClockSource(long index) override { return index == 0 ? Ok : InvalidParameter; }

    long getSamplePosition(Wide* position, Wide* time) override {
        if (!position || !time) return InvalidParameter;
        AcquireSRWLockShared(&clock_lock_);
        const uint64_t p = position_, t = time_;
        ReleaseSRWLockShared(&clock_lock_);
        if (!t) return NotAdvancing;
        *position = {DWORD(p >> 32), DWORD(p)};
        *time = {DWORD(t >> 32), DWORD(t)};
        return Ok;
    }

    long controlPanel() override {
        note("controlPanel");
        open_app_soon(true);
        return Ok;
    }
    long future(long selector, void*) override {
        note("future %ld", selector);
        return InvalidParameter;
    }
    long outputReady() override {        // anche da un callback in ritardo, quando il driver è già stato lasciato
        ready_ = true;
        return Ok;
    }

    // ---- blocchi
    long createBuffers(BufferInfo* infos, long count, long block, Callbacks* callbacks) override {
        Guard g(lock_);
        const long result = create(infos, count, block, callbacks);
        note("createBuffers: %ld channels, %ld frames -> %ld", count, block, result);
        return result;
    }
    long disposeBuffers() override {
        Guard g(lock_);
        if (!buffers_) return InvalidMode;
        halt();
        buffers_->release();
        buffers_ = nullptr;
        note("disposeBuffers");
        return Ok;
    }

    // ---- avvio e arresto
    long start() override {
        Guard g(lock_);
        const long result = !buffers_ || !shared_ ? InvalidMode : run_ ? Ok : go();
        note("start -> %ld", result);
        if (result == Ok) open_app_soon(false);
        return result;
    }
    long stop() override {
        Guard g(lock_);
        halt();
        return Ok;
    }

    void loop(Run& r);

private:
    ~MergeFX() {
        if (shared_) UnmapViewOfFile(shared_);
        if (map_) CloseHandle(map_);
        if (need_) CloseHandle(need_);
        DeleteCriticalSection(&lock_);
        g_objects--;
    }

    // Un callback rimasto indietro (vedi halt) finisce appena il programma lascia il suo lock: gli si dà il tempo prima
    // di ricominciare o di sparire.
    void settle() {
        for (int i = 0; holds_ > 1 && i < 60; i++) Sleep(5);
    }

    bool open_shared();
    long create(BufferInfo* infos, long count, long block, const Callbacks* callbacks);
    long go();
    void halt();
    void publish(Run& r);
    bool app_reading(Run& r, int64_t now);
    void cycle(Run& r, bool push);
    void take(Run& r, long half, bool push);

    std::atomic<long> refs_{1}, holds_{1};
    CRITICAL_SECTION lock_;              // chiamate del programma; il thread audio non lo prende mai
    char error_[120] = "";
    HANDLE map_ = nullptr, need_ = nullptr;
    Shared* shared_ = nullptr;
    Buffers* buffers_ = nullptr;
    Run* run_ = nullptr;
    std::atomic<bool> ready_{false};
    SRWLOCK clock_lock_;
    uint64_t position_ = 0, time_ = 0;   // dell'ultimo blocco: frame dall'avvio e nanosecondi (0 = fermo)
};

void Run::release() {
    if (--refs) return;
    buffers->release();
    if (stop) CloseHandle(stop);
    driver->unhold();
    delete this;
}

bool MergeFX::open_shared() {
    SECURITY_ATTRIBUTES sa = {sizeof sa, nullptr, FALSE};
    ConvertStringSecurityDescriptorToSecurityDescriptorW(kAccess, SDDL_REVISION_1, &sa.lpSecurityDescriptor, nullptr);
    // chi arriva per primo, driver o app, crea; l'altro apre la stessa
    map_ = CreateFileMappingW(INVALID_HANDLE_VALUE, &sa, PAGE_READWRITE, 0, sizeof(Shared), kMapName);
    const DWORD e1 = map_ ? 0 : GetLastError();
    need_ = CreateEventW(&sa, FALSE, FALSE, kNeedName);
    const DWORD e2 = need_ ? 0 : GetLastError();
    if (sa.lpSecurityDescriptor) LocalFree(sa.lpSecurityDescriptor);
    if (map_) shared_ = static_cast<Shared*>(MapViewOfFile(map_, FILE_MAP_READ | FILE_MAP_WRITE, 0, 0, sizeof(Shared)));
    if (shared_ && need_) {
        shared_->magic = kMagic;
        shared_->version = 1;
        return true;
    }
    snprintf(error_, sizeof error_, "MergeFX+: cannot share memory with the app (error %lu/%lu/%lu)", e1, e2,
             GetLastError());
    if (shared_) UnmapViewOfFile(shared_);
    if (map_) CloseHandle(map_);
    if (need_) CloseHandle(need_);
    shared_ = nullptr;
    map_ = need_ = nullptr;
    return false;
}

long MergeFX::create(BufferInfo* infos, long count, long block, const Callbacks* callbacks) {
    if (!infos || !callbacks || !callbacks->buffer_switch || count < 1 || count > kChannels) return InvalidParameter;
    if (block < kMinBlock || block > kMaxBlock) return InvalidMode;
    bool active[kChannels] = {};
    for (long i = 0; i < count; i++) {
        const long c = infos[i].channel;
        if (infos[i].is_input || c < 0 || c >= kChannels || active[c]) return InvalidParameter;
        active[c] = true;
    }
    halt();
    settle();
    Buffers* b = Buffers::create(block, *callbacks);
    if (!b) return NoMemory;
    memcpy(b->active, active, sizeof active);
    for (long i = 0; i < count; i++)
        for (long h = 0; h < 2; h++) infos[i].buffers[h] = b->half(h, infos[i].channel);
    if (buffers_) buffers_->release();
    buffers_ = b;
    return Ok;
}

void MergeFX::publish(Run& r) {
    shared_->rate = uint32_t(kRate);
    shared_->block = uint32_t(r.buffers->block);
    shared_->host_pid = GetCurrentProcessId();
    r.session = ++shared_->session;
    shared_->running = 1;
}

long MergeFX::go() {
    Run* r = new (std::nothrow) Run;
    if (!r) return NoMemory;
    hold();
    buffers_->refs++;
    r->driver = this;
    r->buffers = buffers_;
    r->stop = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    publish(*r);
    r->thread = r->stop ? spawn([](void* p) {
        Run* run = static_cast<Run*>(p);
        run->driver->loop(*run);
        run->release();
    }, r, &r->thread_id) : nullptr;
    if (!r->thread) {
        shared_->running = 0;
        r->refs = 1;
        r->release();
        return HardwareFault;
    }
    full_speed(true);
    run_ = r;
    return Ok;
}

// Con lock_ preso. Non aspetta per sempre: se il callback è fermo ad aspettare chi ci ha chiamato, il thread finisce
// da solo appena si libera, senza più toccare la memoria condivisa.
void MergeFX::halt() {
    Run* r = run_;
    if (!r) return;
    run_ = nullptr;
    r->stopped = true;
    SetEvent(r->stop);
    if (shared_->session == r->session) shared_->running = 0;
    const bool inside = GetCurrentThreadId() == r->thread_id;
    const bool done = !inside && WaitForSingleObject(r->thread, kStopMs) == WAIT_OBJECT_0;
    note("stop%s", done ? "" : inside ? " from the callback" : ", callback still busy");
    AcquireSRWLockExclusive(&clock_lock_);
    position_ = time_ = 0;
    ReleaseSRWLockExclusive(&clock_lock_);
    full_speed(false);
    CloseHandle(r->thread);
    r->release();
}

// ---------------------------------------------------------------------------------------------------- thread audio

bool MergeFX::app_reading(Run& r, int64_t now) {
    const uint64_t read = shared_->read;
    if (!shared_->attached) r.moved = 0;
    else if (!r.moved || read != r.read) r.moved = now;
    r.read = read;
    return r.moved && now - r.moved < kAliveMs * qpc_hz() / 1000;
}

void MergeFX::loop(Run& r) {
    DWORD index = 0;
    HANDLE priority = AvSetMmThreadCharacteristicsW(L"Pro Audio", &index);
    if (!priority) SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_TIME_CRITICAL);
    const HANDLE wake[2] = {r.stop, need_};
    const int64_t hz = qpc_hz(), period = hz * r.buffers->block / kRate;
    int64_t due = qpc();
    while (!r.stopped) {
        const int64_t now = qpc();
        if (!shared_->running && !r.stopped) publish(r);  // si è fermato chi era partito dopo: tocca di nuovo a noi
        const bool mine = shared_->session == r.session;
        if (mine) shared_->beats++;
        const bool pulled = mine && app_reading(r, now);
        const int64_t waiting = int64_t(shared_->write - shared_->read);
        const bool room = mine && waiting >= 0 && waiting < int64_t(std::min(shared_->target.load(), kRing / 2));
        DWORD ms;
        if (pulled) {                                     // il tempo lo dà l'uscita dell'app
            due = now + period;
            if (room) {
                cycle(r, true);
                continue;
            }
            ms = 10;
        } else if (now >= due) {                          // nessuno ascolta: stessa velocità, senza suono
            due = now - due > hz / 10 ? now + period : due + period;
            r.free++;
            cycle(r, room);
            continue;
        } else {
            ms = DWORD((due - now) * 1000 / hz) + 1;
        }
        WaitForMultipleObjects(mine ? 2 : 1, wake, FALSE, ms);     // la richiesta dell'app è per l'ultimo avviato
    }
    if (priority) AvRevertMmThreadCharacteristics(priority);
    note("audio thread done: %llu blocks, %llu to the app, %llu on its own time, longest callback %.1f ms", r.switches,
         r.pushed, r.free, 1000.0 * double(r.longest) / double(hz));
}

// Un blocco di rekordbox.
void MergeFX::cycle(Run& r, bool push) {
    if (r.pending) take(r, r.half ^ 1, push);             // senza outputReady() la metà è pronta solo adesso
    r.pending = false;
    AcquireSRWLockExclusive(&clock_lock_);
    position_ = r.position;
    time_ = uint64_t(timeGetTime()) * 1000000 + 1;
    ReleaseSRWLockExclusive(&clock_lock_);
    ready_ = false;
    const int64_t t0 = qpc();
    r.buffers->callbacks.buffer_switch(r.half, 1);
    r.longest = std::max(r.longest, qpc() - t0);
    if (r.stopped) return;
    r.switches++;
    r.position += r.buffers->block;
    if (ready_) take(r, r.half, push);
    else r.pending = true;
    r.half ^= 1;
}

void MergeFX::take(Run& r, long half, bool push) {
    Buffers& b = *r.buffers;
    if (push) {
        const uint64_t w = shared_->write;
        for (long c = 0; c < kChannels; c++) {
            const float* from = b.half(half, c);
            for (long i = 0; i < b.block; i++) shared_->ring[(w + i) % kRing][c] = tame(from[i]);
        }
        shared_->write = w + b.block;
        r.pushed++;
    }
    memset(b.half(half, 0), 0, sizeof(float) * kChannels * b.block);   // se il prossimo giro non la riempie: silenzio
}

// ----------------------------------------------------------------------------------------------------------- COM

struct Factory final : IClassFactory {
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid, void** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        if (iid != IID_IUnknown && iid != IID_IClassFactory) return E_NOINTERFACE;
        *out = this;
        return S_OK;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return 2; }
    ULONG STDMETHODCALLTYPE Release() override { return 1; }
    HRESULT STDMETHODCALLTYPE CreateInstance(IUnknown* outer, REFIID iid, void** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        if (outer) return CLASS_E_NOAGGREGATION;
        MergeFX* driver = new (std::nothrow) MergeFX;
        if (!driver) return E_OUTOFMEMORY;
        const HRESULT hr = driver->QueryInterface(iid, out);
        driver->Release();
        return hr;
    }
    HRESULT STDMETHODCALLTYPE LockServer(BOOL lock) override {
        g_objects += lock ? 1 : -1;
        return S_OK;
    }
} g_factory;

}  // namespace

STDAPI DllGetClassObject(REFCLSID clsid, REFIID iid, void** out) {
    if (clsid == kClsid) return g_factory.QueryInterface(iid, out);
    if (out) *out = nullptr;
    return CLASS_E_CLASSNOTAVAILABLE;
}

STDAPI DllCanUnloadNow() { return g_objects ? S_FALSE : S_OK; }

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, void*) {
    if (reason == DLL_PROCESS_ATTACH) g_module = module;
    return TRUE;
}
