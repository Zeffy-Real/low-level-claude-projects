from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


# ── Chat ────────────────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    """Incoming chat message from the user."""

    message: str = Field(..., description="The user's prompt or question.")
    conversation_id: Optional[str] = Field(
        None, description="Optional ID to keep a conversation thread alive."
    )
    workspace: str = Field(default=".", description="Project root directory to operate in.")


class ChatResponse(BaseModel):
    """Agent response after one or more Observe-Think-Act cycles."""

    reply: str = Field(..., description="Final reply to the user.")
    conversation_id: Optional[str] = None
    steps: list[AgentStep] = Field(default_factory=list)


class AgentStep(BaseModel):
    """A single step logged during the agent loop."""

    phase: str = Field(..., description="Observe | Think | Act")
    content: str = Field(..., description="What the agent did or observed.")


# ── File Operations ─────────────────────────────────────────────────────
class FileOp(str, Enum):
    read = "read"
    write = "write"
    delete = "delete"
    rename = "rename"
    list = "list"


class FileOperationRequest(BaseModel):
    """Request to perform a file operation."""

    op: FileOp
    path: str = Field(..., description="File path relative to workspace.")
    content: Optional[str] = None
    new_path: Optional[str] = None  # used for rename


class FileOperationResponse(BaseModel):
    """Result of a file operation."""

    success: bool
    message: str
    data: Optional[Any] = None


# ── Shell Execution ─────────────────────────────────────────────────────
class ShellExecRequest(BaseModel):
    command: str = Field(..., description="Shell command to run.")
    timeout_sec: int = Field(default=30, ge=1, le=300)


class ShellExecResponse(BaseModel):
    exit_code: int
    stdout: str
    stderr: str


# ── Code Search ──────────────────────────────────────────────────────────
class CodeSearchRequest(BaseModel):
    pattern: str = Field(..., description="Regex or keyword to search.")
    include: str = Field(default="*.py", description="Glob pattern to filter files.")
    max_results: int = Field(default=20, ge=1, le=200)


class CodeSearchResponse(BaseModel):
    matches: list[CodeMatch] = Field(default_factory=list)


class CodeMatch(BaseModel):
    file: str
    line: int
    content: str
