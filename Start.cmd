@echo off
setlocal
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "GDS_PY=%~dp0.venv\Scripts\python.exe"
if exist "%GDS_PY%" goto setup
where py >nul 2>nul
if errorlevel 1 goto python
py -3 -m venv "%~dp0.venv"
if not errorlevel 1 goto setup
:python
python -m venv "%~dp0.venv"
if errorlevel 1 goto missing
:setup
"%GDS_PY%" -c "import sys;sys.exit(0 if sys.version_info>=(3,11) else 1)"
if errorlevel 1 goto missing
fc /b "%~dp0requirements.txt" "%~dp0.venv\installed.txt" >nul 2>nul
if not errorlevel 1 goto run
"%GDS_PY%" -m pip install --only-binary=:all: -r "%~dp0requirements.txt"
if errorlevel 1 goto failed
copy /y "%~dp0requirements.txt" "%~dp0.venv\installed.txt" >nul
:run
"%GDS_PY%" -B -X utf8 "%~dp0launcher.py" %*
if errorlevel 1 goto failed
exit /b 0
:missing
echo Please install 64-bit Python 3.11 to 3.14 with pip and tkinter.
:failed
echo See the message above and README.md
pause
exit /b 1
