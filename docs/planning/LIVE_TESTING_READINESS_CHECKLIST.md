# Live End-to-End Testing — Operational Readiness Checklist

Companion to `TEAM_LIVE_TESTING_GUIDE.md` (full command reference). This page is the short
pre-flight list for the next phase. Nothing here was executed live from the development machine:
Docker/PostgreSQL and Ollama were unavailable there, so every live step below is **unverified until
run on the testing machine**.

## 0. What a clone does and does not contain

| In Git (clone has it) | Not in Git (bring it separately) |
|---|---|
| Backend, tracked Planning data `data/academic/`, synthetic student fixtures, 40-case matrix, evaluator | Official source PDFs (`data/academic_foundation/raw/documents`, 64 MB) |
| Foundation pipeline sources (`data/academic_foundation/`), pinned fingerprint | Prepared RAG corpus (`data/prepared_rag`, `data/academic_foundation/rag`) and the PostgreSQL volume with ingested chunks |
| `.env.example` | `.env`, the BGE-M3 cache (`data/model-cache`), Ollama models |

RAG ingestion and transfer: `RAG_Offline_Ingestion_and_Transfer_Runbook.md` (workspace root).
B10-001, B10-002 and B10-004 are Planning-only cases (`rag_expectation: NOT_APPLICABLE`) but the
live composition still builds the RAG retriever, so PostgreSQL/pgvector and the embedding model
must be reachable.

## 1. Code and data identity

```powershell
git fetch origin; git rev-parse HEAD; git status -sb                        # expected branch/HEAD
python data/academic_foundation/pipeline.py check-repro --mode head         # committed state reproduces
```

The tracked Planning dataset fingerprint must equal the pin
`c8d4d501df39a1cacc3b510926c69da811ca8997e41fe1dfd0f7f54f79a1c283`
(`evals/academic/golden_case_coverage.json`); the check above verifies it.
Record the system-prompt version (`advisor-system-v8`) from the report manifest.

## 2. Docker / PostgreSQL

```powershell
Copy-Item .env.example .env        # set POSTGRES_PASSWORD; never commit .env
docker compose up -d postgres
docker compose ps                  # postgres healthy
cd backend; alembic upgrade head   # or the compose backend entrypoint
Invoke-WebRequest http://localhost:8000/health
Invoke-WebRequest http://localhost:8000/api/v1/ready    # DB + pgvector only, NOT proof of RAG content
```

Re-run the DB-gated tests where PostgreSQL is reachable (they were skipped on the development
machine): `python -m pytest backend/tests -q` and expect the 11 DB skips to become runs.

## 3. Ollama

```powershell
ollama serve; ollama list          # the model named by LLM_MODEL must be listed
```

`LLM_MODEL` default `qwen3.5:9b-q4_K_M`, `LLM_BASE_URL=http://localhost:11434` (use a
container-reachable address if the backend runs in Docker). Record the exact model tag actually used;
the report stores `actual_response_models`.

## 4. Student dataset (synthetic only)

Set `STUDENT_DATA_PATH` to `evals/academic/synthetic_students.json` for the process, with
`ACADEMIC_DATA_PATH=data/academic` and the mirrored `ACADEMIC_DATA_FOUNDATION_PATH`
(TEAM_LIVE_TESTING_GUIDE section 3). Never point it at `data/students/students.json`.

## 5. Offline BGE-M3

The code reads the model from `EMBEDDING_CACHE_DIR` (`data/model-cache`). There is **no repository
flag that forces offline mode**; to guarantee no network access also set `HF_HUB_OFFLINE=1` and
`TRANSFORMERS_OFFLINE=1` in the environment and confirm
`data/model-cache/models--BAAI--bge-m3` exists. Verify with the existing embedding check
(`python -m app.rag.validation.verify_embedding` from `backend/`).

## 6. First live runs

```powershell
$e = "evals/academic/synthetic_evaluation_cases.json"
python evals/orchestration/live_eval.py --cases $e --case-id B10-001 --student-id SYN-R23-NEW-001 --repetitions 3 --output evals/orchestration/results/b10-001.json
python evals/orchestration/live_eval.py --cases $e --case-id B10-004 --student-id SYN-R23-PROGRESS-001 --repetitions 1 --output evals/orchestration/results/b10-004.json
python evals/orchestration/live_eval.py --cases $e --case-id B10-002 --student-id SYN-R23-NEW-001 --repetitions 1 --output evals/orchestration/results/b10-002.json
```

