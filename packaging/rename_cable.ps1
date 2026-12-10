# Rinomina l'uscita "CABLE In 16ch" di VB-CABLE in "MergeFX+" (Windows, e quindi rekordbox, la mostrano con quel nome).
# Come "Rinomina" nelle impostazioni audio di Windows. Serve l'amministratore (lo avvia l'installer).
# Se VB-CABLE non c'è non fa niente; si può rilanciare quando vuoi: tasto destro > Esegui con PowerShell (come amministratore).
param([string]$From = "CABLE In 16ch", [string]$To = "MergeFX+")

$code = @"
using System;
using System.Runtime.InteropServices;

[StructLayout(LayoutKind.Sequential)] public struct PropKey { public Guid Fmt; public int Pid; }
[StructLayout(LayoutKind.Explicit, Size = 24)] public struct PropVariant { [FieldOffset(0)] public ushort Vt; [FieldOffset(8)] public IntPtr Ptr; }

[ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IPropertyStore {
    int GetCount(out int count);
    int GetAt(int index, out PropKey key);
    int GetValue(ref PropKey key, out PropVariant value);
    int SetValue(ref PropKey key, ref PropVariant value);
    int Commit();
}
[ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice {
    int Activate(ref Guid iid, int clsCtx, IntPtr activationParams, out IntPtr iface);
    int OpenPropertyStore(int access, out IPropertyStore properties);
    int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
    int GetState(out int state);
}
[ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceCollection { int GetCount(out int count); int Item(int index, out IMMDevice device); }
[ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator { int EnumAudioEndpoints(int dataFlow, int stateMask, out IMMDeviceCollection devices); }
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumerator { }

public static class CableRename {
    static readonly Guid DevProps = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0");      // PKEY_Device_*
    static readonly Guid IfProps = new Guid("026e516e-b814-414b-83cd-856d6fef4822");       // PKEY_DeviceInterface_*

    static string Get(IPropertyStore ps, Guid fmt, int pid) {
        var key = new PropKey { Fmt = fmt, Pid = pid };
        PropVariant v;
        if (ps.GetValue(ref key, out v) != 0 || v.Vt != 31) return null;                   // 31 = VT_LPWSTR
        return Marshal.PtrToStringUni(v.Ptr);
    }

    static void Set(IPropertyStore ps, Guid fmt, int pid, string value) {
        var key = new PropKey { Fmt = fmt, Pid = pid };
        var v = new PropVariant { Vt = 31, Ptr = Marshal.StringToCoTaskMemUni(value) };
        try { Marshal.ThrowExceptionForHR(ps.SetValue(ref key, ref v)); }
        finally { Marshal.FreeCoTaskMem(v.Ptr); }
    }

    public static string Run(string from, string to) {
        var en = (IMMDeviceEnumerator)new MMDeviceEnumerator();
        IMMDeviceCollection all;
        Marshal.ThrowExceptionForHR(en.EnumAudioEndpoints(0, 0xF, out all));               // uscite, tutti gli stati
        int n;
        all.GetCount(out n);
        string result = "not found";
        for (int i = 0; i < n; i++) {
            IMMDevice dev;
            IPropertyStore ps;
            if (all.Item(i, out dev) != 0 || dev.OpenPropertyStore(0, out ps) != 0) continue;
            string name = Get(ps, DevProps, 2);                                              // nome del dispositivo
            if (name == to) return "already " + to;
            if (name == null || !name.StartsWith(from, StringComparison.OrdinalIgnoreCase)) continue;
            string iface = Get(ps, IfProps, 2) ?? "VB-Audio Virtual Cable";
            IPropertyStore rw;
            Marshal.ThrowExceptionForHR(dev.OpenPropertyStore(2, out rw));                   // lettura e scrittura
            Set(rw, DevProps, 2, to);                                                        // nome
            Set(rw, DevProps, 14, to + " (" + iface + ")");                                  // nome completo
            rw.Commit();
            result = "renamed " + name + " -> " + to;
        }
        return result;
    }
}
"@

try {
    Add-Type -TypeDefinition $code -Language CSharp
    Write-Output ([CableRename]::Run($From, $To))
} catch {
    Write-Output ("not renamed: " + $_.Exception.Message)
}
exit 0
