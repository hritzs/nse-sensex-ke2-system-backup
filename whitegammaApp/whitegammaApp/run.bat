@echo off
REM WhiteGamma Live on this Windows PC. Market feed on 172.16.9.119:9002 (see config.json).
REM Double-click to start, then open http://127.0.0.1:8200/
cd /d "%~dp0"

set PY=
if exist "%USERPROFILE%\anaconda3\python.exe" set PY="%USERPROFILE%\anaconda3\python.exe"
if not defined PY for %%P in (python.exe py.exe) do if not defined PY (where %%P >nul 2>nul && set PY=%%P)
if not defined PY (
  echo Python not found. Install Python 3.10+ or Anaconda, then run this again.
  pause & exit /b 1
)

%PY% -c "import fastapi, uvicorn, websockets" 2>nul
if errorlevel 1 (
  echo Installing fastapi, uvicorn, websockets ...
  %PY% -m pip install -r requirements.txt || (pause & exit /b 1)
)

echo Checking the market feed ...
%PY% check_feed.py
echo.
echo Starting WhiteGamma Live at http://127.0.0.1:8200/  (close this window to stop)
start "" http://127.0.0.1:8200/
%PY% -u server.py --config config.json
pause
