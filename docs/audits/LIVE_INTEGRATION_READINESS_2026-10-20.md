# CHECKPOINT — Live Integration Readiness

Project: Local Intelligent Academic Advisor
Date: 2026-10-20
Branch: feat/orchestration-grounded-advisor
HEAD: cbd791982a065b2eb0225ac9c38718fc41645927
Decision: BLOCKED for live end-to-end execution; CONDITIONAL for offline/team-pack preparation.

No live success is claimed. The only live probe reached application/RAG
discovery and stopped because required local services and a complete embedding
model cache were unavailable.

## Verification evidence

| Check | Result |
| --- | --- |
| B10 synthetic-pack tests | 12 passed |
| B11 academic golden suite | 9 passed, 39 explicit xfailed; no full-case golden PASS |
| Evaluator/oracle/manifest/repetition tests | 96 passed |
| B8/B9/recovery/localization/verdict/fingerprint tests | 97 passed |
| Full backend suite | 856 passed, 11 skipped, 39 explicit xfailed |
| Python compileall | Exit 0; inaccessible ignored pytest-cache directories were reported |
| Compose syntax | docker compose config --quiet passed |
| Scoped git diff check | Passed |
| Full Ruff | 5 unrelated pre-existing unused-import findings |

The full-suite Windows path assertion was corrected narrowly in
backend/tests/test_config.py by comparing Path values instead of a POSIX
string. The existing intentional rejection of two different academic roots
remains covered, and a same-root legacy-compatibility regression was added.

## Environment readiness

### Docker, PostgreSQL, migrations

- Docker client 29.6.2 is installed.
- Docker server is unavailable: the Linux engine pipe
  dockerDesktopLinuxEngine is not present. No container was started or
  modified.
- Compose parses and declares postgres and backend. The images are
  pgvector/pgvector:pg16 and intelligent-academic-advisor-backend.
- Container health cannot be queried while the daemon is unavailable.
- localhost:8000/health and localhost:8000/api/v1/ready are unreachable.
- Alembic revisions 0001 (pgvector extension) and 0002 (RAG source/chunk
  tables and vector index) are present. The host Python environment lacks the
  Alembic CLI; the Docker image installs it from backend/requirements.txt.
  Migration state was not verified.
- No migration, database reset, volume deletion, RAG ingestion, or data
  re-import was attempted.

Compose now mirrors /data/academic into the legacy
ACADEMIC_DATA_FOUNDATION_PATH variable as well as the explicit
ACADEMIC_DATA_PATH. This preserves the configuration conflict guard while
allowing an older local .env to coexist with the tracked normalized dataset.

### Configuration and mounts

The existing .env was read but not changed. Effective non-secret values are:

- configured Ollama model: qwen3.5:4b-q4_K_M;
- Ollama timeout: 60 seconds;
- model context: 8192;
- B8: unset / model-default / no output caps;
- B9: context budget off with no evidence or output reserve;
- legacy academic and document paths are relative to the backend/container
  convention, not the repository-root host convention.

The host guide now sets absolute per-process paths for synthetic students,
tracked academic data, official documents, and the embedding cache. The
existing .env is never overwritten. The backend mounts ./backend:/app and
./data:/data; evals/ is added only for an evaluator container run.

### RAG readiness

Offline source inspection found:

- 19 physical official-document files;
- 11 registry/recommended sources;
- 11/11 raw source paths and 11/11 extracted-text paths present;
- 3,712 prepared chunks across 11 sources;
- prepared chunks contain text/metadata but no embeddings, so they do not prove
  pgvector persistence;
- the local data/model-cache contains a BAAI/bge-m3 directory, but the live
  provider still attempted Hugging Face metadata/model resolution. The cache
  is incomplete for this runtime or insufficient for the current loader.

PostgreSQL extension state, rag_sources/rag_chunks row counts, vector
dimension, and an official-document retrieval result were not verified. No
official RAG evidence/citation can be claimed.

