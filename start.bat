@echo off
rem echofix: runs in the background, tray icon next to the clock (click it to open the window).
rem Options for echofix.py (e.g. --mic "name") can be added after tray.py. Running it again just opens the window.
cd /d "%~dp0"
start "" ".venv\Scripts\pythonw.exe" tray.py %*
