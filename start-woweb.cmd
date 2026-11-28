@echo off
cd /d "%~dp0"
if not exist "logs" mkdir "logs"
".venv\Scripts\python.exe" "serve.py" >> "logs\woweb.log" 2>&1