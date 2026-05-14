"""Document parser supporting PDF, TXT, and Markdown.

Algorithm: Format detection via extension, parallel parsing with fallback chains.
"""

from __future__ import annotations

from pathlib import Path
from loguru import logger


def parse_document(filepath: str | Path) -> str:
    """Parse a document into plain text based on file extension."""
    path = Path(filepath)
    ext = path.suffix.lower()

    parsers = {".txt": _parse_txt, ".md": _parse_txt, ".pdf": _parse_pdf}
    parser = parsers.get(ext)
    if not parser:
        raise ValueError(f"Unsupported format: {ext}")

    logger.info("Parsing {} ({} bytes)", path.name, path.stat().st_size)
    return parser(path)


def parse_bytes(content: bytes, filename: str) -> str:
    """Parse document from raw bytes."""
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return _parse_pdf_bytes(content)
    return content.decode("utf-8", errors="replace")


def _parse_txt(path: Path) -> str:
    return path.read_text("utf-8", errors="replace")


def _parse_pdf(path: Path) -> str:
    import fitz  # PyMuPDF
    doc = fitz.open(path)
    pages = []
    for page_num, page in enumerate(doc, 1):
        text = page.get_text()
        # Mark each page for citation
        pages.append(f"\n\n--- Page {page_num} ---\n{text.strip()}")
    doc.close()
    text = "".join(pages).strip()
    logger.info("Extracted {} chars from {} pages", len(text), len(doc))
    return text


def _parse_pdf_bytes(content: bytes) -> str:
    import fitz
    doc = fitz.open(stream=content, filetype="pdf")
    pages = []
    for page_num, page in enumerate(doc, 1):
        text = page.get_text()
        pages.append(f"\n\n--- Page {page_num} ---\n{text.strip()}")
    doc.close()
    return "".join(pages).strip()
