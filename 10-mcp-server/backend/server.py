"""
MCP Server — STDIO and SSE Transport Support

Transport Implementations:
  - STDIO: reads JSON lines from stdin, writes JSON lines to stdout
  - SSE: Server-Sent Events over HTTP for streaming responses

Request Batching:
  - Multiple tool calls can be batched in a single JSON array
  - Responses are returned in the same order as requests

Streaming:
  - Tools can return partial results via intermediate events
  - Final response contains the complete result
"""

import json
import sys
import asyncio
from typing import Any, AsyncGenerator

from fastapi import Request
from fastapi.responses import StreamingResponse
from loguru import logger

from .models import (
    JSONRPCRequest, JSONRPCResponse, ToolCallRequest, ToolCallResult,
    MCPRequest, MCPResponse,
)
from .protocol import JSONRPCProtocol, success_response, error_response, INTERNAL_ERROR
from .tools_registry import ToolRegistry


class MCPServer:
    """MCP server with JSON-RPC 2.0 protocol and multiple transport support."""

    def __init__(self, tool_registry: ToolRegistry):
        self.tool_registry = tool_registry
        self.protocol = JSONRPCProtocol()
        self.protocol.register_tools_as_methods(tool_registry)

    # -----------------------------------------------------------------------
    # STDIO Transport
    # -----------------------------------------------------------------------

    async def handle_stdio(self) -> None:
        """Read JSON-RPC messages from stdin and write responses to stdout."""
        logger.info("MCP server started in STDIO mode")
        try:
            for line in sys.stdin:
                line = line.strip()
                if not line:
                    continue

                try:
                    raw = json.loads(line)
                except json.JSONDecodeError as e:
                    err_resp = error_response(-32700, f"Parse error: {e}", None)
                    print(json.dumps(err_resp.model_dump()), flush=True)
                    continue

                response = await self.protocol.handle(raw)

                if response is None:
                    continue

                if isinstance(response, list):
                    print(json.dumps([r.model_dump() for r in response]), flush=True)
                else:
                    print(json.dumps(response.model_dump()), flush=True)

        except EOFError:
            logger.info("STDIO EOF — shutting down")
        except KeyboardInterrupt:
            logger.info("STDIO interrupted — shutting down")

    # -----------------------------------------------------------------------
    # SSE Transport
    # -----------------------------------------------------------------------

    async def handle_sse_stream(self, request: Request) -> AsyncGenerator[str, None]:
        """Handle SSE streaming connection."""
        yield "event: connected\ndata: {}\n\n"

        try:
            async for line in request.stream():
                raw_text = line.decode("utf-8").strip()
                if not raw_text:
                    continue

                try:
                    raw = json.loads(raw_text)
                except json.JSONDecodeError as e:
                    err_resp = error_response(-32700, f"Parse error: {e}", None)
                    yield f"event: error\ndata: {json.dumps(err_resp.model_dump())}\n\n"
                    continue

                response = await self.protocol.handle(raw)

                if response is None:
                    continue

                if isinstance(response, list):
                    for resp in response:
                        yield f"event: response\ndata: {json.dumps(resp.model_dump())}\n\n"
                else:
                    yield f"event: response\ndata: {json.dumps(response.model_dump())}\n\n"

        except asyncio.CancelledError:
            logger.info("SSE connection cancelled")
        except Exception as e:
            logger.error(f"SSE error: {e}")
            yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"

    # -----------------------------------------------------------------------
    # HTTP Transport (single request-response)
    # -----------------------------------------------------------------------

    async def handle_http(self, raw: Any) -> dict | list | None:
        """Handle a single HTTP JSON-RPC request.

        Returns dict or list for JSON serialization, or None for notifications.
        """
        response = await self.protocol.handle(raw)

        if response is None:
            return None

        if isinstance(response, list):
            return [r.model_dump() for r in response]

        return response.model_dump()

    # -----------------------------------------------------------------------
    # Direct Tool Call (non-JSON-RPC wrapper for convenience)
    # -----------------------------------------------------------------------

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> ToolCallResult:
        """Directly call a tool by name (bypasses JSON-RPC)."""
        return await self.tool_registry.execute_tool(tool_name, arguments)
