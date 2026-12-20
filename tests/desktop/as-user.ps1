# Runs the packaged checks as an ordinary person, with an account of their own and no administrator rights.
# GitHub's Windows computers work as administrator otherwise. An installer that needs that would go unnoticed, and
# installers take other ways there than they do at home.
param([string]$Older, [string]$Newer)
if (-not $env:GITHUB_ACTIONS) { throw "This makes an account. It is only for GitHub's throw-away computers." }

$here = (Get-Location).Path
$folder = Join-Path $here "test-results"
$hands = Join-Path $folder "hands"
New-Item -ItemType Directory -Force $hands | Out-Null
$log = Join-Path $folder "windows.log"
$done = Join-Path $folder "windows.done"
$script = Join-Path $folder "try.cmd"
@"
@echo off
cd /d "$here"
rem Windows hands down the surroundings of the administrator.
set USERNAME=kim
set USERPROFILE=%SystemDrive%\Users\kim
set HOMEPATH=\Users\kim
set APPDATA=%USERPROFILE%\AppData\Roaming
set LOCALAPPDATA=%USERPROFILE%\AppData\Local
set TEMP=%LOCALAPPDATA%\Temp
set TMP=%TEMP%
if not exist "%TEMP%" mkdir "%TEMP%"
set L_AI_HANDS=$hands
whoami /groups | findstr /i "S-1-16 S-1-5-32" > "$log"
"$((Get-Command node).Source)" tests\desktop\packaged.mjs "$Older" "$Newer" >> "$log" 2>&1
echo %errorlevel% > "$done"
"@ | Set-Content -Encoding oem $script

# WebView2 listens to its debugging port only when the person or the whole computer says so.
$policy = "HKLM:\Software\Policies\Microsoft\Edge\WebView2\AdditionalBrowserArguments"
New-Item -Force $policy | Out-Null
Set-ItemProperty $policy "l-ai.exe" "--remote-debugging-port=9333"
(New-Object -ComObject Shell.Application).MinimizeAll()

$password = ConvertTo-SecureString -AsPlainText -Force "Aa1!$([guid]::NewGuid())"
New-LocalUser kim -Password $password | Out-Null
Add-LocalGroupMember -SID S-1-5-32-545 -Member kim
icacls $here /grant "kim:(OI)(CI)M" /Q | Out-Null
$kim = New-Object System.Management.Automation.PSCredential "$env:COMPUTERNAME\kim", $password
Start-Process cmd.exe "/c `"$script`"" -Credential $kim -LoadUserProfile -WorkingDirectory $here -WindowStyle Minimized

# Windows here belong to the administrator, and they take no keys from a program of an ordinary person. So the keys are
# pressed from this side, where they arrive like those of a real keyboard.
$ask = Join-Path $hands "ask.ps1"
$end = (Get-Date).AddMinutes(9)
while (-not (Test-Path $done) -and (Get-Date) -lt $end) {
  if (Test-Path $ask) {
    $work = Join-Path $hands "now.ps1"
    Move-Item -Force $ask $work
    $said = powershell -NoProfile -ExecutionPolicy Bypass -File $work
    Set-Content (Join-Path $hands "said.part") "$said"
    Move-Item -Force (Join-Path $hands "said.part") (Join-Path $hands "said")
  }
  Start-Sleep -Milliseconds 50
}
Get-Content $log
if (-not (Test-Path $done)) { Write-Output "The checks didn't end in time."; exit 1 }
Start-Sleep -Milliseconds 200
exit [int](Get-Content $done)
