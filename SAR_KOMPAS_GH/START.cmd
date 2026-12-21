@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Die lokale Python-Umgebung fehlt.
    echo Bitte zuerst die Einrichtung in ANLEITUNG.txt durchfuehren.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" web.py --open-browser
pause
