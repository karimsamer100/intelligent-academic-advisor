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

1. Start the backend as described in `FRONTEND_API_HANDOFF.md` (`APP_ENV=development`, `DEV_STUDENT_ID=…`, `CORS_ALLOWED_ORIGINS` including `http://localhost:5173`).
2. Set `VITE_USE_MOCK=false` in `frontend/.env` and restart `npm run dev`.

Chat, conversation history and the student summary then use the real API. Sign-in, GPA,
course history, import and advisor cases are still mock data (see the TODO list below).

## Sample accounts (sign-in is mock in both modes)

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

Served by mock data today, in both modes (`src/api/extensions.ts`, `src/api/mock/extensions.ts`):

1. **Sign-in and roles** — `signIn`, `signOut`, current account (the backend binds `DEV_STUDENT_ID`).
2. **Student profile fields** — display name, university ID, level, GPA, academic standing, credits in progress.
3. **Field training progress.**
4. **Course history with grades** per term.
5. **Import record** — preview and save of a pasted transcript.
6. **Advisor review cases** — create from a flagged answer, list mine, status (Sent / In review / Reviewed), advisor reply.
7. **Advisor workspace** — case list and detail, mark reviewed, reply, private note, assigned students.
8. **Assigned advisor name** shown when sending a case (hard-coded in `components/cases.tsx`).
9. **Conversation rename** (in the product contract; no endpoint yet, so not shown).
