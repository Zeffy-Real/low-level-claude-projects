@echo off
cd /d "%~dp0"
echo Starting AI Code Agent on port 8004...
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8004 --reload
pause
