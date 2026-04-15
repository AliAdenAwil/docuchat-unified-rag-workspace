# DocuChat Unified RAG Workspace

DocuChat Unified RAG Workspace is a single-page document chat workspace with a unified prompt that routes to chat, SQL, REST, or ingestion. It uses open tools, a lightweight local vector store, SQLite history, and a browser-scoped user id so each browser profile only sees its own data.

## Highlights

- One-page UI with auto-routing and an explanation hint under `Route`
- Browser-scoped data using `localStorage` plus `X-DocuChat-User-Id`
- Chat, SQL, REST, history, ingestion, and inspection endpoints
- SQLite-backed history and vector storage
- Groq or Ollama for chat generation
- Public web ingestion with localhost/private URL blocking
- Automatic retention (per-user caps + inactive user cleanup)
- Starter SQL tables and starter docs are auto-seeded for testing

## Architecture

- Frontend: Next.js at `http://localhost:3000`
- Backend: FastAPI at `http://localhost:8000`
- Chat: `/api/chat`
- SQL: `/api/v1/sql/chat`
- REST: `/api/v1/rest/chat`
- Ingestion: `/api/ingest`
- History: `/api/v1/history/*`
- Indexed document preview: `/api/index/documents`
- Reset: `/api/v1/history/reset`, `/api/index/documents`, `/api/reset`

## Quick Start

### 1. Configure Environment

```bash
cp .env.example .env
```

Set `LLM_PROVIDER=groq` and `GROQ_API_KEY=...` for hosted chat, or keep `LLM_PROVIDER=ollama` for local Ollama.

### 2. Run Backend

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

### 3. Run Frontend

```bash
cd frontend
npm install
npm run dev -- --port 3000
```

Open `http://localhost:3000`.

## Using the UI

- Type one prompt and let auto-route decide the endpoint
- Use `/chat`, `/sql`, `/rest`, or `/ingest` to force a route
- The prompt route hint explains why the app chose chat, SQL, REST, or ingest
- The scope badge shows the active browser identity

## Data Scope

- Scope is browser-persistent
- The frontend stores a generated id in `localStorage`
- Every request sends `X-DocuChat-User-Id`
- Refreshing the page keeps the same scope
- Clearing site storage or using another browser/profile creates a new scope

## Retention Policy

- Keep only the most recent `MAX_CONVERSATIONS_PER_USER` conversations per user
- Keep only the most recent `MAX_DOCUMENTS_PER_USER` indexed chunks per user
- Purge users inactive for `USER_INACTIVITY_DAYS` days
- Retention is enforced automatically on API requests

## Starter Test Data

- SQL tables are auto-created with starter rows (`users`, `products`, `orders`)
- Each new user scope is auto-seeded with starter indexed docs if none exist yet
- This provides a ready-to-test baseline without manual setup

## Available Now

- Unified one-page prompt with auto-routing for chat, SQL, REST, and ingest
- Per-browser user scope isolation with `X-DocuChat-User-Id`
- Automatic starter docs for a new user scope
- Automatic starter SQL tables and rows for local query testing
- Automatic retention and inactive-user cleanup

Quick checks:

```bash
curl -sS http://localhost:8000/api/health
curl -sS http://localhost:8000/api/stats -H "X-DocuChat-User-Id: demo-user"
curl -sS "http://localhost:8000/api/index/documents?limit=10" -H "X-DocuChat-User-Id: demo-user"
curl -sS -X POST http://localhost:8000/api/v1/sql/chat \
	-H "Content-Type: application/json" \
	-H "X-DocuChat-User-Id: demo-user" \
	-d '{"messages":[{"role":"user","content":"show users"}]}'
```

## View Ingested Data

```bash
curl -sS "http://localhost:8000/api/index/documents?limit=10"
``` 

Each item includes `source`, `doc_id`, `chunk_index`, `created_at`, and a text snippet.

## Reset Data

```bash
curl -X DELETE http://localhost:8000/api/v1/history/reset
curl -X DELETE http://localhost:8000/api/index/documents
curl -X DELETE http://localhost:8000/api/reset
```

