"""Browser Agent orchestrator — Observe-Think-Act loop.

Algorithm: Iterative action cycle with error recovery and step limits.
"""

from __future__ import annotations

import uuid
import time
from loguru import logger

from browser_controller import BrowserController
from llm_reasoner import LLMReasoner
from models import TaskRequest, TaskResponse, BrowserAction, ActionType, StepResult


class BrowserOrchestrator:
    """Manages the Observe → Think → Act loop."""

    def __init__(self):
        self._tasks: dict = {}
        self.max_steps = 30

    async def run(self, req: TaskRequest) -> TaskResponse:
        task_id = uuid.uuid4().hex[:12]
        controller = BrowserController(headless=req.headless)
        reasoner = LLMReasoner()
        steps = []
        final_output = None

        try:
            await controller.start()

            # Initial navigate if URL provided
            if req.url:
                initial_action = BrowserAction(
                    action=ActionType.navigate, url=req.url, description=f"Navigate to {req.url}"
                )
                result = await controller.execute(initial_action)
                steps.append({"action": "navigate", "url": req.url, "success": result.success})

            # Main loop
            for step_num in range(self.max_steps):
                logger.info("Step {}/{}", step_num + 1, self.max_steps)

                last_result = result if step_num > 0 or not getattr(req, 'url', None) else result
                last_actions = [s for s in steps if s.get("action") != "error"]

                action = await reasoner.decide(
                    instruction=req.instruction,
                    step_result=last_result,
                    previous_actions=last_actions[-5:],
                )

                if action.action == ActionType.done:
                    # Extract final content
                    final_result = await controller.execute(
                        BrowserAction(action=ActionType.extract, description="Extract final content")
                    )
                    final_output = (final_result.extracted_text or
                                    f"Task completed at {last_result.page_url}")
                    steps.append({"action": "done", "description": action.description, "success": True})
                    break

                result = await controller.execute(action)
                step_entry = {
                    "action": action.action.value,
                    "selector": action.selector,
                    "value": action.value,
                    "description": action.description,
                    "success": result.success,
                    "url": result.page_url,
                }
                if result.error:
                    step_entry["error"] = result.error
                steps.append(step_entry)

                if not result.success:
                    # Let the LLM try a different approach
                    logger.warning("Step {} failed, continuing", step_num + 1)
            else:
                final_output = f"Reached maximum steps ({self.max_steps}). Here's what was accomplished."

            return TaskResponse(
                task_id=task_id,
                status="completed" if not final_output else "partial",
                steps=steps,
                final_output=final_output or "Task completed.",
            )

        except Exception as e:
            logger.error("Task failed: {}", e)
            return TaskResponse(
                task_id=task_id,
                status="error",
                steps=steps,
                error=str(e),
            )
        finally:
            await controller.stop()

    def get_status(self, task_id: str) -> TaskResponse | None:
        return self._tasks.get(task_id)
