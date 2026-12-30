# Lovable React/TypeScript Frontend Integration Plan

## 1. Current Baseline
- **Backend**: FastAPI (`app/main.py`, `app/api/review_routes.py`, `app/api/enrichment_routes.py`) + Supabase Auth, PostgreSQL (migrations `0001`–`0004`), private Storage (`documents` bucket), and Gemini/Claude metadata enrichment.
- **Frontend**: None exists yet (`frontend/` will be added inside this same repository; no second backend or database will be created).
- **Backup**: Non-destructive source archive created at `backups/pre-ui-baseline-20261231.zip` (excluded by `.gitignore`).

## 2. Target Repository Layout
```text
Enterprise AI Knowledge Platform/
├── app/                     # Existing FastAPI backend (unchanged)
├── supabase/migrations/     # Existing PostgreSQL migrations 0001–0004
├── docs/                    # Architecture & integration docs
├── tests/                   # Existing pytest suite
└── frontend/                # Lovable-generated React + TypeScript + Vite app
    ├── src/
    │   ├── lib/supabase.ts  # Supabase JS client (VITE_SUPABASE_URL + VITE_SUPABASE_ANON_KEY ONLY)
    │   ├── lib/api.ts       # Typed fetch wrapper attaching Authorization: Bearer <access_token>
    │   ├── types/api.ts     # TypeScript interfaces matching Pydantic response schemas
    │   └── pages/           # Upload, Enrichment, Review Queue, Approved Knowledge
    └── vite.config.ts       # Dev proxy /api -> http://127.0.0.1:8000
```

## 3. Security & Environment Boundaries
- **Frontend env vars (`frontend/.env.local`, gitignored)**:
  - `VITE_SUPABASE_URL`
  - `VITE_SUPABASE_ANON_KEY` (publishable/anon key only)
  - `VITE_API_BASE_URL` (e.g., `/api` or `http://127.0.0.1:8000`)
- **Never expose in frontend**: `SUPABASE_SERVICE_ROLE_KEY`, `GEMINI_API_KEY`, or `ANTHROPIC_API_KEY`.
- **Backend CORS**: Before running `frontend/` directly against `http://127.0.0.1:8000` without a proxy, add FastAPI `CORSMiddleware` allowing the Vite origin (`http://localhost:5173`).

## 4. API Integration Map (Existing Endpoints)

| UI Feature | Method & Path | Auth / Role | Key Responses |
| --- | --- | --- | --- |
| Health check | `GET /health` | Public | `200` |
| Document upload | `POST /documents/upload` | Bearer JWT | `200`, `400`, `401`, `409` (duplicate SHA-256), `413` |
| Text extraction | `GET /documents/{filename}/extract` | Local/Storage | `200`, `400`, `404`, `422` |
| Trigger enrichment | `POST /documents/{id}/enrich` | Owner / Uploader / Reviewer | `200` (or `queued` if `async_mode=true`), `403`, `409`, `502`, `504` |
| Retry enrichment | `POST /documents/{id}/enrich/retry` | Owner / Uploader / Reviewer | `200`, `409` |
| Enrichment status | `GET /documents/{id}/enrichment-status` | Owner / Uploader / Reviewer | `200`, `404` |
| Enriched metadata | `GET /documents/{id}/metadata` | Owner / Uploader / Reviewer | `200`, `404` |
| Submit for review | `POST /documents/{id}/submit-review` | Bearer JWT | `200`, `409` |
| Approve / Reject | `POST /documents/{id}/approve` · `/reject` | `reviewer` / `admin` + not owner/uploader | `200`, `401`, `403`, `409`, `422` |
| Review state | `GET /documents/{id}/review` | Bearer JWT | `200`, `404` |
| Approved catalog | `GET /documents/approved` | Bearer JWT | `200` |

## 5. Git Baseline Commands (When Ready to Commit)
```powershell
git add .gitignore .env.example pyproject.toml app docs supabase tests .vscode
git commit -m "chore: backend P0 baseline before Lovable React/Vite UI"
```
