"""FastAPI server for Multi-Agent Collaboration System."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from llm_adapter import LLMAdapter
from models import Task, TaskRequest, TaskResponse, TaskStatus
from orchestrator import Orchestrator

load_dotenv()

llm: LLMAdapter | None = None
orchestrator: Orchestrator | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global llm, orchestrator
    llm = LLMAdapter(model=os.getenv("LLM_MODEL", "gpt-4o-mini"))
    orchestrator = Orchestrator(llm)
    logger.info("Multi-Agent System started")
    yield
    logger.info("Multi-Agent System shutdown")


app = FastAPI(title="Multi-Agent Collaboration System", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/tasks", response_model=TaskResponse)
async def create_task(req: TaskRequest):
    if not orchestrator:
        raise HTTPException(503, "Service starting")
    task = Task(user_request=req.message)
    task = await orchestrator.run(task)
    return TaskResponse(
        task_id=task.id,
        status=task.status,
        plan=task.plan,
        steps=[s.model_dump() for s in task.steps],
        final_answer=task.final_answer,
    )


@app.get("/tasks/{task_id}", response_model=TaskResponse)
async def get_task(task_id: str):
    if not orchestrator:
        raise HTTPException(503, "Service starting")
    task = orchestrator.get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    return TaskResponse(
        task_id=task.id,
        status=task.status,
        plan=task.plan,
        steps=[s.model_dump() for s in task.steps],
        final_answer=task.final_answer,
    )


@app.get("/tasks")
async def list_tasks():
    if not orchestrator:
        return {"tasks": []}
    tasks = orchestrator.get_all_tasks()
    return {"tasks": [
        {"task_id": t.id, "status": t.status.value, "plan": t.plan, "steps": len(t.steps)}
        for t in tasks
    ]}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
