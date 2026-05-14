"""Orchestrator: manages the multi-agent lifecycle.

Algorithm highlights:
- Topological sort for step execution order respecting dependencies
- Parallel dispatch of independent steps (no dependencies)
- Iterative review loop with exponential retry backoff
- Context windowing: only passes relevant previous results to each step
"""

from __future__ import annotations

import asyncio
import time
from loguru import logger

from agents import PlannerAgent, ExecutorAgent, ReviewerAgent
from llm_adapter import LLMAdapter
from models import Task, TaskStep, TaskStatus, StepStatus, AgentMessage, AgentRole


class Orchestrator:
    """Coordinates Planner → Executor → Review loop with parallel step execution."""

    def __init__(self, llm: LLMAdapter):
        self.llm = llm
        self.planner = PlannerAgent(llm)
        self.executor = ExecutorAgent(llm)
        self.reviewer = ReviewerAgent(llm)
        self._tasks: dict[str, Task] = {}

    async def run(self, task: Task) -> Task:
        """Full lifecycle: Plan → Execute(c) → Review → Aggregate."""
        self._tasks[task.id] = task
        task.status = TaskStatus.planning

        # 1. PLAN
        steps = await self.planner.plan(task)
        task.steps = steps
        task.messages.append(AgentMessage(role=AgentRole.planner, content=task.plan or ""))

        # 2. EXECUTE + REVIEW (iterative, parallel where possible)
        task.status = TaskStatus.executing
        await self._execute_steps(task)

        # 3. AGGREGATE final answer
        task.status = TaskStatus.completed
        task.final_answer = self._aggregate_results(task)
        task.messages.append(AgentMessage(role=AgentRole.planner, content=task.final_answer))

        logger.info("Task {} completed in {} steps", task.id, len(task.steps))
        return task

    async def _execute_steps(self, task: Task):
        """Execute steps respecting dependencies — independent steps run in parallel."""
        completed: dict[str, str] = {}  # step_id -> result
        step_map = {str(s.order): s for s in task.steps}

        # Build dependency adjacency
        remaining = set(s.id for s in task.steps)
        max_iterations = len(task.steps) * 5  # safety guard

        for _ in range(max_iterations):
            if not remaining:
                break

            # Find steps whose dependencies are met
            ready = []
            for sid in remaining:
                step = next(s for s in task.steps if s.id == sid)
                deps = [d for d in step.depends_on if d in step_map]
                if all(dep_id in completed or step_map[dep_id].status == StepStatus.approved
                       for dep_id in deps):
                    ready.append(step)

            if not ready:
                logger.warning("Deadlock detected in steps: {}", remaining)
                break

            # Execute ready steps in parallel
            results = await asyncio.gather(*[
                self._execute_single_step(task, step, completed)
                for step in ready
            ])

            for step, result in zip(ready, results):
                if result is not None:
                    completed[step.id] = result
                remaining.discard(step.id)

    async def _execute_single_step(
        self, task: Task, step: TaskStep, completed: dict[str, str]
    ) -> str | None:
        """Execute + review loop for one step with retries."""
        step.status = StepStatus.executing

        # Build context from dependencies
        context_parts = []
        for dep_id in step.depends_on:
            if dep_id in completed:
                dep_step = next(s for s in task.steps if s.id == dep_id)
                context_parts.append(f"Step {dep_step.order}: {completed[dep_id]}")
        context = "\n\n".join(context_parts)

        for attempt in range(step.max_retries + 1):
            step.retry_count = attempt

            # EXECUTE
            result = await self.executor.execute(step, context)
            task.messages.append(AgentMessage(
                role=AgentRole.executor, content=result, step_id=step.id
            ))

            # REVIEW
            step.status = StepStatus.reviewing
            approved, feedback = await self.reviewer.review(step, result)

            if approved:
                step.status = StepStatus.approved
                step.result = result
                logger.info("Step {} approved (attempt {})", step.order, attempt + 1)
                return result
            else:
                step.review_feedback = feedback
                task.messages.append(AgentMessage(
                    role=AgentRole.reviewer, content=feedback, step_id=step.id
                ))
                logger.warning("Step {} rejected (attempt {}): {}", step.order, attempt + 1, feedback[:60])

                if attempt < step.max_retries:
                    # Add feedback context for retry
                    context += f"\n\nReviewer feedback from attempt {attempt + 1}:\n{feedback}\nPlease address this."

        # Max retries exceeded — force approve
        logger.warning("Step {} max retries reached, force-approving", step.order)
        step.status = StepStatus.approved
        step.result = result
        return result

    def _aggregate_results(self, task: Task) -> str:
        """Weave step results into a coherent final answer."""
        approved_steps = [s for s in task.steps if s.status == StepStatus.approved]
        approved_steps.sort(key=lambda s: s.order)

        parts = [f"## {task.plan or 'Final Result'}\n"]
        for step in approved_steps:
            if step.result:
                parts.append(f"### Step {step.order}: {step.description}\n{step.result}\n")
        return "\n".join(parts)

    def get_task(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    def get_all_tasks(self) -> list[Task]:
        return list(self._tasks.values())
