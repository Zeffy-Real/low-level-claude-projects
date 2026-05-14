"""Tool registry with decorator-based registration and automatic schema generation.

Algorithm highlights:
- O(1) tool lookup via dict
- Parallel execution for independent tools (max concurrent workers)
- LRU cache for repeated identical invocations
- Circuit breaker for failing tools
"""

from __future__ import annotations

import asyncio
import time
import functools
from typing import Any, Callable, Coroutine
from collections import OrderedDict

from pydantic import create_model
from loguru import logger

from models import ToolSchema, ToolCallInfo


class _CircuitBreaker:
    """Simple circuit breaker: after N failures in window, trips for cooldown."""

    def __init__(self, failure_threshold: int = 3, cooldown_s: float = 30.0):
        self.failure_threshold = failure_threshold
        self.cooldown_s = cooldown_s
        self._failures: list[float] = []
        self._open_until: float = 0.0

    @property
    def is_open(self) -> bool:
        if time.monotonic() < self._open_until:
            return True
        # Sliding window cleanup
        now = time.monotonic()
        self._failures = [f for f in self._failures if now - f < self.cooldown_s]
        return False

    def record_failure(self):
        self._failures.append(time.monotonic())
        if len(self._failures) >= self.failure_threshold:
            self._open_until = time.monotonic() + self.cooldown_s
            logger.warning("Circuit breaker opened for {}s", self.cooldown_s)

    def record_success(self):
        self._failures.clear()


class ToolRegistry:
    """Thread-safe tool registry with async execution and caching."""

    def __init__(self, max_cache_size: int = 128):
        self._tools: dict[str, dict] = {}
        self._circuit_breakers: dict[str, _CircuitBreaker] = {}
        self._cache: OrderedDict[str, Any] = OrderedDict()
        self._max_cache_size = max_cache_size
        self._semaphore = asyncio.Semaphore(5)  # Max 5 concurrent tool calls

    def register(
        self,
        name: str | None = None,
        description: str = "",
        cache_ttl: float = 0.0,
        timeout: float = 10.0,
    ):
        """Decorator: auto-generate schema from type hints and register tool."""

        def decorator(func: Callable[..., Coroutine | Any]):
            import inspect

            is_async = asyncio.iscoroutinefunction(func)
            nonlocal name
            tool_name = name or func.__name__

            # Auto-generate Pydantic model from type hints
            sig = inspect.signature(func)
            fields = {}
            required_params = []
            for param_name, param in sig.parameters.items():
                if param_name == "self":
                    continue
                annotation = param.annotation if param.annotation is not inspect.Parameter.empty else str
                default = param.default if param.default is not inspect.Parameter.empty else ...
                if default is ...:
                    required_params.append(param_name)
                fields[param_name] = (annotation, default)

            # Build JSON Schema from the auto-generated model
            if fields:
                model = create_model(f"{tool_name}_params", **fields)
                model_schema = model.model_json_schema()
                parameters = {
                    "type": "object",
                    "properties": model_schema.get("properties", {}),
                    "required": required_params,
                }
            else:
                parameters = {"type": "object", "properties": {}}

            tool_def = {
                "type": "function",
                "function": {
                    "name": tool_name,
                    "description": description,
                    "parameters": parameters,
                },
            }

            @functools.wraps(func)
            async def async_wrapper(**kwargs) -> Any:
                # Check circuit breaker
                cb = self._circuit_breakers.setdefault(tool_name, _CircuitBreaker())
                if cb.is_open:
                    raise RuntimeError(f"Tool '{tool_name}' is temporarily unavailable (circuit open)")

                # Check cache
                cache_key = f"{tool_name}:{hash(frozenset(kwargs.items()))}"
                if cache_ttl > 0 and cache_key in self._cache:
                    logger.debug("Cache hit for {}({})", tool_name, kwargs)
                    return self._cache[cache_key]

                async with self._semaphore:
                    try:
                        start = time.monotonic()
                        if is_async:
                            result = await func(**kwargs)
                        else:
                            result = await asyncio.to_thread(func, **kwargs)
                        elapsed = time.monotonic() - start
                        cb.record_success()

                        # Cache result
                        if cache_ttl > 0:
                            self._cache[cache_key] = result
                            self._cache.move_to_end(cache_key)
                            while len(self._cache) > self._max_cache_size:
                                self._cache.popitem(last=False)

                        logger.info("Tool {}({}) completed in {:.0f}ms", tool_name, kwargs, elapsed * 1000)
                        return result
                    except Exception as e:
                        cb.record_failure()
                        logger.error("Tool {}({}) failed: {}", tool_name, kwargs, e)
                        raise

            self._tools[tool_name] = {
                "definition": tool_def,
                "schema": ToolSchema(
                    name=tool_name,
                    description=description,
                    parameters=parameters,
                ),
                "handler": async_wrapper,
                "timeout": timeout,
            }
            return async_wrapper

        return decorator

    def get_definition(self, name: str) -> dict | None:
        tool = self._tools.get(name)
        return tool["definition"] if tool else None

    def get_all_definitions(self) -> list[dict]:
        return [t["definition"] for t in self._tools.values()]

    def get_handler(self, name: str) -> Callable | None:
        tool = self._tools.get(name)
        return tool["handler"] if tool else None

    async def execute(
        self, name: str, arguments: dict[str, Any], timeout: float | None = None
    ) -> ToolCallInfo:
        tool = self._tools.get(name)
        if not tool:
            raise ValueError(f"Unknown tool: {name}")

        start = time.monotonic()
        actual_timeout = timeout or tool["timeout"]
        try:
            result = await asyncio.wait_for(
                tool["handler"](**arguments), timeout=actual_timeout
            )
            elapsed = time.monotonic() - start
            result_str = str(result)
            logger.info("Tool {} returned in {:.0f}ms", name, elapsed * 1000)
            return ToolCallInfo(
                name=name,
                arguments=arguments,
                result=result_str,
                duration_ms=round(elapsed * 1000, 1),
            )
        except asyncio.TimeoutError:
            elapsed = time.monotonic() - start
            logger.error("Tool {} timed out after {:.0f}s", name, actual_timeout)
            return ToolCallInfo(
                name=name,
                arguments=arguments,
                result=f"[TIMEOUT after {actual_timeout}s]",
                duration_ms=round(elapsed * 1000, 1),
            )
        except Exception as e:
            elapsed = time.monotonic() - start
            logger.error("Tool {} error: {}", name, e)
            return ToolCallInfo(
                name=name,
                arguments=arguments,
                result=f"[ERROR: {e}]",
                duration_ms=round(elapsed * 1000, 1),
            )

    async def execute_parallel(
        self, tool_calls: list[tuple[str, dict[str, Any]]]
    ) -> list[ToolCallInfo]:
        """Execute multiple independent tools in parallel."""
        tasks = [self.execute(name, args) for name, args in tool_calls]
        return await asyncio.gather(*tasks)


# Global singleton
registry = ToolRegistry()
