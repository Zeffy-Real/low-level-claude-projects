@echo off
cd /d "%~dp0"
echo Starting AI Workflow Engine on port 8005...
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8005 --reload
pause
