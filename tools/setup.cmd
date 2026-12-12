@echo off
setlocal EnableExtensions DisableDelayedExpansion
if not defined GDA_ROOT exit /b 1
if not defined GDA_PY exit /b 1
if exist "%GDA_PY%\python.exe" goto packages
echo Game Design Analyzer - preparing local Python for Windows x64...
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -Command ^
 "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue';" ^
 "$homeDir=[IO.Path]::GetFullPath($env:GDA_ROOT); $base=Join-Path $homeDir '.runtime'; $dest=Join-Path $base 'py312';" ^
 "if ($dest -ne $env:GDA_PY -or [IntPtr]::Size -ne 8) {throw 'Use 64-bit Windows in a writable local folder.'};" ^
 "[IO.Directory]::CreateDirectory($base) | Out-Null; if ((Get-Item -LiteralPath $base -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'Expected a local .runtime directory.'};" ^
 "$tmp=Join-Path $base ('python-'+[Guid]::NewGuid().ToString('N')); $zip=$tmp+'.zip';" ^
 "$url='https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip';" ^
 "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12;" ^
 "try {Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $zip -TimeoutSec 120;" ^
 "$sha=[Security.Cryptography.SHA256]::Create(); try {$hash=[BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($zip))).Replace('-','')} finally {$sha.Dispose()};" ^
 "if ($hash -ne '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3') {throw 'Python archive SHA-256 mismatch.'};" ^
 "Add-Type -AssemblyName System.IO.Compression.FileSystem; [IO.Compression.ZipFile]::ExtractToDirectory($zip,$tmp);" ^
 "if ([IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($tmp)) -ne $base -or [IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($dest)) -ne $base) {throw 'Invalid Python location.'};" ^
 "[IO.Directory]::Move($tmp,$dest)} finally {if (Test-Path -LiteralPath $zip -PathType Leaf) {Remove-Item -LiteralPath $zip -Force}}"
if errorlevel 1 exit /b 1
:packages
"%GDA_PY%\python.exe" -I -B -X utf8 "%GDA_ROOT%tools\bootstrap.py"
exit /b %errorlevel%
