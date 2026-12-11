@echo off
rem Lance Tomap sans construire l'exe (utile pour tester).
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" app.py
) else (
  py -3 app.py --browser || python app.py --browser
)
