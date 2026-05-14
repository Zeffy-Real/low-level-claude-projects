"""
Three-Tier Memory Store

Architecture:
  - Working Memory:   dict-based, O(1) read/write, volatile
  - Episodic Memory:  ordered event list with timestamps, append-only
  - Semantic Memory:  ChromaDB vector store for similarity-based fact retrieval

Key Algorithms:
  - Importance scoring: recency * 0.4 + frequency * 0.35 + salience * 0.25
  - Forgetting curve: P(recall) = e^(-t / S) where S = strength based on importance
"""

import uuid
from datetime import datetime, timedelta
from typing import Any, Optional

import chromadb
from chromadb.config import Settings as ChromaSettings
from loguru import logger

from .models import Memory, MemoryType, MemoryQuery


# ---------------------------------------------------------------------------
# Importance Scoring
# ---------------------------------------------------------------------------

def _score_importance(
    memory: Memory,
    now: datetime,
    decay_half_life_hours: float = 24.0,
) -> float:
    """Compute importance from recency, frequency, and base salience.

    recency weight  = exp(-hours_since_access / half_life)
    frequency bonus = min(access_count / 10, 1.0) * 0.35
    salience        = base importance * 0.25
    """
    if memory.last_accessed is None:
        hours_since = (now - memory.timestamp).total_seconds() / 3600
    else:
        hours_since = (now - memory.last_accessed).total_seconds() / 3600

    recency = max(0.0, 1.0 - hours_since / decay_half_life_hours)
    frequency = min(memory.access_count / 10.0, 1.0)
    salience = memory.importance

    score = recency * 0.40 + frequency * 0.35 + salience * 0.25
    return min(1.0, max(0.0, score))


# ---------------------------------------------------------------------------
# Working Memory
# ---------------------------------------------------------------------------

class WorkingMemory:
    """Fast, ephemeral key-value store for active session context."""

    def __init__(self, max_size: int = 50, ttl_minutes: int = 30):
        self._store: dict[str, Memory] = {}
        self.max_size = max_size
        self.ttl = timedelta(minutes=ttl_minutes)

    def add(self, content: str, metadata: dict | None = None, importance: float = 0.5) -> Memory:
        memory = Memory(
            id=f"wm-{uuid.uuid4().hex[:12]}",
            type=MemoryType.WORKING,
            content=content,
            metadata=metadata or {},
            importance=importance,
        )
        self._store[memory.id] = memory
        self._evict_if_needed()
        logger.debug(f"Working memory added: {memory.id}")
        return memory

    def get(self, memory_id: str) -> Memory | None:
        mem = self._store.get(memory_id)
        if mem:
            mem.access_count += 1
            mem.last_accessed = datetime.utcnow()
        return mem

    def query(self, query: MemoryQuery) -> list[Memory]:
        """Simple keyword match over working memory content."""
        now = datetime.utcnow()
        results = []
        query_lower = query.query.lower()

        for mem in self._store.values():
            if query.type and mem.type != query.type:
                continue
            if query.min_importance > 0 and _score_importance(mem, now) < query.min_importance:
                continue

            if query_lower in mem.content.lower():
                mem.access_count += 1
                mem.last_accessed = now
                results.append(mem)

        results.sort(key=lambda m: _score_importance(m, now), reverse=True)
        return results[: query.top_k]

    def delete(self, memory_id: str) -> bool:
        if memory_id in self._store:
            del self._store[memory_id]
            return True
        return False

    def get_all(self) -> list[Memory]:
        return list(self._store.values())

    def size(self) -> int:
        return len(self._store)

    def _evict_if_needed(self):
        if len(self._store) <= self.max_size:
            return
        now = datetime.utcnow()
        scored = [(m, _score_importance(m, now)) for m in self._store.values()]
        scored.sort(key=lambda x: x[1])
        to_evict = scored[: len(self._store) - self.max_size]
        for mem, _score in to_evict:
            del self._store[mem.id]
            logger.debug(f"Evicted working memory: {mem.id} (score={_score:.3f})")


# ---------------------------------------------------------------------------
# Episodic Memory
# ---------------------------------------------------------------------------

class EpisodicMemory:
    """Ordered, append-only event store with time-based decay."""

    def __init__(self, max_events: int = 1000):
        self._events: list[Memory] = []
        self.max_events = max_events

    def add(self, content: str, metadata: dict | None = None, importance: float = 0.3) -> Memory:
        memory = Memory(
            id=f"em-{uuid.uuid4().hex[:12]}",
            type=MemoryType.EPISODIC,
            content=content,
            metadata=metadata or {},
            importance=importance,
        )
        self._events.append(memory)
        self._truncate()
        logger.debug(f"Episodic memory added: {memory.id}")
        return memory

    def query(self, query: MemoryQuery) -> list[Memory]:
        now = datetime.utcnow()
        results = []
        query_lower = query.query.lower()

        for mem in reversed(self._events):  # newest first
            if query.type and mem.type != query.type:
                continue

            importance = _score_importance(mem, now, decay_half_life_hours=48.0)
            if query.min_importance > 0 and importance < query.min_importance:
                continue

            if query_lower in mem.content.lower():
                mem.access_count += 1
                mem.last_accessed = now
                results.append(mem)

        return results[: query.top_k]

    def get_all(self) -> list[Memory]:
        return list(self._events)

    def size(self) -> int:
        return len(self._events)

    def _truncate(self):
        if len(self._events) > self.max_events:
            self._events = self._events[-self.max_events :]


