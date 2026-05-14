"""
FastAPI application for the Email Agent.

Endpoints:
  GET    /emails          — List emails (optionally grouped into threads)
  GET    /emails/{id}/summary — AI classification + summary of a single email
  POST   /emails/draft    — Draft a reply to an email
  POST   /emails/action   — Execute an action (reply, archive, label, delete, etc.)
  GET    /emails/priority — Get priority-sorted inbox with AI summaries
  GET    /health          — Health check
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from loguru import logger

from .agent import EmailAgent
from .models import (
    EmailAction,
    EmailActionResponse,
    EmailMessage,
    EmailSummary,
    EmailThread,
)

load_dotenv()

# ── Lifespan ────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Email Agent API starting …")
    yield
    logger.info("Email Agent API stopped.")


app = FastAPI(
    title="Email Agent",
    description="AI-powered email triage: classify, summarise, draft replies, and manage labels.",
    version="1.0.0",
    lifespan=lifespan,
)

# ── Health ──────────────────────────────────────────────────────────────


@app.get("/health")
async def health():
    return {"status": "ok"}


# ── List emails ─────────────────────────────────────────────────────────


@app.get("/emails", response_model=list[EmailMessage] | list[EmailThread])
async def list_emails(
    folder: str = Query("INBOX", description="IMAP folder."),
    limit: int = Query(20, ge=1, le=200),
    unseen_only: bool = Query(False),
    group_by_thread: bool = Query(False),
):
    """Fetch recent emails (or threads) from the mailbox."""
    agent = EmailAgent()
    try:
        if group_by_thread:
            return agent.list_threads(folder, limit)
        return agent.list_emails(folder, limit, unseen_only)
    except Exception as exc:
        logger.opt(exception=True).error("Failed to list emails")
        raise HTTPException(status_code=502, detail=str(exc))


# ── Email summary (AI classification) ───────────────────────────────────


@app.get("/emails/{email_id}/summary", response_model=EmailSummary)
async def summarize_email(email_id: str):
    """Classify and summarise a single email by its ID."""
    agent = EmailAgent()
    try:
        emails = agent.list_emails(limit=200)
        target = next((e for e in emails if e.id == email_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail=f"Email '{email_id}' not found.")
        return agent.classify_and_summarize(target)
    except HTTPException:
        raise
    except Exception as exc:
        logger.opt(exception=True).error("Summarize failed")
        raise HTTPException(status_code=502, detail=str(exc))


# ── Draft a reply ───────────────────────────────────────────────────────


class DraftRequest(EmailMessage):
    """Override to make fields optional for the draft endpoint."""

    user_intent: str = ""


@app.post("/emails/draft")
async def draft_reply(req: DraftRequest):
    """Draft a reply to an email using AI."""
    agent = EmailAgent()
    try:
        draft = agent.draft_reply(req, req.user_intent)
        return draft
    except Exception as exc:
        logger.opt(exception=True).error("Draft failed")
        raise HTTPException(status_code=502, detail=str(exc))


# ── Execute action ──────────────────────────────────────────────────────


@app.post("/emails/action", response_model=EmailActionResponse)
async def execute_action(action: EmailAction):
    """Perform an email action: reply, archive, move, label, delete, etc."""
    agent = EmailAgent()
    try:
        return agent.execute_action(action)
    except Exception as exc:
        logger.opt(exception=True).error("Action failed")
        raise HTTPException(status_code=502, detail=str(exc))


# ── Priority inbox ─────────────────────────────────────────────────────


@app.get("/emails/priority", response_model=list[EmailSummary])
async def priority_inbox(
    folder: str = Query("INBOX"),
    limit: int = Query(50, ge=1, le=200),
):
    """Fetch, classify, and return emails sorted by AI priority score."""
    agent = EmailAgent()
    try:
        return agent.get_priority_inbox(folder, limit)
    except Exception as exc:
        logger.opt(exception=True).error("Priority inbox failed")
        raise HTTPException(status_code=502, detail=str(exc))
