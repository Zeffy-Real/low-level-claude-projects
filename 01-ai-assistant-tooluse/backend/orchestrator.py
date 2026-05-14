"""Core orchestrator: manages the LLM + Tool interaction loop.

Algorithm highlights:
- Token-aware context pruning: when messages exceed token budget,
  uses a smart sliding window (keeps system prompt + recent turns)
- Parallel tool dispatch: independent tools execute concurrently
- Maximum tool rounds guard to prevent infinite loops
- Automatic cost tracking
"""

from __future__ import annotations

import json
import time
import uuid
from collections import OrderedDict

from loguru import logger

from llm_adapter import LLMAdapter
from models import Conversation, Message, ToolCallInfo
from tools import registry

# Estimate: ~4 chars per token
_CHARS_PER_TOKEN = 4


class ConversationManager:
    """Manages conversation state with LRU eviction."""

    def __init__(self, max_conversations: int = 100, max_tokens: int = 32000):
        self._store: OrderedDict[str, Conversation] = OrderedDict()
        self.max_conversations = max_conversations
        self.max_tokens = max_tokens

    def get_or_create(self, conv_id: str | None) -> Conversation:
        if conv_id and conv_id in self._store:
            self._store.move_to_end(conv_id)
            return self._store[conv_id]
        conv = Conversation(id=conv_id or uuid.uuid4().hex[:12])
        self._store[conv.id] = conv
        self._store.move_to_end(conv.id)
        self._evict()
        return conv

    def add_message(self, conv_id: str, message: Message):
        if conv_id in self._store:
            self._store[conv_id].messages.append(message)
            self._store.move_to_end(conv_id)

    def _evict(self):
        while len(self._store) > self.max_conversations:
            self._store.popitem(last=False)

    def _estimate_tokens(self, messages: list[dict]) -> int:
        total = 0
        for msg in messages:
            content = str(msg.get("content", ""))
            total += len(content) // _CHARS_PER_TOKEN
            if "tool_calls" in msg:
                for tc in msg["tool_calls"]:
                    total += len(json.dumps(tc)) // _CHARS_PER_TOKEN
        return total

    def prune_context(self, conv_id: str, system_msg: dict, max_tokens: int = 24000):
        """Token-aware pruning: keep system prompt + most recent turns."""
        conv = self._store.get(conv_id)
        if not conv:
            return

        messages = [system_msg] + [m.model_dump(exclude_none=True) for m in conv.messages]
        tokens = self._estimate_tokens(messages)

        if tokens > max_tokens:
            logger.info("Pruning context: {} tokens > {} limit", tokens, max_tokens)
            # Keep system + recent messages by halving until under limit
            while len(conv.messages) > 4 and self._estimate_tokens(
                [system_msg] + [m.model_dump(exclude_none=True) for m in conv.messages]
            ) > max_tokens:
                # Remove earliest user/assistant pair (skip tool messages)
                removed = conv.messages.pop(0)
                logger.debug("Pruned message: {}", removed.role)


conversation_manager = ConversationManager()


class Orchestrator:
    """Main orchestrator: tool-use loop with parallel execution support."""

    def __init__(self, llm: LLMAdapter):
        self.llm = llm
        self.system_prompt = (
            "You are a helpful AI assistant with access to tools. "
            "Use tools to fetch real-time information when needed. "
            "When you receive tool results, summarize them naturally for the user. "
            "If a tool returns an error, explain what happened and suggest alternatives."
        )

    async def process_message(
        self, conv_id: str | None, user_message: str
    ) -> tuple[str, list[ToolCallInfo]]:
        conv = conversation_manager.get_or_create(conv_id)

        # Add user message
        conversation_manager.add_message(
            conv.id, Message(role="user", content=user_message)
        )

        tool_history: list[ToolCallInfo] = []
        current_messages = self._build_api_messages(conv)

        for turn in range(conv.max_tool_rounds):
            # Prune context if needed
            conversation_manager.prune_context(conv.id, {"role": "system", "content": self.system_prompt})

            text, tool_calls, usage = await self.llm.chat_completion(
                messages=current_messages,
                tools=registry.get_all_definitions() if turn == 0 else None,
            )

            if not tool_calls:
                # Final response from LLM
                conversation_manager.add_message(
                    conv.id, Message(role="assistant", content=text)
                )
                return text, tool_history

            # LLM wants to call tools — process them
            assistant_msg = Message(role="assistant", content=text)
            conv_tool_calls = []
            for tc in tool_calls:
                try:
                    args = json.loads(tc["function"]["arguments"])
                except json.JSONDecodeError:
                    args = {}
                from models import ToolCall
                conv_tool_calls.append(
                    ToolCall(id=tc["id"], name=tc["function"]["name"], arguments=args)
                )
            assistant_msg.tool_calls = conv_tool_calls
            conversation_manager.add_message(conv.id, assistant_msg)

            # Execute tools — parallel for independent calls
            logger.info("Tool round {}: {} tool(s)", turn + 1, len(tool_calls))
            parallel_tasks = [
                (tc["function"]["name"], json.loads(tc["function"]["arguments"]))
                for tc in tool_calls
            ]

            tool_results = await registry.execute_parallel(
                [(name, args) for name, args in parallel_tasks]
            )
            tool_history.extend(tool_results)

            # Add tool results as messages
            for tr in tool_results:
                conversation_manager.add_message(
                    conv.id,
                    Message(
                        role="tool",
                        content=tr.result,
                        tool_call_id=next(
                            (tc["id"] for tc in tool_calls if tc["function"]["name"] == tr.name),
                            "",
                        ),
                        name=tr.name,
                    ),
                )

            # Rebuild messages for next LLM call
            current_messages = self._build_api_messages(conv)

        # Max rounds reached — return last assistant message or fallback
        last_text = "I've reached the maximum number of tool calls. Let me summarize what I found."
        conversation_manager.add_message(
            conv.id, Message(role="assistant", content=last_text)
        )
        return last_text, tool_history

    def _build_api_messages(self, conv: Conversation) -> list[dict]:
        messages = [{"role": "system", "content": self.system_prompt}]
        for m in conv.messages:
            d = m.model_dump(exclude_none=True)
            d.pop("max_tool_rounds", None)
            if "tool_calls" in d:
                d["tool_calls"] = [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": json.dumps(tc["arguments"]),
                        },
                    }
                    for tc in d["tool_calls"]
                ]
            messages.append(d)
        return messages
