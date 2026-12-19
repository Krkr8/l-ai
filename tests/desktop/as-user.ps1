# Runs the packaged checks without administrator rights, the way an ordinary person has them.
# GitHub's Windows computers work as administrator otherwise, and an installer that needs that would go unnoticed.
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
}
runas /trustlevel:0x20000 "cmd /c $script"
$end = (Get-Date).AddMinutes(8)
while (-not (Test-Path $done) -and (Get-Date) -lt $end) { Start-Sleep -Milliseconds 500 }
Get-Content $log
if (-not (Test-Path $done)) { Write-Output "The checks didn't end in time."; exit 1 }
Start-Sleep -Milliseconds 200
exit [int](Get-Content $done)
