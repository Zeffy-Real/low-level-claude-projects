"""
Memory Consolidation — Hierarchical Transfer Between Memory Tiers

Ebbinghaus Forgetting Curve:
  P(recall) = e^(-t / S)
  where S = strength = importance * 24 (hours), t = time since last access

Consolidation Pipeline:
  Working → Episodic (on demand / periodic)
    - Evicted working memories with importance > threshold → episodic
    - Low-importance working memories → forgotten

  Episodic → Semantic (on demand / periodic)
    - High-importance, frequently accessed episodic memories → semantic
    - Semantic storage includes LLM-generated summary + extracted entities

  Forgetting:
    - Memories below recall probability threshold are pruned
"""

import math
import time
from datetime import datetime
from typing import Optional

from loguru import logger

from .models import Memory, MemoryType, ConsolidationReport
from .compression import MemoryCompressor


def forgetting_curve_recall_probability(
    hours_since_access: float,
    importance: float,
    strength_multiplier: float = 24.0,
) -> float:
    """Ebbinghaus forgetting curve.

    P(recall) = e^(-t / S)
    S = importance * strength_multiplier (in hours)
    """
    if importance <= 0:
        return 0.0
    strength = importance * strength_multiplier
    return math.exp(-hours_since_access / strength)


def should_forget(
    memory: Memory,
    threshold: float = 0.05,
    now: Optional[datetime] = None,
) -> bool:
    """Determine if a memory should be forgotten based on recall probability."""
    if now is None:
        now = datetime.utcnow()

    last = memory.last_accessed or memory.timestamp
    hours_since = (now - last).total_seconds() / 3600

    prob = forgetting_curve_recall_probability(hours_since, memory.importance)
    return prob < threshold


class ConsolidationEngine:
    """Background consolidation — moves memories up the hierarchy and forgets old ones."""

    def __init__(
        self,
        working_memory,
        episodic_memory,
        semantic_memory,
        openai_client=None,
        model: str = "gpt-4o-mini",
    ):
        self.working = working_memory
        self.episodic = episodic_memory
        self.semantic = semantic_memory
        self.compressor = MemoryCompressor(openai_client, model)

        # Thresholds
        self.working_to_episodic_threshold = 0.4
        self.episodic_to_semantic_threshold = 0.6
        self.forgetting_threshold = 0.05

    def consolidate(self) -> ConsolidationReport:
        """Run the full consolidation pipeline."""
        report = ConsolidationReport()
        logger.info("Starting memory consolidation...")

        # Step 1: Working → Episodic
        w2e = self._transfer_working_to_episodic()
        report.working_to_episodic = w2e
        if w2e > 0:
            report.details.append(f"Moved {w2e} working memories to episodic")

        # Step 2: Episodic → Semantic
        e2s = self._transfer_episodic_to_semantic()
        report.episodic_to_semantic = e2s
        if e2s > 0:
            report.details.append(f"Consolidated {e2s} episodic memories to semantic")

        # Step 3: Forget
        forgotten = self._forget_old_memories()
        report.forgotten = forgotten
        if forgotten > 0:
            report.details.append(f"Forgot {forgotten} memories below recall threshold")

        logger.info(f"Consolidation complete: {report.model_dump()}")
        return report

    def _transfer_working_to_episodic(self) -> int:
        """Move important working memories to episodic storage."""
        count = 0
        now = datetime.utcnow()

        for mem in self.working.get_all():
            # Score current importance including recency/frequency
            from .memory_store import _score_importance
            score = _score_importance(mem, now)

            if score >= self.working_to_episodic_threshold:
                self.episodic.add(
                    content=mem.content,
                    metadata={**mem.metadata, "source": "working", "original_id": mem.id},
                    importance=mem.importance,
                )
                self.working.delete(mem.id)
                count += 1

        return count

    def _transfer_episodic_to_semantic(self) -> int:
        """Transfer high-importance episodic memories to semantic vector store."""
        count = 0
        now = datetime.utcnow()

        for mem in self.episodic.get_all():
            from .memory_store import _score_importance
            score = _score_importance(mem, now, decay_half_life_hours=48.0)

            if score >= self.episodic_to_semantic_threshold:
                # Compress before storing semantically
                compressed = self.compressor.compress_memory(mem.content, mem.metadata)

                self.semantic.add(
                    content=compressed["summary"] or mem.content,
                    metadata={
                        **mem.metadata,
                        "source": "episodic",
                        "original_id": mem.id,
                        "entities": compressed["entities"],
                        "compression_ratio": compressed["compression_ratio"],
                    },
                    importance=mem.importance,
                )
                count += 1

        return count

    def _forget_old_memories(self) -> int:
        """Remove memories with recall probability below threshold."""
        count = 0
        now = datetime.utcnow()

        # Forget from working memory
        for mem in self.working.get_all():
            if should_forget(mem, self.forgetting_threshold, now):
                if self.working.delete(mem.id):
                    count += 1

        return count
