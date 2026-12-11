# Backend QA, Regression & CI Task

**Project:** Local Intelligent Academic Advisor  
**Task Owner:** Omar  
**Task Type:** Independent Backend QA / Regression / CI  
**Starting Branch:** `integration/backend-planning-rag`  
**Recommended Working Branch:** `test/backend-qa-regression`  
**Current Integrated Scope:** Backend Foundation + Planning Engine + RAG + PostgreSQL/pgvector  
**Primary Rule:** **Find, reproduce, document, and test bugs — do NOT fix production bugs. Karim reviews and fixes them.**

---

# 1. Goal

Your job is to independently verify that the currently integrated backend behaves correctly and remains stable.

You are **not** responsible for redesigning the architecture or fixing production code.

Your responsibilities are:

1. Run the current backend from a clean environment.
2. Run the complete existing test suite.
3. Add missing QA/regression/negative/integration tests where useful.
4. Try to break the system through invalid inputs, dependency failures, database failures, bad filters, repeated operations, and edge cases.
5. Track every confirmed issue in a persistent QA ledger immediately.
6. Produce reproducible evidence for every reported bug.
7. Add CI so the stable automated checks can run consistently.
8. Hand confirmed bugs to Karim for review and fixing.
9. Re-test bugs after Karim provides a fix.

The purpose of this task is not merely to obtain a green test result.

The purpose is to answer:

> **Can we trust the integrated Backend + Planning + RAG baseline, and can we detect regressions when future LLM/orchestration work is added?**

---

# 2. Important Working Rule

## DO NOT FIX PRODUCTION BUGS

You may identify the likely cause and suggest a fix direction in the report, but do not change production implementation unless Karim explicitly asks you to.

### Do not modify these to fix a discovered bug:

```text
backend/app/**
data/academic/**
backend/alembic/versions/**
docker-compose.yml
.env.example
```

Do not change:

- academic rules
- Planning Engine logic
- RAG retrieval logic
- chunking logic
- embedding behavior
- database schema
- migrations
- API behavior
- configuration defaults

just to make a failing test pass.

If a production defect is found:

```text
Find bug
  ↓
Reproduce bug
  ↓
Record bug
  ↓
Add evidence / regression reproduction
  ↓
STOP
  ↓
Send to Karim
  ↓
Karim decides/fixes
  ↓
Re-test the fix
```

Never silently "repair" the code while testing it.

---

# 3. Allowed Changes

You may modify or add files only for QA infrastructure unless Karim approves otherwise.

Allowed areas include:

```text
backend/tests/**
docs/qa/**
scripts/qa/**
.github/workflows/**
```

You may also add a **test/development-only** dependency file if required, for example:

```text
backend/requirements-dev.txt
```

Do not add libraries to runtime dependencies just because a QA tool needs them.

Before adding any new dependency, first check whether the current stack can perform the test without it.

---

# 4. Start From the Latest Integrated Branch

Do not work from an old copy of the project.

Run:

```bash
git fetch origin

git checkout integration/backend-planning-rag

git pull --ff-only origin integration/backend-planning-rag
```

Record the exact starting commit:

```bash
git rev-parse HEAD
```

Put that SHA in the QA run log.

Then create your own branch:

```bash
git checkout -b test/backend-qa-regression
git push -u origin test/backend-qa-regression
```

Do all QA work on this branch.

Do not work directly on:

```text
main
integration/backend-planning-rag
```

---

# 5. Current Baseline Assumptions

The integrated branch currently contains:

```text
FastAPI backend
PostgreSQL
pgvector
Alembic migrations
Planning Engine
Academic Data adapter
RAG ingestion
RAG chunking
RAG metadata
RAG embeddings
RAG pgvector storage
RAG retrieval
RAG API boundary
Backend ↔ Planning integration
Backend ↔ RAG integration
```

RAG similarity filtering currently has **no mandatory fixed minimum score by default**.

The intended configuration is:

```text
RAG_MIN_SCORE=
```

meaning:

```text
min_score = None
```

Do not add an arbitrary similarity threshold such as `0.60`.

A lower score is not automatically an incorrect result, and a fixed threshold must not be invented without evaluation/calibration evidence.

