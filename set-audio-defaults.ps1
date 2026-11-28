# Вывод по умолчанию -> колонки, ввод по умолчанию -> CABLE Output (очищенный микрофон для Discord).
# Нужен потому, что Windows после установки VB-CABLE сама делает CABLE Input выводом по умолчанию.
# Источник интерфейса: IPolicyConfig (недокументированный COM Windows, тот же подход в
# https://github.com/frgnca/AudioDeviceCmdlets).
param(
    [string]$Playback = "Динамики",
    [string]$Recording = "CABLE Output"
)
$ErrorActionPreference = "Stop"

Add-Type @"
using System;
using System.Runtime.InteropServices;
[ComImport, Guid("f8679f50-850a-41cf-9c72-430f290290c8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IPolicyConfig {
    int GetMixFormat(); int GetDeviceFormat(); int ResetDeviceFormat(); int SetDeviceFormat();
    int GetProcessingPeriod(); int SetProcessingPeriod(); int GetShareMode(); int SetShareMode();
    int GetPropertyValue(); int SetPropertyValue();
    [PreserveSig] int SetDefaultEndpoint([MarshalAs(UnmanagedType.LPWStr)] string id, int role);
}
[ComImport, Guid("870af99c-171d-4f9e-af0d-e63df40c2bc9")] class CPolicyConfigClient {}
public static class AudioDefault {
    public static void Set(string id) {
        var pc = (IPolicyConfig)new CPolicyConfigClient();
        for (int role = 0; role < 3; role++) {  // console, multimedia, communications
            int hr = pc.SetDefaultEndpoint(id, role);
            if (hr != 0) Marshal.ThrowExceptionForHR(hr);
        }
    }
}
"@

function Find-Endpoint([string]$kind, [string]$name) {
    $prefix = if ($kind -eq "Render") { "{0.0.0.00000000}." } else { "{0.0.1.00000000}." }
    $base = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\$kind"
    foreach ($k in Get-ChildItem $base) {
        if ((Get-ItemProperty $k.PSPath).DeviceState -ne 1) { continue }
        $p = Get-ItemProperty "$($k.PSPath)\Properties"
        $full = "$($p.'{a45c254e-df1c-4efd-8020-67d146a850e0},2') ($($p.'{b3f8fa53-0004-438e-9003-51a46e139bfc},6'))"
        if ($full -like "*$name*") { return @{ Id = $prefix + $k.PSChildName; Name = $full } }
    }
    throw "Не найдено активное устройство ($kind) «$name»"
}

foreach ($t in @(@("Render", $Playback), @("Capture", $Recording))) {
    $ep = Find-Endpoint $t[0] $t[1]
    [AudioDefault]::Set($ep.Id)
    "$($t[0]) по умолчанию: $($ep.Name)"
}
