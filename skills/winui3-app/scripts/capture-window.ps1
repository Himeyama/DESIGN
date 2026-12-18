param(
    [Parameter(Mandatory=$true)][string]$ProcessName,
    [string]$Output = 'screenshot.png'
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
if (-not ('WindowCapture' -as [type])) {
Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @'
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
public static class WindowCapture {
    [StructLayout(LayoutKind.Sequential)] struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr hwnd, out Rect rect);
    [DllImport("user32.dll")] static extern bool PrintWindow(IntPtr hwnd, IntPtr dc, uint flags);
    public static void Save(IntPtr hwnd, string path) {
        Rect r;
        if (!GetWindowRect(hwnd, out r) || r.Right <= r.Left || r.Bottom <= r.Top) throw new InvalidOperationException("Cannot get window bounds.");
        using (var bitmap = new Bitmap(r.Right-r.Left, r.Bottom-r.Top))
        using (var graphics = Graphics.FromImage(bitmap)) {
            IntPtr dc = graphics.GetHdc();
            try { if (!PrintWindow(hwnd, dc, 2)) throw new InvalidOperationException("PrintWindow failed."); }
            finally { graphics.ReleaseHdc(dc); }
            bitmap.Save(path, ImageFormat.Png);
        }
    }
}
'@
}
$processes = @(Get-Process -Name $ProcessName -ErrorAction Stop | Where-Object { $_.MainWindowHandle -ne [IntPtr]::Zero })
if ($processes.Count -ne 1) { throw "Expected one process with a main window; found $($processes.Count)." }
$fullPath = [IO.Path]::GetFullPath((Join-Path (Get-Location).Path $Output))
[WindowCapture]::Save($processes[0].MainWindowHandle, $fullPath)
Write-Output "Saved: $fullPath"
