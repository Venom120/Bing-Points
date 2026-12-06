@echo off
cd /d "%~dp0"
pip install -r req.txt --quiet >nul 2>&1
start /B pythonw main.py
exit