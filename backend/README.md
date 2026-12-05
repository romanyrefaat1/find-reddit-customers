# findredditcustomers Python Backend

FastAPI service wrapping `backend/agent.py` (untouched) with background job execution, run persistence, deliverable serving (`results.csv`, `results.md`, `log.md`), Supabase Realtime sync, and Dodo Payments webhook verification.

## Setup & Run

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add GEMINI_API_KEY=... (or run local Ollama) and SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY in .env
uvicorn main:app --port 8000
```

> **Note:** Avoid `--reload` while running agent jobs (or pass `--reload-exclude "data/*"`), because writing `data/runs_index.json` or `results.csv` inside `backend/` can trigger WatchFiles to restart the server mid-run.

## Supabase Realtime Setup

Run `supabase_schema.sql` in your Supabase SQL Editor to create `public.research_runs` and enable Realtime, then set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` in `backend/.env`.
