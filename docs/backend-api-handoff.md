# Backend API handoff for frontend integration

Audience: the teammate wiring the frontend (branch `feat/frontend`, PR #2) to this backend.
All data in this document is synthetic. Every path is under `/api/v1`.

## 1. What exists

Branch `feat/backend-frontend-api`, four commits on top of `main` (`91dabf7`):

| Commit | What it adds |
|---|---|
| `f870962` feat(api): demo sign-in and roles | `/auth/*`, HS256 Bearer tokens, student/advisor roles |
| `d72085d` feat(api): SIS paste import, student profile and course history | `/student/record/*`, `/student/profile`, `/student/course-history`, migration 0004, seed CLI |
| `c78ba93` feat(api): advisor review cases and workspace | `/cases*`, `/advisor/*`, migration 0005 |
| `158ea89` feat(api): SIS import v2 with grades and attempts | letter grades, earlier (failed) attempts, preview `severity` |

Tests on that head: 1805 passed, 1 failed (pre-existing, see section 6), 39 xfailed. Evals: 338 passed.
No new endpoint calls an LLM. Identity always comes from the token, never from the body or query.

## 2. Run locally

`.env` (copy `.env.example`; keep `DATABASE_URL` as in the example):

```
AUTH_MODE=demo                      # off (default) = old DEV_STUDENT_ID behavior, /auth/* -> 404
AUTH_SECRET=<random, >= 32 chars>   # app refuses to start in demo mode without it
DEMO_ACCOUNTS_PATH=../data/students/demo_accounts.json
CHAT_SESSION_STORE_BACKEND=postgres
STUDENT_RECORD_STORE_BACKEND=postgres
REVIEW_CASE_STORE_BACKEND=postgres
```

Generate a secret: `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
The `memory` stores lose all data on restart. Use `postgres` for anything you want to click through.

```
docker compose up -d postgres
cd backend
alembic upgrade head                                   # applies 0001 to 0006
python -m app.cli.seed_demo_students --dry-run         # shows what it would import
python -m app.cli.seed_demo_students --apply           # needs STUDENT_RECORD_STORE_BACKEND=postgres
uvicorn app.main:app --reload
```

Open `http://localhost:8000/docs` for the live OpenAPI schema. CORS allows the `Authorization` header for the Vite origin.

## 3. Demo accounts (fake)

| Role | account_id | Maps to / assigned | Password | Seeded data |
|---|---|---|---|---|
| student | 99P0001 | DEMO-STUDENT-001 | `Demo-Student-1!` | SIS sample (comes out PARTIAL, see 6) |
| student | 99P0002 | DEMO-STUDENT-002 | `Demo-Student-2!` | near graduation, GPA 3.05, COMPLETE |
| student | 99P0003 | DEMO-STUDENT-003 | `Demo-Student-3!` | GPA 1.85, COMPLETE |
| student | 99P0004 | DEMO-STUDENT-004 | `Demo-Student-4!` | empty: first sign-in / import flow |
| advisor | ST-0217 | students 001, 002 | `Demo-Advisor-1!` | |
| advisor | ST-0342 | students 003, 004 | `Demo-Advisor-2!` | |

The seed pastes are in `data/students/demo_sis/<account_id>.txt`. The parser fixtures are `backend/tests/fixtures/sis_export_sample.txt` (v1, no grades) and `sis_export_sample_v2.txt` (with grade sub-tables). All of them are fake.
In demo mode the pasted `Code` must equal the signed-in `account_id`. So, to test the paste flow as 99P0004, edit the `Code` lines of a fake sample to `99P0004` first.

## 4. Endpoints

Common errors: `401 UNAUTHORIZED` (no, bad or expired token), `403 FORBIDDEN` (wrong role), `404` (not found **or** not yours: same body), `422` (validation). Error body: `{"error":{"code","message","details"}}`.

### Auth (any role)
| Method | Path | Request | Response |
|---|---|---|---|
| POST | `/auth/sign-in` | `{role, account_id, password}` | `{token, account: AuthAccount}`. One generic 401 for any bad credential |
| GET | `/auth/me` | | `AuthAccount` (`role, account_id, display_name, first_name, first_sign_in`) |
| POST | `/auth/sign-out` | | 204 (stateless: the client drops the token) |

The token is HS256 and expires after 8h. `first_sign_in` stays true until the student confirms an import.
Existing `/chat`, `/chat/sessions*` and `/student/summary` use the token identity in demo mode (student role).

### Student: SIS import, profile, history (role=student)
| Method | Path | Request | Response / errors |
|---|---|---|---|
| POST | `/student/record/preview` | `{text}` | `ImportPreview`. Nothing saved. 413 `PAYLOAD_TOO_LARGE` (>100 KB), 422 `SIS_PASTE_INVALID`, `SIS_PROGRAM_UNSUPPORTED`, `SIS_IDENTITY_MISMATCH` |
| POST | `/student/record/confirm` | `{text}` (server re-parses) | 204. Same errors. A re-import supersedes the old record and never deletes it |
| GET | `/student/profile` | | `StudentProfileExtras`. 404 if no import |
| GET | `/student/course-history` | | `CourseHistoryTerm[]`, newest first. 404 if no import |

### Plan board (role=student, no LLM)

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/student/plan/options` | | `{regulation, program, max_courses, authoritative: false, notice, courses: PlanCourse[]}`. Every program course the student has not passed, with its deterministic eligibility `status` (`ELIGIBLE`, `NOT_ELIGIBLE`, `HUMAN_REVIEW_REQUIRED`, ...) and `missing` prerequisite codes. Eligible first |
| POST | `/student/plan/check` | `{course_codes}` (1..8) | `{status, authoritative: false, requires_human_review, load, courses, reasons, notice}` from the semester-basket validator. 422 `PLAN_COURSES_INVALID` for unknown, repeated or malformed codes. Never a registration approval (offering and timetable are not modeled) |

### Degree progress and advisor (role=student, no LLM)

| Method | Path | Body | Returns |
|---|---|---|---|
| GET | `/student/degree-progress` | | `{regulation, program, groups, history_coverage, authoritative: false, requires_human_review}`. Groups from the confirmed import + program catalog: `required` (non-elective program courses, in credit hours, every course listed), `technical_electives` (passed courses from the technical-elective pool, counted in courses against the pool's required count; `requires_review` while the pool is not approved), `other` (passed courses outside the catalog, e.g. ASU requirements; no target). 404 without an import |
| GET | `/student/advisor` | | `{display_name}` of the advisor whose `assigned_student_ids` holds the student. 404 `ADVISOR_NOT_ASSIGNED`; 404 `AUTH_DISABLED` when `AUTH_MODE=off` |

### Review cases: student side (role=student)
| Method | Path | Request | Response / errors |
|---|---|---|---|
| POST | `/cases` | `{session_id, turn_index, student_note?}` (note ≤1000) | 201 `ReviewCase`. 404 if the session or turn is not yours or has expired, 409 `REVIEW_CASE_ALREADY_EXISTS`, 409 `NO_ADVISOR_ASSIGNED` when no advisor is assigned to the student (no case is stored), 422 on any extra field |
| GET | `/cases/mine` | | `ReviewCase[]`, newest first, never `private_note` |

### Advisor workspace (role=advisor, demo mode only; `AUTH_MODE=off` -> 404 `AUTH_DISABLED`)
| Method | Path | Request | Response |
|---|---|---|---|
| GET | `/advisor/cases` | | `AdvisorCaseDetail[]` |
| GET | `/advisor/cases/{id}` | | `AdvisorCaseDetail`. The first open moves SENT -> IN_REVIEW |
| POST | `/advisor/cases/{id}/reviewed` | `{reviewed: bool}` | `AdvisorCaseDetail` (true -> REVIEWED, false -> IN_REVIEW) |
| POST | `/advisor/cases/{id}/reply` | `{text}` (1..4000) | `AdvisorCaseDetail`. A later reply replaces the earlier one |
| PUT | `/advisor/cases/{id}/note` | `{note}` (≤4000, empty clears) | 204 |
| GET | `/advisor/students` | | `AdvisorStudentItem[]` (assigned only, with `open_cases`) |
| GET | `/advisor/students/{student_id}` | | `{student: AdvisorStudentItem, cases: AdvisorCaseDetail[]}` |

Unassigned students and cases return the same 404 as missing ones. No route returns the full chat.

## 5. Contract changes vs `frontend/src/api/extensions.ts` (on `feat/frontend`)

1. Send `Authorization: Bearer <token>` on **every** call. Handle 401 (sign in again) and 403 (wrong role). Demo ids look like `99P0001`, not `2025-10473`.
2. Import confirm sends `{ text }` again, not the preview rows. It returns 204.
3. `ImportPreview` adds `profile` (`name, name_ar, university_id, plan{bylaw, program, regulation, program_code}, level, cumulative_gpa, cumulative_gpa_hours, training_weeks_approved`), `terms[]` (`term, study_year, level, term_gpa, term_hours, cumulative_gpa, passed_hours`) and `history_coverage` (`COMPLETE | PARTIAL`). Rows add `grade`, `attempts_count` and `severity` (`info | warning | error | null`).
4. `ImportIssue` values: `UNKNOWN_CODE`, `DUPLICATE`, `BYLAW_MISMATCH`, `MALFORMED_ROW`, `ORPHAN_ATTEMPT`, `UNKNOWN_GRADE`, `MISSING_GRADE` (info only, not counted in `issues_count`; the row is still imported).
5. Course grades: `grade` is a letter (`A … F`), `P`, or `null` (no grade sub-table pasted). `status` is `PASSED | FAILED`. History courses add `attempts[]` (`{term, grade, status}`, earlier attempts). `name_ar` is `""` (the SIS has none, so fall back to `name_en`). `term_id` looks like `fall-2024`. Term GPA comes from the SIS and is never recomputed.
6. `academic_standing` is computed from the bylaw's `ACADEMIC_WARNING` rule (R23-035: cumulative GPA under 2.00 after a main term) and the latest Fall/Spring cumulative GPA: `WARNING`, `GOOD`, or `null` when the rule or the GPA is unknown. `standing_reason` carries `{rule_id, cumulative_gpa, threshold, term}` on the profile and the advisor's student snapshot. `PROBATION` is never produced. `credits_in_progress` is always `null` (the SIS paste has no current term).
7. `CreateReviewCaseRequest = { session_id, turn_index, student_note }`. The server builds the case from the stored chat turn, so take `session_id` and `turn_index` from the chat response. 409 if that answer was already flagged.
8. `ReviewCase.review_reasons` are the uncertainty lines of the flagged answer's verdicts, copied verbatim (sentences in the answer's language), so the UI shows them as they come.
9. The advisor list, reviewed and reply endpoints return `AdvisorCaseDetail` (a superset of `ReviewCase`, adds `private_note`).
10. Advisor student detail is `{ student, cases }`.
11. New 422 `SIS_IDENTITY_MISMATCH`: the pasted page belongs to another student.

## 6. Known limits

- `POST /rag/search` (raw document search with caller-chosen scope) is a staff tool: with `AUTH_MODE=demo` only advisors may call it (401 without a token, 403 for students); with `AUTH_MODE=off` it is open only when `APP_ENV` is development/test. Students search documents through chat, scoped by their own record.

- `ASUx11`, `ASUx12` and `ASUx48` are not in the academic course data yet. A paste containing them gets `UNKNOWN_CODE` and the import is `PARTIAL`. The planning engine then treats pass status as unknown (summary shows no passed courses, `requires_human_review: true`). This is being fixed in the academic data task. 99P0002/99P0003 are COMPLETE and work end to end.
- Migrations 0001 to 0006 run up, down and up on real PostgreSQL + pgvector in CI (`.github/workflows/ci.yml`), with the full backend suite and evals.
- No push notification when an advisor replies: poll `GET /cases/mine`.
- Sign-out is stateless: a token stays valid until its 8h expiry. Failed sign-ins are throttled per account and per client address (`SIGN_IN_MAX_FAILURES`, `SIGN_IN_MAX_FAILURES_PER_ADDRESS`, `SIGN_IN_WINDOW_SECONDS`, 429 `SIGN_IN_RATE_LIMITED`); the counter is in-process, so run one API worker.
- With `CHAT_SESSION_STORE_BACKEND=postgres`, chat history is kept `CHAT_HISTORY_RETENTION_DAYS` (default 180) after the last message. The memory store still expires after 30 idle minutes.
- Advisor replies form a thread (`advisor_replies`, oldest first, max 20); `advisor_reply` is the latest one.
- The 100 KB paste limit is checked on the `text` field after the body is read. Put a proxy body limit in front for real deployments.

## 7. Integration checklist (done on `feat/frontend-integration`, 2026-12-14)

- [x] Set up `.env` as in section 2, run migrations and the seed, open `/docs`.
- [x] Sign in through `/auth/sign-in`, store the token, attach it to every request, and handle 401/403.
- [x] Route by `account.role`. Use `first_sign_in` to send a new student to the import screen.
- [x] Import screen: paste -> `preview` -> `confirm` with the same `{text}`. (The preview screen shows terms and course counts; `profile`, per-term GPA and row `severity` are typed but not displayed yet.)
- [x] Profile and course history pages read `/student/profile` and `/student/course-history` (grades, attempts, FAILED status).
- [x] Chat: keep `session_id` and `turn_index` from each answer, and wire "flag for review" to `POST /cases`. Show `/cases/mine` with the advisor reply.
- [x] Advisor workspace: `/advisor/cases`, case detail, reply, mark reviewed, private note, students list and detail.
- [x] Apply the section 5 contract changes (the types stay in `extensions.ts`, served by `realExtensions.ts` or the mock).
- [x] Happy path end to end on real Postgres: 99P0004 import, flag a stored answer, ST-0342 replies, adds a private note and marks reviewed, the student sees the reply and not the note.
- [ ] The same path starting from a live Gemini chat answer (needs an LLM; run on a laptop with `GEMINI_API_KEY`, synthetic students only).

## Added 2026-12-22 (Batch B)

- `GET /student/current-courses` and `PUT /student/current-courses` `{ "course_codes": ["CSE142"] }`: what the student
  says they are taking now (the SIS paste has no such list). `422 CURRENT_COURSES_INVALID` for an unknown, repeated or
  already passed course; `404` without an import. A re-import keeps the list, minus the courses now passed.
- `/student/plan/*` courses have `if_passed` (with status `CONDITIONAL`) and `reasons`.
- `/student/degree-progress` has a `university_electives` group and course status `in_progress`. It and
  `/student/summary` use the same calculation (`app/planning/audit/degree_groups.py`).
- `/student/record/preview` has `credits_check` and `rows[].blocks_answers`; `/student/profile` has `credits_check`.
- `academic_standing` and the required training weeks appear only when their bylaw rule is `APPROVED` in the data.

## Added 2026-12-22 (Batches C, D and ideas)

Run `alembic upgrade head` (migration `0007`).

- `POST /chat` accepts `request_id` (UUID). The same id again returns the first answer (in-process memory, one API
  worker); a failed turn is tried again. `ADVISOR_TURN_TIMEOUT_SECONDS` defaults to 50, under the 60 s web timeout.
- `GET /chat/sessions/{id}` turns have `verdicts`, `language`, `grounding_status` and `receipt`
  `{answered_at, record_date, data_version}`. Turns stored earlier have no verdicts.
- `GET /sources/text?rule_id=|chunk_id=&source_id=&page=`: stored text of a citation; `text` is null when not stored.
- With `LLM_PROVIDER=gemini`, `/chat` answers `403 CHAT_NOT_AVAILABLE` unless the student is synthetic (imported
  university code starts with `99P`, or no import and a `DEV-`/`DEMO-` id).
- Withdrawal, dismissal, failing, graduation, attendance, fees and similar questions show the quoted official text,
  never the generated summary (`rag_summary.fallback_reason = IMPORTANT_TOPIC_QUOTED`).
- `POST /cases/question` `{question, include_plan}`: straight to the advisor. `409` codes: `NO_ADVISOR_ASSIGNED`,
  `OPEN_QUESTION_LIMIT` (5 waiting), `PLAN_NOT_SAVED`. Cases have `kind`, `receipt` and `plan`.
- `GET`/`PUT /student/plan` `{course_codes}`: the saved draft plan.
- `GET /advisor/students/{id}` has `courses` (terms, grades, current courses), null before an import.
- `/student/plan/options` courses have `opens` (later courses that need this one); verdicts have `courses_to_pass`.
