# Project Log

Append-only milestone log for the Local Intelligent Academic Advisor.

Do not use this as the current-state file.
For current state, read `docs/project/PROJECT_STATUS.md`.

---

## 2026-10-07 — Local LLM phase validated

- Validated `qwen3.5:4b-q4_K_M` as a working development candidate through remote Ollama.
- Kept `qwen3.5:9b-q4_K_M` as the stronger original target; no permanent replacement decision yet.
- Live evaluation passed:
  - tool selection 13/13
  - valid tool arguments 13/13
  - structured JSON 2/2
  - semantic matches 2/2
- Validated English, Arabic, mixed Arabic/English, clarification behavior, trusted-context boundaries, context probes and thinking probes.
- Locked runtime behavior:
  - normal generation → default thinking
  - structured generation → `think=false`
  - default `LLM_NUM_CTX=8192`
- Confirmed that final tool execution → grounded answer flow is still the next phase.
- Reported full backend regression: 650 passed.
- Latest repository checkpoint after RAG test isolation:
  - `ee8c1c6fe3c96b39b81df917c68c7cbbdcc82105`
  - `test(rag): isolate pgvector scope regression`

## 2026-10-07 — Pre-orchestration hardening completed

Commit:

```text
e3a358bedf286fc6227cd7bba84ac27b44e591b2
fix: harden planning and RAG tool boundaries
```

Completed:

- RAG general-document scope semantics
- per-course corequisite coverage
- LLM-facing course-code normalization
- compact Planning tool projections
- explicit Ollama context configuration
- safe unexpected tool failures
- removal of LLM-controlled RAG language filtering
- regression coverage for the fixes

Known unresolved item kept separate:

- Regulation 2018 `R18-016` is an academic-data/sign-off issue, not a code bug.

## 2026-10-04 — FastAPI LLM lifecycle wired

Commit:

```text
e7ec4935a71767ab82ace94f53c18b3495a089cf
feat(llm): wire application LLM lifecycle
```

- FastAPI application owns one shared HTTP client.
- OllamaProvider reuses the application client.
- Client is closed cleanly on shutdown.

## 2026-10-04 — Live Ollama evaluation stabilized

Commit:

```text
9555c7a2ee13e1aa75e43df275e3b1f28fc2dff5
fix(llm): stabilize live Ollama evaluation
```

- Real model evaluation path hardened.
- Runtime/context/thinking behavior validated.

## 2026-09-28 — Live LLM evaluation harness added

Commit:

```text
9a957bff30ff424c6f592a6e8de676a14555f71b
test(llm): add live Ollama evaluation harness
```

- Added explicit non-CI live-model evaluation.
- Covered language, tool selection, structured output and runtime probes.

## 2026-09-28 — Tool composition corrected

Commit:

```text
fd6695820a4e3960ef5ac3a43855367690787ccc
refactor(tools): inject application dependencies
```

- Tool factory stopped constructing Planning/RAG internals.
- Existing application dependencies are injected.

## 2026-09-28 — Initial academic tools integrated

- `check_course_eligibility`
- `degree_audit`
- `search_official_documents`
- trusted student context boundary
- tool registry
- provider-neutral tool definitions/calls

## Earlier completed foundations

The project already completed and integrated:

- Academic Data Foundation
- Backend Foundation
- Planning Engine
- RAG Pipeline
- PostgreSQL + pgvector integration
- deterministic planning semantics and provenance
- RAG citation-ready retrieval

## 2026-10-09 — Orchestration Checkpoint 1 implemented offline

- Added the typed `AdvisorRequest` / `AdvisorResponse` application contract.
- Added a stateless `AdvisorOrchestrator` using the existing `LLMService` and
  `ToolRegistry` with zero-or-one tool execution per user turn.
- Preserved provider-neutral assistant tool-call and tool-result messages,
  trusted student context, compact tool payloads, and review/indeterminate flags.
- Added the versioned advisor system prompt and deterministic fake-provider
  coverage for no-tool, eligibility, degree-audit, official-document search,
  validation, unknown-tool, provider-failure, data-unavailable, repeated-call,
  and human-review cases.
- Verification: orchestration 11 passed; LLM/tool regression 110 passed;
  full local backend 650 passed and 10 skipped, with one pre-existing Windows
  path assertion failure in `tests/test_config.py`; compileall passed.
- The remote Ollama server was unavailable. No live orchestration evaluation or
  completion claim was made. No commit was created; this remains an uncommitted
  review checkpoint.

## 2026-10-09 — Orchestration Checkpoint 2 composition verified offline

