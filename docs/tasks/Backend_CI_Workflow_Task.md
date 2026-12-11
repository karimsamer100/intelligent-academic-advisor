# Backend CI Workflow Task

**Project:** Local Intelligent Academic Advisor  
**Task Type:** CI / Regression Automation  
**Starting Branch:** `integration/backend-planning-rag`  
**Recommended Working Branch:** `ci/backend-regression`  
**Current reference checkpoint:** `e3a358bedf286fc6227cd7bba84ac27b44e591b2`  
**Primary Goal:** Run the existing backend regression suite automatically on GitHub with PostgreSQL + pgvector and fail reliably when migrations or tests fail.

## 1. Context

The backend already has a substantial test suite covering Backend, Planning, RAG, LLM, tools, and database integration.

This task is **not** to write another QA suite and **not** to redesign testing.

The missing piece is CI automation.

The workflow must prove that a clean GitHub runner can:

```text
checkout repository
→ install backend dependencies
→ start PostgreSQL + pgvector
→ apply Alembic migrations
→ run the existing backend test suite
→ force DB-required tests to execute
→ fail clearly on any error
```

The CI must not depend on:

- Ollama being online
- the remote GPU laptop
- a real Qwen model
- external LLM APIs
- downloaded BGE-M3 model weights
- the gitignored Academic Data Foundation PDF package
- local developer files
- a committed `.env`

## 2. Before Editing

Start from the latest integration branch:

```bash
git fetch origin
git checkout integration/backend-planning-rag
git pull --ff-only origin integration/backend-planning-rag
git rev-parse HEAD
```

Record the actual starting SHA.

Create the CI branch:

```bash
git checkout -b ci/backend-regression
```

Before changing anything, inspect at minimum:

```text
.github/workflows/
backend/pytest.ini
backend/tests/conftest.py
backend/requirements.txt
backend/Dockerfile
backend/alembic.ini
docker-compose.yml
.env.example
```

Also inspect any existing QA documentation if present.

Do not assume old task instructions are still correct if the current repository differs.

## 3. Required Deliverable

Create:

```text
.github/workflows/backend-qa.yml
```

Do not create multiple workflows for this task.

The workflow should remain small and understandable.

## 4. Required Triggers

The workflow must run on:

```text
pull_request
    targeting integration/backend-planning-rag
    targeting main

push
    to integration/backend-planning-rag

workflow_dispatch
```

Do not run it on every push to every feature branch unless there is a clear need.

## 5. Runner and Runtime

Use:

```text
ubuntu-latest
Python 3.12
```

Use a PostgreSQL service container based on:

```text
pgvector/pgvector:pg16
```

The service must:

- create a dedicated CI database;
- expose PostgreSQL to the job;
- include a health check;
- use test-only credentials defined directly in the workflow environment.

Suggested values:

```text
POSTGRES_DB=advisor_ci
POSTGRES_USER=advisor
POSTGRES_PASSWORD=advisor_ci
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
```

Set a matching `DATABASE_URL`, for example:

```text
postgresql+psycopg://advisor:advisor_ci@localhost:5432/advisor_ci
```

Also set:

```text
APP_ENV=test
REQUIRE_DB_TESTS=1
```

`REQUIRE_DB_TESTS=1` is mandatory so PostgreSQL integration tests fail if the database is unavailable instead of silently skipping.

## 6. Dependency Installation

Install the current backend dependencies from:

```text
backend/requirements.txt
```

Respect the repository's current CPU-only Torch approach.

Do not introduce Poetry, uv, Conda, or another dependency manager.

Do not add runtime dependencies just for CI.

Use pip caching if it can be added simply through `actions/setup-python`.

The workflow must not download a real language model or start Ollama.

## 7. Migration Step

Before pytest, run from `backend/`:

```bash
alembic upgrade head
```

If migrations fail, the workflow must fail immediately.

Do not hide migration failures with `continue-on-error`.

Do not modify migrations merely to make CI green.

## 8. Test Step

Run the canonical full backend suite from `backend/`:

```bash
pytest -q
```

with:

```text
REQUIRE_DB_TESTS=1
```

The suite must include the current:

- backend/API tests;
- Planning tests;
- RAG tests;
- LLM/provider tests;
- tool tests;
- PostgreSQL/pgvector integration tests.

Do not split the test suite into many jobs in this first version.

Do not exclude slow-looking tests without evidence that they are inappropriate for CI.

## 9. Lightweight Sanity Checks

After the tests, include only checks that use tools already available in the repository/runtime.

Required:

```bash
python -m compileall app tests
```

Also run:

```bash
git diff --check
```

