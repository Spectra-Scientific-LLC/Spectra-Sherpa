# Native qualification only: close a window belonging to the exact spawned PID.
param([Parameter(Mandatory = $true)][ValidateRange(1, 2147483647)][int]$OwnedProcessId)
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
public static class SherpaOwnedWindow {
    public delegate bool WindowCallback(IntPtr handle, IntPtr state);
    [DllImport("user32.dll")] static extern bool EnumWindows(WindowCallback callback, IntPtr state);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr handle, out uint processId);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr handle, StringBuilder name, int maximum);
    [DllImport("user32.dll", SetLastError = true)] static extern bool PostMessage(IntPtr handle, uint message, IntPtr wParam, IntPtr lParam);
    public static IntPtr[] Find(uint processId) {
        var result = new List<IntPtr>();
        EnumWindows((handle, state) => {
            uint owner; GetWindowThreadProcessId(handle, out owner);
            var name = new StringBuilder(256);
            if (owner == processId && GetClassName(handle, name, name.Capacity) > 0 && name.ToString() == "Chrome_WidgetWin_1") result.Add(handle);
            return true;
        }, IntPtr.Zero);
        return result.ToArray();
    }
    public static bool Close(IntPtr handle) { return PostMessage(handle, 0x0010, IntPtr.Zero, IntPtr.Zero); }
}
"@
for ($attempt = 0; $attempt -lt 40; $attempt++) {
    $windows = @([SherpaOwnedWindow]::Find([uint32]$OwnedProcessId))
    if ($windows.Count -gt 1) { throw 'Multiple owned application windows; refusing an ambiguous close' }
    if ($windows.Count -eq 1) {
        if (-not [SherpaOwnedWindow]::Close($windows[0])) { throw 'Owned window refused WM_CLOSE' }
        exit 0
    }
    Start-Sleep -Milliseconds 500
}
throw 'No Electron application window found for the owned process'
