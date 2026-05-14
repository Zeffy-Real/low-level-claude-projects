"""FastAPI server for the AI Assistant."""

from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from llm_adapter import LLMAdapter
from models import ChatRequest, ChatResponse
from orchestrator import Orchestrator

load_dotenv()

# Import tools so they register with the global registry
import tools.search  # noqa: F401
import tools.weather  # noqa: F401
import tools.calculator  # noqa: F401

llm: LLMAdapter | None = None
orchestrator: Orchestrator | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global llm, orchestrator
    provider = os.getenv("LLM_PROVIDER", "openai")
    model = os.getenv("LLM_MODEL", None)
    llm = LLMAdapter(provider=provider, model=model)
    orchestrator = Orchestrator(llm)
    logger.info("AI Assistant started | provider={} model={}", provider, llm.model)
    yield
    logger.info(
        "AI Assistant shutdown | total_tokens={} total_cost=${:.4f}",
        llm.total_tokens,
        llm.total_cost,
    )


app = FastAPI(title="AI Assistant Tool-Use", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    return {"status": "ok", "model": llm.model if llm else "starting"}


@app.get("/tools")
async def list_tools():
    """List all registered tools with their schemas."""
    from tools import registry
    return {"tools": registry.get_all_definitions()}


@app.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    if not orchestrator:
        raise HTTPException(status_code=503, detail="Service still starting")

    start = time.monotonic()
    reply, tool_calls = await orchestrator.process_message(
        req.conversation_id, req.message
    )
    elapsed = time.monotonic() - start

    return ChatResponse(
        conversation_id=orchestrator.conversation_manager.get_or_create(
            req.conversation_id
        ).id,
        reply=reply,
        tool_calls=tool_calls,
    )


@app.get("/usage")
async def usage():
    """Get token and cost statistics."""
    if not llm:
        return {"status": "not_started"}
    return {
        "total_tokens": llm.total_tokens,
        "total_cost": round(llm.total_cost, 6),
        "model": llm.model,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
