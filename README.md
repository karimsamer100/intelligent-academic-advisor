# Intelligent Academic Advisor (ASU CAIE)

An academic advising product for Computer & AI Engineering students at Ain Shams University.
Students import their SIS record, ask questions in English or Egyptian Arabic, check a next-term plan,
and send an answer to their advisor for review. Advisors work a case queue and reply.

The rule: **the LLM never decides eligibility.** Prerequisites, degree audit and plan checks come from a
deterministic Planning Engine over the faculty's academic data; the LLM only explains results, with
citations to the bylaws. When data is missing the answer says so and asks for advisor review.

| Part | Where | Stack |
|---|---|---|
| Backend API | `backend/` | FastAPI, SQLAlchemy, Alembic, PostgreSQL 16 + pgvector |
| Planning Engine | `backend/app/planning/` | Pure Python, no LLM |
| RAG + chat orchestration | `backend/app/rag/`, `backend/app/orchestration/` | Gemini or local Ollama |
| Frontend | `frontend/` | React, TypeScript, Vite, Tailwind; English + Arabic (RTL) |
| Academic data | `data/` | Courses, rules, R18/R23 regulations |
| Evals | `evals/` | Offline golden cases |

**Docs: start at [`docs/README.md`](docs/README.md)**, one file per topic: status, decisions, architecture, API,
deployment, data and testing. CI (`.github/workflows/ci.yml`) runs migrations,
the backend suite and evals on real PostgreSQL, and the frontend build, on every PR.

### Run the whole product locally

```bash
cp .env.example .env    # set AUTH_MODE=demo, AUTH_SECRET, the three *_STORE_BACKEND=postgres
docker compose up -d postgres
cd backend && alembic upgrade head && python -m app.cli.seed_demo_students --apply
uvicorn app.main:app --reload                       # http://localhost:8000
cd ../frontend && npm install
VITE_USE_MOCK=false npm run dev                      # http://localhost:5173
```

The sign-in screen lists the fake demo accounts. For chat set `LLM_PROVIDER=gemini` and `GEMINI_API_KEY`
(synthetic students only).

## Backend only (Docker)

```bash
cp .env.example .env          # then set POSTGRES_PASSWORD (and DATABASE_URL to match)
docker compose up --build
```

On startup the backend container runs `alembic upgrade head` (which enables pgvector) and then starts the API.

| URL | Purpose |
|---|---|
| http://localhost:8000/health | Liveness (also at `/api/v1/health`) |
| http://localhost:8000/api/v1/ready | Readiness: PostgreSQL reachable + pgvector enabled |
| http://localhost:8000/docs | OpenAPI docs (disabled when `APP_ENV=production`) |

```bash
curl localhost:8000/api/v1/ready
# {"status":"ready","checks":{"database":"ok","pgvector":"ok"},"pgvector_version":"0.8.x"}
```

## Tests

```bash
docker compose exec -e REQUIRE_DB_TESTS=1 backend pytest -q
cd backend && pytest -q ../evals   # offline golden cases (no LLM calls)
```

This is the canonical full-suite command from the backend container. It collects Backend tests, Planning tests, and PostgreSQL/pgvector integration tests in the same `backend/` application-root context.
Tests marked `integration` (real PostgreSQL + pgvector) are **skipped** if the database is unreachable. Set `REQUIRE_DB_TESTS=1` to make that a failure instead (recommended in CI).

## Running without Docker

```bash
docker compose up -d postgres              # or use your own PostgreSQL with pgvector
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
pytest
```

`.env` is read from the repository root; real environment variables override it.
`DATABASE_URL` wins if set, otherwise the URL is built from `POSTGRES_*`.
Inside Compose, `POSTGRES_HOST` is forced to `postgres`.

## Migrations

```bash
cd backend
alembic upgrade head                                   # apply
alembic revision --autogenerate -m "describe change"   # new migration (after adding ORM models)
alembic upgrade head --sql                             # preview SQL without a database
```

The DB URL is never stored in `alembic.ini`; `alembic/env.py` reads it from `app.core.config`.
Revisions `0001` to `0007`: pgvector, RAG chunks, chat sessions, imported student records, review cases, advisor reply thread, direct questions and saved plan.

## Layout and boundaries

```text
API route  ->  Service  ->  Repository / RAG module / Planning module
```

```text
backend/app/
  main.py          app factory, lifespan, CORS, middleware, routers
  api/             router.py, deps.py (wiring), routes/ (auth, student, chat, cases, advisor, rag, health)
  core/            config.py (only place env vars are read), logging.py, middleware.py, exceptions.py
  db/              base.py (declarative base), session.py (engine + request-scoped session), models/
  schemas/         common.py (errors, health), rag.py (shared RAG contract + metadata)
  services/        auth, chat, student summary/plan, review cases, health, RAG
  repositories/    chat sessions, student records, review cases (memory or postgres)
  sis_import/      SIS paste parser (whitelisted fields, no raw text stored)
  rag/             retrieval over the bylaws (pgvector)
  planning/        deterministic Planning Engine (eligibility, audit, semester checks)
  llm/             Gemini / Ollama providers
  tools/           tools the advisor may call (eligibility, basket check, degree audit, ...)
  orchestration/   tool-calling advisor, grounded response composition
```

## Conventions

**Errors** - every error has one shape and never contains a stack trace:

```json
{"error": {"code": "DATABASE_UNAVAILABLE", "message": "Database connection is unavailable", "details": null}}
```

Examples: `VALIDATION_ERROR` (422), `UNAUTHORIZED` (401), `STUDENT_NOT_FOUND` (404),
`SIGN_IN_RATE_LIMITED` (429), `DATABASE_UNAVAILABLE` / `STUDENT_DATA_UNAVAILABLE` (503), `INTERNAL_SERVER_ERROR` (500).
A 404 means the thing does not exist; a 503 means a store is down and a retry may work.
Validation errors return only `loc`/`message`/`type` - never the submitted input.

**Logging** - one JSON object per line on stdout: `timestamp`, `level`, `module`, `message`, plus `request_path`
and `request_id` inside requests (also returned as the `X-Request-ID` header). Never log passwords, keys, secrets or
full student records.

**Config** - add new settings to `app/core/config.py` and `.env.example`; never call `os.getenv` elsewhere.
