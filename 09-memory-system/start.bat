@echo off
cd /d "%~dp0"
echo Starting AI Memory System on port 8008...
call venv\Scripts\activate.bat 2>nul || echo No venv found, using system Python
uvicorn backend.main:app --host 0.0.0.0 --port 8008 --reload
pause
