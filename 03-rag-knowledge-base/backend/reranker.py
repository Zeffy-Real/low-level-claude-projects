"""Cross-encoder re-ranker for improved retrieval precision.

Algorithm: Cross-Encoder computes query-document relevance scores,
significantly outperforming cosine similarity on embedding vectors.
Falls back gracefully if model is unavailable.
"""

from __future__ import annotations

from loguru import logger


class Reranker:
    """Cross-encoder re-ranker with fallback to score-based sorting."""

    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"):
        self.model_name = model_name
        self._model = None
        self._loaded = False

    def _load(self):
        if not self._loaded:
            try:
                from sentence_transformers import CrossEncoder
                self._model = CrossEncoder(self.model_name)
                self._loaded = True
                logger.info("Loaded cross-encoder: {}", self.model_name)
            except Exception as e:
                logger.warning("Failed to load cross-encoder ({}), using fallback", e)
                self._loaded = False

    def rerank(self, query: str, results: list[dict], top_n: int = 5) -> list[dict]:
        """Re-rank search results using cross-encoder scores."""
        if not results:
            return []

        self._load()

        if not self._model:
            # Fallback: return top_n by original score
            logger.info("Using fallback re-ranking (by vector score)")
            return results[:top_n]

        pairs = [(query, r["text"]) for r in results]
        scores = self._model.predict(pairs)

        ranked = list(zip(results, scores))
        ranked.sort(key=lambda x: x[1], reverse=True)

        logger.info("Re-ranked {} items, top score: {:.4f}", len(ranked), ranked[0][1] if ranked else 0)

        output = []
        for r, score in ranked[:top_n]:
            r["rerank_score"] = float(score)
            output.append(r)

        return output