### Ollama readiness

- Ollama client 0.24.0 is installed.
- ollama list could not connect to a running server; the attempted local
  auto-start reported an access-denied log-file operation and timed out.
- /api/tags did not return a response.
- Actual loaded model name, digest, runtime version, and generation latency are
  unavailable.
- .env.example retains qwen3.5:9b-q4_K_M as the target; local .env selects the
  validated 4B development candidate. No model choice was silently changed.

## Dataset readiness

### Academic dataset

The tracked normalized dataset loads through the real adapter:

    path: data/academic/normalized/
    fingerprint: 9c36fd9d43fe486c89dc82dac720aae07713a734fb4c9281e37f6eb317eeb1cc
    source mode: NORMALIZED_DEVELOPMENT
    diagnostics: 49
    authority: non-authoritative

The provisioned external foundation's normalized files currently produce the
same fingerprint and diagnostic count, but that does not promote the data to
approved authority.

### Synthetic students and B10 matrix

- 8 synthetic personas and 8 synthetic repository rows are present.
- All 8 load through the real JsonStudentRepository; scoped course identity,
  chronology, attempt counts, GPA/credits, and registration checks pass.
- Synthetic IDs do not overlap the real student fixture.
- The matrix contains exactly 40 unique cases, B10-001 through B10-040.
- Tester ranges A, B, C, D, and E are contiguous and each contains 8 cases.
- Evaluation classes: 16 VERIFIED_STRUCTURAL, 20
  ACADEMIC_EXPECTATION_LIMITED, and 4 UNSUPPORTED_OR_REVIEW.
- No unsupported/review case asserts a definitive academic decision.
- The evaluator rejects mixed-persona batches before dependency execution and
  binds the selected profile through backend-owned ToolExecutionContext. The
  case schema is consumed directly; no manual conversion is used.

### B11 boundary

The 41-case B11 register reports 17 executed components and 24 blocked cases,
with 0 fully verified golden cases. It also records 10 expectation conflicts,
2 partial-component cases, 3 metadata conflicts, and 14 owner-review cases.
The 24 blocked B11 cases remain outside every verified academic correctness
claim. SOURCE_VERIFIED remains distinct from APPROVED.

## Live smoke-test outcome

| Test | Persona | Intended coverage | Outcome |
| --- | --- | --- | --- |
| B10-001 | SYN-R23-NEW-001 | course eligibility | BLOCKED |
| B10-002 | SYN-R23-NEW-001 | course information/prerequisites | BLOCKED |
| B10-008 | SYN-R23-PROGRESS-001 | degree progress/audit | BLOCKED |
| B10-025 | SYN-R23-CLOSE-001 | official-document RAG | BLOCKED |
| B10-028 | SYN-R23-PROGRESS-001 | Planning + RAG | BLOCKED |
| B10-006 | SYN-R23-PROGRESS-001 | Egyptian Arabic | BLOCKED |
| B10-022 | SYN-R23-NEW-001 | unknown course/clarification | BLOCKED |
| B10-021 | SYN-R23-CLOSE-001 | human review/incomplete data | BLOCKED |

Connectivity was attempted first with B10-001. The documented host command
initially failed at configuration validation because the existing .env legacy
academic path conflicted with the tracked-path override. After the narrow
guide/Compose correction, the runner loaded the application, discovered the
synthetic profile, and entered real RAG discovery, but the embedding provider
attempted unavailable Hugging Face resolution. The probe was stopped before
repeated network retries.

No tool execution, structured Planning decision, RAG citation, model
generation, final student-visible answer, independent oracle result, or
latency measurement was produced. The remaining seven cases were not started.
A three-repetition B5 subset was not run. No live case is counted as PASS, and
no safe fallback is counted as academic correctness.

## Academic safety verification

Offline evidence supports these structural claims:

- Planning remains the source of eligibility/audit facts; RAG is documentary
  and citation-bearing only.
