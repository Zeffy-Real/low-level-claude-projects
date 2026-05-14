@echo off
cd /d "%~dp0"
echo Starting Email Agent on port 8006...
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8006 --reload
pause
