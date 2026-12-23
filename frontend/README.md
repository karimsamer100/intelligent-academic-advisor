# Academic Advisor — frontend

React + TypeScript + Vite + Tailwind CSS. English and Arabic (full RTL).

## Run

```bash
cd frontend
cp .env.example .env        # optional: `npm run dev` uses mock data by default
npm install
npm run dev                 # http://localhost:5173
```

```bash
npm test                    # unit tests (Vitest)
npm run build               # type check + production build
npm run typecheck           # type check only
```

### Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000/api/v1` | Backend base URL, including `/api/v1`. |
| `VITE_USE_MOCK` | unset | `true`: built-in mock data, no backend needed. `false`: call the real backend. Unset: mock in `npm run dev`, real backend in `npm run build` (a production build never shows sample data unless asked). |
| `VITE_SHOW_DEMO_ACCOUNTS` | unset | `true`: a production build also lists the fake demo accounts on the sign-in page. For a demo server only. |

### Against the real backend

1. Start the backend as in `docs/backend-api-handoff.md` section 2 (`AUTH_MODE=demo`, `AUTH_SECRET`,
   the three `*_STORE_BACKEND=postgres`, migrations, then `python -m app.cli.seed_demo_students --apply`).
2. Set `VITE_USE_MOCK=false` in `frontend/.env` and restart `npm run dev`.

Everything then uses the real API: sign-in returns a bearer token (kept in `sessionStorage`, sent on
every request, dropped on sign-out and on a 401), SIS import, profile, course history, chat, review cases and the
advisor workspace. In `npm run dev` the sign-in screen lists the fake demo accounts
with their passwords; a production build does not, unless `VITE_SHOW_DEMO_ACCOUNTS=true`.

Degree progress per group, the academic-warning card and risk labels (from the bylaw rule and the
imported GPA) and the assigned advisor's name come from the backend in real mode. Their design samples
appear only in mock mode (`src/data/unavailable.ts`).

## Sample accounts (mock mode)

Any password works.

| ID | Account |
|---|---|
| `2025-10473` | Youssef Adel, student (has history and review cases) |
| `2026-11208` | Hana Mostafa, student signing in for the first time → Import |
| `2019-03381` | Omar Said, Regulation 2018 student (null numbers show “—”) |
| `ST-0217` | Dr. Nadia Fahmy, advisor |

In mock mode, put one of these in a chat message to see a state: `#fail` (failed turn),
`#busy`, `#limit`, `#503`, `#403`, `#timeout`.

## Screens

- **Sign in** `/sign-in` → student Overview, or first-time welcome `/welcome` → import `/import`, or advisor queue.
- **Student:** Overview + chat `/` and `/c/:sessionId` (conversations in the sidebar), Plan next term `/plan`
  (slot board, each course checked by the backend), Degree progress `/progress`, Record `/record`
  (with "Import again"), My cases `/cases`, Ask my advisor `/cases/new` (from any answer).
  Import is reached from welcome and the Record page, not the main menu.
- **Advisor:** queue `/advisor` (search, sort, tabs), students `/advisor/students`, student
  `/advisor/students/:id`, case view `/advisor/cases/:caseId` (reply thread, private note).
  Advisors see case summaries and the student's note, never a student's conversation.

## Code layout

```
src/api/          all backend calls (frozen layer)
  types.ts        backend contract types (match the FastAPI schemas)
  client.ts       fetch wrapper: base URL, 60 s chat timeout, bearer token, one error shape (ApiError)
  backend.ts      chat, history, summary, health
  extensions.ts   types for auth, profile, import, cases, plan, degree progress
  realExtensions.ts  the real calls for those
  mock/           mock backend + mock extensions (same types and error codes)
  index.ts        `api` and `ext`: real or mock, by VITE_USE_MOCK
src/data/         hooks the pages use (reads, mutations); mock-only design samples in unavailable.ts
src/i18n/         en.ts, ar.ts and the locale/RTL provider
src/lib/          formatting and answer helpers
src/components/   UI, chat, layouts
src/pages/        student, advisor, sign-in and import pages
src/__tests__/    unit tests, and page tests against a fake server (support/)
```

Pages import data only through `src/data`; they never know which mode is on.

## Rules kept from the backend handoff

- `answer` is shown exactly as returned; the governance lines after the last blank line are styled smaller, never hidden.
- The chat body is only `message` and optional `session_id`; `student_id` is never sent.
- One request at a time per conversation; send is disabled while waiting; 60 s timeout; waiting indicator (no streaming).
- Direction from `language` (`EGYPTIAN_ARABIC`/`ARABIC` → RTL, `ENGLISH` → LTR, `MIXED` → auto); history turns use `dir="auto"`.
- `turn_status: "failed"` shows the answer with **Try again**.
- Null numbers show “—”, never 0. The summary `notice` is always shown.
- Errors: 404 `CHAT_SESSION_NOT_FOUND` → new chat with the message kept; 409 `CHAT_SESSION_BUSY` / `CHAT_SESSION_TURN_LIMIT`;
  503 `CHAT_STORAGE_UNAVAILABLE`; 403 `CHAT_IDENTITY_UNAVAILABLE`; 422 `VALIDATION_ERROR`; plus timeout and network errors.

## Not built yet

- **This term's courses**: the SIS paste has no current term, so the screens leave that part out.
- **Conversation rename** (no endpoint).
- Push notifications: advisor replies show up on the next page load.
