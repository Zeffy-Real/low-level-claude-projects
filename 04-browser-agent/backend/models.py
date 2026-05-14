"""Data models for Browser Agent."""

from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, Field


class ActionType(str, Enum):
    navigate = "navigate"
    click = "click"
    type = "type"
    select = "select"
    scroll = "scroll"
    extract = "extract"
    screenshot = "screenshot"
    wait = "wait"
    done = "done"
    error = "error"


class BrowserAction(BaseModel):
    action: ActionType
    selector: str | None = None
    value: str | None = None
    url: str | None = None
    description: str = ""


class StepResult(BaseModel):
    action_taken: BrowserAction
    success: bool
    screenshot_base64: str | None = None
    page_url: str = ""
    page_title: str = ""
    dom_summary: str = ""
    extracted_text: str | None = None
    error: str | None = None


class TaskRequest(BaseModel):
    instruction: str
    headless: bool = True
    url: str | None = None


class TaskResponse(BaseModel):
    task_id: str
    status: str
    steps: list[dict] = Field(default_factory=list)
    final_output: str | None = None
    error: str | None = None
