"""Data models for RAG Knowledge Base."""

from __future__ import annotations

import uuid
from pydantic import BaseModel, Field


class Document(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    filename: str
    content: str
    metadata: dict = Field(default_factory=dict)


class Chunk(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    doc_id: str
    text: str
    metadata: dict = Field(default_factory=dict)
    embedding: list[float] | None = None


class Source(BaseModel):
    filename: str
    page: int | None = None
    snippet: str


class QueryRequest(BaseModel):
    query: str
    top_k: int = 5


class QueryResponse(BaseModel):
    answer: str
    sources: list[Source] = Field(default_factory=list)
    retrieval_time_ms: float = 0.0
    generation_time_ms: float = 0.0


class UploadResponse(BaseModel):
    doc_id: str
    filename: str
    chunks: int
    status: str