These reset endpoints only affect the current `X-DocuChat-User-Id` scope unless you omit the header.

## Key Environment Variables

| Variable | Purpose |
|----------|---------|
| `LLM_PROVIDER` | `ollama` or `groq` |
| `OLLAMA_BASE_URL` | Ollama host URL |
| `OLLAMA_MODEL` | Ollama model name |
| `GROQ_BASE_URL` | Groq API base URL |
| `GROQ_MODEL` | Groq model id |
| `GROQ_API_KEY` | Groq key when using `groq` |
| `DATABASE_URL` | SQL demo database |
| `HISTORY_DB_URL` | Conversation history database |
| `VECTOR_DB_URL` | Indexed document storage database |
| `WEB_SCRAPER_TIMEOUT` | Web ingestion timeout |
| `MAX_WEB_TEXT_CHARS` | Maximum scraped text length |
| `MAX_CONVERSATIONS_PER_USER` | Per-user conversation cap |
| `MAX_DOCUMENTS_PER_USER` | Per-user indexed chunk cap |
| `USER_INACTIVITY_DAYS` | Days before inactive user data is purged |
| `STARTER_SQL_SEED_ENABLED` | Auto-create and seed SQL starter tables |
| `STARTER_DOCS_SEED_ENABLED` | Auto-seed starter indexed docs per user |

## Test It

```bash
python -m pytest -q
```

## Leadgen Demo

The workspace also includes a small demand-gen intelligence prototype under [leadgen/](leadgen/).

What it does:

- Ingests a few public reference pages, local demo assets, and an optional PDF into the shared vector store
- Can also ingest a HubSpot contacts CSV export as a dedicated CRM source
- Can also ingest HubSpot deals exports and email campaign exports
- Can also ingest campaign analytics exports such as LinkedIn and Google Analytics CSVs
- Can also ingest PDF samples with follow-up chat text and embedded images
- Scores fictional CRM contacts with retrieval plus an LLM justification
- Logs every run to a local SQLite eval log for later review
- Exposes a simple Streamlit dashboard for ranked leads and human feedback

Install the demo extras first:

```bash
pip install -r requirements.txt -r leadgen/requirements_leadgen.txt
```

Then run it with:

```bash
python -m leadgen.ingest_sources
python -m leadgen.score_leads
streamlit run leadgen/dashboard.py
```

To automate daily scoring refreshes (score + auto-feedback + clustering):

```bash
python -m leadgen.daily_rerun --loop
```

To schedule by Toronto local time (runs once per day after 09:00 America/Toronto):

```bash
python -m leadgen.daily_rerun --loop --run-at 09:00 --timezone America/Toronto
```

To run the daily flow only when due and exit:

```bash
python -m leadgen.daily_rerun --once
```

To run one due-check cycle using Toronto local schedule and exit:

```bash
python -m leadgen.daily_rerun --once --run-at 09:00 --timezone America/Toronto
```

To force one immediate refresh and exit:

```bash
python -m leadgen.daily_rerun --once --force
```

If you want to include a PDF, pass `--pdf path/to/file.pdf` to the ingest step.
Local demo assets live in [leadgen/assets/](leadgen/assets/) and can be extended with your own notes, CSVs, or markdown files.
To ingest a HubSpot export, pass `--hubspot-csv path/to/contacts.csv`.
Any CSV dropped into [leadgen/assets/](leadgen/assets/) is picked up automatically by the prep flow, including marketing analytics exports.
The repo now includes sample HubSpot deals, email campaign, and case-study assets in [leadgen/assets/](leadgen/assets/).
PDF samples live under [leadgen/assets/pdf_samples/](leadgen/assets/pdf_samples/) and are ingested automatically.

For a single prep run, use:

```bash
python -m leadgen.prepare_demo
```

## Notes

- Everything in the app is scoped to a browser identity stored in `localStorage`
- Use the reset endpoints to clear your own history or ingested docs
- Use the index preview endpoint to inspect stored chunks before asking a question
- Automatic cleanup also applies retention limits and removes inactive user data