Do not add Ruff, Mypy, coverage tools, security scanners, or formatting tools in this task unless they are already part of the repository.

Those can be separate tasks later.

## 10. Important Failure Rules

The workflow must fail when:

- PostgreSQL/pgvector does not become healthy;
- Alembic cannot migrate a clean database;
- DB-required tests cannot connect;
- any pytest test fails;
- Python compilation fails.

Do not use:

```text
continue-on-error
|| true
pytest ... || echo ...
```

for required steps.

A green workflow must genuinely mean the required checks passed.

## 11. Scope Restrictions

Do **not** modify production behavior in this task.

Avoid changes to:

```text
backend/app/**
backend/alembic/versions/**
data/academic/**
docker-compose.yml
```

unless a CI-specific repository bug makes the workflow impossible and the issue is first reported for approval.

Do not change:

- Planning logic;
- RAG logic;
- LLM behavior;
- tool behavior;
- academic data;
- test expectations;
- similarity thresholds;
- model configuration;

just to make CI pass.

If an existing test fails in CI but passes locally:

1. reproduce the failure;
2. determine whether it is CI setup, environment dependence, or a real product/test bug;
3. fix only CI/environment setup if that is the cause;
4. report product/test bugs instead of silently changing production code.

## 12. External Dependencies and Models

Normal CI must remain self-contained.

Do not require:

```text
Ollama
Qwen
GPU
remote teammate laptop
live embedding model download
external university PDFs
external network services
```

Tests that use fake/hash embedding providers and mocked LLM providers should remain the normal CI path.

Live LLM evaluation remains a separate explicit/manual process.

## 13. GitHub Actions Versions

Use current stable official GitHub actions for:

```text
actions/checkout
actions/setup-python
```

Pin to normal stable major versions used by the current GitHub Actions ecosystem.

Do not add third-party marketplace actions unless necessary.

## 14. Workflow Quality Requirements

The workflow should be easy to understand from one file.

Use descriptive step names such as:

```text
Checkout
Set up Python
Install backend dependencies
Run Alembic migrations
Run backend regression suite
Compile Python sources
Check whitespace errors
```

Set a reasonable job timeout so a stuck dependency install or test does not run indefinitely.

Do not add matrices, multiple operating systems, multiple Python versions, Docker image publishing, deployment, or release automation.

## 15. Validation Before Commit

Before committing, validate locally as much as possible.

At minimum run the existing full suite in the known project environment:

```bash
docker compose exec -e REQUIRE_DB_TESTS=1 backend pytest -q
```

If using a fresh environment is practical, prefer:

```bash
docker compose -p advisor-ci-check up -d --build
docker compose -p advisor-ci-check exec -e REQUIRE_DB_TESTS=1 backend pytest -q
docker compose -p advisor-ci-check down -v
```

Do not claim the GitHub workflow itself passed until an actual GitHub Actions run is green.

## 16. Definition of Done

This task is complete only when:

- [ ] `.github/workflows/backend-qa.yml` exists.
- [ ] It runs on the required triggers.
- [ ] It uses Python 3.12.
- [ ] It starts `pgvector/pgvector:pg16`.
- [ ] PostgreSQL health checking works.
- [ ] Alembic upgrades a clean CI database to head.
- [ ] `REQUIRE_DB_TESTS=1` is enabled.
- [ ] The complete existing pytest suite runs.
- [ ] DB-required tests cannot silently skip because PostgreSQL is unavailable.
- [ ] `python -m compileall app tests` passes.
- [ ] `git diff --check` passes.
- [ ] No Ollama/GPU/live-model dependency exists.
- [ ] No production or academic logic was changed to obtain a green run.
- [ ] An actual GitHub Actions run finishes green.
- [ ] The final commit contains only CI-related changes unless an explicitly approved exception was necessary.

## 17. Expected Commit

Use a focused commit such as:

```text
ci: add backend regression workflow
```

Do not mix unrelated fixes into this commit.

## 18. Required Final Report

When finished, report exactly:

```text
Starting SHA:
Branch:
Commit SHA:
Commit message:

Files changed:

Workflow triggers:

Python version:
PostgreSQL/pgvector image:
Migration command:
Test command:

GitHub Actions run:
- URL or run identifier
- status
- duration

Pytest result:
- passed
- failed
- skipped
- errors

Any differences between local and CI runs:

Any remaining CI limitations:
```

If the workflow is not green, do not report the task as complete.

## 19. Final Rule

This task automates the tests that already exist.

It does **not** redesign QA, add new product behavior, or expand project scope.

The desired outcome is simple:

> Every important backend change should receive a trustworthy automatic regression result on GitHub.
