"""FastAPI server for Browser Agent."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from models import TaskRequest, TaskResponse
from orchestrator import BrowserOrchestrator

load_dotenv()

orchestrator: BrowserOrchestrator | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global orchestrator
    orchestrator = BrowserOrchestrator()
    logger.info("Browser Agent started")
    yield
    logger.info("Browser Agent shutdown")


app = FastAPI(title="Browser Agent", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.post("/run")
async def run_task(req: TaskRequest):
    if not orchestrator:
        raise HTTPException(503, "Service starting")
    return await orchestrator.run(req)


@app.get("/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8003)
