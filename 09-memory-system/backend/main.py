"""
AI Memory System — FastAPI Application

Endpoints:
  POST /remember     — Store a new memory
  POST /recall       — Query memories across all tiers
  POST /forget       — Delete a specific memory
  POST /consolidate  — Run consolidation pipeline
  GET  /stats        — Memory tier statistics

Run:
  uvicorn backend.main:app --reload --port 8008
"""

import os
from datetime import datetime

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger
from openai import OpenAI

from .models import Memory, MemoryQuery, MemoryType, ConsolidationReport
from .memory_store import MemoryStore
from .consolidation import ConsolidationEngine

load_dotenv()

app = FastAPI(
    title="AI Memory System",
    description="Three-tier memory with consolidation and forgetting curves",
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
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
MEMORY_PERSIST_DIR = os.getenv("MEMORY_PERSIST_DIR", "./chroma_memory")

# ---------------------------------------------------------------------------
# Stores (lazy init)
# ---------------------------------------------------------------------------
_store: MemoryStore | None = None
_engine: ConsolidationEngine | None = None
_openai_client: OpenAI | None = None


def get_store() -> MemoryStore:
    global _store
    if _store is None:
        _store = MemoryStore(persist_directory=MEMORY_PERSIST_DIR)
    return _store


def get_consolidation_engine() -> ConsolidationEngine:
    global _engine, _openai_client
    if _engine is None:
        store = get_store()
        if OPENAI_API_KEY and _openai_client is None:
            _openai_client = OpenAI(api_key=OPENAI_API_KEY)
        _engine = ConsolidationEngine(
            working_memory=store.working,
            episodic_memory=store.episodic,
            semantic_memory=store.semantic,
            openai_client=_openai_client,
        )
    return _engine


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.get("/health")
async def health():
    return {"status": "ok", "service": "ai-memory-system"}


@app.post("/remember")
async def remember(
    content: str,
    type: MemoryType = MemoryType.WORKING,
    importance: float = 0.5,
    metadata: dict | None = None,
):
    """Store a new memory in the specified tier."""
    store = get_store()
    memory = store.remember(
        content=content,
        mem_type=type,
        metadata=metadata or {},
        importance=importance,
    )
    logger.info(f"Stored memory: {memory.id} [{type.value}]")
    return memory.model_dump(mode="json")


@app.post("/recall", response_model=list[dict])
async def recall(query: MemoryQuery):
    """Search memories across all tiers."""
    store = get_store()
    results = store.recall(query)
    logger.info(f"Recalled {len(results)} memories for: {query.query}")
    return [m.model_dump(mode="json") for m in results]


@app.post("/forget")
async def forget(memory_id: str):
    """Delete a specific memory by ID."""
    store = get_store()
    success = store.forget(memory_id)
    if not success:
        raise HTTPException(status_code=404, detail=f"Memory {memory_id} not found")
    logger.info(f"Forgot memory: {memory_id}")
    return {"status": "deleted", "memory_id": memory_id}


@app.post("/consolidate", response_model=ConsolidationReport)
async def consolidate():
    """Run the consolidation pipeline (working -> episodic -> semantic)."""
    engine = get_consolidation_engine()
    report = engine.consolidate()
    return report


@app.get("/stats")
async def stats():
    """Get memory tier statistics."""
    store = get_store()
    return store.get_stats()


@app.get("/memories")
async def list_memories(type: MemoryType | None = None):
    """List all memories, optionally filtered by type."""
    store = get_store()
    memories = []

    if type is None or type == MemoryType.WORKING:
        memories.extend(store.working.get_all())
    if type is None or type == MemoryType.EPISODIC:
        memories.extend(store.episodic.get_all())
    if type is None or type == MemoryType.SEMANTIC:
        memories.extend(store.semantic.get_all())

    return [m.model_dump(mode="json") for m in memories]


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8008, reload=True)
