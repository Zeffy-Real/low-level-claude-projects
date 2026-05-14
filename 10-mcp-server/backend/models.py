"""MCP (Model Context Protocol) Server Models

JSON-RPC 2.0 request/response structures and tool definitions.
"""

from pydantic import BaseModel, Field
from typing import Any, Optional
from enum import Enum


# ---------------------------------------------------------------------------
# JSON-RPC 2.0 Types
# ---------------------------------------------------------------------------

class JSONRPCRequest(BaseModel):
    jsonrpc: str = Field(default="2.0", pattern="^2\.0$")
    method: str = Field(..., description="RPC method name")
    params: Optional[dict[str, Any]] = Field(default=None)
    id: Optional[int | str] = Field(None, description="Request identifier")


class JSONRPCResponse(BaseModel):
    jsonrpc: str = Field(default="2.0")
    id: Optional[int | str] = None
    result: Optional[Any] = None
    error: Optional[dict[str, Any]] = None


class JSONRPCError(Exception):
    """JSON-RPC 2.0 error with standard code and message."""

    def __init__(self, code: int, message: str, data: Any = None):
        self.code = code
        self.message = message
        self.data = data
        super().__init__(f"[{code}] {message}")


# ---------------------------------------------------------------------------
# MCP Tool Types
# ---------------------------------------------------------------------------

class ToolParameter(BaseModel):
    name: str
    type: str = Field(default="string", description="JSON Schema type")
    description: str = ""
    required: bool = False


class ToolDefinition(BaseModel):
    name: str = Field(..., description="Unique tool identifier")
    description: str = Field(..., description="Human-readable tool description")
    parameters: list[ToolParameter] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list, description="Required permission scopes")
    timeout_seconds: int = Field(default=30, ge=1, le=300)


class ToolCallRequest(BaseModel):
    tool: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    id: Optional[str] = None


class ToolCallResult(BaseModel):
    tool: str
    success: bool
    output: Any = None
    error: Optional[str] = None
    duration_ms: float = 0.0


# ---------------------------------------------------------------------------
# MCP Request/Response Wrappers
# ---------------------------------------------------------------------------

class MCPRequest(BaseModel):
    """Unified MCP request — wraps either JSON-RPC or tool call."""
    type: str = Field(default="tool_call", pattern="^(tool_call|rpc)$")
    payload: ToolCallRequest | JSONRPCRequest


class MCPResponse(BaseModel):
    """Unified MCP response."""
    type: str = Field(default="tool_result", pattern="^(tool_result|rpc)$")
    payload: ToolCallResult | JSONRPCResponse


# ---------------------------------------------------------------------------
# MCP Enums
# ---------------------------------------------------------------------------

class PermissionScope(str, Enum):
    FILESYSTEM_READ = "fs_read"
    FILESYSTEM_WRITE = "fs_write"
    NETWORK = "network"
    SHELL = "shell"
    CALCULATOR = "calculator"
    TIME = "time"
    ECHO = "echo"


class TransportType(str, Enum):
    STDIO = "stdio"
    SSE = "sse"
    HTTP = "http"
