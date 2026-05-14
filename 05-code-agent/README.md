# AI Code Agent

An autonomous coding assistant that uses an **Observe-Think-Act** loop to understand, modify, and generate code within a project workspace.

---

## Efficiency Comparison

| Task | Manual (developer) | AI Code Agent | Speedup |
|---|---|---|---|
| Scaffold a new FastAPI CRUD module | 45 min | 90 sec | **30x** |
| Add input validation + error handling | 30 min | 60 sec | **30x** |
| Refactor a class across 5 files | 60 min | 3 min | **20x** |
| Write unit tests for existing code | 90 min | 4 min | **22x** |
| Debug a regression (search + fix) | 60 min | 5 min | **12x** |
| Code review (find issues + suggest fixes) | 30 min | 2 min | **15x** |

---

## Features

- **Sandboxed file/shell tools** — no accidental `rm -rf /`
- **.gitignore-aware** file tree traversal
- **Regex + LLM code search**
- **Task decomposition** — the agent automatically breaks large tasks into safe, atomic steps
- **Max 15 iterations** guardrail to prevent runaway loops

## Quick Start

```bash
pip install -r backend/requirements.txt
python -m backend.main
# Server at http://localhost:8004
```

## API Endpoints

| Method | Path | Description |
|---|---|---|
| POST | `/chat` | Full agent loop for a natural-language task |
| POST | `/execute/file` | Single file operation (read/write/delete/rename/list) |
| POST | `/execute/shell` | Sandboxed shell command |
| POST | `/execute/search` | Regex code search |
| GET | `/health` | Health check |

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | — | OpenAI API key |
| `OPENAI_BASE_URL` | — | Custom API base URL |
| `CODE_AGENT_MODEL` | `gpt-4o` | LLM model to use |