- Backend-owned student identity and trusted academic fields cannot be
  supplied by model tool arguments.
- Unknown, incomplete, blocked, or conflicting academic data preserves
  uncertainty/review metadata rather than becoming yes/no.
- Partial tool failures preserve valid sibling Planning facts.
- Deterministic B1/B1.2 verdict-first and localized B6/B7 behavior is covered
  by the offline regression suite.
- B8/B9 effective defaults are unconfigured/off in the current .env; no live
  usage or context measurement was fabricated.

These are structural/offline claims, not approval of unresolved academic
policies or live Qwen answer quality.

## Privacy-safe reporting

- .env was inspected without copying secret or private endpoint values into
  this report.
- Synthetic persona IDs are fixture metadata, not real student identifiers.
- Generated evaluation reports remain under ignored results locations and are
  not proposed for commit.
- The existing evals/llm/results.json is an unrelated generated artifact and
  is excluded from the proposed scope.
- Team reports should retain bounded tool summaries, typed facts, independent
  classification, model/digest availability, latency/usage, and a
  secret-free reproduction command.

## Proposed scoped-commit inventory

No commit was made. The following is the candidate checkpoint implementation
scope after inspecting the current diffs:

    .env.example
    docker-compose.yml
    data/academic/README.md
    backend/app/api/deps.py
    backend/app/core/config.py
    backend/app/llm/__init__.py
    backend/app/llm/context_budget.py
    backend/app/llm/contracts.py
    backend/app/llm/providers/ollama.py
    backend/app/main.py
    backend/app/orchestration/__init__.py
    backend/app/orchestration/composition.py
    backend/app/orchestration/contracts.py
    backend/app/orchestration/orchestrator.py
    backend/app/orchestration/prompts/advisor.py
    backend/app/orchestration/verdicts.py
    backend/app/planning/repositories/adapters/academic_data_adapter.py
    backend/app/planning/repositories/adapters/academic_data_fingerprint.py
    backend/app/planning/repositories/adapters/academic_data_types.py
    backend/app/planning/repositories/adapters/academic_json_loader.py
    backend/app/tools/course_information.py
    backend/app/tools/eligibility.py
    backend/app/tools/errors.py
    backend/tests/llm/test_ollama.py
    backend/tests/llm/test_b8_controls.py
    backend/tests/llm/test_b9_context_budget.py
    backend/tests/llm/test_b9_usage.py
    backend/tests/orchestration/test_application_composition.py
    backend/tests/orchestration/test_b8_deadlines.py
    backend/tests/orchestration/test_b9_context_integration.py
    backend/tests/orchestration/test_localized_errors.py
    backend/tests/orchestration/test_offline_end_to_end.py
    backend/tests/orchestration/test_orchestrator.py
    backend/tests/orchestration/test_partial_tool_recovery.py
    backend/tests/orchestration/test_verdicts.py
    backend/tests/planning/test_academic_data_adapter.py
    backend/tests/planning/test_academic_data_fingerprint.py
    backend/tests/planning/test_academic_golden_cases.py
    backend/tests/test_config.py
    backend/tests/tools/test_course_information_tool.py
    backend/tests/tools/test_eligibility_tool.py
    docs/architecture/ADVISOR_ERROR_HANDLING.md
    docs/architecture/ADVISOR_RUNTIME_POLICY.md
    docs/data/BACKEND_INTEGRATION.md
    docs/planning/ACADEMIC_GOLDEN_CASE_COVERAGE.md
    docs/planning/TEAM_LIVE_TESTING_GUIDE.md
    evals/academic/golden_case_coverage.json
    evals/academic/synthetic_evaluation_cases.json
    evals/academic/synthetic_personas.json
    evals/academic/synthetic_students.json
    evals/orchestration/README.md
    evals/orchestration/adversarial_cases.json
    evals/orchestration/evaluator.py
    evals/orchestration/independent_oracle.py
    evals/orchestration/live_eval.py
    evals/orchestration/manifest.py
    evals/orchestration/test_b10_synthetic.py
    evals/orchestration/test_b9_usage.py
    evals/orchestration/test_evaluator.py
    evals/orchestration/test_independent_oracle.py
    evals/orchestration/test_manifest.py
    evals/orchestration/test_repetitions.py
    docs/audits/LIVE_INTEGRATION_READINESS_2026-10-20.md

