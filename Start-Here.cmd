@echo off
setlocal EnableExtensions DisableDelayedExpansion
title FindMyNTU - Local video review
echo.
echo   FindMyNTU  /  Videos 01, 11 and 17
echo   Your videos stay on this computer.
echo   First use downloads about 178 MB of verified tools.
echo.
set "NTU_LAUNCHER=%~dp0scripts\windows_pilot.py"
if not exist "%NTU_LAUNCHER%" set "NTU_LAUNCHER=%~dp0FindMyNTU\scripts\windows_pilot.py"
if not exist "%NTU_LAUNCHER%" goto :extract
if not defined LOCALAPPDATA goto :failed
set "NTU_HOME=%LOCALAPPDATA%\FindMyNTU"
set "NTU_PY=%NTU_HOME%\python-3.13.15-r1"
set "NTU_PACKAGE=%NTU_HOME%\python-3.13.15-embed-amd64.zip"
set "NTU_HASH=d1f04d990aee1253d8569e8e5104e30fa9f5fa830899f14843448872d936a2cf"
if not exist "%NTU_HOME%\" mkdir "%NTU_HOME%"
if not exist "%NTU_HOME%\" goto :failed
if exist "%NTU_PY%\python.exe" goto :run
echo Preparing Python for Windows x64...
"%SystemRoot%\System32\curl.exe" -q --fail --location --proto "=https" --proto-redir "=https" --connect-timeout 30 --retry 1 --output "%NTU_PACKAGE%" "https://www.python.org/ftp/python/3.13.15/python-3.13.15-embed-amd64.zip"
if errorlevel 1 goto :failed
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "$ErrorActionPreference='Stop'; if ((Get-FileHash -LiteralPath $env:NTU_PACKAGE -Algorithm SHA256).Hash -ne $env:NTU_HASH) { throw 'Python download failed verification.' }; Add-Type -AssemblyName System.IO.Compression.FileSystem; $temp=$env:NTU_PY+'-'+[guid]::NewGuid().ToString('N'); [IO.Compression.ZipFile]::ExtractToDirectory($env:NTU_PACKAGE,$temp); [IO.File]::AppendAllText((Join-Path $temp 'python313._pth'),[Environment]::NewLine+'packages'+[Environment]::NewLine); [IO.Directory]::Move($temp,$env:NTU_PY)"
if errorlevel 1 goto :failed

:run
"%NTU_PY%\python.exe" -B -X utf8 -u "%NTU_LAUNCHER%"
if errorlevel 1 goto :failed
echo.
pause
exit /b 0

:extract
echo Please right-click the original ZIP and choose Extract All.
echo Open the extracted folder and double-click Start-Here again.
pause
exit /b 1

:failed
echo.
echo Processing stopped. Your source files are unchanged.
echo Check the message above. You can reopen Start-Here to resume.
echo If you need help, share the error text with private paths removed.
pause
exit /b 1
