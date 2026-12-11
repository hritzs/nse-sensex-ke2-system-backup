@echo off
REM Build dist\WhiteGammaLive.exe (one file, no console) with PyInstaller.
REM Uses a clean virtual environment (.buildenv) so Anaconda's numpy / Qt / IPython
REM are not packed in: the EXE only needs fastapi, uvicorn, websockets and pywebview.
cd /d "%~dp0"

set PY=
if exist "%USERPROFILE%\anaconda3\python.exe" set PY="%USERPROFILE%\anaconda3\python.exe"
if not defined PY for %%P in (python.exe py.exe) do if not defined PY (where %%P >nul 2>nul && set PY=%%P)
if not defined PY (
  echo Python not found.
  pause & exit /b 1
)

if not exist ".buildenv\Scripts\python.exe" (
  echo Creating build environment .buildenv ...
  %PY% -m venv .buildenv || (pause & exit /b 1)
)
set BPY=".buildenv\Scripts\python.exe"

echo Installing PyInstaller and the app's packages into .buildenv ...
%BPY% -m pip install -q -U pip
%BPY% -m pip install -q -U pyinstaller -r requirements.txt || (pause & exit /b 1)

echo.
echo Building WhiteGammaLive.exe ...
%BPY% -m PyInstaller --noconfirm --clean WhiteGammaLive.spec
if errorlevel 1 (
  echo Build failed.
  pause & exit /b 1
)

copy /y "dist\WhiteGammaLive.exe" "WhiteGammaLive.exe" >nul
echo.
echo Done: WhiteGammaLive.exe (also in dist\)
echo   - Keep it next to config.json. marks.json, box.json, ui_state.json, the span\ folder,
echo     trade_check.txt and whitegamma.log are written next to the EXE.
echo   - A static\ folder next to the EXE overrides the UI baked into it (no rebuild needed).
echo.
pause