Unsupported-query / insufficient-evidence behavior will be handled and evaluated separately.

---

# 6. Canonical QA Files

Create:

```text
docs/qa/
├── QA_FINDINGS.md
├── QA_RUN_LOG.md
└── QA_SUMMARY.md
```

These files are the **canonical source of truth** for QA findings.

Do not rely only on AI chat history.

Do not wait until the end of the week to remember bugs.

**Every issue must be recorded immediately when discovered.**

You may copy the final findings into Notion later, but the repository files are authoritative.

---

# 7. QA_FINDINGS.md Format

Start the file with this status vocabulary:

```text
NEW
CONFIRMED
NEEDS_DECISION
DUPLICATE
NOT_A_BUG
FIXED_BY_KARIM
RETEST_PASSED
RETEST_FAILED
```

Use bug IDs:

```text
QA-001
QA-002
QA-003
...
```

For every finding, record:

```markdown
## QA-001 — Short title

**Status:** CONFIRMED  
**Severity:** P1  
**Component:** RAG / Planning / API / DB / Docker / Config  
**Baseline SHA:** <commit>  
**Date:** YYYY-MM-DD  
**Reproducibility:** 3/3  

### Summary
One precise sentence describing the defect.

### Preconditions
Exact environment/state required.

### Reproduction Steps
1. ...
2. ...
3. ...

### Command / Request
```text
exact command, HTTP request, or test invocation
```

### Expected Result
What should have happened.

### Actual Result
What actually happened.

### Evidence
- response body
- exception type
- failing assertion
- relevant log excerpt
- screenshot only if actually useful

### Suspected Location
File/module/function if known.

### Likely Cause
Short technical hypothesis.
Do not present guesses as confirmed facts.

### Suggested Fix Direction
A possible direction for Karim to evaluate.
Do not implement it.

### Regression Test
Name/path of a reproduction test if one was created.

### Notes / Decision Needed
Anything ambiguous that requires Karim's decision.
```

---

# 8. Severity Rules

Do not exaggerate severity.

## P0 — Critical

Examples:

- data corruption
- destructive behavior
- major security/privacy exposure
- system cannot start at all
- broad incorrect academic decisions with dangerous propagation

Report to Karim immediately.

## P1 — High

Examples:

- core feature unusable
- cross-regulation RAG leakage
- Planning gives clearly incorrect deterministic result
- major DB/RAG persistence failure
- migration cannot run on clean DB
- critical API crashes consistently

Report to Karim immediately.

## P2 — Medium

Examples:

- meaningful bug with workaround
- one filter behaves incorrectly
- non-core endpoint failure
- error handling produces wrong status/contract

Track normally and include in the next handoff.

## P3 — Low

Examples:

- minor diagnostics
- misleading message
- non-blocking QA/tooling problem
- small developer-experience issue

Track it, but do not interrupt work unnecessarily.

---

# 9. QA_RUN_LOG.md

Every substantial QA run should be recorded.

Use:

```markdown
## Run QA-RUN-001

**Date:** YYYY-MM-DD  
**Branch:** test/backend-qa-regression  
**Baseline SHA:** <sha>  
**Environment:** Docker / Windows / Linux / etc.  
**Database:** fresh / existing QA DB  

### Commands
```bash
...
```

### Result
- Passed: X
- Failed: X
- Skipped: X
- Errors: X

### New Findings
- QA-001
- QA-002

### Notes
...
```

This prevents test results from disappearing inside an AI conversation.

---

# 10. QA_SUMMARY.md

This is the handoff file Karim should be able to read quickly.

Keep sections:

```text
Current baseline SHA
Overall status
P0 findings
P1 findings
P2 findings
P3 findings
Open decisions
Tests added
CI status
Known untested areas
Recommended next QA work
```

Update it before every handoff.

---

# 11. Phase A — Clean Baseline Verification

Before writing new tests, prove that the repository can run cleanly.

Use an isolated QA environment.

Recommended:

```bash
docker compose -p advisor-qa up -d --build
docker compose -p advisor-qa ps
```

Then run the full integrated suite:

```bash
docker compose -p advisor-qa exec -e REQUIRE_DB_TESTS=1 backend pytest -q
```

