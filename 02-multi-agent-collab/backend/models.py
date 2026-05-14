"""Data models for Multi-Agent Collaboration System."""

from __future__ import annotations

import uuid
from enum import Enum
from pydantic import BaseModel, Field


class TaskStatus(str, Enum):
    pending = "pending"
    planning = "planning"
    executing = "executing"
    reviewing = "reviewing"
    completed = "completed"
    failed = "failed"


class StepStatus(str, Enum):
    pending = "pending"
    executing = "executing"
    reviewing = "reviewing"
    approved = "approved"
    rejected = "rejected"


class AgentRole(str, Enum):
    planner = "planner"
    executor = "executor"
    reviewer = "reviewer"


class TaskStep(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    description: str
    order: int
    depends_on: list[str] = Field(default_factory=list)
    status: StepStatus = StepStatus.pending
    result: str | None = None
    review_feedback: str | None = None
    retry_count: int = 0
    max_retries: int = 3
    duration_ms: float | None = None


class AgentMessage(BaseModel):
    role: AgentRole
    content: str
    step_id: str | None = None
    metadata: dict = Field(default_factory=dict)


class Task(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12])
    user_request: str
    status: TaskStatus = TaskStatus.pending
    steps: list[TaskStep] = Field(default_factory=list)
    plan: str | None = None
    final_answer: str | None = None
    messages: list[AgentMessage] = Field(default_factory=list)


class TaskRequest(BaseModel):
    message: str


class TaskResponse(BaseModel):
    task_id: str
    status: TaskStatus
    plan: str | None = None
    steps: list[dict] = Field(default_factory=list)
    final_answer: str | None = None


class TaskStatusResponse(BaseModel):
    task_id: str
    status: TaskStatus
    steps: list[dict] = Field(default_factory=list)
    plan: str | None = None
    final_answer: str | None = None
