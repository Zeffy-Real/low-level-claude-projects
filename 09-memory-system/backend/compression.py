"""
Memory Compression — Summarization, Entity Extraction, and Importance Scoring

Key Algorithms:
  - Compression ratio: measures information density of raw vs compressed text
  - Entity extraction: identifies named entities from memory content
  - Importance scoring: estimates how critical a memory is for future recall
"""

import re
from datetime import datetime
from typing import Any, Optional

from loguru import logger


class MemoryCompressor:
    """Compress and enrich memories through summarization and entity extraction."""

    def __init__(self, openai_client=None, model: str = "gpt-4o-mini"):
        self.client = openai_client
        self.model = model

    def summarize(self, text: str, max_words: int = 50) -> str:
        """Summarize memory content to a concise form.

        Falls back to extractive truncation if no LLM available.
        """
        if not text or not text.strip():
            return ""

        if self.client:
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "Summarize the following memory in under "
                                f"{max_words} words. Preserve key entities, dates, "
                                "and actionable information. Output ONLY the summary."
                            ),
                        },
                        {"role": "user", "content": text},
                    ],
                    temperature=0.3,
                    max_tokens=100,
                )
                summary = response.choices[0].message.content or ""
                return summary.strip()
            except Exception as e:
                logger.warning(f"LLM summarization failed, using extractive: {e}")

        # Extractive fallback: first sentence up to max_words
        sentences = re.split(r"[.!?]", text)
        words = []
        for sent in sentences:
            sent_words = sent.strip().split()
            if len(words) + len(sent_words) > max_words:
                break
            words.extend(sent_words)
        return " ".join(words) + ("." if words else "")

    def extract_entities(self, text: str) -> list[dict[str, str]]:
        """Extract named entities from text using regex patterns.

        Returns list of {type, value} dicts.
        """
        entities = []

        # Dates (ISO format, common date strings)
        date_pattern = r"\b\d{4}-\d{2}-\d{2}\b"
        for match in re.finditer(date_pattern, text):
            entities.append({"type": "date", "value": match.group()})

        # Email addresses
        email_pattern = r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"
        for match in re.finditer(email_pattern, text):
            entities.append({"type": "email", "value": match.group()})

        # URLs
        url_pattern = r"https?://[^\s,;)]+"
        for match in re.finditer(url_pattern, text):
            entities.append({"type": "url", "value": match.group()})

        # Numbers (integers and decimals)
        num_pattern = r"\b\d+(?:\.\d+)?\b"
        for match in re.finditer(num_pattern, text):
            val = match.group()
            # Skip short numbers that are likely false positives
            if len(val) >= 3:
                entities.append({"type": "number", "value": val})

        # Capitalized words (potential named entities)
        name_pattern = r"\b[A-Z][a-z]+(?:\s[A-Z][a-z]+)*\b"
        seen_names = set()
        for match in re.finditer(name_pattern, text):
            name = match.group()
            if name not in seen_names and len(name) > 2:
                seen_names.add(name)
                entities.append({"type": "entity", "value": name})

        return entities

    def score_importance(
        self,
        text: str,
        entities: Optional[list[dict]] = None,
        recency_hours: float = 0.0,
    ) -> float:
        """Score memory importance on 0-1 scale using heuristics.

        Factors:
          - Text length: very short or very long → lower importance
          - Entity density: more entities → higher importance
          - Keyword signals: words like 'urgent', 'important', 'critical'
          - Recency: newer memories get a bonus
        """
        if not text or not text.strip():
            return 0.0

        if entities is None:
            entities = self.extract_entities(text)

        score = 0.5  # baseline

        # Text length factor (bell curve: optimal at ~100 words)
        word_count = len(text.split())
        if 10 <= word_count <= 200:
            score += 0.1
        elif word_count < 5:
            score -= 0.2

        # Entity density
        density = len(entities) / max(word_count, 1)
        score += min(density * 10, 0.15)

        # Keyword signals
        importance_signals = [
            r"\burgen[ct]\b", r"\bimportant\b", r"\bcritical\b",
            r"\bdeadline\b", r"\bremembers?\b", r"\bkey\b",
            r"\bsignificant\b", r"\bnotice\b", r"\bwarning\b",
            r"\bdecision\b", r"\bresolved?\b",
        ]
        text_lower = text.lower()
        for pattern in importance_signals:
            if re.search(pattern, text_lower):
                score += 0.05

        # Recency bonus (if within the last hour)
        if recency_hours < 1.0:
            score += 0.1 * (1.0 - recency_hours)

        return min(1.0, max(0.0, score))

    def compress_memory(self, text: str, metadata: dict | None = None) -> dict[str, Any]:
        """Full compression pipeline: summarize, extract entities, score importance.

        Returns:
          {
            "summary": str,
            "entities": list[dict],
            "importance": float,
            "compression_ratio": float,
          }
        """
        original_word_count = len(text.split())
        summary = self.summarize(text)
        summary_word_count = len(summary.split())
        entities = self.extract_entities(text)

        # Recency from metadata
        recency_hours = 0.0
        if metadata and "timestamp" in metadata:
            try:
                ts = metadata["timestamp"]
                if isinstance(ts, str):
                    ts = datetime.fromisoformat(ts)
                recency_hours = (datetime.utcnow() - ts).total_seconds() / 3600
            except (ValueError, TypeError):
                pass

        importance = self.score_importance(summary, entities, recency_hours)
        compression_ratio = (
            summary_word_count / max(original_word_count, 1)
            if original_word_count > 0
            else 0.0
        )

        return {
            "summary": summary,
            "entities": entities,
            "importance": round(importance, 4),
            "compression_ratio": round(compression_ratio, 4),
        }
