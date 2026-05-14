"""FastAPI server for RAG Knowledge Base."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from models import QueryRequest, QueryResponse, UploadResponse
from rag_pipeline import RAGPipeline

load_dotenv()

pipeline: RAGPipeline | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global pipeline
    pipeline = RAGPipeline(persist_dir="./chroma_data")
    logger.info("RAG Knowledge Base started")
    yield
    logger.info("RAG Knowledge Base shutdown")


app = FastAPI(title="RAG Knowledge Base", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


ALLOWED_EXTENSIONS = {".txt", ".md", ".pdf"}


@app.post("/upload", response_model=UploadResponse)
async def upload_file(file: UploadFile = File(...)):
    if not pipeline:
        raise HTTPException(503, "Service starting")

    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"Unsupported format: {ext}. Allowed: {ALLOWED_EXTENSIONS}")

    content = await file.read()
    doc = await pipeline.ingest(content, file.filename)

    # Count chunks for this document
    chunks = pipeline.vector_store.count()

    return UploadResponse(
        doc_id=doc.id,
        filename=file.filename,
        chunks=chunks,
        status="indexed",
    )


@app.post("/query", response_model=QueryResponse)
async def query(req: QueryRequest):
    if not pipeline:
        raise HTTPException(503, "Service starting")
    return await pipeline.query(req)


@app.get("/stats")
async def stats():
    if not pipeline:
        return {"status": "not_ready"}
    return pipeline.get_stats()


@app.get("/health")
async def health():
    return {"status": "ok", "docs": pipeline.get_stats()["documents"] if pipeline else 0}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
