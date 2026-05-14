# AI Research Agent

An automated research assistant that performs end-to-end research using a structured Plan-Search-Read-Analyze-Report pipeline powered by large language models.

---

## Efficiency Comparison

### Manual Research

| Aspect | Detail |
|---|---|
| **Time per topic** | 4–8 hours (literature search, reading, synthesis) |
| **Coverage** | Limited by the researcher's prior knowledge |
| **Bias** | Confirmation bias, selective reading |
| **Output quality** | Varies greatly with experience |

### AI-Automated Research Pipeline

| Aspect | Detail |
|---|---|
| **Time per topic** | 3–8 minutes |
| **Coverage** | Systematic multi-angle exploration |
| **Consistency** | Same rigorous pipeline every time |
| **Output quality** | Structured, cited, comprehensive |

**Productivity gain: ~30–100x vs. manual research.**

---

## Pipeline

```
User Topic
    │
    ▼
┌─────────────┐
│  Phase 1    │  Plan: decompose topic into 4-6 subtopics
│  Plan       │
└─────┬───────┘
      │
      ▼
┌─────────────┐
│  Phase 2    │  Search: parallel DDG search per subtopic
│  Search     │
└─────┬───────┘
      │
      ▼
┌─────────────┐
│  Phase 3    │  Read: parallel URL fetching + content extraction
│  Read       │
└─────┬───────┘
      │
      ▼
┌─────────────┐
│  Phase 4    │  Analyze: LLM extracts key findings per subtopic
│  Analyze    │
└─────┬───────┘
      │
      ▼
┌─────────────┐
│  Phase 5    │  Report: generate structured markdown with citations
│  Report     │
└─────────────┘
```

## Tech Stack

- **Backend:** Python FastAPI (async) + SSE streaming
- **AI:** OpenAI GPT-4o for planning, analysis, and report generation
- **Search:** DuckDuckGo (free, no API key) with fallback mock search
- **Content extraction:** httpx + BeautifulSoup
- **Frontend:** Vanilla JS SPA with phase progress indicators

## Getting Started

1. Create a `.env` file in `backend/`:
   ```
   OPENAI_API_KEY=sk-...
   ```
2. Run `start.bat` or:
   ```bash
   cd backend
   pip install -r requirements.txt
   uvicorn main:app --host 0.0.0.0 --port 8011 --reload
   ```
3. Open `frontend/index.html` in a browser (or serve it).

## API Endpoints

| Method | Path | Description |
|---|---|---|
| POST | `/research` | Start research (SSE streaming response) |
| GET | `/health` | Liveness check |
