"""
Pydantic models for the Research Agent.
Defines the request/report data structures used throughout the pipeline.
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class ResearchRequest(BaseModel):
    """Payload for initiating a research task."""
    topic: str = Field(..., min_length=5, max_length=500, description="Research topic")
    max_sources: int = Field(default=15, ge=1, le=50, description="Maximum number of sources to gather")


class Source(BaseModel):
    """A single web source discovered during research."""
    title: str = ""
    url: str = ""
    snippet: str = ""
    content: Optional[str] = None
    subtopic: Optional[str] = None


class Section(BaseModel):
    """One section of the final research report."""
    heading: str
    content: str
    source_indices: List[int] = Field(default_factory=list)


class ResearchReport(BaseModel):
    """The final structured research report."""
    topic: str
    subtopics: List[str] = Field(default_factory=list)
    sources: List[Source] = Field(default_factory=list)
    sections: List[Section] = Field(default_factory=list)
    executive_summary: str = ""
    conclusion: str = ""
    raw_markdown: str = ""


# ---------------------------------------------------------------------------
# SSE event payloads
# ---------------------------------------------------------------------------


class PhaseEvent(BaseModel):
    """Sent from server to client via SSE to report pipeline progress."""
    phase: str  # "plan" | "search" | "read" | "analyze" | "report"
    status: str  # "active" | "done" | "error"
    message: str = ""
    data: dict = Field(default_factory=dict)
