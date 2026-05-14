@echo off
cd /d "%~dp0"
echo Starting MCP Server on port 8009...
call venv\Scripts\activate.bat 2>nul || echo No venv found, using system Python
uvicorn backend.main:app --host 0.0.0.0 --port 8009 --reload
pause