Record the complete result in `QA_RUN_LOG.md`.

Check:

```text
Backend tests
Planning tests
RAG tests
PostgreSQL integration tests
pgvector tests
migration-dependent tests
```

If this command fails, do not immediately edit production code.

First determine:

```text
Is it a real product bug?
Is it a test-environment problem?
Is it stale local state?
Is it an expected test failure?
```

Record the result correctly.

---

# 12. Phase B — Clean Database & Migration Testing

Use only the dedicated QA Docker environment because destructive DB reset operations may be required.

Verify:

```text
empty PostgreSQL starts
pgvector extension is enabled
Alembic upgrade reaches head
RAG tables are created
expected indexes exist
vector dimension matches runtime contract
backend readiness becomes healthy
```

Test a clean migration path, not only an already-populated database.

Also test repeated startup:

```text
start
stop
start again
```

It should not break migrations or database initialization.

Do not test destructive downgrade operations against valuable development data.

---

# 13. Phase C — Backend/API Negative Testing

Do not only test valid requests.

Test examples such as:

```text
empty request body
invalid JSON
missing required field
empty query
top_k = 0
top_k < 0
top_k > configured maximum
invalid regulation
invalid program format
unsupported document type
wrong data type
unexpected field
very long input
database unavailable
```

Verify:

```text
correct HTTP status
consistent error contract
no stack trace leaked to client
no secret leaked
no server crash
request remains isolated
```

Where behavior is ambiguous, mark:

```text
NEEDS_DECISION
```

Do not invent the desired product behavior yourself.

---

# 14. Phase D — RAG Regression Testing

Test the integrated RAG as a retrieval system, not as an LLM answer generator.

Verify:

### Retrieval

```text
query → embedding → pgvector → ranked chunks
```

### Filtering

Test separately:

```text
regulation
program
document type
language
official status
top_k
```

Pay special attention to:

```text
Regulation 2018 must not leak into a Regulation 2023 scoped query
Regulation 2023 must not leak into a Regulation 2018 scoped query
```

### Persistence

Verify:

```text
ingestion writes expected source/chunk rows
re-ingestion does not create uncontrolled duplicates
replace_source behaves consistently
source state reflects real chunk count
```

### Metadata

Verify:

```text
source_id
page_start/page_end
document_type
regulation
program
language
applicable_regulations
applicable_programs
```

remain consistent.

### Score Behavior

Do **not** fail a result simply because its similarity score is below an invented number.

Current default behavior has no fixed threshold.

Evaluate correctness using:

```text
expected source
expected page
correct regulation
correct ranking
relevant content
```

Use existing RAG calibration cases where possible:

```text
evals/rag/rag_calibration_cases.json
```

If a query retrieves weak or irrelevant Top-K evidence, record it as retrieval-quality evidence.

Do not "fix" it by inventing a threshold.

---

# 15. Phase E — Planning Engine Regression Testing

The Planning Engine already has substantial deterministic tests.

Your job is primarily to verify integration stability and identify missing boundary cases.

Check:

```text
eligibility
degree audit
program progress
semester validation
candidate generation
ranking
single-semester planning
multi-semester planning
what-if
UEL progress
```

Critical principles to preserve:

```text
Regulation boundaries stay isolated
unknown data is not silently treated as false
blocked/conflicted data fails closed
unapproved data is not upgraded into authoritative truth
results remain deterministic
```

Do not invent new academic expected outputs from personal reasoning.

For academic correctness cases, expected behavior must come from:

```text
existing tests
approved structured data
golden cases
documented Planning semantics
```

If expected academic behavior is unclear, record:

```text
NEEDS_DECISION
```

instead of declaring a bug.

---

# 16. Phase F — Cross-Component Integration Tests

Test boundaries between components.

Examples:

```text
FastAPI → RAGService → Retriever → DB
FastAPI → health/readiness → DB/pgvector
Backend → PlanningService → PlanningEngine
configuration → runtime provider
request-scoped DB session lifecycle
```

Look especially for:

```text
wrong dependency lifetime
session leaks
stale cache
shared mutable state
incorrect exception conversion
different behavior between local and Docker
```

---

# 17. Phase G — Repetition / Stability Tests

