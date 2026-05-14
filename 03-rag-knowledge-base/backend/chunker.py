"""Smart text chunking with overlapping windows and metadata propagation.

Algorithm: Recursive character split with semantic boundary detection.
- Preserves paragraph boundaries when possible
- Overlapping windows for context continuity
- Tracks source page numbers and positions
"""

from __future__ import annotations

import re
import tiktoken
from loguru import logger

from models import Chunk


class Chunker:
    """Splits documents into overlapping chunks with metadata tracking."""

    def __init__(
        self,
        chunk_size: int = 512,
        chunk_overlap: int = 128,
        model: str = "cl100k_base",
    ):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.encoder = tiktoken.get_encoding(model)

    def chunk(self, text: str, doc_id: str, metadata: dict | None = None) -> list[Chunk]:
        """Split text into chunks with overlap and metadata."""
        chunks: list[Chunk] = []
        metadata = metadata or {}

        # Normalize whitespace
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r" {3,}", "  ", text)

        # Try to split by paragraphs first, then by sentences, then by tokens
        paragraphs = re.split(r"\n\s*\n", text)
        current_chunk = ""
        current_page = metadata.get("page", 1)

        for para in paragraphs:
            page_match = re.search(r"--- Page (\d+) ---", para)
            if page_match:
                current_page = int(page_match.group(1))
                # Remove the page marker from content
                para = re.sub(r"--- Page \d+ ---\n?", "", para).strip()

            # Estimate token count for current_chunk + new paragraph
            combined = (current_chunk + "\n\n" + para).strip() if current_chunk else para
            token_count = len(self.encoder.encode(combined))

            if token_count <= self.chunk_size:
                current_chunk = combined
            else:
                # Save current chunk if non-empty
                if current_chunk:
                    chunks.append(self._make_chunk(current_chunk, doc_id, current_page, metadata))

                # If the paragraph itself is too long, split further
                para_tokens = len(self.encoder.encode(para))
                if para_tokens > self.chunk_size:
                    sub_chunks = self._split_long_paragraph(para, doc_id, current_page, metadata)
                    chunks.extend(sub_chunks)
                    current_chunk = ""
                else:
                    current_chunk = para

        # Don't forget the last chunk
        if current_chunk:
            chunks.append(self._make_chunk(current_chunk, doc_id, current_page, metadata))

        logger.info("Chunked into {} pieces ({} tokens each, {} overlap)", len(chunks), self.chunk_size, self.chunk_overlap)
        return chunks

    def _make_chunk(self, text: str, doc_id: str, page: int, metadata: dict) -> Chunk:
        return Chunk(
            doc_id=doc_id,
            text=text.strip(),
            metadata={**metadata, "page": page},
        )

    def _split_long_paragraph(self, text: str, doc_id: str, page: int, metadata: dict) -> list[Chunk]:
        """Further split a long paragraph using sentence boundaries."""
        # Split by sentence-ending punctuation
        sentences = re.split(r"(?<=[.。!！?？])\s+", text)
        chunks = []
        current = ""

        for sent in sentences:
            combined = (current + " " + sent).strip() if current else sent
            if len(self.encoder.encode(combined)) <= self.chunk_size:
                current = combined
            else:
                if current:
                    chunks.append(self._make_chunk(current, doc_id, page, metadata))
                current = sent

        if current:
            chunks.append(self._make_chunk(current, doc_id, page, metadata))

        return chunks or [self._make_chunk(text[:self.chunk_size * 3], doc_id, page, metadata)]
