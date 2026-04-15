# Quick Start Guide

## 1. Configure

```bash
cp .env.example .env
```

Use either:
- `LLM_PROVIDER=groq` with `GROQ_API_KEY=...`
- `LLM_PROVIDER=ollama` for local Ollama

## 2. Start Backend

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

## 3. Start Frontend

```bash
cd frontend
npm install
npm run dev -- --port 3000
```

Open `http://localhost:3000`.

## 4. User Scope

- The UI stores a per-browser `user_id` in `localStorage`
- Every request sends `X-DocuChat-User-Id`
- Refreshing the page keeps your scope
- Clearing site storage, using another browser, or incognito creates a new scope

## 5. Retention Defaults

- `MAX_CONVERSATIONS_PER_USER=50`
- `MAX_DOCUMENTS_PER_USER=500`
- `USER_INACTIVITY_DAYS=2`

Retention runs automatically on API requests. It trims old conversations and indexed chunks per user, and removes inactive users after the configured window.

## 6. Try It

### Chat

Type a normal question and send it.

### SQL

Type something like:

```text
Give me names and email of the users.
```

### REST

Type something like:

```text
Get Pokemon Pikachu.
```

### Ingest

Type a public URL like:

```text
/ingest https://en.wikipedia.org/wiki/Puntland
```

## 7. Inspect Indexed Data

```bash
curl -sS "http://localhost:8000/api/index/documents?limit=10" -H "X-DocuChat-User-Id: your-user-id"
curl -sS "http://localhost:8000/api/index/documents?limit=10&source_contains=puntland" -H "X-DocuChat-User-Id: your-user-id"
```

## 8. Reset Data

```bash
curl -X DELETE http://localhost:8000/api/v1/history/reset -H "X-DocuChat-User-Id: your-user-id"
curl -X DELETE http://localhost:8000/api/index/documents -H "X-DocuChat-User-Id: your-user-id"
curl -X DELETE http://localhost:8000/api/reset -H "X-DocuChat-User-Id: your-user-id"
```

## 9. API Summary

| Endpoint | Purpose |
|----------|---------|
| `/api/chat` | Chat grounded in indexed docs |
| `/api/ingest` | Ingest public content |
| `/api/health` | Health check |
| `/api/stats` | Scoped document count |
| `/api/index/documents` | Preview ingested chunks |
| `/api/v1/sql/chat` | Natural language SQL |
| `/api/v1/rest/chat` | Natural language REST |
| `/api/v1/history/*` | Scoped history management |

## 10. Troubleshooting

- If REST returns unexpected data, use explicit keywords like `pokemon` or `/rest`
- If ingest rejects a URL, it is probably localhost/private/internal
- If chat says there is not enough indexed info, inspect the relevant chunks with `/api/index/documents`
