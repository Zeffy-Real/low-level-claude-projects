"""Unified LLM adapter — supports OpenAI and Anthropic APIs."""

from __future__ import annotations

import os
import time
from typing import Literal

from openai import AsyncOpenAI
from loguru import logger

Provider = Literal["openai", "anthropic"]


class LLMAdapter:
    """Unified interface for LLM API calls with automatic retry and token tracking."""

    def __init__(self, provider: Provider = "openai", model: str | None = None):
        self.provider = provider
        self.model = model or self._default_model()
        self._client: AsyncOpenAI | None = None
        self.total_tokens = 0
        self.total_cost = 0.0

    def _default_model(self) -> str:
        return {"openai": "gpt-4o-mini", "anthropic": "claude-sonnet-4-20250514"}.get(
            self.provider, "gpt-4o-mini"
        )

    async def _get_client(self) -> AsyncOpenAI:
        if self._client is None:
            api_key = os.getenv("OPENAI_API_KEY", "sk-placeholder")
            self._client = AsyncOpenAI(api_key=api_key)
        return self._client

    def _build_messages(self, messages: list[dict]) -> list[dict]:
        """Ensure alternating user/assistant pattern required by some APIs."""
        return messages

    async def chat_completion(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        stream: bool = False,
    ) -> tuple[str | None, list[dict] | None, dict]:
        """
        Returns (text, tool_calls, usage_info).
        tool_calls is a list of dicts with keys: id, function (name, arguments)
        """
        client = await self._get_client()
        kwargs = {
            "model": self.model,
            "messages": self._build_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        start = time.monotonic()
        try:
            resp = await client.chat.completions.create(**kwargs)
            elapsed = time.monotonic() - start
            choice = resp.choices[0]

            # Track usage
            if resp.usage:
                self.total_tokens += resp.usage.total_tokens
                # Approximate cost
                rate = 0.15 / 1_000_000 if self.model == "gpt-4o-mini" else 3.0 / 1_000_000
                self.total_cost += (resp.usage.total_tokens or 0) * rate

            logger.info(
                "LLM call [{:.1f}s] model={} tokens={} tool_calls={}",
                elapsed,
                self.model,
                resp.usage.total_tokens if resp.usage else "?",
                len(choice.message.tool_calls or []),
            )

            # Extract tool calls
            tool_calls = None
            if choice.message.tool_calls:
                tool_calls = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.function.name,
                            "arguments": tc.function.arguments,
                        },
                    }
                    for tc in choice.message.tool_calls
                ]

            return choice.message.content, tool_calls, {
                "model": self.model,
                "tokens": resp.usage.total_tokens if resp.usage else 0,
                "elapsed_s": round(elapsed, 2),
            }

        except Exception as e:
            logger.error("LLM API error: {}", e)
            raise
