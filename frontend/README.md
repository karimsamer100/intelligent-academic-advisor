# Academic Advisor — frontend

React + TypeScript + Vite + Tailwind CSS. English and Arabic (full RTL).

## Run

```bash
cd frontend
cp .env.example .env        # optional: mock mode is the default
npm install
npm run dev                 # http://localhost:5173
```

```bash
npm run build               # type check + production build
npm run typecheck           # type check only
```

### Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000/api/v1` | Backend base URL, including `/api/v1`. |
| `VITE_USE_MOCK` | `true` | `true`: built-in mock data, no backend needed. `false`: call the real backend. |

### Against the real backend

1. Start the backend as in `docs/backend-api-handoff.md` section 2 (`AUTH_MODE=demo`, `AUTH_SECRET`,
   the three `*_STORE_BACKEND=postgres`, migrations, then `python -m app.cli.seed_demo_students --apply`).
2. Set `VITE_USE_MOCK=false` in `frontend/.env` and restart `npm run dev`.

Everything then uses the real API: sign-in returns a bearer token (kept in `sessionStorage`, sent on
every request, dropped on any 401), SIS import, profile, course history, chat, review cases and the
advisor workspace. The sign-in screen lists the fake demo accounts with their passwords.

Screens whose data the backend does not have yet (Plan next term, per-group degree progress, risk
labels, this term's courses, the assigned advisor's name) show their "not available yet" state in real
mode; their design samples appear only in mock mode (`src/data/unavailable.ts`).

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

- **Sign in** `/sign-in` → student home, first-time welcome `/welcome` → import `/import`, or advisor home.
- **Student:** home + chat `/` and `/c/:sessionId` (conversation list in the sidebar),
  degree progress `/progress`, academic history `/history`, profile with review requests `/profile`.
  “Ask my advisor to review” appears on answers marked *Needs advisor review*.
- **Advisor:** home `/advisor`, students `/advisor/students`, student `/advisor/students/:id`,
  cases `/advisor/cases`, case view `/advisor/cases/:caseId`. Advisors see case summaries only,
  never a student's conversation.

## Code layout

```
src/api/          all backend calls
  types.ts        backend contract types (match the FastAPI schemas)
  client.ts       fetch wrapper: base URL, 60 s chat timeout, one error shape (ApiError)
  backend.ts      the six real endpoints
  extensions.ts   types for data the backend doesn't have yet — TODO(backend)
  mock/           mock backend + mock extensions (same types and error codes)
  index.ts        `api` (real or mock, by VITE_USE_MOCK) and `ext` (always mock for now)
src/i18n/         en.ts, ar.ts and the locale/RTL provider
src/components/   UI, chat, case summary, layouts
src/pages/        student, advisor, sign-in and import pages
```

Components import only from `src/api`; they never know which mode is on.

## Rules kept from the backend handoff

- `answer` is shown exactly as returned; the governance lines after the last blank line are styled smaller, never hidden.
- The chat body is only `message` and optional `session_id`; `student_id` is never sent.
- One request at a time per conversation; send is disabled while waiting; 60 s timeout; waiting indicator (no streaming).
- Direction from `language` (`EGYPTIAN_ARABIC`/`ARABIC` → RTL, `ENGLISH` → LTR, `MIXED` → auto); history turns use `dir="auto"`.
- `turn_status: "failed"` shows the answer with **Try again**.
- Null numbers show “—”, never 0. The summary `notice` is always shown.
- Errors: 404 `CHAT_SESSION_NOT_FOUND` → new chat with the message kept; 409 `CHAT_SESSION_BUSY` / `CHAT_SESSION_TURN_LIMIT`;
  503 `CHAT_STORAGE_UNAVAILABLE`; 403 `CHAT_IDENTITY_UNAVAILABLE`; 422 `VALIDATION_ERROR`; plus timeout and network errors.

## TODO(backend)

Not in the backend yet; mock-only in mock mode, "not available" in real mode (`src/data/unavailable.ts`):

1. **Plan next term**: per-course eligibility and a plan check from the Planning Engine.
2. **Degree progress by requirement group.**
3. **Risk / standing label** with its reason (the SIS paste has no standing).
4. **This term's courses** (manual entry).
5. **Assigned advisor name** before any reply exists.
6. **Conversation rename** (no endpoint yet, so not shown).