Results land in `evals/orchestration/results/` (git-ignored; never commit them).

## 7. What to inspect in a result

| Question | Field |
|---|---|
| Which tools were selected / run, in which round | `selected_tools`, `requested_tools_by_round`, `executed_tools`, `rejected_tool_calls`, `tool_selection_correct` |
| Did tool execution and trusted arguments hold | `tool_execution_success`, `trusted_arguments_integrity`, `facts_integrity`, `tool_authority_review_integrity` |
| Planning facts the answer was built from | `trusted_tool_summaries`, `academic_facts` |
| Final student-visible answer | `final_answer` (deterministic render, redacted) |
| Grounding | `grounding_status` (`GROUNDED`/`SAFE_FALLBACK`), `grounding_issues`, `fallback_occurred`, `narrative_quality` |
| Independent oracle | `independent_evaluation` (`classification`, `trusted_academic`, `raw_model`, `final_response`, `guard_classification`, `manual_review`) |
| Model/prompt identity | `actual_response_models`, `prompt_hashes`, `generation_settings`, manifest `prompt_version` |

**Raw (pre-guard) model answer.** Reports do not persist it by default (privacy contract). For ONE
diagnosis repetition add `--capture-model-answer`: each case then carries `answer_capture` with the redacted,
2,000-character-bounded, reasoning-stripped `pre_guard_answer`, the `post_guard_answer`, `grounding_issues` and
`fallback_applied`. Use it only to explain a `SAFE_FALLBACK`; do not enable it for routine runs.

**Where the time goes.** `timing_ms` (run level: app startup, discovery with `rag_discovery`, provider metadata,
cases total) and `latency_breakdown_ms` (case level: `setup`, `turn`, `provider_generation_total`,
`orchestration_tools_render_guard`) are written to every report; per-generation Ollama durations are in
`generation_usage`. Discovery no longer runs a vector search or eligibility probes unless a selected case needs them
(`discovery.rag_reason = discovery_not_required_by_selected_cases`).

**Which cases are worth running live.** `docs/planning/EVALUATION_CASE_MATRIX.md` classifies all 40 B10 cases
(`LIVE_DEFINITIVE`, `LIVE_REVIEW_LIMITED`, `LIVE_STRUCTURAL`, `NEEDS_RAG_CORPUS`, `OFFLINE_ONLY_FAULT`). The five
fault-injection cases cannot be induced by `live_eval.py` and must not be run live.

## 8. Reading results correctly

* **Structural correctness is not academic correctness.** `status` PASS/NEEDS_MANUAL_REVIEW describes
  tool routing, argument trust, fact preservation and grounding; `STRUCTURALLY_CONSISTENT_BUT_NARRATIVE_UNVERIFIED`
  means a human has not verified the narrative.
* **Do not repeat B10-001/B10-004 without a new hypothesis.** Their live behavior (single-tool and two-tool routing, trusted arguments, `HUMAN_REVIEW_REQUIRED` from the data state) is established; the next informative live step is the first rule-evaluated case after human review (see the matrix).
* **Expected outcomes today.** B10-001 (CSE121) is limited by data, not by the model: CSE121 prerequisite
  coverage is `UNKNOWN` (no reviewed "none" statement) and nothing is approved, so
  `HUMAN_REVIEW_REQUIRED`, `authoritative=false` is the correct result. B10-001 must select **only**
  `check_course_eligibility`; B10-004 must select both `check_course_eligibility` and
  `get_course_information`; B10-002 only `get_course_information`.
* B11 golden-case academic validation is **not complete** (explicit xfails remain visible); synthetic
  profiles and the development dataset are non-authoritative.
* A blocked, skipped or manually-reviewed repetition is never a verified PASS.

## 9. Known open items before declaring academic readiness

Human coverage reviews and approvals for 29 `UNKNOWN` courses (11 in R23/CAIE, including CSE121),
20 open data conflicts, corequisite review (`NOT_RECORDED` for every course), and the owner decision
on strict development-mode corequisite coverage — see `ACADEMIC_RULE_COVERAGE.md`.
