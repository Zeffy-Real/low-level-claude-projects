"""
FastAPI application for the AI Research Agent.

Endpoints:
  POST /research  – start a research task (Server-Sent Events streaming)
  GET  /health    – liveness check
"""

from __future__ import annotations

import json
import os
from typing import AsyncGenerator

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from loguru import logger

from models import ResearchRequest
from researcher import ResearchAgent

load_dotenv()

# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------

app = FastAPI(
    title="AI Research Agent",
    description="Automated research pipeline: Plan, Search, Read, Analyse, Report",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# SSE helpers
# ---------------------------------------------------------------------------


def sse_event(phase: str, status: str, message: str = "", **data) -> str:
    """Format a single SSE data frame."""
    payload = json.dumps({
        "phase": phase,
        "status": status,
        "message": message,
        **data,
    }, ensure_ascii=False)
    return f"data: {payload}\n\n"


# ---------------------------------------------------------------------------
# Research endpoint (SSE streaming)
# ---------------------------------------------------------------------------


@app.post("/research")
async def research(req: ResearchRequest):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="OPENAI_API_KEY not configured")

    agent = ResearchAgent(api_key=api_key)

    async def event_stream() -> AsyncGenerator[str, None]:
        try:
            # ---- Phase 1: Plan ----
            yield sse_event("plan", "active", "Decomposing topic into subtopics...")
            subtopics = await agent.plan(req.topic)
            yield sse_event("plan", "done", f"Identified {len(subtopics)} subtopics", subtopics=subtopics)

            # ---- Phase 2: Search ----
            yield sse_event("search", "active", "Searching for sources on each subtopic...")
            sources = await agent.search(subtopics)
            yield sse_event("search", "done", f"Found {len(sources)} sources", sources_count=len(sources))

            # ---- Phase 3: Read ----
            yield sse_event("read", "active", "Fetching and extracting page content...")
            contents = await agent.read(sources)
            yield sse_event("read", "done", f"Extracted content from {len(contents)} pages", pages_read=len(contents))

            # ---- Phase 4: Analyze ----
            yield sse_event("analyze", "active", "Extracting key findings per subtopic...")
            findings = await agent.analyze(subtopics, contents)
            yield sse_event("analyze", "done", "Analysis complete", subtopics_analyzed=list(findings.keys()))

            # ---- Phase 5: Report ----
            yield sse_event("report", "active", "Generating structured markdown report...")
            report = await agent.generate_report(req.topic, subtopics, findings, sources)
            yield sse_event("report", "done", "Report generation complete", report=report)

        except Exception as exc:
            logger.error("Research pipeline failed: {}", exc)
            yield sse_event("error", "error", str(exc))
        finally:
            await agent.close()
            yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


@app.get("/health")
async def health():
    return {"status": "ok"}
