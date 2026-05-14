"""
DAG-based Workflow Engine

Core responsibilities:
  - Topological sort scheduling from a WorkflowDef
  - Parallel node dispatch (within the same dependency tier)
  - Retry logic with exponential backoff
  - Conditional branching
  - Cycle detection at validation time
"""

from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Callable, Optional

import networkx as nx
from loguru import logger

from .models import (
    CodeNodeConfig,
    ConditionNodeConfig,
    LLMNodeConfig,
    NodeConfig,
    NodeResult,
    NodeStatus,
    ToolNodeConfig,
    WorkflowDef,
    WorkflowExec,
    WorkflowStatus,
)

# ── Type alias for node runners ─────────────────────────────────────────

NodeRunner = Callable[[NodeConfig, dict[str, Any]], Any]


class WorkflowEngine:
    """Executes a DAG-based workflow with parallel dispatch and retries."""

    def __init__(self, node_runners: dict[str, NodeRunner] | None = None):
        self._runners: dict[str, NodeRunner] = node_runners or {}
        self._max_workers = 8

    def register_runner(self, node_type: str, runner: NodeRunner) -> None:
        """Register a callable that handles a specific node type."""
        self._runners[node_type] = runner

    # ── Public API ──────────────────────────────────────────────────

    def execute(
        self,
        workflow: WorkflowDef,
        initial_context: dict[str, Any] | None = None,
    ) -> WorkflowExec:
        """Run *workflow* from its entry point, returning the full execution record."""
        exec_id = str(uuid.uuid4())
        execution = WorkflowExec(
            id=exec_id,
            workflow_id=workflow.id or "inline",
            context=initial_context or {},
            status=WorkflowStatus.running,
            started_at=datetime.utcnow().isoformat(),
        )

        # ── Validate ────────────────────────────────────────────────
        errors = self._validate(workflow)
        if errors:
            execution.status = WorkflowStatus.failed
            execution.error = "; ".join(errors)
            execution.finished_at = datetime.utcnow().isoformat()
            return execution

        # ── Build the DAG & execution plan ─────────────────────────
        dag = self._build_dag(workflow)
        topo_order = list(nx.topological_sort(dag))
        # Group by depth for parallel dispatch
        levels = self._group_by_level(dag, topo_order)

        logger.info(
            "Executing workflow '{}' ({} nodes, {} levels)",
            workflow.name,
            len(topo_order),
            len(levels),
        )

        node_map: dict[str, NodeConfig] = {n.id: n for n in workflow.nodes}

        for level in levels:
            # Filter: skip nodes whose condition branch doesn't lead here
            active = self._filter_active(execution, node_map, level)
            if not active:
                continue

            # Fire off all nodes in this tier concurrently
            self._run_level(execution, node_map, active, workflow.max_retries)

            # Check for failures
            for nid in active:
                nr = execution.node_results.get(nid)
                if nr and nr.status == NodeStatus.failed:
                    execution.status = WorkflowStatus.failed
                    execution.error = f"Node '{nid}' failed: {nr.error}"
                    execution.finished_at = datetime.utcnow().isoformat()
                    return execution

        # ── All done ───────────────────────────────────────────────
        execution.status = WorkflowStatus.success
        execution.finished_at = datetime.utcnow().isoformat()
        logger.info("Workflow '{}' completed successfully", workflow.name)
        return execution

    # ── Validation ──────────────────────────────────────────────────

    def _validate(self, workflow: WorkflowDef) -> list[str]:
        """Return a list of validation errors (empty = valid)."""
        errors: list[str] = []
        ids = {n.id for n in workflow.nodes}

        if workflow.entry_point not in ids:
            errors.append(f"entry_point '{workflow.entry_point}' not found in nodes.")

        # Cycle detection
        dag = self._build_dag(workflow)
        try:
            cycles = list(nx.simple_cycles(dag))
            if cycles:
                errors.append(f"Cycles detected: {cycles}")
        except nx.NetworkXNoCycle:
            pass

        # Validate condition nodes have branches
        for node in workflow.nodes:
            if isinstance(node, ConditionNodeConfig):
                if node.true_branch not in ids:
                    errors.append(f"Condition '{node.id}': true_branch '{node.true_branch}' not found.")
                if node.false_branch not in ids:
                    errors.append(f"Condition '{node.id}': false_branch '{node.false_branch}' not found.")

        return errors

    # ── Graph construction ──────────────────────────────────────────

    def _build_dag(self, workflow: WorkflowDef) -> nx.DiGraph:
        """Build a NetworkX DiGraph from *workflow*."""
        dag = nx.DiGraph()
        for node in workflow.nodes:
            dag.add_node(node.id)
            for dep in node.depends_on:
                dag.add_edge(dep, node.id)
        return dag

    @staticmethod
    def _group_by_level(dag: nx.DiGraph, topo_order: list[str]) -> list[list[str]]:
        """Group nodes by dependency depth for parallel execution."""
        depth: dict[str, int] = {}
        for nid in topo_order:
            preds = list(dag.predecessors(nid))
            if not preds:
                depth[nid] = 0
            else:
                depth[nid] = max(depth[p] for p in preds) + 1

        max_d = max(depth.values(), default=0)
        levels: list[list[str]] = [[] for _ in range(max_d + 1)]
        for nid, d in depth.items():
            levels[d].append(nid)
        return levels

    # ── Level execution ─────────────────────────────────────────────

    def _filter_active(
        self,
        execution: WorkflowExec,
        node_map: dict[str, NodeConfig],
        level: list[str],
    ) -> list[str]:
        """Return only the nodes in *level* that should run based on condition results."""
        active: list[str] = []
        for nid in level:
            node = node_map[nid]
            # If a node has a predecessor that is a condition, check branch routing
            for dep in node.depends_on:
                dep_node = node_map.get(dep)
                if isinstance(dep_node, ConditionNodeConfig):
                    dep_result = execution.node_results.get(dep)
                    if dep_result and dep_result.output is not None:
                        # The condition's output is either "true" or "false"
                        branch_taken = dep_result.output
                        expected = dep_node.true_branch if branch_taken is True else dep_node.false_branch  # noqa: SIM210
                        if nid != expected:
                            # Mark as skipped
                            execution.node_results[nid] = NodeResult(
                                node_id=nid,
                                status=NodeStatus.skipped,
                            )
                            continue
            active.append(nid)
        return active

    def _run_level(
        self,
        execution: WorkflowExec,
        node_map: dict[str, NodeConfig],
        node_ids: list[str],
        max_retries: int,
    ) -> None:
        """Execute all *node_ids* concurrently in a thread pool."""
        with ThreadPoolExecutor(max_workers=min(len(node_ids), self._max_workers)) as pool:
            fut_map = {
                pool.submit(self._run_single_node, execution, node_map[nid], max_retries): nid
                for nid in node_ids
            }
            for fut in as_completed(fut_map):
                nid = fut_map[fut]
                try:
                    fut.result()
                except Exception as exc:
                    execution.node_results[nid] = NodeResult(
                        node_id=nid,
                        status=NodeStatus.failed,
                        error=str(exc),
                    )

    def _run_single_node(
        self,
        execution: WorkflowExec,
        node: NodeConfig,
        max_retries: int,
    ) -> None:
        """Execute *node* with retry logic."""
        # Determine runner
        runner = self._runners.get(node.type.value)
        if runner is None:
            execution.node_results[node.id] = NodeResult(
                node_id=node.id,
                status=NodeStatus.failed,
                error=f"No runner registered for node type '{node.type.value}'.",
            )
            return

        for attempt in range(1 + max_retries):
            result = NodeResult(
                node_id=node.id,
                status=NodeStatus.running,
                started_at=datetime.utcnow().isoformat(),
            )
            try:
                output = runner(node, execution.context)
                result.status = NodeStatus.success
                result.output = output
                result.finished_at = datetime.utcnow().isoformat()

                # Store in context
                key = getattr(node, "output_key", "result")
                execution.context[key] = output

                # For condition nodes, store boolean
                if isinstance(node, ConditionNodeConfig):
                    execution.context["__branch__"] = output

                execution.node_results[node.id] = result
                return

            except Exception as exc:
                logger.warning(
                    "Node '{}' attempt {}/{} failed: {}",
                    node.id,
                    attempt + 1,
                    max_retries + 1,
                    exc,
                )
                result.status = NodeStatus.failed
                result.error = str(exc)
                result.finished_at = datetime.utcnow().isoformat()
                execution.node_results[node.id] = result

                if attempt < max_retries:
                    wait = 2 ** attempt  # exponential backoff
                    time.sleep(wait)
                else:
                    return
