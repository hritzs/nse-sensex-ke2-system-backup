@echo off
REM WhiteGamma Live — Desktop Application
REM Double-click to open the native window (no browser needed).
cd /d "%~dp0"

set PY=
if exist "%USERPROFILE%\anaconda3\python.exe" set PY="%USERPROFILE%\anaconda3\python.exe"
if not defined PY for %%P in (python.exe py.exe) do if not defined PY (where %%P >nul 2>nul && set PY=%%P)
if not defined PY (
  echo Python not found. Install Python 3.10+ or Anaconda, then run this again.
  pause & exit /b 1
)

%PY% -c "import fastapi, uvicorn, websockets, webview" 2>nul
if errorlevel 1 (
  echo Installing required packages (fastapi, uvicorn, websockets, pywebview) ...
  %PY% -m pip install -r requirements.txt || (pause & exit /b 1)
)

echo Starting WhiteGamma Live desktop app ...
%PY% -u desktop_app.py --config config.json
if errorlevel 1 pause