These files are not safely separable by filename alone. Shared files with
multiple checkpoint layers include backend/app/core/config.py,
backend/tests/test_config.py, docker-compose.yml,
backend/app/orchestration/orchestrator.py,
backend/app/orchestration/composition.py,
backend/app/orchestration/contracts.py, backend/app/llm/contracts.py,
backend/app/llm/providers/ollama.py, backend/tests/orchestration/*,
evals/orchestration/evaluator.py, evals/orchestration/live_eval.py,
evals/orchestration/README.md, .env.example, and the academic adapter tests.
They require whole-file diff review before splitting into commits.

Project-reference files are shared across several earlier checkpoints and are
intentionally not included in the clean candidate list:

    docs/project/PROJECT_STATUS.md
    docs/project/PROJECT_LOG.md
    docs/decisions/Project_Decisions.md

The following existing/unrelated artifacts are preserved but excluded:

    docs/decisions/Desicions.md
    docs/audits/PLANNING_RAG_ARCHITECTURE_AUDIT.md
    docs/superpowers/plans/2026-09-28-local-llm-milestone-1.md
    docs/tasks/Backend_CI_Workflow_Task.md
    docs/tasks/Backend_QA_Regression_CI_Task_Omar.md
    docs/tasks/Frontend_Product_UX_Contract_v1.md
    docs/tasks/Local_LLM_Integration_Correction_and_Next_Steps.md
    docs/tasks/Local_LLM_Layer_Decisions_and_Implementation_Baseline.md
    docs/tasks/Orchestration_and_Grounded_Advisor_Response_Task.md
    evals/llm/results.json

## Recovery and next actions

1. Start Docker Desktop with the Linux engine, then run:

       docker version
       docker compose up -d --build
       docker compose ps
       Invoke-WebRequest http://localhost:8000/health
       Invoke-WebRequest http://localhost:8000/api/v1/ready

2. Verify migration and pgvector state without changing data:

       docker compose exec -T backend alembic current
       docker compose exec -T postgres psql -U advisor -d advisor -c "SELECT extname FROM pg_extension WHERE extname = 'vector'; SELECT count(*) AS sources FROM rag_sources; SELECT count(*) AS chunks FROM rag_chunks;"

3. Verify a complete locally provisioned BAAI/bge-m3 cache. Do not start
   ingestion until the provider reports model BAAI/bge-m3 and dimension 1024.
   Do not delete the PostgreSQL volume or re-import the prepared corpus
   without owner approval. If approved ingestion is required, the repository
   command is:

       docker compose exec -T backend python -m app.rag.ingestion.cli ingest-prepared --prepared-dir /data/academic_foundation/rag

4. Start Ollama on the Windows host and verify the configured model:

       ollama serve
       ollama list
       ollama show qwen3.5:4b-q4_K_M
       Invoke-RestMethod http://127.0.0.1:11434/api/tags

   If Ollama remains on the host while the backend runs in Docker, pass
   LLM_BASE_URL=http://host.docker.internal:11434 to the evaluator without
   committing it.

5. Re-run one profile-matched B10 case with three repetitions using the
   corrected path block in TEAM_LIVE_TESTING_GUIDE.md. Only after that
   succeeds should the team run the five eight-case ranges in smaller
   persona-matched batches. Inspect the B5 manifest and independent oracle;
   never count BLOCKED, SKIPPED, ACADEMIC_EXPECTATION_LIMITED, or
   UNSUPPORTED_OR_REVIEW as verified academic correctness.
