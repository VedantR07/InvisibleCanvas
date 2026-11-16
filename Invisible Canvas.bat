@echo off
rem Invisible Canvas home screen (brain.md D82): double-click to start. Point at the app and hold (or press Enter) to
rem open it; Esc in the app comes back to the home screen; Esc on the home screen closes everything.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m invisible_canvas home %*
if errorlevel 1 pause
