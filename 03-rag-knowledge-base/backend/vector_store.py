"""Vector store wrapper with CRUD and hybrid search support.

Algorithm: HNSW-based ANN search with metadata filtering.
Uses ChromaDB for persistence with optional in-memory mode.
"""

from __future__ import annotations

import uuid
from loguru import logger
import chromadb
from chromadb.config import Settings

from models import Chunk


class VectorStore:
    """ChromaDB wrapper with metadata filtering."""

    def __init__(self, persist_dir: str = "./chroma_data"):
        self.client = chromadb.PersistentClient(
            path=persist_dir,
            settings=Settings(anonymized_telemetry=False),
        )
        self.collection = self.client.get_or_create_collection(
            name="rag_docs",
            metadata={"hnsw:space": "cosine"},
        )
        logger.info("Vector store initialized ({} items)", self.collection.count())

    def add_chunks(self, chunks: list[Chunk], embeddings: list[list[float]]):
        """Batch insert chunks with embeddings."""
        if not chunks:
            return

        ids = [c.id for c in chunks]
        texts = [c.text for c in chunks]
        metadatas = [
            {**c.metadata, "doc_id": c.doc_id, "text_preview": c.text[:80]}
            for c in chunks
        ]

        self.collection.add(
            ids=ids,
            embeddings=embeddings,
            documents=texts,
            metadatas=metadatas,
        )
        logger.info("Added {} chunks to vector store", len(chunks))

    def search(
        self,
        query_embedding: list[float],
        top_k: int = 20,
        filter_doc_id: str | None = None,
    ) -> list[dict]:
        """ANN search with optional document filter."""
        where = {"doc_id": filter_doc_id} if filter_doc_id else None

        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            where=where,
            include=["documents", "metadatas", "distances"],
        )

        items = []
        if results["ids"][0]:
            for idx, doc_id in enumerate(results["ids"][0]):
                items.append({
                    "id": doc_id,
                    "text": results["documents"][0][idx],
                    "metadata": results["metadatas"][0][idx],
                    "score": 1.0 - (results["distances"][0][idx] if results["distances"][0] else 0),
                })
            items.sort(key=lambda x: x["score"], reverse=True)

        logger.info("Vector search returned {} results", len(items))
        return items

    def count(self) -> int:
        return self.collection.count()

    def delete_document(self, doc_id: str):
        self.collection.delete(where={"doc_id": doc_id})
        logger.info("Deleted document {} from vector store", doc_id)

    def reset(self):
        self.client.delete_collection("rag_docs")
        self.collection = self.client.create_collection("rag_docs")
        logger.info("Vector store reset")