# ---------------------------------------------------------------------------
# Semantic Memory
# ---------------------------------------------------------------------------

class SemanticMemory:
    """Vector-based knowledge store using ChromaDB for similarity search."""

    def __init__(self, persist_directory: str = "./chroma_memory"):
        self.client = chromadb.PersistentClient(
            path=persist_directory,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self.collection = self.client.get_or_create_collection(
            name="semantic_memory",
            metadata={"hnsw:space": "cosine"},
        )
        self._id_counter = 0

    def add(self, content: str, metadata: dict | None = None, importance: float = 0.5, embedding: list[float] | None = None) -> Memory:
        memory = Memory(
            id=f"sm-{uuid.uuid4().hex[:12]}",
            type=MemoryType.SEMANTIC,
            content=content,
            metadata=metadata or {},
            importance=importance,
            embedding=embedding,
        )
        self._id_counter += 1

        # Use a placeholder embedding if not provided (ChromaDB requires it)
        emb = embedding if embedding else [0.0] * 384

        self.collection.add(
            ids=[memory.id],
            embeddings=[emb],
            metadatas=[{
                "content": content,
                "importance": importance,
                "timestamp": memory.timestamp.isoformat(),
                **(metadata or {}),
            }],
            documents=[content],
        )
        logger.debug(f"Semantic memory added: {memory.id}")
        return memory

    def query(self, query: MemoryQuery, query_embedding: list[float] | None = None) -> list[Memory]:
        if query_embedding is None:
            query_embedding = [0.0] * 384

        n_results = min(query.top_k, self.collection.count() or 1)

        if self.collection.count() == 0:
            return []

        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=max(1, n_results),
        )

        memories = []
        for i, mem_id in enumerate(results["ids"][0]):
            meta = results["metadatas"][0][i]
            memories.append(Memory(
                id=mem_id,
                type=MemoryType.SEMANTIC,
                content=meta.get("content", results["documents"][0][i]),
                metadata={k: v for k, v in meta.items() if k not in ("content", "importance", "timestamp")},
                importance=float(meta.get("importance", 0.5)),
                timestamp=datetime.fromisoformat(meta.get("timestamp", datetime.utcnow().isoformat())),
            ))

        return memories

    def delete(self, memory_id: str) -> bool:
        try:
            self.collection.delete(ids=[memory_id])
            return True
        except Exception:
            return False

    def get_all(self) -> list[Memory]:
        all_data = self.collection.get()
        memories = []
        for i, mem_id in enumerate(all_data["ids"]):
            meta = all_data["metadatas"][i] if all_data["metadatas"] else {}
            doc = all_data["documents"][i] if all_data["documents"] else ""
            memories.append(Memory(
                id=mem_id,
                type=MemoryType.SEMANTIC,
                content=meta.get("content", doc),
                metadata={k: v for k, v in meta.items() if k not in ("content", "importance", "timestamp")},
                importance=float(meta.get("importance", 0.5)),
                timestamp=datetime.fromisoformat(meta.get("timestamp", datetime.utcnow().isoformat())),
            ))
        return memories

    def count(self) -> int:
        return self.collection.count()


# ---------------------------------------------------------------------------
# Unified Memory Store
# ---------------------------------------------------------------------------

class MemoryStore:
    """Unified access to all three memory tiers."""

    def __init__(self, persist_directory: str = "./chroma_memory"):
        self.working = WorkingMemory()
        self.episodic = EpisodicMemory()
        self.semantic = SemanticMemory(persist_directory)

    def remember(self, content: str, mem_type: MemoryType = MemoryType.WORKING, metadata: dict | None = None, importance: float = 0.5) -> Memory:
        """Store a new memory in the specified tier."""
        if mem_type == MemoryType.WORKING:
            return self.working.add(content, metadata, importance)
        elif mem_type == MemoryType.EPISODIC:
            return self.episodic.add(content, metadata, importance)
        else:
            return self.semantic.add(content, metadata, importance)

    def recall(self, query: MemoryQuery) -> list[Memory]:
        """Search across all memory tiers."""
        results = []
        results.extend(self.working.query(query))
        results.extend(self.episodic.query(query))
        results.extend(self.semantic.query(query))

        # Deduplicate by content heuristic, keep highest importance
        seen: set[str] = set()
        deduped = []
        for mem in sorted(results, key=lambda m: m.importance, reverse=True):
            if mem.content not in seen:
                seen.add(mem.content)
                deduped.append(mem)

        return deduped[: query.top_k]

    def forget(self, memory_id: str) -> bool:
        """Delete a memory by ID across all tiers."""
        return (
            self.working.delete(memory_id)
            or self.semantic.delete(memory_id)
        )

    def get_stats(self) -> dict[str, int]:
        return {
            "working_count": self.working.size(),
            "episodic_count": self.episodic.size(),
            "semantic_count": self.semantic.count(),
            "total": self.working.size() + self.episodic.size() + self.semantic.count(),
        }