Some bugs appear only after repetition.

Try:

```text
same request many times
same source ingested repeatedly
backend restart after ingestion
database restart
multiple sequential requests
multiple different filters
test suite repeated twice
```

Results for identical deterministic inputs should remain stable unless the feature is intentionally nondeterministic.

Do not perform aggressive load testing yet.

Load/performance testing comes later when the LLM/orchestration runtime is available.

---

# 18. Regression Reproduction Tests for Bugs

If a confirmed bug has a clear expected result, create a minimal automated reproduction.

Recommended location:

```text
backend/tests/qa/
```

Example:

```text
backend/tests/qa/test_qa_001_regulation_filter.py
```

Do not rewrite existing production logic to make the test pass.

For a bug pending Karim's fix, one acceptable approach on the QA branch is:

```python
@pytest.mark.xfail(strict=True, reason="QA-001 pending Karim fix")
def test_qa_001_...():
    ...
```

Rules:

1. The bug must still be documented in `QA_FINDINGS.md`.
2. The xfail test must not be silently merged into the production branch as a permanent accepted failure.
3. After Karim fixes the bug, remove `xfail`.
4. The test must then pass and remain as a permanent regression test.

If expected behavior is not unambiguous, do **not** create an assertion based on guesswork. Report `NEEDS_DECISION`.

---

# 19. CI Task

Create a simple GitHub Actions workflow for stable automated checks.

Recommended file:

```text
.github/workflows/backend-qa.yml
```

The first CI version should be conservative.

It should aim to verify:

```text
dependencies install
PostgreSQL/pgvector is available
Alembic migrations run
pytest suite runs
DB-required tests are not silently skipped
```

Do not download or benchmark a large local LLM model in this QA workflow.

Do not redesign Docker or production deployment to make CI work.

If the existing architecture makes a CI step impossible, report the gap first.

---

# 20. Coverage

Coverage is useful for identifying untested code, but:

> **100% coverage is not the goal.**

Focus on meaningful boundaries and failure modes.

If `pytest-cov` is not currently installed and coverage is added, prefer a development-only file such as:

```text
backend/requirements-dev.txt
```

rather than putting QA-only packages into runtime dependencies.

Report:

```text
overall coverage
important low-coverage modules
critical untested branches
```

Do not create meaningless tests only to raise the percentage.

---

# 21. Static Checks

After baseline runtime testing is stable, static checks may be added.

Useful options include:

```text
ruff
mypy (only if compatible with current typing strategy)
```

Do not spend the whole task reformatting the repository.

Do not perform mass style changes.

A style warning is not automatically a product bug.

---

# 22. What Prometheus and Grafana Are NOT

Do not use Prometheus/Grafana as the main testing solution.

They are mainly observability tools:

```text
Prometheus → collect runtime metrics
Grafana    → visualize metrics/dashboards
```

They may be useful later for:

```text
API latency
LLM latency
RAG latency
error rate
CPU/RAM
request volume
```

They do not replace:

```text
pytest
API tests
integration tests
regression tests
negative tests
CI
```

Observability will be a later task.

---

# 23. AI Usage Rules

You may use AI heavily, but the AI must follow this process.

Before changing or adding a test, instruct it to:

1. Inspect the actual current code.
2. Inspect existing tests for the same component.
3. Identify the documented expected behavior.
4. Explain what is being tested.
5. Run the smallest relevant test first.
6. Only then add a new test if coverage is missing.

When a failure appears, AI must **not immediately fix the implementation**.

It must first answer:

```text
What failed?
Where?
Exact reproduction?
Expected behavior source?
Is it reproducible?
Is it a product bug or test/setup bug?
What evidence proves that?
```

Then update `QA_FINDINGS.md`.

### Important

AI chat memory is not a bug tracker.

Every confirmed issue must be written to the repository immediately.

---

# 24. Bug Discovery Protocol

For every suspected bug:

### Step 1 — Re-run

Reproduce it at least twice.

For important P0/P1 issues, prefer 3/3 reproduction when possible.

### Step 2 — Minimize

Find the smallest request/command/state that reproduces it.

### Step 3 — Classify

Choose one:

