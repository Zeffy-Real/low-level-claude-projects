# AI Data Analyst (Project 08)

Natural language to SQL query engine with automatic data visualization.

## Efficiency: Writing SQL Manually vs NL2SQL

| Aspect | Manual SQL | NL2SQL |
|---|---|---|
| **Time per query** | 5-30 min (table discovery + syntax) | 3-10 sec |
| **Learning curve** | Months to proficiency | Zero |
| **Schema knowledge** | Required (column names, types, joins) | Automatic (injected into prompt) |
| **Error rate** | ~30% (typos, missing joins, wrong types) | ~5-15% (LLM hallucination) |
| **Complex joins** | Full control | Struggles with 5+ table joins |
| **Cost** | Free (human labor) | ~$0.01-0.05 per query (LLM API) |
| **Repeatability** | Identical every time | May vary slightly |

### When to use NL2SQL
- Rapid prototyping and ad-hoc analysis
- Non-technical stakeholders exploring data
- Well-documented schemas with clear column names

### When to write SQL manually
- Production queries that run on a schedule
- Complex multi-step transformations (CTEs, window functions)
- Performance-critical queries needing query plan optimization
- Regulatory environments requiring deterministic queries

## Architecture

```
User Question → NL2SQLEngine → SQL Validation → DB Execution → Results → Visualizer → Chart Spec
```

## Setup

```bash
pip install -r backend/requirements.txt
echo "OPENAI_API_KEY=sk-..." > .env
python -m uvicorn backend.main:app --reload --port 8007
```

## API

- `POST /query` — Send a natural language question, get SQL + results + chart
- `GET /tables` — List all tables with schemas and sample rows
