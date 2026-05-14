@echo off
title AI Resume Optimizer
echo ============================================
echo   AI Resume Optimizer (AI简历优化器)
echo ============================================
echo.

cd /d "%~dp0"
cd backend

echo [1/2] Installing dependencies ...
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo Failed to install dependencies.
    pause
    exit /b 1
)

echo [2/2] Starting server on http://localhost:8010
echo.
uvicorn main:app --host 0.0.0.0 --port 8010 --reload

pause
