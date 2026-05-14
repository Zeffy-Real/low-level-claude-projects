#!/bin/bash
# Start AI Assistant (Tool-Use) — backend on :8000
echo "=== AI Assistant (Tool-Use) ==="
cd "$(dirname "$0")/backend"
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example — please set your OPENAI_API_KEY"
fi
echo "Starting backend on http://localhost:8000"
python main.py
