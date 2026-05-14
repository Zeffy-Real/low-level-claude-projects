# MCP Server (Project 10)

Model Context Protocol server with JSON-RPC 2.0, STDIO/SSE/HTTP transports, and sandboxed tools.

## Efficiency: MCP Protocol Standardization vs Custom API Integration

| Aspect | Custom API Integration | MCP Protocol |
|---|---|---|
| **Standardization** | Each tool defines its own protocol, auth, error format | Single JSON-RPC 2.0 standard across all tools |
| **Client integration** | N different SDKs/libraries for N tool providers | One MCP client works with any MCP server |
| **Tool discovery** | Manual documentation reading | Automatic via `tools/list` endpoint |
| **Transport** | HTTP-only (typically) | STDIO, SSE, HTTP — choose per deployment |
| **Batching** | Rarely supported | Native JSON-RPC batch |
| **Streaming** | Custom implementations | Standardized SSE transport |
| **Error handling** | Ad-hoc per API | Standard JSON-RPC error codes (-32700 to -32000) |
| **Security model** | Varies wildly | Permission scopes per tool, filesystem sandbox |
| **Time to integrate new tool** | Weeks (auth, docs, SDK) | Hours (register handler, define schema) |

### When to use MCP
- Building a platform with multiple tools/services
- You want auto-discoverable tool interfaces
- Need to support multiple transport modes (stdio for local, SSE for remote)
- Standardized error handling matters

### When Custom API is better
- Single-purpose, simple tool with one consumer
- Need deep optimization for specific client capabilities
- Tightly coupled first-party systems

## Architecture

```
Client → STDIO/SSE/HTTP → JSONRPCProtocol → ToolRegistry → Sandbox → Tool
                           │                  │
                           │   validate       │   permission check
                           │   dispatch       │   timeout
                           │   format         │   error boundary
```

## Transports

| Transport | Mode | Use Case |
|-----------|------|----------|
| STDIO | Process stdin/stdout | Local CLI tools, subprocess |
| SSE | Event stream over HTTP | Long-lived connections, real-time |
| HTTP | Request-response over HTTP | Simple stateless calls |

## Built-in Tools

| Tool | Description | Permission |
|------|-------------|------------|
| `filesystem.read` | Read file from sandbox | `fs_read` |
| `filesystem.write` | Write file to sandbox | `fs_write` |
| `filesystem.list` | List sandbox directory | `fs_read` |
| `calculator.eval` | Safe arithmetic eval | `calculator` |
| `echo` | Echo test message | `echo` |
| `time.now` | Current date/time | `time` |
| `time.format` | Format timestamp | `time` |

## Setup

```bash
pip install -r backend/requirements.txt
python -m uvicorn backend.main:app --reload --port 8009

# Or STDIO mode:
python -m backend.main stdio
```

## API

- `POST /rpc` — JSON-RPC 2.0 request (single or batch)
- `GET /sse` — SSE streaming transport
- `POST /tools/call` — Direct tool call
- `GET /tools/list` — List all tools
- `GET /health` — Health check
