"""
JSON-RPC 2.0 Protocol Implementation

Strict implementation of the JSON-RPC 2.0 specification:
  - Request: {jsonrpc: "2.0", method: string, params?: object|array, id?: string|number}
  - Response: {jsonrpc: "2.0", result?: any, error?: {code, message, data}, id}
  - Notification: Request without "id" (no response sent)
  - Batch: Array of request objects

Error codes:
  -32700  Parse error
  -32600  Invalid Request
  -32601  Method not found
  -32602  Invalid params
  -32603  Internal error
  -32000  Server error (tool execution failure)
"""

from typing import Any, Optional, Sequence
from loguru import logger

from .models import JSONRPCRequest, JSONRPCResponse, JSONRPCError


# ---------------------------------------------------------------------------
# Standard JSON-RPC Error Codes
# ---------------------------------------------------------------------------

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
SERVER_ERROR = -32000


def _validate_request(raw: Any) -> JSONRPCRequest:
    """Validate and parse a raw JSON-RPC request."""
    if not isinstance(raw, dict):
        raise JSONRPCError(PARSE_ERROR, "Request must be a JSON object")

    if raw.get("jsonrpc") != "2.0":
        raise JSONRPCError(INVALID_REQUEST, 'Must contain "jsonrpc": "2.0"')

    method = raw.get("method")
    if not method or not isinstance(method, str):
        raise JSONRPCError(INVALID_REQUEST, "Method must be a non-empty string")

    return JSONRPCRequest(
        jsonrpc="2.0",
        method=method,
        params=raw.get("params"),
        id=raw.get("id"),
    )


def success_response(result: Any, request_id: Optional[int | str]) -> JSONRPCResponse:
    """Create a successful JSON-RPC response."""
    return JSONRPCResponse(
        jsonrpc="2.0",
        id=request_id,
        result=result,
        error=None,
    )


def error_response(
    code: int,
    message: str,
    request_id: Optional[int | str],
    data: Any = None,
) -> JSONRPCResponse:
    """Create a JSON-RPC error response."""
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return JSONRPCResponse(
        jsonrpc="2.0",
        id=request_id,
        result=None,
        error=err,
    )


# ---------------------------------------------------------------------------
# Protocol Handler
# ---------------------------------------------------------------------------

class JSONRPCProtocol:
    """Handles JSON-RPC 2.0 message formatting, validation, and dispatch."""

    def __init__(self):
        self._method_registry: dict[str, callable] = {}

    def register_method(self, name: str, handler: callable):
        """Register an RPC method handler."""
        self._method_registry[name] = handler
        logger.debug(f"Registered RPC method: {name}")

    def register_tools_as_methods(self, tool_registry):
        """Register all tools from a ToolRegistry as RPC methods.

        Each tool is registered as two methods:
          - tools/{name} — execute the tool
          - tools/list   — list available tools
        """
        for tool_def in tool_registry.list_tools():
            def make_handler(tool_name: str):
                async def handler(params: dict | None = None):
                    args = params or {}
                    result = await tool_registry.execute_tool(tool_name, args)
                    return result.model_dump()
                return handler

            self.register_method(f"tools/{tool_def.name}", make_handler(tool_def.name))

        # tools/list
        async def list_tools_handler(params: dict | None = None):
            return [t.model_dump() for t in tool_registry.list_tools()]

        self.register_method("tools/list", list_tools_handler)

    def is_notification(self, raw: dict) -> bool:
        """Check if a request is a notification (no id field)."""
        return "id" not in raw

    async def handle_single(self, raw: dict) -> Optional[JSONRPCResponse]:
        """Process a single JSON-RPC request.

        Returns None for notifications (no response expected).
        """
        try:
            request = _validate_request(raw)
        except JSONRPCError as e:
            # Only respond to non-notifications
            req_id = raw.get("id") if isinstance(raw, dict) else None
            return error_response(e.code, e.message, req_id, e.data)

        is_notification = request.id is None

        # Find method handler
        handler = self._method_registry.get(request.method)
        if handler is None:
            err = error_response(METHOD_NOT_FOUND, f"Method not found: {request.method}", request.id)
            logger.warning(f"Method not found: {request.method}")
            return None if is_notification else err

        try:
            params = request.params or {}
            if not isinstance(params, dict):
                raise JSONRPCError(INVALID_PARAMS, "Params must be an object (dict)")

            result = await handler(params)
            return None if is_notification else success_response(result, request.id)

        except JSONRPCError as e:
            return None if is_notification else error_response(e.code, e.message, request.id, e.data)
        except Exception as e:
            logger.error(f"Handler error for {request.method}: {e}")
            return None if is_notification else error_response(
                INTERNAL_ERROR, str(e), request.id
            )

    async def handle_batch(self, raw_batch: list) -> list[JSONRPCResponse]:
        """Process a batch of JSON-RPC requests."""
        responses = []
        for item in raw_batch:
            resp = await self.handle_single(item)
            if resp is not None:
                responses.append(resp)
        return responses

    async def handle(self, raw: Any) -> Optional[list[JSONRPCResponse] | JSONRPCResponse]:
        """Process a JSON-RPC message (single or batch).

        Returns:
          - JSONRPCResponse for single requests
          - list[JSONRPCResponse] for batch requests
          - None for notifications
        """
        if isinstance(raw, list):
            return await self.handle_batch(raw)

        if isinstance(raw, dict):
            return await self.handle_single(raw)

        return error_response(PARSE_ERROR, "Request must be a JSON object or array", None)
