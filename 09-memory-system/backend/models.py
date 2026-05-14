"""Memory System Models

Three-tier memory architecture:
  - Working: short-term, fast dict-based storage
  - Episodic: event sequence storage
  - Semantic: vector-based fact/knowledge storage
"""

from pydantic import BaseModel, Field
from typing import Any, Optional
from enum import Enum
from datetime import datetime


class MemoryType(str, Enum):
    WORKING = "working"
    EPISODIC = "episodic"
    SEMANTIC = "semantic"


class Memory(BaseModel):
    id: str = Field(..., description="Unique memory identifier")
    type: MemoryType = Field(..., description="Memory tier")
    content: str = Field(..., description="Main memory content / description")
    metadata: dict[str, Any] = Field(default_factory=dict)
    importance: float = Field(default=0.0, ge=0.0, le=1.0, description="Importance score 0-1")
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    access_count: int = Field(default=0, description="How many times this memory was recalled")
    last_accessed: Optional[datetime] = None
    embedding: Optional[list[float]] = None

    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat(),
        }


class MemoryQuery(BaseModel):
    query: str = Field(..., description="Search query for memory recall")
    type: Optional[MemoryType] = Field(None, description="Filter by memory type")
    top_k: int = Field(default=5, ge=1, le=50, description="Max memories to return")
    min_importance: float = Field(default=0.0, ge=0.0, le=1.0)


class MemorySearchResult(BaseModel):
    memories: list[Memory]
    total_count: int
    query: str


class ConsolidationReport(BaseModel):
    working_to_episodic: int = 0
    episodic_to_semantic: int = 0
    forgotten: int = 0
    details: list[str] = Field(default_factory=list)
