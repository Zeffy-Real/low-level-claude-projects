from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


# ── Node Types ──────────────────────────────────────────────────────────


class NodeType(str, Enum):
    llm = "llm"
    tool = "tool"
    condition = "condition"
    code = "code"


class NodeConfig(BaseModel):
    """Configuration shared across all node types."""

    id: str = Field(..., description="Unique node identifier.")
    label: str = Field(default="", description="Human-readable label.")
    type: NodeType
    depends_on: list[str] = Field(default_factory=list, description="Node IDs this node depends on.")
    retry_count: int = Field(default=0, ge=0, le=10)
    timeout_sec: int = Field(default=60, ge=1, le=3600)


class LLMNodeConfig(NodeConfig):
    type: NodeType = NodeType.llm
    model: str = Field(default="gpt-4o")
    system_prompt: str = ""
    user_template: str = Field(..., description="Prompt template with {placeholder} substitution.")
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    output_key: str = Field(default="result", description="Key to store output in workflow context.")


class ToolNodeConfig(NodeConfig):
    type: NodeType = NodeType.tool
    tool_name: str = Field(..., description="Name of the registered tool.")
    tool_params: dict[str, Any] = Field(default_factory=dict)
    output_key: str = Field(default="result")


class ConditionNodeConfig(NodeConfig):
    type: NodeType = NodeType.condition
    expression: str = Field(
        ...,
        description=(
            "Python expression evaluated against context. "
            "E.g. 'context[\"score\"] > 0.8'"
        ),
    )
    true_branch: str = Field(..., description="Node ID to route to if True.")
    false_branch: str = Field(..., description="Node ID to route to if False.")


class CodeNodeConfig(NodeConfig):
    type: NodeType = NodeType.code
    source: str = Field(
        ...,
        description="Inline Python code. Receives `context` dict, must set context[output_key].",
    )
    output_key: str = Field(default="result")


# ── Workflow Definition ─────────────────────────────────────────────────


class WorkflowDef(BaseModel):
    """A complete DAG-based workflow definition."""

    id: str = Field(default="", description="Unique workflow ID (auto-generated if empty).")
    name: str = Field(..., description="Human-readable name.")
    description: str = ""
    nodes: list[LLMNodeConfig | ToolNodeConfig | ConditionNodeConfig | CodeNodeConfig] = Field(
        ..., discriminator="type"
    )
    entry_point: str = Field(..., description="Node ID of the first node to execute.")
    max_retries: int = Field(default=2, ge=0, le=10)
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())


# ── Execution ───────────────────────────────────────────────────────────


class NodeStatus(str, Enum):
    pending = "pending"
    running = "running"
    success = "success"
    failed = "failed"
    skipped = "skipped"


class NodeResult(BaseModel):
    node_id: str
    status: NodeStatus
    output: Optional[Any] = None
    error: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None


class WorkflowStatus(str, Enum):
    pending = "pending"
    running = "running"
    success = "success"
    failed = "failed"
    cancelled = "cancelled"


class WorkflowExec(BaseModel):
    """A single workflow execution run."""

    id: str = Field(..., description="Unique execution ID.")
    workflow_id: str
    status: WorkflowStatus = WorkflowStatus.pending
    context: dict[str, Any] = Field(default_factory=dict)
    node_results: dict[str, NodeResult] = Field(default_factory=dict)
    error: Optional[str] = None
    started_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    finished_at: Optional[str] = None
