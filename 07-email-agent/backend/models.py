from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


# ── Email Message ───────────────────────────────────────────────────────


class EmailAddress(BaseModel):
    name: str = ""
    email: str


class EmailMessage(BaseModel):
    """A single email message (RFC 2822 compatible representation)."""

    id: str = Field(..., description="IMAP UID or message-id.")
    subject: str = ""
    sender: EmailAddress = Field(default_factory=EmailAddress)
    recipients: list[EmailAddress] = Field(default_factory=list)
    cc: list[EmailAddress] = Field(default_factory=list)
    bcc: list[EmailAddress] = Field(default_factory=list)
    body_text: str = ""
    body_html: str = ""
    attachments: list[AttachmentInfo] = Field(default_factory=list)
    in_reply_to: Optional[str] = None
    references: list[str] = Field(default_factory=list)
    thread_id: Optional[str] = None
    date: Optional[str] = None
    labels: list[str] = Field(default_factory=list)
    read: bool = False
    priority: int = Field(default=0, ge=0, le=100, description="Calculated priority score.")


class AttachmentInfo(BaseModel):
    filename: str
    mime_type: str = "application/octet-stream"
    size_bytes: int = 0


# ── Email Summary ───────────────────────────────────────────────────────


class EmailSummary(BaseModel):
    """AI-generated summary of an email."""

    email_id: str
    subject: str
    sender: str
    one_liner: str = Field(..., description="One-sentence summary.")
    key_points: list[str] = Field(default_factory=list)
    sentiment: str = Field(default="neutral", description="positive | negative | neutral | urgent")
    suggested_action: Optional[str] = None
    priority_score: int = Field(default=0, ge=0, le=100)
    category: str = Field(
        default="inbox",
        description="inbox | newsletter | social | notification | spam | sent",
    )


# ── Email Action ────────────────────────────────────────────────────────


class ActionType(str, Enum):
    reply = "reply"
    forward = "forward"
    draft = "draft"
    archive = "archive"
    move = "move"
    label = "label"
    delete = "delete"
    mark_read = "mark_read"
    mark_unread = "mark_unread"


class EmailAction(BaseModel):
    """An action to perform on an email."""

    type: ActionType
    email_id: str
    body: Optional[str] = None  # used for reply / forward / draft
    destination: Optional[str] = None  # folder for move
    labels: list[str] = Field(default_factory=list)


class EmailActionResponse(BaseModel):
    success: bool
    message: str


# ── Email Thread ────────────────────────────────────────────────────────


class EmailThread(BaseModel):
    """A grouped email thread."""

    thread_id: str
    subject: str
    messages: list[EmailMessage] = Field(default_factory=list)
    latest_date: Optional[str] = None
    message_count: int = 0
    participants: list[str] = Field(default_factory=list)
