# AI Resume Optimizer (AI简历优化器)

An intelligent SaaS application that leverages large language models to analyze resumes and provide structured, actionable feedback.

---

## Efficiency Comparison

### Manual Resume Review

| Aspect | Detail |
|---|---|
| **Time per resume** | 15–30 minutes |
| **Consistency** | Varies by reviewer experience and bias |
| **Coverage** | May miss 30–50% of improvement opportunities |
| **Scalability** | Each review requires a human expert |

### AI-Assisted Analysis

| Aspect | Detail |
|---|---|
| **Time per resume** | 30–60 seconds |
| **Consistency** | Identical rubric applied every time |
| **Coverage** | Systematic evaluation of structure, keywords, formatting |
| **Scalability** | Hundreds of resumes in minutes |

**Productivity gain: ~20–30x vs. manual review.**

---

## Architecture

```
User → [Auth] → Paste Resume → [AI Analyzer (GPT-4o)] → Structured Report
                                                           ├── Overall Score
                                                           ├── Section Scores
                                                           ├── Strengths & Weaknesses
                                                           ├── Keyword Analysis
                                                           └── Actionable Suggestions
```

## Tech Stack

- **Backend:** Python FastAPI (async) + SQLAlchemy + aiosqlite
- **AI:** OpenAI GPT-4o with structured JSON output
- **Frontend:** Vanilla JS single-page app with dark/light theme
- **Auth:** Token-based (SHA-256 hashed passwords, bearer tokens)

## Getting Started

1. Create a `.env` file in `backend/`:
   ```
   OPENAI_API_KEY=sk-...
   ```
2. Run `start.bat` or:
   ```bash
   cd backend
   pip install -r requirements.txt
   uvicorn main:app --host 0.0.0.0 --port 8010 --reload
   ```
3. Open `frontend/index.html` in a browser (or serve it).

## API Endpoints

| Method | Path | Description |
|---|---|---|
| POST | `/auth/register` | Create account |
| POST | `/auth/login` | Login, get token |
| POST | `/analyze` | Analyze resume (auth required) |
| GET | `/history` | Past analyses (auth required) |
| GET | `/health` | Liveness check |
