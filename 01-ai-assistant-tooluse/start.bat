@echo off
echo === AI Assistant (Tool-Use) ===
cd /d "%~dp0backend"
if not exist .env (
  copy .env.example .env
  echo Created .env from .env.example — please set your OPENAI_API_KEY
)
echo Starting backend on http://localhost:8000
python main.py
