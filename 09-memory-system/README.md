# AI Memory System (Project 09)

Three-tier memory architecture with Ebbinghaus forgetting curve consolidation.

## Efficiency: Stateless vs Stateful AI with Memory

| Aspect | Stateless AI | Stateful AI with Memory |
|---|---|---|
| **Context window** | Limited to prompt (4K-200K tokens) | Virtually unlimited (external storage) |
| **Conversation continuity** | None per session; all context resets | Remembers across sessions indefinitely |
| **User personalization** | Must re-describe preferences each time | Learns preferences over time |
| **Fact retention** | Confabulates without external grounding | Stores verified facts in semantic memory |
| **Cost per interaction** | Lower per-call (smaller context) | Higher per-call (retrieval + context injection) |
| **Latency** | Lower (no retrieval step) | Higher (vector search + consolidation) |
| **Forgetting** | Hard reset (all or nothing) | Graceful decay via forgetting curve |
| **Use case fit** | One-shot Q&A, translation, summarization | Personal assistants, CRM, tutoring systems |

### Memory Tier Architecture

```
User Input
    │
    ▼
┌─────────────────┐
│  Working Memory  │  ← Fast dict storage, ~50 items, 30min TTL
│  (ephemeral)     │
└────────┬────────┘
         │ importance ≥ 0.4
         ▼
┌─────────────────┐
│  Episodic Memory │  ← Ordered event log, ~1000 events
│  (recent past)   │
└────────┬────────┘
         │ importance ≥ 0.6
         ▼
┌─────────────────┐
│  Semantic Memory │  ← ChromaDB vector store, facts
│  (long-term)     │
└─────────────────┘
```

### Forgetting Curve

```
P(recall) = e^(-t / S)

where:
  S = importance × 24 (hours)
  importance ∈ [0, 1]

Example: importance=0.8 → S=19.2h → 50% recall after ~13.3h
         importance=0.2 → S=4.8h  → 50% recall after ~3.3h
```

## Setup

```bash
pip install -r backend/requirements.txt
echo "OPENAI_API_KEY=sk-..." > .env
python -m uvicorn backend.main:app --reload --port 8008
```

## API

- `POST /remember` — Store a memory (working/episodic/semantic)
- `POST /recall` — Query memories across all tiers
- `POST /forget` — Delete a specific memory
- `POST /consolidate` — Run background consolidation pipeline
- `GET /stats` — Tier statistics and counts
