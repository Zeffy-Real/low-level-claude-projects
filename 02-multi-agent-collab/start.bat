@echo off
echo === Multi-Agent Collaboration System ===
cd /d "%~dp0backend"
if not exist .env (
  echo OPENAI_API_KEY=sk-your-key-here > .env
  echo Created .env — please set your OPENAI_API_KEY
)
echo Starting backend on http://localhost:8001
python main.py
