"""LLM adapter with caching and retry for agent calls."""

from __future__ import annotations

import os
import time
import hashlib
import json
from collections import OrderedDict

from openai import AsyncOpenAI
from loguru import logger


class LLMAdapter:
    """LLM wrapper with response caching for repeated identical prompts."""

    def __init__(self, model: str = "gpt-4o-mini"):
        self.model = model
        self._client: AsyncOpenAI | None = None
        self._cache: OrderedDict[str, str] = OrderedDict()
        self._cache_size = 64
        self.total_tokens = 0

    async def _get_client(self) -> AsyncOpenAI:
        if self._client is None:
            self._client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY", "sk-placeholder"))
        return self._client

    def _cache_key(self, messages: list[dict]) -> str:
        return hashlib.md5(json.dumps(messages, sort_keys=True).encode()).hexdigest()

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        use_cache: bool = True,
    ) -> str:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        if use_cache:
            key = self._cache_key(messages)
            if key in self._cache:
                self._cache.move_to_end(key)
                logger.debug("LLM cache hit")
                return self._cache[key]

        client = await self._get_client()
        start = time.monotonic()

        resp = await client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )

        elapsed = time.monotonic() - start
        text = resp.choices[0].message.content or ""

        if resp.usage:
            self.total_tokens += resp.usage.total_tokens

        logger.info("LLM call [{:.1f}s] tokens={} len={}", elapsed, resp.usage.total_tokens if resp.usage else "?", len(text))

        if use_cache:
            self._cache[key] = text
            self._cache.move_to_end(key)
            while len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)

        return text
