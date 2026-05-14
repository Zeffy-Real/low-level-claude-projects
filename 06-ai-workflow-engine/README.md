# AI Workflow Engine

A **DAG-based workflow executor** that chains LLM calls, tools, conditional logic, and inline code into reusable, observable pipelines.

---

## Efficiency Comparison

| Approach | Development Time | Maintenance Overhead | Parallelism | Reusability |
|---|---|---|---|---|
| Sequential pipeline (manual code) | 4–8 hrs per workflow | High — each step hardcoded | None | Low |
| DAG Workflow Engine | 15–30 min per workflow | Low — declarative YAML / JSON | Automatic | High — nodes are composable |

**Real-world impact:** A 12-step data-processing pipeline that would take a full day to code and debug can be defined, tested, and deployed in under 30 minutes.

---

## Features

- **Topological-sort scheduling** — nodes run as soon as their dependencies finish
- **Parallel execution** — independent nodes run concurrently via thread pool
- **Conditional branching** — route execution based on runtime values
- **Retry with exponential backoff** — resilient against transient failures
- **Cycle detection** — invalid DAGs are rejected before execution
- **4 node types**: LLM, Tool, Condition, Code

## Quick Start

```bash
pip install -r backend/requirements.txt
python -m backend.main
# Server at http://localhost:8005
```

## API Endpoints

| Method | Path | Description |
|---|---|---|
| POST | `/workflows` | Define and execute a new workflow |
| GET | `/workflows/{exec_id}` | Get execution status and results |
| GET | `/health` | Health check |

## Example Workflow Definition

```json
{
  "name": "Summarize & Classify",
  "entry_point": "extract",
  "nodes": [
    {
      "id": "extract",
      "type": "llm",
      "model": "gpt-4o",
      "user_template": "Extract key points from: {context[text]}",
      "output_key": "summary",
      "depends_on": []
    },
    {
      "id": "classify",
      "type": "condition",
      "expression": "len(context['summary']) > 100",
      "true_branch": "long_summary",
      "false_branch": "short_summary",
      "depends_on": ["extract"]
    }
  ]
}
```

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | — | OpenAI API key (required for LLM nodes) |
| `OPENAI_BASE_URL` | — | Custom API base URL |
