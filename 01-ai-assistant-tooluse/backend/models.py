"""Pydantic models for the AI Assistant."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any]


class ChoiceDelta(BaseModel):
    role: str | None = None
    content: str | None = None
    tool_calls: list[ToolCall] | None = None


class Message(BaseModel):
    role: str  # system / user / assistant / tool
    content: str | None = None
    tool_calls: list[ToolCall] | None = None
    tool_call_id: str | None = None
    name: str | None = None


class Conversation(BaseModel):
    id: str
    messages: list[Message] = Field(default_factory=list)
    max_tool_rounds: int = 5


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str
    stream: bool = False


class ChatResponse(BaseModel):
    conversation_id: str
    reply: str
    tool_calls: list[ToolCallInfo] = Field(default_factory=list)


class ToolCallInfo(BaseModel):
    name: str
    arguments: dict[str, Any]
    result: str | None = None
    duration_ms: float | None = None


class ToolSchema(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]