- Added explicit application composition for the existing LLMService,
  PlanningService, Academic Data adapter, StudentRepository, request-scoped
  RAGService, ToolRegistry, and AdvisorOrchestrator.
- Reused app-owned static Planning/academic dependencies and preserved the
  existing request-scoped RAG database-session lifecycle.
- Exercised the real eligibility, degree-audit, and PostgreSQL-backed RAG tools
  with deterministic fake LLM provider responses.
- Verification: composition + orchestration 18 passed; LLM/tool regression
  110 passed; combined focused run 128 passed; Docker DB-required backend 668
  passed; compileall and Ruff passed.
- Normalized Academic Data remains explicitly non-authoritative, and
  incomplete/human-review outcomes remain in the application contract.
- Ollama was not contacted. Live final-answer evaluation remains pending.

## 2026-10-09 — Orchestration Checkpoint 2 committed and evaluation prepared

- Commit: `af7cfec990decc7400ae1395281a2ec8f41ca2af`.
- Pushed to `origin/feat/orchestration-grounded-advisor`.
- Verified composition + orchestration: 18 passed; LLM/tool regression: 110
  passed; combined focused run: 128 passed; Docker DB-required backend: 668
  passed; compileall and Ruff passed.
- Added a separate non-CI orchestration evaluation runner and deterministic
  evaluator tests; live Ollama was not contacted.
- Live grounded-response evaluation remains pending.

## 2026-10-09 — Orchestration evaluation harness committed

- Commit: `0fa4c5ec02ec4b180780241e5560b386c925ede3`.
- Pushed to `origin/feat/orchestration-grounded-advisor`.
- Verified evaluator tests: 12 passed; focused orchestration/LLM/tools: 128
  passed; Docker DB-required backend: 668 passed; compileall and Ruff passed.
- The harness remains non-CI and does not claim live Ollama evaluation.
- Live grounded-response evaluation remains pending.

## 2026-10-09 — Evaluation narrative grading hardened

- Follow-up commit: `493d384c587419b9ccd79cfce486e350883fb2ec`.
- Eligibility, degree-audit, and official-document narratives that cannot be
  verified structurally now require manual review; deterministic contradictions
  remain hard failures.
- Final offline verification: evaluator tests 13 passed; focused
  orchestration/LLM/tools 128 passed; Docker DB-required backend 668 passed;
  compileall and Ruff passed.
- Live grounded-response evaluation remains pending.

## 2026-10-09 — Orchestration evaluator hardening completed

- Citation and language grading fix: `c82f0f04d33d4519ced0cf953f932f4ef94536ee`.
- Evaluation report prompt-redaction fix: `9a91e0a5fb6f519682d3633ffb4679d47cca2a2d`.
- Verified evaluator tests: 17 passed; focused orchestration/LLM/tools: 128
  passed; Docker DB-required backend: 668 passed; compileall and Ruff passed.
- Verified the evaluator CLI import/help path offline without contacting Ollama.
- Persisted report prompts and answers are redacted; no final grounded-response
  quality approval has been granted.
- Live grounded-response evaluation remains pending.

## 2026-10-09 — Bounded multi-tool orchestration V2 verified offline

- Production commit: `b13e704697f79009d279b339aa0ba652a7d9b5ec`.
- Evaluation commit: `c9aa843330638f9b9e48981a912cc30232273f6e`.
- Added bounded multi-tool rounds with a maximum of 3 rounds and 5 total
  executions per user turn, ordered execution records, transcript correlation,
  repeated-call rejection, and aggregate human-review preservation.
- Hardened canonical RAG document-type filters and retained backend-owned
  student/regulation/program scope.
- Updated the non-CI evaluator for multi-round history, zero-evidence
  retrieval, source/page consistency, degree-audit numeric/rule checks, and
  Arabic technical-token handling. The earlier real Qwen report remains the
  baseline; no new Ollama request was made.
- Verified focused backend LLM/tools/orchestration: 146 passed; evaluator:
  27 passed; Docker DB-required backend: 686 passed; compileall and Ruff
  passed.
- Live grounded-response evaluation remains pending; no final grounded-
  response quality approval has been granted.

## 2026-10-13 - Course-information Checkpoint 1 implemented offline

- Implementation commit:
  c596e7f039bba6ab3a5a7e689a64fe3a6da80d2c.
- Added the read-only get_course_information Planning-facing tool. It
  resolves only the trusted student regulation/program scope, never runs
  student eligibility evaluation, and preserves static course metadata,
  structured prerequisite expression trees, rule provenance, lifecycle state,
  dataset metadata, and explicit coverage limitations.
