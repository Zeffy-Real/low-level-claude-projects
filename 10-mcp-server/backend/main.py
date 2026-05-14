"""
MCP Server — FastAPI Application

Endpoints:
  POST /rpc           — JSON-RPC 2.0 endpoint (single or batch)
  GET  /sse           — SSE streaming transport
  POST /tools/call    — Direct tool call (simplified)
  GET  /tools/list    — List all available tools
  GET  /health        — Health check

Run:
  uvicorn backend.main:app --reload --port 8009

STDIO mode:
  python -m backend.main stdio
"""

import os
import sys
import json
import asyncio

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from loguru import logger

from .models import ToolCallRequest, ToolCallResult
from .tools_registry import ToolRegistry
from .server import MCPServer

load_dotenv()

app = FastAPI(
    title="MCP Server",
    description="Model Context Protocol server with JSON-RPC 2.0 and multiple transports",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
MCP_SANDBOX_DIR = os.getenv("MCP_SANDBOX_DIR", "./sandbox")

# ---------------------------------------------------------------------------
# Server (lazy init)
# ---------------------------------------------------------------------------
_server: MCPServer | None = None


def get_server() -> MCPServer:
    global _server
    if _server is None:
        registry = ToolRegistry(sandbox_dir=MCP_SANDBOX_DIR)
        _server = MCPServer(tool_registry=registry)
    return _server


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@app.get("/health")
async def health():
    return {"status": "ok", "service": "mcp-server", "transport": "http"}


@app.post("/rpc")
async def rpc_endpoint(request: Request):
    """JSON-RPC 2.0 endpoint — accepts single or batch requests."""
    try:
        raw = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {e}")

    server = get_server()
    result = await server.handle_http(raw)

    if result is None:
        return JSONResponse(content=None, status_code=204)

    return result


@app.get("/sse")
async def sse_endpoint(request: Request):
    """SSE streaming transport."""
    server = get_server()
    return StreamingResponse(
        server.handle_sse_stream(request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/tools/call")
async def call_tool(request: ToolCallRequest):
    """Direct tool call (simplified, non-JSON-RPC)."""
    server = get_server()
    result = await server.call_tool(request.tool, request.arguments)
    return result.model_dump()


@app.get("/tools/list")
async def list_tools():
    """List all available tools with their definitions."""
    server = get_server()
    tools = server.tool_registry.list_tools()
    return {"tools": [t.model_dump() for t in tools]}


@app.get("/tools/{tool_name}")
async def get_tool(tool_name: str):
    """Get a specific tool definition."""
    server = get_server()
    tool = server.tool_registry.get_tool(tool_name)
    if tool is None:
        raise HTTPException(status_code=404, detail=f"Tool not found: {tool_name}")
    return tool.model_dump()


# ---------------------------------------------------------------------------
# STDIO mode entry point
# ---------------------------------------------------------------------------

async def run_stdio():
    """Run the MCP server in STDIO mode."""
    logger.remove()
    logger.add(sys.stderr, level="INFO")

    registry = ToolRegistry(sandbox_dir=MCP_SANDBOX_DIR)
    server = MCPServer(tool_registry=registry)
    await server.handle_stdio()


def main():
    """Entry point — choose transport mode."""
    if len(sys.argv) > 1 and sys.argv[1] == "stdio":
        asyncio.run(run_stdio())
    else:
        import uvicorn
        uvicorn.run("backend.main:app", host="0.0.0.0", port=8009, reload=True)


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    main()
