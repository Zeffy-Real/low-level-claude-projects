"""
FastAPI application for the AI Code Agent.

Endpoints:
  POST /chat        — Run the agent loop (Observe-Think-Act)
  POST /execute     — Execute a single tool call directly
  GET  /health      — Health check
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from loguru import logger

from .agent import CodeAgent
from .models import (
    ChatRequest,
    ChatResponse,
    CodeSearchRequest,
    CodeSearchResponse,
    FileOp,
    FileOperationRequest,
    FileOperationResponse,
    ShellExecRequest,
    ShellExecResponse,
)
from .tools import (
    delete_file,
    list_files,
    read_file,
    rename_file,
    run_shell,
    search_code,
    write_file,
)

load_dotenv()

# ── Lifespan ────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Code Agent API starting …")
    yield
    logger.info("Code Agent API stopped.")


app = FastAPI(
    title="AI Code Agent",
    description="Observe-Think-Act loop for automated code generation and modification.",
    version="1.0.0",
    lifespan=lifespan,
)


# ── Health ──────────────────────────────────────────────────────────────


@app.get("/health")
async def health():
    return {"status": "ok"}


# ── Chat (full agent loop) ──────────────────────────────────────────────


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    """Run the full Observe-Think-Act agent loop."""
    try:
        agent = CodeAgent(workspace=req.workspace)
        reply = agent.run(req.message)
        return ChatResponse(
            reply=reply,
            conversation_id=req.conversation_id,
            steps=agent.steps,
        )
    except Exception as exc:
        logger.opt(exception=True).error("Chat failed")
        raise HTTPException(status_code=500, detail=str(exc))


# ── Execute single tool ─────────────────────────────────────────────────


@app.post("/execute/file", response_model=FileOperationResponse)
async def execute_file_op(req: FileOperationRequest):
    """Perform a single file operation."""
    ws = req.path  # the path field doubles as workspace hint; use cwd
    workspace = os.getcwd()
    try:
        if req.op == FileOp.read:
            content = read_file(workspace, req.path)
            return FileOperationResponse(success=True, message="OK", data=content)
        elif req.op == FileOp.write:
            write_file(workspace, req.path, req.content or "")
            return FileOperationResponse(success=True, message="Written.")
        elif req.op == FileOp.delete:
            delete_file(workspace, req.path)
            return FileOperationResponse(success=True, message="Deleted.")
        elif req.op == FileOp.rename:
            rename_file(workspace, req.path, req.new_path or "")
            return FileOperationResponse(success=True, message="Renamed.")
        elif req.op == FileOp.list:
            data = list_files(workspace, req.path)
            return FileOperationResponse(success=True, message="OK", data=data)
    except Exception as exc:
        return FileOperationResponse(success=False, message=str(exc))


@app.post("/execute/shell", response_model=ShellExecResponse)
async def execute_shell(req: ShellExecRequest):
    """Execute a shell command (sandboxed)."""
    try:
        result = run_shell(req.command, os.getcwd(), req.timeout_sec)
        return ShellExecResponse(**result)
    except ValueError as exc:
        return ShellExecResponse(exit_code=-1, stdout="", stderr=str(exc))


@app.post("/execute/search", response_model=CodeSearchResponse)
async def execute_search(req: CodeSearchRequest):
    """Search code with regex."""
    matches = search_code(os.getcwd(), req.pattern, req.include, req.max_results)
    return CodeSearchResponse(matches=matches)  # type: ignore[arg-type]
