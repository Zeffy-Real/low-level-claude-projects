"""LLM Reasoner — analyzes page state and decides next browser action.

Algorithm: Structured JSON output with chain-of-thought reasoning.
Takes screenshot + DOM summary + task instruction, outputs next action.
"""

from __future__ import annotations

import json
import os
from loguru import logger

from models import BrowserAction, ActionType


SYSTEM_PROMPT = (
    "You are a Browser Agent. Your task is to control a web browser to accomplish a user's goal. "
    "You receive:\n"
    "1. A screenshot (base64 JPEG) of the current page\n"
    "2. A summary of interactive elements on the page\n"
    "3. The current URL and page title\n"
    "4. Your previous action and its result\n\n"
    "Decide the NEXT action to take. Output ONLY valid JSON:\n"
    '{\n'
    '  "reasoning": "brief explanation of what you see and what to do next",\n'
    '  "action": "navigate|click|type|select|scroll|extract|wait|done",\n'
    '  "selector": "css selector or visible text" (for click/type/select), \n'
    '  "value": "text to type or URL for navigate or pixels for scroll",\n'
    '  "description": "what this step does"\n'
    "}\n\n"
    "Rules:\n"
    "- Use 'navigate' to go to a URL\n"
    "- Use 'click' on buttons, links, checkboxes — use the visible text as selector\n"
    "- Use 'type' to fill input fields — first click on the field, then type\n"
    "- Use 'extract' to read the current page content\n"
    "- Use 'done' when the task is complete\n"
    "- Use 'scroll' to scroll down (positive value) or up (negative)\n"
    "- Keep the task focused on what the user asked\n"
    "- If you're stuck after 2 attempts, try a different approach"
)


class LLMReasoner:
    """Decides next action based on page state."""

    def __init__(self, model: str = "gpt-4o-mini"):
        self.model = model

    async def decide(
        self,
        instruction: str,
        step_result: object,
        previous_actions: list[dict],
        attempt: int = 0,
    ) -> BrowserAction:
        """Analyze current page state and return next action."""
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY", "sk-placeholder"))
        max_attempts = 3

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": [
                {"type": "text", "text": f"Task: {instruction}"},
            ]},
        ]

        # Add page state
        if hasattr(step_result, "screenshot_base64") and step_result.screenshot_base64:
            messages[1]["content"].append({
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{step_result.screenshot_base64}"},
            })

        state_text = (
            f"\nCurrent URL: {getattr(step_result, 'page_url', '')}\n"
            f"Title: {getattr(step_result, 'page_title', '')}\n"
            f"DOM Summary:\n{getattr(step_result, 'dom_summary', '')}\n"
            f"Previous action success: {getattr(step_result, 'success', True)}\n"
        )
        if getattr(step_result, 'error', None):
            state_text += f"Error: {step_result.error}\n"
        if getattr(step_result, 'extracted_text', None):
            state_text += f"Extracted content: {step_result.extracted_text[:500]}\n"

        if previous_actions:
            state_text += f"\nSteps taken ({len(previous_actions)}):\n"
            for i, a in enumerate(previous_actions[-5:], 1):
                state_text += f"  {i}. {a.get('action')}: {a.get('description', '')}\n"

        messages[1]["content"].append({"type": "text", "text": state_text})

        for retry in range(max_attempts):
            try:
                resp = await client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=0.3,
                    max_tokens=300,
                    response_format={"type": "json_object"},
                )
                text = resp.choices[0].message.content or "{}"
                data = json.loads(text)

                action = data.get("action", "done")
                return BrowserAction(
                    action=action,
                    selector=data.get("selector"),
                    value=data.get("value"),
                    description=data.get("description", data.get("reasoning", "")),
                )
            except (json.JSONDecodeError, KeyError) as e:
                logger.warning("LLM output parse failed (attempt {}): {}", retry + 1, e)
                continue

        return BrowserAction(action=ActionType.done, description="Failed to decide next action")