```text
PRODUCT_BUG
TEST_BUG
QA_ENVIRONMENT
EXPECTED_BEHAVIOR
NEEDS_DECISION
DUPLICATE
```

### Step 4 — Record

Create/update `QA_FINDINGS.md`.

### Step 5 — Evidence

Save exact:

```text
command
request
response
exception
test name
relevant logs
```

Do not paste hundreds of irrelevant log lines.

### Step 6 — Notify

For P0/P1: notify Karim immediately.

For P2/P3: add to normal handoff.

### Step 7 — Do Not Fix

Wait for Karim.

### Step 8 — Retest

After Karim supplies a fix:

```text
pull/cherry-pick fix
run reproduction
run related test module
run full regression if appropriate
update finding status
```

---

# 25. Communication With Karim

Do not send vague messages such as:

```text
"RAG has an error"
"Backend test failed"
"Something is wrong with DB"
```

Send:

```text
QA-007 — P1 — RAG regulation filter leakage

Baseline: abc1234
Reproducibility: 3/3
Command: ...
Expected: only Reg23 chunks
Actual: one Reg18 chunk returned
Suspected area: ...
Regression reproduction: ...
Full details: docs/qa/QA_FINDINGS.md
```

This lets Karim evaluate the issue quickly before changing production code.

---

# 26. Handoff Cadence

Use **continuous logging + periodic summary**.

Do not keep bugs only in your head until the weekend.

Recommended:

```text
P0/P1 → tell Karim immediately
P2/P3 → keep in ledger and batch in normal handoff
End of each work session → update QA_SUMMARY.md
End of week → provide consolidated summary
```

---

# 27. Things You Must Not Do

Do not:

- change Planning Engine academic logic to satisfy a test
- change RAG scores or thresholds without evaluation evidence
- invent academic expected results
- weaken tests to make them green
- delete failing tests without documenting why
- mark a bug fixed without re-testing it
- hide failures in AI chat
- rewrite production architecture
- replace PostgreSQL/pgvector
- change embedding model
- change chunk size/overlap
- add arbitrary retrieval thresholds
- change source metadata to make retrieval tests pass
- merge directly to `main`
- work directly on the integration branch
- commit `.env`
- commit model cache files
- commit generated large artifacts unnecessarily

---

# 28. Definition of Done

This QA task is considered complete for the current baseline when:

- [ ] Work started from the latest `integration/backend-planning-rag`.
- [ ] Exact baseline SHA is recorded.
- [ ] QA branch exists independently.
- [ ] Full existing test suite was run in the integrated Docker environment.
- [ ] DB-required tests were forced to run rather than silently skipped.
- [ ] Clean PostgreSQL/pgvector migration path was verified.
- [ ] Core API negative/error cases were tested.
- [ ] RAG filtering and persistence were regression-tested.
- [ ] Regulation isolation was verified.
- [ ] Planning integration regressions were tested.
- [ ] Cross-component backend boundaries were tested.
- [ ] Every confirmed bug has a QA ID and reproducible evidence.
- [ ] No production bug was silently fixed by Omar/AI.
- [ ] Stable QA tests were committed.
- [ ] GitHub CI exists for the stable automated suite.
- [ ] QA summary clearly lists open problems and untested areas.
- [ ] P0/P1 findings were communicated immediately.
- [ ] Karim can reproduce each open bug from the report without asking Omar what happened.

---

# 29. Expected Deliverables

At minimum:

```text
test/backend-qa-regression branch

docs/qa/QA_FINDINGS.md
docs/qa/QA_RUN_LOG.md
docs/qa/QA_SUMMARY.md

.github/workflows/backend-qa.yml

backend/tests/qa/...
```

Optional if genuinely useful:

```text
backend/requirements-dev.txt
scripts/qa/...
```

The most valuable output is **not the number of tests**.

The valuable output is:

```text
repeatable QA process
reproducible bug evidence
regression protection
automatic CI
clear handoff to Karim
```

---

# 30. Final Rule

Your role is:

> **Independent verifier, not production-code fixer.**

When something fails:

> **Reproduce it → classify it → document it → test it → hand it to Karim.**

Karim decides whether it is truly a bug, whether a product/academic decision is needed, and how the production fix should be implemented.
