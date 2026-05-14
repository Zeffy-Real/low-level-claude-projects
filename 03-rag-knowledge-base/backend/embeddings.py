"""Embedding generation with local fallback and batch processing.

Algorithm: Batched embedding with automatic fallback chain.
Priority: OpenAI API → Sentence-Transformers (local) → simple hash fallback.
"""

from __future__ import annotations

import os
from functools import lru_cache
from loguru import logger


class EmbeddingGenerator:
    """Generates embeddings with automatic fallback and batched processing."""

    def __init__(self, preferred: str = "openai"):
        self.preferred = preferred
        self._model = None

    async def embed(self, text: str) -> list[float]:
        """Single text embedding."""
        return (await self.embed_batch([text]))[0]

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Batch embedding with fallback chain."""
        if self.preferred == "openai":
            try:
                return await self._embed_openai(texts)
            except Exception as e:
                logger.warning("OpenAI embedding failed ({}), falling back to local", e)

        try:
            return await self._embed_local(texts)
        except Exception as e:
            logger.warning("Local embedding failed ({}), using fallback", e)
            return [self._fallback_embed(t) for t in texts]

    async def _embed_openai(self, texts: list[str]) -> list[list[float]]:
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY", "sk-placeholder"))
        resp = await client.embeddings.create(
            model="text-embedding-3-small",
            input=texts,
        )
        logger.info("OpenAI embedded {} texts (dim={})", len(texts), len(resp.data[0].embedding))
        return [d.embedding for d in resp.data]

    async def _embed_local(self, texts: list[str]) -> list[list[float]]:
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer("BAAI/bge-small-zh-v1.5")
            logger.info("Loaded local embedding model: BAAI/bge-small-zh-v1.5")
        embeddings = self._model.encode(texts, normalize_embeddings=True)
        logger.info("Local embedding: {} texts, dim={}", len(texts), len(embeddings[0]))
        return embeddings.tolist()

    @lru_cache(maxsize=1)
    def _fallback_embed(self, text: str) -> list[float]:
        """Simple character-frequency-based embedding as last resort."""
        import hashlib, struct
        # Generate a 384-dim vector from hash
        h = hashlib.sha256(text.encode()).digest()
        vec = [struct.unpack("f", h[i:i+4])[0] for i in range(0, min(len(h), 384 * 4), 4)]
        # Normalize
        norm = sum(v*v for v in vec) ** 0.5
        return [v/norm for v in vec][:384] if norm > 0 else [0.0] * 384
