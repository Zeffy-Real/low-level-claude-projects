"""Main RAG pipeline: ingest → retrieve → rerank → generate.

Algorithm highlights:
- Batch ingestion with automatic chunking and embedding
- Hybrid retrieval (vector ANN + cross-encoder rerank)
- Context window assembly with token budget management
- Citation-aware generation with source tracking
"""

from __future__ import annotations

import os
import time
import uuid
from pathlib import Path
from loguru import logger

from models import Document, Chunk, Source, QueryRequest, QueryResponse
from document_parser import parse_bytes
from chunker import Chunker
from embeddings import EmbeddingGenerator
from vector_store import VectorStore
from reranker import Reranker


class RAGPipeline:
    """End-to-end RAG pipeline."""

    def __init__(self, persist_dir: str = "./chroma_data"):
        self.chunker = Chunker(chunk_size=512, chunk_overlap=128)
        self.embeddings = EmbeddingGenerator(preferred="openai")
        self.vector_store = VectorStore(persist_dir)
        self.reranker = Reranker()
        self._documents: dict[str, Document] = {}

    async def ingest(self, content: bytes, filename: str) -> Document:
        """Parse, chunk, embed, and store a document."""
        text = parse_bytes(content, filename)
        doc_id = uuid.uuid4().hex[:12]

        doc = Document(id=doc_id, filename=filename, content=text)
        doc.metadata = {"filename": filename, "size_bytes": len(content)}

        chunks = self.chunker.chunk(text, doc_id, {"filename": filename})
        logger.info("Created {} chunks for {}", len(chunks), filename)

        # Batch embed all chunks
        texts = [c.text for c in chunks]
        embeddings = await self.embeddings.embed_batch(texts)

        # Store in vector database
        self.vector_store.add_chunks(chunks, embeddings)

        self._documents[doc_id] = doc
        logger.info("Ingested '{}' ({} chunks, {} chars)", filename, len(chunks), len(text))
        return doc

    async def query(self, req: QueryRequest) -> QueryResponse:
        """Full retrieval-augmented generation pipeline."""
        start_total = time.monotonic()

        # 1. Embed query
        query_vector = await self.embeddings.embed(req.query)
        retrieval_start = time.monotonic()

        # 2. Vector search (retrieve more than needed for reranking)
        results = self.vector_store.search(query_vector, top_k=20)
        retrieval_time = (time.monotonic() - retrieval_start) * 1000

        # 3. Re-rank
        reranked = self.reranker.rerank(req.query, results, top_n=req.top_k)

        # 4. Build context within token budget
        context_chunks = []
        sources = []
        seen = set()
        token_budget = 3000
        current_tokens = 0

        for r in reranked:
            text = r["text"]
            # Rough token estimate
            est_tokens = len(text) // 4
            if current_tokens + est_tokens > token_budget:
                break

            context_chunks.append(text)
            current_tokens += est_tokens

            # Deduplicate sources by filename + page
            meta = r.get("metadata", {})
            src_key = f"{meta.get('filename', '')}:{meta.get('page', '')}"
            if src_key not in seen:
                seen.add(src_key)
                sources.append(Source(
                    filename=meta.get("filename", "Unknown"),
                    page=meta.get("page"),
                    snippet=text[:150] + "...",
                ))

        # 5. Generate answer with LLM
        generation_start = time.monotonic()
        answer = await self._generate(req.query, context_chunks)
        generation_time = (time.monotonic() - generation_start) * 1000

        total_time = (time.monotonic() - start_total) * 1000
        logger.info("Query completed in {:.0f}ms (retrieval={:.0f}ms, gen={:.0f}ms)",
                     total_time, retrieval_time, generation_time)

        return QueryResponse(
            answer=answer,
            sources=sources,
            retrieval_time_ms=round(retrieval_time, 1),
            generation_time_ms=round(generation_time, 1),
        )

    async def _generate(self, query: str, contexts: list[str]) -> str:
        """Generate answer from retrieved contexts using LLM."""
        from openai import AsyncOpenAI

        context_text = "\n\n---\n\n".join(contexts)

        system_prompt = (
            "You are a precise knowledge-base assistant. Answer the user's question "
            "based ONLY on the provided context. If the context doesn't contain enough "
            "information, say so clearly. Always cite specific details from the context.\n\n"
            "Context:\n" + context_text
        )

        client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY", "sk-placeholder"))
        resp = await client.chat.completions.create(
            model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": query},
            ],
            temperature=0.3,
            max_tokens=1024,
        )

        return resp.choices[0].message.content or ""

    def get_stats(self) -> dict:
        return {
            "documents": len(self._documents),
            "chunks": self.vector_store.count(),
            "filenames": [d.filename for d in self._documents.values()],
        }
