"""
FastAPI application for the AI Workflow Engine.

Endpoints:
  POST /workflows       — Create and execute a new workflow
  GET  /workflows/{id}  — Retrieve execution status / results
  GET  /health          — Health check
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from loguru import logger

from .engine import WorkflowEngine
from .models import WorkflowDef, WorkflowExec
from .nodes import get_default_runners

load_dotenv()

# ── In-memory store ─────────────────────────────────────────────────────

_executions: dict[str, WorkflowExec] = {}

# ── Lifespan ────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Workflow Engine API starting …")
    yield
    logger.info("Workflow Engine API stopped.")


app = FastAPI(
    title="AI Workflow Engine",
    description="DAG-based workflow executor with parallel dispatch, conditional branching, and retry logic.",
    version="1.0.0",
    lifespan=lifespan,
)

# ── Single shared engine instance ───────────────────────────────────────

engine = WorkflowEngine(node_runners=get_default_runners())


# ── Health ──────────────────────────────────────────────────────────────


@app.get("/health")
async def health():
    return {"status": "ok"}


# ── Create & execute workflow ───────────────────────────────────────────


@app.post("/workflows", response_model=WorkflowExec)
async def create_workflow(workflow: WorkflowDef):
    """Validate, register, and execute a workflow definition."""
    if not workflow.id:
        workflow.id = f"wf-{uuid.uuid4().hex[:8]}"

    logger.info("Received workflow '{}' ({} nodes)", workflow.name, len(workflow.nodes))

    try:
        execution = engine.execute(workflow)
    except Exception as exc:
        logger.opt(exception=True).error("Workflow execution failed")
        raise HTTPException(status_code=500, detail=str(exc))

    _executions[execution.id] = execution
    return execution


# ── Get execution status ────────────────────────────────────────────────


@app.get("/workflows/{exec_id}", response_model=WorkflowExec)
async def get_workflow(exec_id: str):
    """Retrieve the status and results of a workflow execution."""
    execution = _executions.get(exec_id)
    if execution is None:
        raise HTTPException(status_code=404, detail=f"Execution '{exec_id}' not found.")
    return execution
