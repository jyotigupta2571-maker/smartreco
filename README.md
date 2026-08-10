# SmartReco

**AI-powered course recommendation engine.** SmartReco tracks user browsing behavior, runs a LangGraph agentic pipeline over those signals, and surfaces a personalized narrative + curated course list — updated automatically as users explore.

---

## Architecture

```
Browser (tracker.js)
    │  POST /api/events (batched)
    ▼
Flask App
    ├─ /routes/main.py     — User pages (index, courses, detail, recs, dashboard)
    ├─ /routes/auth.py     — Login / Register / Logout
    ├─ /routes/api.py      — Event tracking + recommendation refresh
    └─ /routes/admin.py    — Admin: product CRUD (dual-write SQL + ChromaDB)
         │
         ├─ SQLAlchemy (SQLite / Postgres)
         │   └─ Users · Products · Events · Recommendations
         │
         ├─ ChromaDB (vector store)
         │   └─ Cosine-similarity semantic search over products
         │
         └─ LangGraph Agent (recommendation_agent.py)
             ├─ analyze_behavior   → LLM interest profile + search queries
             ├─ retrieve_products  → ChromaDB semantic retrieval
             ├─ evaluate_retrieval → quality gate (avg cosine distance)
             ├─ refine_query       → fallback if retrieval quality is poor
             └─ generate_recommendation → persuasive narrative + top-N courses
```

APScheduler runs a **daily digest** at 17:00 UTC — regenerates recommendations for all active users and sends personalized emails (if SMTP is configured).

---

## Quick Start

```bash
# 1. Clone / enter the project
cd smartreco

# 2. Create and activate a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
cp .env.example .env
# Edit .env — at minimum set MESH_API_KEY

# 5. Run
python run.py
```

Open **http://localhost:5000**

**Default admin credentials:** `admin@smartreco.com` / `admin123`

---

## Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `SECRET_KEY` | Yes | `dev-secret` | Flask session secret |
| `MESH_API_KEY` | Yes | — | Mesh API key (OpenAI-compatible LLM) |
| `MESH_MODEL` | No | `openai/gpt-4o-mini` | LLM model name |
| `DATABASE_URL` | No | `sqlite:///smartreco.db` | SQLAlchemy DB URL |
| `CHROMA_PERSIST_DIR` | No | `./chroma_db` | ChromaDB persistence path |
| `SMTP_HOST` | No | — | SMTP server for email digests |
| `LANGSMITH_API_KEY` | No | — | LangSmith tracing |

---

## Production

```bash
gunicorn "app:create_app()" --bind 0.0.0.0:5000 --workers 2
```

Use a Postgres `DATABASE_URL` in production. The ChromaDB `chroma_db/` directory must be writable and persistent (mount a volume if running in Docker).

---

## Tech Stack

- **Flask 3** · Flask-SQLAlchemy · Flask-Login
- **LangGraph** — agentic recommendation pipeline
- **ChromaDB** — local persistent vector store
- **Mesh API** — OpenAI-compatible LLM gateway
- **APScheduler** — daily email digest scheduler
- **Bootstrap 5.3** — UI components
