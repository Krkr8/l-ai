# Runs the packaged checks the way an ordinary person has them: without administrator rights, at the medium level.
# GitHub's Windows computers work as administrator otherwise, and an installer that needs that would go unnoticed.
# `runas /trustlevel` isn't enough there: without UAC it leaves the process at the high level, and then an installer
# takes other ways than it does at home.
param([string]$Older, [string]$Newer)
$folder = Join-Path (Get-Location) "test-results"
New-Item -ItemType Directory -Force $folder | Out-Null
$log = Join-Path $folder "windows.log"
$done = Join-Path $folder "windows.done"
$script = Join-Path $folder "try.cmd"
@"
@echo off
cd /d "$(Get-Location)"
whoami /groups | findstr /i "S-1-16 S-1-5-32-544" > "$log"
node tests\desktop\packaged.mjs "$Older" "$Newer" >> "$log" 2>&1
echo %errorlevel% > "$done"
"@ | Set-Content -Encoding oem $script
# WebView2 takes no debugging port from a process that began as administrator, unless the whole computer says so.
# This is only for GitHub's throw-away computers.
if ($env:GITHUB_ACTIONS) {
  $policy = "HKLM:\Software\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
  New-Item -Force $policy | Out-Null
  Set-ItemProperty $policy "l-ai.exe" "--remote-debugging-port=9333"
  # A window of an administrator would swallow the keys that the checks press.
  (New-Object -ComObject Shell.Application).MinimizeAll()
}
Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;

public static class Ordinary {
  [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
  struct StartupInfo {
    public int cb; public string reserved, desktop, title;
    public int x, y, width, height, columns, rows, fill, flags; public short show, reserved2;
    public IntPtr more, input, output, error;
  }
  [StructLayout(LayoutKind.Sequential)] struct ProcessInfo { public IntPtr process, thread; public int pid, tid; }
  [StructLayout(LayoutKind.Sequential)] struct Label { public IntPtr sid; public uint attributes; }

  [DllImport("advapi32.dll", SetLastError = true)]
  static extern bool SaferCreateLevel(uint scope, uint level, uint flags, out IntPtr made, IntPtr reserved);
  [DllImport("advapi32.dll", SetLastError = true)]
  static extern bool SaferComputeTokenFromLevel(IntPtr level, IntPtr from, out IntPtr token, uint flags, IntPtr reserved);
  [DllImport("advapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
  static extern bool ConvertStringSidToSid(string text, out IntPtr sid);
  [DllImport("advapi32.dll", SetLastError = true)]
  static extern bool SetTokenInformation(IntPtr token, int kind, ref Label label, int size);
  [DllImport("advapi32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
  static extern bool CreateProcessAsUser(IntPtr token, string program, string line, IntPtr a, IntPtr b, bool inherit,
    uint flags, IntPtr environment, string folder, ref StartupInfo start, out ProcessInfo made);

  static void Check(bool fine) { if (!fine) throw new Win32Exception(); }

  public static void Run(string line) {
    IntPtr level, token;
    Check(SaferCreateLevel(2, 0x20000, 1, out level, IntPtr.Zero)); // the person's scope, an ordinary user
    Check(SaferComputeTokenFromLevel(level, IntPtr.Zero, out token, 0, IntPtr.Zero));
    var medium = new Label { attributes = 0x20 };
    Check(ConvertStringSidToSid("S-1-16-8192", out medium.sid));
    Check(SetTokenInformation(token, 25, ref medium, Marshal.SizeOf(medium)));
    var start = new StartupInfo { desktop = "winsta0\\default", flags = 1, show = 7 }; // put away, without taking the front
    start.cb = Marshal.SizeOf(start);
    ProcessInfo made;
    Check(CreateProcessAsUser(token, null, line, IntPtr.Zero, IntPtr.Zero, false, 0x10, IntPtr.Zero, null, ref start, out made));
  }
}
'@
[Ordinary]::Run("cmd.exe /c `"$script`"")
$end = (Get-Date).AddMinutes(8)
while (-not (Test-Path $done) -and (Get-Date) -lt $end) { Start-Sleep -Milliseconds 500 }
Get-Content $log
if (-not (Test-Path $done)) { Write-Output "The checks didn't end in time."; exit 1 }
Start-Sleep -Milliseconds 200
exit [int](Get-Content $done)
