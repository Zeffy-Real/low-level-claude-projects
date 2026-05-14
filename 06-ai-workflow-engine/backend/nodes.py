"""
Node type implementations for the Workflow Engine.

Each node runner receives (NodeConfig, context_dict) and returns an output value.
"""

from __future__ import annotations

import os
import subprocess
from typing import Any

from loguru import logger
from openai import OpenAI

from .models import (
    CodeNodeConfig,
    ConditionNodeConfig,
    LLMNodeConfig,
    NodeConfig,
    ToolNodeConfig,
)


# ── Shared LLM client ───────────────────────────────────────────────────

_client: OpenAI | None = None


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(
            api_key=os.getenv("OPENAI_API_KEY"),
            base_url=os.getenv("OPENAI_BASE_URL"),
        )
    return _client


# ── LLM Node ────────────────────────────────────────────────────────────


def run_llm_node(node: NodeConfig, context: dict[str, Any]) -> str:
    """Call an LLM with a templated prompt and return the response."""
    cfg = LLMNodeConfig.model_validate(node.model_dump())
    prompt = cfg.user_template.format(**context)
    logger.info("LLM node '{}': querying {} …", cfg.id, cfg.model)

    resp = _get_client().chat.completions.create(
        model=cfg.model,
        messages=[
            {"role": "system", "content": cfg.system_prompt},
            {"role": "user", "content": prompt},
        ],
        temperature=cfg.temperature,
    )
    text = resp.choices[0].message.content or ""
    logger.info("LLM node '{}': got {} chars", cfg.id, len(text))
    return text


# ── Tool Node ───────────────────────────────────────────────────────────


def run_tool_node(node: NodeConfig, context: dict[str, Any]) -> Any:
    """Execute a named tool function looked up from context['__tools__']."""
    cfg = ToolNodeConfig.model_validate(node.model_dump())
    tools: dict[str, Any] = context.get("__tools__", {})

    tool_fn = tools.get(cfg.tool_name)
    if tool_fn is None:
        raise ValueError(f"Tool '{cfg.tool_name}' not found in context.__tools__.")

    logger.info("Tool node '{}': calling {} …", cfg.id, cfg.tool_name)

    # Resolve parameter values from context if they contain placeholders
    resolved_params: dict[str, Any] = {}
    for k, v in cfg.tool_params.items():
        if isinstance(v, str) and "{" in v:
            resolved_params[k] = v.format(**context)
        else:
            resolved_params[k] = v

    return tool_fn(**resolved_params)


# ── Condition Node ──────────────────────────────────────────────────────


def run_condition_node(node: NodeConfig, context: dict[str, Any]) -> bool:
    """Evaluate a Python expression and return True or False."""
    cfg = ConditionNodeConfig.model_validate(node.model_dump())
    logger.info("Condition node '{}': evaluating '{}' …", cfg.id, cfg.expression)

    try:
        result = bool(eval(cfg.expression, {"__builtins__": {}}, {"context": context}))
    except Exception as exc:
        raise RuntimeError(f"Condition '{cfg.id}' expression failed: {exc}") from exc

    logger.info("Condition node '{}' -> {}", cfg.id, result)
    return result


# ── Code Node ───────────────────────────────────────────────────────────


def run_code_node(node: NodeConfig, context: dict[str, Any]) -> Any:
    """Execute inline Python code with access to *context*."""
    cfg = CodeNodeConfig.model_validate(node.model_dump())
    logger.info("Code node '{}': executing inline code …", cfg.id)

    local_vars: dict[str, Any] = {"context": context, "result": None}
    try:
        exec(cfg.source, {"__builtins__": __builtins__}, local_vars)  # noqa: S102
    except Exception as exc:
        raise RuntimeError(f"Code node '{cfg.id}' execution failed: {exc}") from exc

    output = local_vars.get("result", local_vars.get("context", {}).get(cfg.output_key))
    context[cfg.output_key] = output
    return output


# ── Runner registry ─────────────────────────────────────────────────────


def get_default_runners() -> dict[str, Any]:
    """Return a dict mapping node-type strings to runner callables."""
    return {
        "llm": run_llm_node,
        "tool": run_tool_node,
        "condition": run_condition_node,
        "code": run_code_node,
    }
