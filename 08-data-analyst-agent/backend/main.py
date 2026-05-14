"""
AI Data Analyst — FastAPI Application

Endpoints:
  POST /query  — Natural language to SQL query execution with visualization
  GET  /tables — List database tables with schema information

Run:
  uvicorn backend.main:app --reload --port 8007
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from .models import QueryRequest, QueryResponse, ChartSpec
from .nl2sql import NL2SQLEngine
from .visualizer import generate_chart_spec

load_dotenv()

app = FastAPI(
    title="AI Data Analyst",
    description="Natural language to SQL query engine with auto-visualization",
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
# Configuration
# ---------------------------------------------------------------------------
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data.db")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
NL2SQL_MODEL = os.getenv("NL2SQL_MODEL", "gpt-4o-mini")

# ---------------------------------------------------------------------------
# Engine (lazy init)
# ---------------------------------------------------------------------------
_engine: NL2SQLEngine | None = None


def get_engine() -> NL2SQLEngine:
    global _engine
    if _engine is None:
        if not OPENAI_API_KEY:
            logger.warning("OPENAI_API_KEY not set; NL2SQL will fail")
        _engine = NL2SQLEngine(
            database_url=DATABASE_URL,
            openai_api_key=OPENAI_API_KEY,
            model=NL2SQL_MODEL,
        )
    return _engine


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.get("/health")
async def health():
    return {"status": "ok", "service": "ai-data-analyst"}


@app.get("/tables")
async def list_tables():
    """List all database tables with schema information."""
    try:
        engine = get_engine()
        tables = engine.get_table_info()
        return {"tables": [t.model_dump() for t in tables]}
    except Exception as e:
        logger.error(f"Failed to list tables: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/query", response_model=QueryResponse)
async def query(request: QueryRequest):
    """Execute a natural language query against the database."""
    logger.info(f"Query: {request.question}")

    engine = get_engine()
    sql, results, error = engine.query(request)

    # If no results and no error, the question may have been unanswerable
    if error:
        return QueryResponse(
            question=request.question,
            sql=sql or "",
            results=[],
            columns=[],
            row_count=0,
            explanation=f"Query failed: {error}",
            chart=None,
            error=error,
        )

    columns = list(results[0].keys()) if results else []

    # Auto-generate chart
    chart: ChartSpec | None = None
    if results and columns:
        try:
            chart = generate_chart_spec(request.question, columns, results)
        except Exception as e:
            logger.warning(f"Chart generation skipped: {e}")

    # Build explanation
    row_count = len(results)
    if row_count == 0:
        explanation = f"The query ran successfully but returned no results. SQL: {sql}"
    elif row_count <= 5:
        explanation = f"Found {row_count} record(s). SQL: {sql}"
    else:
        explanation = f"Found {row_count} records. SQL: {sql}"

    return QueryResponse(
        question=request.question,
        sql=sql or "",
        results=results or [],
        columns=columns,
        row_count=row_count,
        explanation=explanation,
        chart=chart,
        error=None,
    )


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8007, reload=True)
