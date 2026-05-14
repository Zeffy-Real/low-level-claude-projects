"""
CodeAgent — Observe-Think-Act loop with task decomposition.

The agent:
  1. **Observes** the current project state (file tree, search results, etc.)
  2. **Thinks** by calling an LLM to decide the next action
  3. **Acts** using the sandboxed tools (file read/write, shell, code search)
  4. Repeats until the task is complete or a maximum iteration count is reached.
"""

from __future__ import annotations

import json
import os
from typing import Any, Optional

from dotenv import load_dotenv
from loguru import logger
from openai import OpenAI

from .models import AgentStep
from .tools import (
    delete_file,
    list_files,
    read_file,
    rename_file,
    run_shell,
    search_code,
    write_file,
)

load_dotenv()

# ── Defaults ────────────────────────────────────────────────────────────

MAX_ITERATIONS = 15
DEFAULT_MODEL = os.getenv("CODE_AGENT_MODEL", "gpt-4o")


# ── System Prompt ───────────────────────────────────────────────────────

SYSTEM_PROMPT = """\
You are an AI code agent that helps users build and modify software projects.

You operate in an **Observe-Think-Act** loop:
1. **Observe** — Gather information about the current codebase using provided tools.
2. **Think** — Reason about what needs to be done next.
3. **Act** — Perform one concrete action (file edit, shell command, code search).

Available tools (call them via JSON):
  - `read_file(path)` — read a file's contents
  - `write_file(path, content)` — write content to a file
  - `delete_file(path)` — delete a file
  - `rename_file(path, new_path)` — rename a file
  - `list_files(path)` — list directory contents
  - `run_shell(command)` — execute a shell command in the workspace
  - `search_code(pattern, include)` — search code with regex
  - `final_answer(reply)` — signal that the task is complete

Respond **only** with valid JSON in one of these forms:
{"tool": "read_file", "args": {"path": "..."}}
{"tool": "write_file", "args": {"path": "...", "content": "..."}}
...
{"tool": "final_answer", "args": {"reply": "Task complete."}}

Always decompose large tasks into small, safe steps.
"""


# ── Agent ───────────────────────────────────────────────────────────────


class CodeAgent:
    """Observe-Think-Act agent for code generation & modification."""

    def __init__(
        self,
        workspace: str,
        model: str = DEFAULT_MODEL,
        max_iterations: int = MAX_ITERATIONS,
    ):
        self.workspace = os.path.abspath(workspace)
        self.model = model
        self.max_iterations = max_iterations
        self.steps: list[AgentStep] = []

        client_kwargs: dict[str, Any] = {}
        api_key = os.getenv("OPENAI_API_KEY")
        if api_key:
            client_kwargs["api_key"] = api_key

        base_url = os.getenv("OPENAI_BASE_URL")
        if base_url:
            client_kwargs["base_url"] = base_url

        self.client = OpenAI(**client_kwargs)

    # ── Public entry point ──────────────────────────────────────────

    def run(self, user_message: str) -> str:
        """Execute the Observe-Think-Act loop and return the final answer."""
        messages: list[dict] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ]

        for iteration in range(1, self.max_iterations + 1):
            logger.info("Agent iteration {}/{}", iteration, self.max_iterations)

            # ── Think ───────────────────────────────────────────────
            thought = self._call_llm(messages)
            self.steps.append(AgentStep(phase="Think", content=thought[:500]))
            messages.append({"role": "assistant", "content": thought})

            action = self._parse_action(thought)
            if action is None:
                messages.append(
                    {
                        "role": "user",
                        "content": "Invalid JSON response. Please respond with a valid tool call.",
                    }
                )
                continue

            tool_name = action["tool"]
            args = action["args"]

            # ── Final answer? ───────────────────────────────────────
            if tool_name == "final_answer":
                self.steps.append(
                    AgentStep(phase="Observe", content=args.get("reply", ""))
                )
                return args.get("reply", "Done.")

            # ── Act ─────────────────────────────────────────────────
            result = self._execute_tool(tool_name, args)
            self.steps.append(
                AgentStep(
                    phase="Act",
                    content=f"{tool_name}({json.dumps(args)[:200]}) -> {str(result)[:300]}",
                )
            )

            messages.append({"role": "user", "content": json.dumps(result)})

        # Exceeded max iterations
        return "Task exceeded maximum iterations without a final answer."

    # ── Internals ───────────────────────────────────────────────────

    def _call_llm(self, messages: list[dict]) -> str:
        """Send messages to the LLM and return the text response."""
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.2,
        )
        return resp.choices[0].message.content or ""

    def _parse_action(self, text: str) -> Optional[dict]:
        """Extract a JSON tool call from *text*."""
        # Try to find a JSON block
        try:
            # Locate first { ... } block
            start = text.index("{")
            end = text.rindex("}") + 1
            obj = json.loads(text[start:end])
            if "tool" in obj and "args" in obj:
                return obj
        except (ValueError, json.JSONDecodeError):
            pass
        return None

    def _execute_tool(self, tool_name: str, args: dict) -> Any:
        """Dispatch a tool call to the appropriate handler."""
        tool_map = {
            "read_file": lambda: read_file(self.workspace, args["path"]),
            "write_file": lambda: write_file(
                self.workspace, args["path"], args["content"]
            ),
            "delete_file": lambda: delete_file(self.workspace, args["path"]),
            "rename_file": lambda: rename_file(
                self.workspace, args["path"], args["new_path"]
            ),
            "list_files": lambda: list_files(
                self.workspace, args.get("path", ".")
            ),
            "run_shell": lambda: run_shell(
                args["command"], self.workspace, args.get("timeout_sec", 30)
            ),
            "search_code": lambda: search_code(
                self.workspace,
                args["pattern"],
                args.get("include", "*.py"),
                args.get("max_results", 20),
            ),
        }
        handler = tool_map.get(tool_name)
        if handler is None:
            return {"error": f"Unknown tool: {tool_name}"}

        try:
            return handler()
        except Exception as exc:
            logger.opt(exception=True).error("Tool {} failed", tool_name)
            return {"error": str(exc)}
