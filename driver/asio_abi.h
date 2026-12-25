// Interfaccia binaria di un driver ASIO a 64 bit, scritta da zero: solo quello che serve a MergeFX+.
// Nomi propri, stessa disposizione in memoria e stesso ordine dei metodi che si aspetta il programma che lo carica.
// ASIO is a trademark and software of Steinberg Media Technologies GmbH.
#pragma once
#include <windows.h>
#include <unknwn.h>

#include <cstddef>

namespace asio_abi {

enum Error : long {
    Ok = 0,
    Success = 0x3f4847a0,        // risposta positiva di future()
    NotPresent = -1000,
    HardwareFault = -999,
    InvalidParameter = -998,
    InvalidMode = -997,
    NotAdvancing = -996,
    NoClock = -995,              // frequenza non disponibile
    NoMemory = -994,
};

enum SampleType : long { Float32LSB = 19 };

#pragma pack(push, 4)

struct Wide {                    // 64 bit in due metà
    unsigned long hi, lo;
};

struct ClockSource {
    long index, channel, group, current;
    char name[32];
};

struct ChannelInfo {
    long channel, is_input;      // li scrive il programma
    long active, group, type;    // il resto lo scrive il driver
    char name[32];
};

struct BufferInfo {
    long is_input, channel;
    void* buffers[2];
};

struct Callbacks {
    void (*buffer_switch)(long half, long direct);
    void (*rate_changed)(double rate);
    long (*message)(long selector, long value, void* message, double* opt);
    void* (*buffer_switch_time_info)(void* time, long half, long direct);
};

#pragma pack(pop)

static_assert(sizeof(long) == 4 && sizeof(void*) == 8, "solo Windows a 64 bit");
static_assert(sizeof(ClockSource) == 48 && sizeof(ChannelInfo) == 52, "ABI");
static_assert(sizeof(BufferInfo) == 24 && offsetof(BufferInfo, buffers) == 8 && sizeof(Callbacks) == 32, "ABI");

struct Driver : IUnknown {       // l'ordine dei metodi È l'interfaccia
    virtual long init(void* window) = 0;                                  // 1 = pronto
    virtual void getDriverName(char* name) = 0;
    virtual long getDriverVersion() = 0;
    virtual void getErrorMessage(char* text) = 0;
    virtual long start() = 0;
    virtual long stop() = 0;
    virtual long getChannels(long* inputs, long* outputs) = 0;
    virtual long getLatencies(long* input, long* output) = 0;
    virtual long getBufferSize(long* min, long* max, long* preferred, long* granularity) = 0;
    virtual long canSampleRate(double rate) = 0;
    virtual long getSampleRate(double* rate) = 0;
    virtual long setSampleRate(double rate) = 0;
    virtual long getClockSources(ClockSource* clocks, long* count) = 0;
    virtual long setClockSource(long index) = 0;
    virtual long getSamplePosition(Wide* position, Wide* time) = 0;
    virtual long getChannelInfo(ChannelInfo* info) = 0;
    virtual long createBuffers(BufferInfo* infos, long count, long block, Callbacks* callbacks) = 0;
    virtual long disposeBuffers() = 0;
    virtual long controlPanel() = 0;
    virtual long future(long selector, void* opt) = 0;
    virtual long outputReady() = 0;
};

}  // namespace asio_abi