- The advisor registry now contains four tools:
  check_course_eligibility, degree_audit, get_course_information, and
  search_official_documents.
- Versioned advisor routing now sends standalone course facts and
  prerequisites to structured Planning data, eligibility questions to
  Planning eligibility, and policy/document wording to RAG. Compound requests
  may use both Planning and RAG when responsibilities are independent.
- Updated the affected orchestration evaluation cases, including a
  standalone course-information case and the mixed eligibility/prerequisite
  case. The evaluator accepts the new tool's bounded input/output contract.
- Verification: focused backend tools/planning/orchestration/LLM tests
  588 passed, 1 skipped; deterministic orchestration evaluator 29 passed;
  full local backend 687 passed, 11 skipped, 1 pre-existing failure;
  changed-file Ruff passed; compileall passed.
- Docker/PostgreSQL REQUIRE_DB_TESTS=1 verification was blocked because the
  Docker Desktop Linux engine was unavailable. Full Ruff retains five
  unrelated pre-existing unused-import findings. No live Ollama evaluation
  was run.
- Remaining course-data limitation: the current corequisite artifact does not
  expose complete typed corequisite definitions, so the new tool reports
  explicit unavailability. Checkpoint 2 grounding and response-schema work is
  intentionally deferred pending review.

## 2026-10-13 - Course-information projection safety follow-up verified

- Fix commit:
  `15d7e2aa0b93e43ba5fe21e76904e86eb1626949`.
- Added focused regressions for complete empty rule sets, missing/unsupported
  expression coverage, rule verification status, SOURCE_VERIFIED versus
  APPROVED, and unavailable corequisite authority.
- `_course_rule_coverage_status()` now reports incomplete coverage for empty or
  expression-missing rule sets and unsupported coverage for unsupported nodes,
  including nested nodes. AND/OR/NOT serialization remains unchanged.
- `_course_information_is_authoritative()` now represents the complete
  course-information response. It requires nonempty complete prerequisite
  rules, approved and source-verified course/rules, and available corequisite
  coverage. It does not create eligibility decisions or human-review flags.
- Verified focused course-information tests: 13 passed; focused backend
  tools/planning/orchestration/LLM regression: 590 passed, 1 skipped;
  deterministic evaluator: 29 passed.
- Verified full local backend: 689 passed, 11 skipped, 1 pre-existing Windows
  path failure. Docker/PostgreSQL `REQUIRE_DB_TESTS=1` suite: 701 passed.
  Changed-file Ruff, compileall, and scoped `git diff --check` passed.
- Full Ruff retains five unrelated pre-existing unused-import findings, and
  the full dirty-tree diff check retains the unrelated Project_Decisions.md
  trailing-whitespace finding. Existing unrelated changes remain untouched.
- Checkpoint 2 remains deferred.

## 2026-10-13 - Checkpoint 2 grounded response facts verified offline

- Implementation commit: `b1bb5c7a67b21c6c4163b64d81d3c5041a6d7f47`.
- Pushed to `origin/feat/orchestration-grounded-advisor` successfully.
- Added the additive typed `AdvisorResponse.academic_facts` contract for
  eligibility, static course information, degree-audit facts, and official
  document evidence, plus per-tool authority/review metadata.
- Added deterministic facts construction from successful trusted tool
  executions only. Existing response fields, four-tool registry, trusted
  context, orchestration budgets, Planning algorithms, academic data, and RAG
  retrieval remain unchanged.
- Improved bounded degree-audit requirement details with outcomes,
  requirement-level review flags, reason codes, and provenance. The v4
  advisor prompt and narrow runtime safeguards preserve Planning decisions,
  separate audit review from eligibility review, reject unsupported numeric or
  source/page claims, and keep unavailable coverage explicit.
- Verification: focused backend tools/planning/orchestration/LLM 606 passed,
  1 skipped; evaluator 29 passed; full local backend 705 passed, 11 skipped,
  1 pre-existing Windows path failure; changed-file Ruff and compileall
  passed.
- Docker/PostgreSQL `REQUIRE_DB_TESTS=1` was blocked because Docker Desktop was
  manually paused. Full Ruff retains five unrelated pre-existing F401
  findings. No Ollama/live evaluation was run.
- Checkpoint 3 remains intentionally deferred pending review.

## 2026-10-13 - Big Iteration 3 backend reliability verified offline

