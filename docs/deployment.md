# Deployment guide

How to run the advisor for real users (a faculty pilot), not just on a laptop.
For local development see `README.md` and `docs/backend-api-handoff.md`.

## 1. What runs

| Piece | What it is | Notes |
|---|---|---|
| PostgreSQL 16 + pgvector | All state: chat history, imported student records, review cases, RAG index | Image `pgvector/pgvector:pg16`. Back it up. |
| Backend | FastAPI (`backend/`), one process | Runs migrations, then `uvicorn`. |
| Frontend | Static files from `npm run build` (`frontend/dist`) | Any static host or the same reverse proxy. |
| LLM | Gemini API (`LLM_PROVIDER=gemini`) or a local Ollama | Only the chat uses it. Eligibility, audit and plan checks never do. |
| Reverse proxy | Nginx, Caddy or a platform load balancer | TLS, body size limit, forwards the client address. |

## 2. Backend settings (production)

Set these as real environment variables or a secret store, never in git.

```
APP_ENV=production                  # turns off /docs and /openapi.json
AUTH_MODE=demo                      # sign-in with accounts from DEMO_ACCOUNTS_PATH
AUTH_SECRET=<random, >= 32 chars>   # python -c "import secrets; print(secrets.token_urlsafe(48))"
DEMO_ACCOUNTS_PATH=/secure/path/accounts.json
DATABASE_URL=postgresql+psycopg://<user>:<password>@<host>:5432/<db>
CHAT_SESSION_STORE_BACKEND=postgres
STUDENT_RECORD_STORE_BACKEND=postgres
REVIEW_CASE_STORE_BACKEND=postgres
CORS_ALLOWED_ORIGINS=https://<frontend host>
LLM_PROVIDER=gemini
GEMINI_API_KEY=<key>
ADVISOR_RESPONSE_MODE=composed
LOG_LEVEL=INFO
```

With `APP_ENV=production` the backend refuses to start with a memory store, with an accounts file it cannot
read, or with any account from the repository's demo file.

Leave `DEV_STUDENT_ID` empty: outside development it is ignored and chat answers 403.

Optional, defaults shown:

```
CHAT_HISTORY_RETENTION_DAYS=180     # chat history kept after the last message
SIGN_IN_MAX_FAILURES=5              # failed sign-ins per account...
SIGN_IN_MAX_FAILURES_PER_ADDRESS=50 # ...and per client address (shared campus networks)...
SIGN_IN_WINDOW_SECONDS=900          # ...inside this window, then 429 with Retry-After
```

Every setting is listed in `.env.example`.

### Accounts

`AUTH_MODE=demo` reads accounts (role, id, display name, scrypt password hash) from
`DEMO_ACCOUNTS_PATH`. The repository's `data/students/demo_accounts.json` holds fake accounts with
published passwords: never deploy it. Make a new file with real hashes, keep it outside the repository,
and give each student and advisor their own password. Same shape as the demo file; make a hash with:

```
cd backend
python -c "import getpass; from app.core.security import hash_password; print(hash_password(getpass.getpass()))"
```

University SSO is not built; it would replace
`AuthService.sign_in` and keep the same Bearer token flow.

## 3. Start order

```
cd backend
alembic upgrade head                # 0001 to 0007; safe to run on every deploy
uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=<proxy ip>
```

- Run **one** backend worker. The failed-sign-in counter, the list of signed-out tokens and the chat `request_id` memory live
  in the process (saved data is safe across processes: Postgres row locks guard it). To scale out, move those three to a
  shared store first.
- `--proxy-headers` with the proxy's address lets the backend see the real client address for
  sign-in throttling. Without it every request looks like the proxy.
- Do not use `--reload` or the Compose `command` from `docker-compose.yml` in production.
- `backend/Dockerfile` already runs as a non-root user.

## 4. Health checks

| Endpoint | Use |
|---|---|
| `GET /health` | Liveness: the process answers. |
| `GET /api/v1/ready` | Readiness: PostgreSQL reachable and pgvector enabled. Route traffic only when this is 200. |

## 5. Reverse proxy

- Serve everything over HTTPS. Bearer tokens must never travel over plain HTTP.
- Limit request bodies to about 200 KB (the SIS paste limit is 100 KB of text).
- Forward `X-Forwarded-For` / `X-Forwarded-Proto` to the backend.
- Serve the frontend's `index.html` for unknown paths (client-side routes like `/plan`).

## 6. Frontend build

```
cd frontend
VITE_USE_MOCK=false VITE_API_BASE_URL=https://<api host>/api/v1 npm run build
```

Upload `frontend/dist/`. The values are baked in at build time; rebuild to change them.
The build hides the fake demo accounts on the sign-in page; `VITE_SHOW_DEMO_ACCOUNTS=true` shows them, for a demo server only.

## 7. Data and privacy

- Students paste their SIS "My Profile" page. The parser keeps whitelisted academic fields only and
  never stores the raw text.
- With Gemini, chat questions and the student's academic summary leave the server. Get the faculty's
  approval for that, or run a local model with `LLM_PROVIDER=ollama`.
- Logs are JSON lines on stdout without passwords, tokens or full student records. Keep them private anyway.
- Back up PostgreSQL daily; it holds student records and advisor notes. Keep the dumps private and encrypted:
  `pg_dump -Fc "$PG_URL" > advisor.dump`. To restore into an empty database: `pg_restore --no-owner -d "$PG_URL" advisor.dump`,
  then `alembic upgrade head` and check `/api/v1/ready`. Try one restore before opening to students.
- Chat history is deleted `CHAT_HISTORY_RETENTION_DAYS` after the last message. Imported records and review cases are kept until
  someone deletes them; agree with the faculty on how long.

## 8. Before opening to students

- [ ] Academic data fixed (missing courses, open conflicts) so imports are `COMPLETE`.
- [ ] Real accounts file with unique passwords; fake demo accounts removed.
- [ ] `APP_ENV=production`, new `AUTH_SECRET`, HTTPS, CORS set to the real frontend origin.
- [ ] `alembic upgrade head` ran; `/api/v1/ready` is 200.
- [ ] One end-to-end pass: sign in, import, chat, ask advisor to review, advisor replies, plan check.
