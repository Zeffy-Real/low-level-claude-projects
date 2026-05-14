"""
FastAPI application for AI Resume Optimizer (AI简历优化器).

Endpoints:
  POST /auth/register   – create account
  POST /auth/login      – authenticate, receive token
  POST /analyze         – analyse a resume
  GET  /history         – past analyses for the current user
  GET  /health          – liveness check
"""

import os
from typing import Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from auth import authenticate_user, create_session, create_user, get_user_by_token
from analyzer import ResumeAnalyzer
from models import AnalysisResult, get_db, init_db

load_dotenv()

# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------

app = FastAPI(
    title="AI Resume Optimizer",
    description="AI简历优化器 – AI-powered resume analysis",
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
# Pydantic schemas
# ---------------------------------------------------------------------------


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=50)
    email: str = Field(..., max_length=100)
    password: str = Field(..., min_length=4, max_length=128)


class LoginRequest(BaseModel):
    username: str
    password: str


class AnalyzeRequest(BaseModel):
    resume_text: str = Field(..., min_length=20)


class TokenResponse(BaseModel):
    token: str
    user_id: int
    username: str


class HistoryItem(BaseModel):
    id: int
    overall_score: float
    strengths: list
    weaknesses: list
    created_at: str


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------


async def get_current_user(
    authorization: Optional[str] = Header(None),
    db: AsyncSession = Depends(get_db),
):
    """Validate Bearer token and return the authenticated User."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    token = authorization[7:]
    user = await get_user_by_token(db, token)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------


@app.on_event("startup")
async def on_startup():
    await init_db()
    logger.info("Database tables ready")


# ---------------------------------------------------------------------------
# Auth routes
# ---------------------------------------------------------------------------


@app.post("/auth/register", response_model=TokenResponse)
async def register(req: RegisterRequest, db: AsyncSession = Depends(get_db)):
    try:
        user = await create_user(db, req.username, req.email, req.password)
        session = await create_session(db, user.id)
        return TokenResponse(token=session.token, user_id=user.id, username=user.username)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/auth/login", response_model=TokenResponse)
async def login(req: LoginRequest, db: AsyncSession = Depends(get_db)):
    user = await authenticate_user(db, req.username, req.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    session = await create_session(db, user.id)
    return TokenResponse(token=session.token, user_id=user.id, username=user.username)


# ---------------------------------------------------------------------------
# Resume analysis
# ---------------------------------------------------------------------------


@app.post("/analyze")
async def analyze(
    req: AnalyzeRequest,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="OPENAI_API_KEY not configured on server")

    analyzer = ResumeAnalyzer(api_key=api_key)

    try:
        result = await analyzer.analyze(req.resume_text)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Analysis failed: {exc}")

    # Persist raw resume data
    resume = ResumeData(user_id=user.id, raw_text=req.resume_text)
    db.add(resume)
    await db.commit()
    await db.refresh(resume)

    # Persist analysis
    analysis = AnalysisResult(
        user_id=user.id,
        resume_id=resume.id,
        overall_score=result.get("overall_score", 0),
        strengths=result.get("strengths", []),
        weaknesses=result.get("weaknesses", []),
        suggestions=result.get("suggestions", []),
        section_scores=result.get("section_scores", {}),
        keywords_found=result.get("keywords_found", []),
        keywords_missing=result.get("keywords_missing", []),
        format_issues=result.get("format_issues", []),
        raw_analysis=str(result),
    )
    db.add(analysis)
    await db.commit()
    await db.refresh(analysis)

    return {
        "id": analysis.id,
        "overall_score": analysis.overall_score,
        "strengths": analysis.strengths,
        "weaknesses": analysis.weaknesses,
        "suggestions": analysis.suggestions,
        "section_scores": analysis.section_scores,
        "keywords_found": result.get("keywords_found", []),
        "keywords_missing": result.get("keywords_missing", []),
        "format_issues": result.get("format_issues", []),
        "created_at": analysis.created_at.isoformat(),
    }


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------


@app.get("/history")
async def history(user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    stmt = (
        select(AnalysisResult)
        .where(AnalysisResult.user_id == user.id)
        .order_by(desc(AnalysisResult.created_at))
        .limit(20)
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [
        HistoryItem(
            id=r.id,
            overall_score=r.overall_score,
            strengths=r.strengths or [],
            weaknesses=r.weaknesses or [],
            created_at=r.created_at.isoformat(),
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------


@app.get("/health")
async def health():
    return {"status": "ok"}