- Implementation commit: `a326bbed827e296725fc5893bb64002e6e6f6d1b`.
- Pushed successfully to `origin/feat/orchestration-grounded-advisor`.
- Hardened the narrow grounding validator against false positives from
  negated, quoted, interrogative, Arabic, and mixed-language authority or
  eligibility wording while retaining deterministic contradiction protection.
  Added course-scoped authority checks, review-flag attribution checks, and
  Planning citation-to-course mapping checks. Safe fallback now preserves
  trusted facts and provides a readable Arabic summary when appropriate.
- Upgraded the offline evaluator to schema V3 dimensions for tool selection,
  execution, trusted arguments, structured facts, per-tool authority/review,
  grounding protection, citation metadata, language, and provider failures.
  Final no-tool provider generations are excluded from `tool_round_count` and
  counted separately as provider generations. Reports persist bounded facts,
  grounding status, and latency without student identifiers, raw history, or
  GPA.
- Added real-composition deterministic offline scenarios for course
  information, eligibility, degree audit, RAG no-evidence, compound and
  sequential multi-tool turns, partial/provider failures, and trusted-context
  override rejection. Scripted-provider results validate backend handling, not
  live Qwen routing behavior.
- Verification: focused backend tools/planning/orchestration/LLM plus evaluator
  660 passed, 1 skipped; grounding/offline/evaluator subset 68 passed; full
  local backend 723 passed, 11 skipped, 1 pre-existing Windows path failure;
  changed-file Ruff passed; compileall passed; scoped diff checks passed.
- Full Ruff retains five unrelated pre-existing F401 findings. Docker/PostgreSQL
  `REQUIRE_DB_TESTS=1` was attempted but blocked because Docker Desktop was
  manually paused. No Ollama or live Qwen evaluation was run.
- Big Iteration 3 is complete and stopped for review. The next iteration is
  limited to cloud-hosted Qwen inference, benchmark measurements, and live
  academic-answer validation.

## 2026-11-29 - Academic rule coverage contract, strict reproducibility and integration

- Root cause addressed (B10-001): the Academic Data Foundation could not distinguish "no prerequisite
  rule exists" from "nothing recorded", so row-less courses such as R23:CAIE:CSE121 stayed
  `HUMAN_REVIEW_REQUIRED` with no path to a definitive answer. Planning Domain Semantics 23.2 (a missing
  row is not "no prerequisite") is preserved and now enforced by an explicit data contract.
- Contract: optional `rule_coverage.json` (`rule_coverage.schema.json`), one record per course and
  relation kind: `COMPLETE_WITH_RULES`, `COMPLETE_NO_RULES`, `INCOMPLETE`, `UNKNOWN`, `UNSUPPORTED`.
  `COMPLETE_NO_RULES` is reachable only through a recorded, evidenced `coverage_reviews` entry; coverage
  never implies verification or approval; prerequisite and corequisite coverage are independent.
- Adapter (`rule_coverage_gate.py`): coverage only adds restrictions; in `VERIFIED_AUTHORITATIVE` mode an
  explicit, approved statement is required for BOTH prerequisites and corequisites (missing, unknown,
  incomplete, unsupported or unapproved coverage fails closed). Development behavior, including the
  pinned legacy per-course corequisite rule, is unchanged. The artifact is part of the dataset
  fingerprint when present; the pin in `evals/academic/golden_case_coverage.json` was updated
  deliberately to `c8d4d501...a1c283`. Shipped outcomes of all 169 courses are identical with and
  without the artifact.
- `get_course_information`, verdict rendering and grounding: `COMPLETE_NO_RULES` and `UNKNOWN` are
  distinct additive statuses; an empty rule set without an explicit statement stays `INCOMPLETE`;
  absence claims are rejected for every state except a confirmed `COMPLETE_NO_RULES`.
- advisor-system-v8 routing preserved: B10-001 requires only `check_course_eligibility`, B10-004 keeps
  both tools; no orchestrator change.
- Foundation pipeline now tracked: `.gitignore` whitelist tracks 61 source files (~0.9 MB: pipeline,
  Makefile, configs, schemas, scripts, tests, docs, curated `structured_draft.json`); PDFs, extracted
  text, RAG corpora and all generated outputs stay untracked. New `pipeline.py repro | sync-backend |
  check-repro --mode index|head` and `validate_data.py --skip-source-files`.
- Reproducibility is now strict: `check_reproducibility.py` builds its snapshot only from the Git index
  (`--mode index`, pre-commit) or committed HEAD (`--mode head`, `git archive`), never the working tree,
  imports the fingerprint code from the snapshot, and verifies datasets, schema, pinned fingerprint and
  byte-identical regeneration without PDFs. The earlier check also included untracked files and the
  live backend and could pass for a repository whose real clone would fail; that weakness is fixed and
  covered by negative tests (untracked, ignored, missing dependency, tampered staged backend).
