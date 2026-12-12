@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "GDA_ROOT=%~dp0"
set "GDA_PY=%~dp0.runtime\py312"
if not exist "%GDA_PY%\ready-v1" goto setup
if exist "%GDA_PY%\python.exe" goto run
:setup
call "%~dp0tools\setup.cmd"
if errorlevel 1 goto failed
:run
"%GDA_PY%\python.exe" -I -B -X utf8 "%~dp0tools\launch.py" %*
exit /b %errorlevel%
:failed
echo Setup failed. Check your internet connection and write access, then try again.
if "%~1"=="" pause
exit /b 1
