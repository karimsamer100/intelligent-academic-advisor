# Project Status

**Last updated:** 2026-12-23. **Branch that matters:** `main`; all work reaches it through pull requests with CI.

## Done

| Part | State |
|---|---|
| Backend, database, migrations `0001` to `0007` | Done |
| Planning Engine | Done (eligibility, audit, semester checks; more exists than the app exposes, see below) |
| Document search (RAG) | Done, 11 official sources |
| Chat | Done, English and Arabic, Gemini or local Ollama, history kept 180 days |
| Sign-in, roles, SIS import | Done with demo accounts |
| Next-term plan board, saved plan | Done |
| Degree progress, academic warning, current courses | Done, one shared calculation |
| Advisor workspace | Done: case queue, reply thread, private notes, direct questions, student record |
| Frontend | Done, English and Arabic (RTL), wired to the real API |
| CI | Done: migrations, backend tests and evals on PostgreSQL, frontend tests and build |
| Academic data | All 20 conflicts resolved; credit-load, warning and training rules approved for planning |

## Left

1. **Final end-to-end test** with a live Gemini chat: sign in, import, chat, ask the advisor, reply, plan check.
   The checklist is in [`deployment.md`](../deployment.md), section 8.
2. **Evaluation report and defense material.**

## Known limits

- **Results are never authoritative.** The app says so and points to the advisor.
- **Data gaps that stay "needs review":** entry conditions of a few foundation courses (R23 ASU041/PHM011, R18 placement
  tests), and prerequisites of ASUx24 and MDP114. Details: `data/academic/review/KNOWN_ISSUES.md`.
- **Not modeled:** which courses are offered next term, timetables, seats.
- **Gemini is for synthetic students only.** The chat refuses others with `403 CHAT_NOT_AVAILABLE`; real students need a
  local model or the faculty's approval.
- **Run one API worker:** sign-in throttling and repeat-request protection live in the process.
- **Sign-in is demo accounts**, no university SSO. A token stays valid for up to 8 hours after sign-out.
- **No push notifications:** advisor replies appear on the next load.
- **In the engine but not in the app:** candidate ranking, multi-term plans and what-if.

## Timeline

| When (2026) | Milestone |
|---|---|
| September | Academic data package, backend foundation, Planning Engine, RAG, local LLM layer |
| October | Tool-calling advisor, grounded answers, reliability work, evaluation harness |
| November | Explicit prerequisite coverage and reproducible data pipeline |
| Early December | Semester basket tool, natural wording, chat storage, Gemini provider, API for the frontend |
| 12 to 14 December | React frontend, redesign, CI, plan board, security, deployment guide |
| 19 to 22 December | Test-round fixes, final CAIE study plan, audit fixes (batches A to D) |

Update this file when a phase ends, a limit is removed or the next step changes. Details belong in the pull request.
