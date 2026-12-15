# Start m3pfix.exe, wait, optionally click at (clickX, clickY) in window coordinates, screenshot its window into
# research\work\m3pfix\<name>.png, print the pid.
param([string]$name = "gui", [int]$wait = 10, [int]$clickX = -1, [int]$clickY = -1)
$root = (Resolve-Path "$PSScriptRoot\..\..\..").Path
$exe = Join-Path $root "m3pfix.exe"
$p = Start-Process -FilePath $exe -WorkingDirectory (Split-Path $exe) -PassThru
Start-Sleep -Seconds $wait
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public class W3 { [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
[DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
[DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint f);
[DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
[DllImport("user32.dll")] public static extern void mouse_event(uint f, uint x, uint y, uint d, IntPtr e);
public struct RECT { public int L, T, R, B; } }
"@
$p.Refresh(); $h = $p.MainWindowHandle
[W3]::SetForegroundWindow($h) | Out-Null; Start-Sleep -Milliseconds 700
$r = New-Object W3+RECT; [W3]::GetWindowRect($h, [ref]$r) | Out-Null
if ($clickX -ge 0) {   # click at a point given in screenshot (window) coordinates, then let it redraw
    [W3]::SetCursorPos($r.L + $clickX, $r.T + $clickY) | Out-Null
    [W3]::mouse_event(2, 0, 0, 0, [IntPtr]::Zero); Start-Sleep -Milliseconds 80; [W3]::mouse_event(4, 0, 0, 0, [IntPtr]::Zero)
    Start-Sleep -Milliseconds 800
}
$bmp = New-Object System.Drawing.Bitmap ($r.R - $r.L), ($r.B - $r.T)
$g = [System.Drawing.Graphics]::FromImage($bmp); $dc = $g.GetHdc(); [W3]::PrintWindow($h, $dc, 2) | Out-Null; $g.ReleaseHdc($dc)
$bmp.Save((Join-Path $PSScriptRoot "$name.png"))
"pid=$($p.Id)"
