@echo off
REM Opens TCP port 8200 in Windows Firewall so other PCs on the LAN can open WhiteGamma Live.
REM Run once. It asks for administrator rights.
net session >nul 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)
netsh advfirewall firewall delete rule name="WhiteGamma Live 8200" >nul 2>&1
netsh advfirewall firewall add rule name="WhiteGamma Live 8200" dir=in action=allow protocol=TCP localport=8200 profile=domain,private,public
if errorlevel 1 ( echo Failed to add the firewall rule. ) else ( echo Firewall rule added: inbound TCP 8200 allowed. )
pause
