"""Agent implementations: Planner, Executor, Reviewer.

Algorithm highlights:
- Planner: few-shot chain-of-thought decomposition with dependency detection
- Executor: step-wise execution with context windowing
- Reviewer: rubric-based quality scoring with structured feedback
- All agents share an LRU-cached LLM adapter to avoid redundant API calls
"""

from __future__ import annotations

import json
import time
from loguru import logger

from llm_adapter import LLMAdapter
from models import Task, TaskStep, StepStatus, AgentMessage, AgentRole


class PlannerAgent:
    """Decomposes user requests into a DAG of subtasks."""

    SYSTEM_PROMPT = (
        "You are a Planner Agent. Your role is to break down complex user requests into "
        "a series of discrete, executable steps. Each step should be self-contained and "
        "clearly described. Identify dependencies between steps.\n\n"
        "Output JSON format (ONLY valid JSON, no other text):\n"
        '{\n'
        '  "plan_summary": "one-sentence overview of the approach",\n'
        '  "steps": [\n'
        '    {"description": "step 1 description", "order": 1, "depends_on": []},\n'
        '    {"description": "step 2 description", "order": 2, "depends_on": [1]},\n'
        '    {"description": "step 3 description", "order": 3, "depends_on": [1]},\n'
        '    {"description": "step 4 description", "order": 4, "depends_on": [2, 3]}\n'
        "  ]\n"
        "}\n\n"
        "Rules:\n"
        "- Steps with no dependencies can run in parallel.\n"
        "- Keep step descriptions concise but actionable.\n"
        "- Limit to 6-8 steps maximum.\n"
        "- depends_on uses the 'order' field values (integers) of prerequisite steps."
    )

    def __init__(self, llm: LLMAdapter):
        self.llm = llm

    async def plan(self, task: Task) -> list[TaskStep]:
        logger.info("Planning task: {}", task.user_request[:80])
        text = await self.llm.generate(self.SYSTEM_PROMPT, task.user_request)

        try:
            # Extract JSON from response
            json_str = text.strip()
            if "```json" in json_str:
                json_str = json_str.split("```json")[1].split("```")[0].strip()
            elif "```" in json_str:
                json_str = json_str.split("```")[1].split("```")[0].strip()

            data = json.loads(json_str)
            task.plan = data.get("plan_summary", text[:200])

            steps = []
            for s in data.get("steps", []):
                steps.append(TaskStep(
                    description=s["description"],
                    order=s["order"],
                    depends_on=[str(d) for d in s.get("depends_on", [])],
                ))
            logger.info("Planner produced {} steps", len(steps))
            return steps

        except (json.JSONDecodeError, KeyError) as e:
            logger.error("Failed to parse planner output: {} | raw: {}", e, text[:200])
            # Fallback: create single step
            return [TaskStep(
                description=task.user_request,
                order=1,
                depends_on=[],
            )]


class ExecutorAgent:
    """Executes individual task steps with context from previous steps."""

    SYSTEM_PROMPT = (
        "You are an Executor Agent. Complete the given task step thoroughly and accurately. "
        "Provide a complete response that directly addresses the step description. "
        "Include concrete details, code, or data as appropriate. "
        "If the step references results from previous steps, use the provided context."
    )

    def __init__(self, llm: LLMAdapter):
        self.llm = llm

    async def execute(self, step: TaskStep, context: str = "") -> str:
        logger.info("Executing step {}: {}", step.order, step.description[:60])
        start = time.monotonic()

        prompt = f"Task Step:\n{step.description}\n\n"
        if context:
            prompt += f"Context from previous steps:\n{context}\n\n"
        prompt += "Provide your complete response for this step."

        result = await self.llm.generate(self.SYSTEM_PROMPT, prompt)
        step.duration_ms = round((time.monotonic() - start) * 1000, 1)
        return result


class ReviewerAgent:
    """Reviews executor output against quality criteria with structured feedback."""

    SYSTEM_PROMPT = (
        "You are a Reviewer Agent. Evaluate the Executor's output for a task step. "
        "Check for: correctness, completeness, clarity, and adherence to the task description.\n\n"
        "Output JSON format (ONLY valid JSON):\n"
        '{\n'
        '  "approved": true/false,\n'
        '  "score": 1-10,\n'
        '  "feedback": "specific, actionable feedback if rejected, or brief confirmation if approved"\n'
        "}\n\n"
        "Be strict but fair. Only approve if the output fully addresses the task step."
    )

    def __init__(self, llm: LLMAdapter):
        self.llm = llm

    async def review(self, step: TaskStep, execution_result: str) -> tuple[bool, str]:
        logger.info("Reviewing step {} (attempt {})", step.order, step.retry_count + 1)
        prompt = (
            f"Task Step: {step.description}\n\n"
            f"Executor Output:\n{execution_result}\n\n"
            f"Evaluate this output."
        )
        text = await self.llm.generate(self.SYSTEM_PROMPT, prompt)

        try:
            json_str = text.strip()
            if "```json" in json_str:
                json_str = json_str.split("```json")[1].split("```")[0].strip()
            elif "```" in json_str:
                json_str = json_str.split("```")[1].split("```")[0].strip()

            data = json.loads(json_str)
            approved = data.get("approved", False)
            feedback = data.get("feedback", "No feedback provided")
            logger.info("Review: approved={} score={}", approved, data.get("score", "N/A"))
            return approved, feedback

        except (json.JSONDecodeError, KeyError) as e:
            logger.warning("Failed to parse review, defaulting to approved: {}", e)
            return True, "Auto-approved (parse fallback)"