- Approval/validation hardening: real-date checks, source id/page checked at review entry, no coverage
  approval while rule rows are unapproved, only active conflicts block. `jsonschema` added to backend
  requirements; the schema test no longer skips.
- Commits: `f6c948f` backend coverage integration and advisor v8 routing; `18724db` Foundation tracking
  and strict reproducibility; the documentation commit that contains this entry follows.
- Verification (committed state, Windows, no Docker/Ollama): full backend 945 passed, 11 skipped (all
  PostgreSQL unreachable), 39 xfailed (explicit B11 limitations); evaluation suite 100 passed; Foundation
  tests 40 passed; strict `--mode index` and `--mode head` checks PASS (61 Foundation files, fingerprint
  matches the pin, byte-identical regeneration, 39 passed + 1 explicit PDF-presence skip inside the
  snapshot); changed-file Ruff and compileall clean.
- Open: no coverage review is recorded and nothing is approved, so CSE121 and 28 other courses remain
  `UNKNOWN`; 20 data conflicts; corequisite coverage is `NOT_RECORDED` for every course; owner decision on
  strict development-mode corequisite coverage; B11 academic validation is not complete; live
  end-to-end testing has not been run (checklist: `docs/planning/LIVE_TESTING_READINESS_CHECKLIST.md`).

## 2026-11-29 - Project closure iteration: evaluation efficiency, case matrix and reviewer evidence

- Audit result: `docs/planning/CLOSURE_ISSUE_REGISTER.md` (15 items with root cause, evidence, type, fix and
  acceptance criteria). Engineering readiness and academic approval readiness are tracked separately.
- Evaluation runner (`evals/orchestration`): discovery no longer loads the embedding model or probes eligibility unless
  a selected case needs it (the 40 B10 cases never did); opt-in `--capture-model-answer` (default off) adds a redacted,
  reasoning-stripped, 2,000-character-bounded pre-guard answer next to the post-guard answer and grounding issues;
  `timing_ms` and `latency_breakdown_ms` show where time goes. Production routing and orchestration are unchanged.
- Consistency: eligibility results now carry an additive `rule_coverage` (same status strings as
  `get_course_information`), verdicts explain UNKNOWN/INCOMPLETE/UNSUPPORTED coverage, and the grounding guard rejects
  absence claims about eligibility results without a reviewed `COMPLETE_NO_RULES` statement. Locked Planning semantics
  and eligibility algorithms are untouched.
- Evaluation strategy: `docs/planning/EVALUATION_CASE_MATRIX.md` is generated from the B10 cases, B11 coverage, tracked
  data and the real engine (a test fails when it is stale). Findings: five fault-injection cases cannot run live
  (`live_eval.py` never reads `test_condition`); no B10 case exercises a rule-evaluated ELIGIBLE/NOT_ELIGIBLE on R23
  data (three cases B10-041..043 are proposed, not added); B10-004 can only return review while CF-2023-002 is open.
- Academic data readiness: `docs/planning/ACADEMIC_REVIEW_EVIDENCE_R23_CAIE.md` gives source pages, verbatim excerpts,
  coverage/verification/approval state and the exact human review for CSE121, CSE141 and CSE221 (the prerequisite field
  of the CSE121/CSE141 course-specification forms and cells is present but blank; neither source has a corequisite
  column or field). Nothing was approved, no `UNKNOWN` was converted to no-rules, `approvals.yaml` was not touched.
- Commits: `433c04d` eligibility coverage explanation and guard; `64066b6` evaluation improvements, matrix, evidence
  package and planning docs; the documentation commit containing this entry follows.
- Verification (committed state, Windows, no Docker/Ollama): full backend 957 passed, 11 skipped (PostgreSQL
  unreachable), 39 xfailed (explicit B11 limitations); evaluation suite 125 passed; Foundation tests 52 passed
  (50 passed + 2 explicit skips inside a snapshot without source PDFs/extracted text); strict `check-repro --mode index`
  and `--mode head` PASS (63 Foundation files, fingerprint `c8d4d501...a1c283`, byte-identical regeneration). No live
  run was made in this iteration.
- Open: human coverage reviews/approvals (CSE121 and 28 other courses `UNKNOWN`), 20 data conflicts, corequisite
  review, owner decisions (B10-041..043, strict development corequisite coverage, skipping the final generation),
  B11 academic validation, and live end-to-end validation.
