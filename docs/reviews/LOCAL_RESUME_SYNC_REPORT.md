# Local Resume Synchronization Report

Project: Local Intelligent Academic Advisor
Date: 2026-11-26
Clone: `C:\Users\Karim\Desktop\GP\intelligent-academic-advisor`
Branch: `feat/orchestration-grounded-advisor`
Mode: read-only audit. This file is the only file created. No checkout, pull,
reset, stash, clean, commit, push, service start/stop, download, migration,
ingestion, database reset or live evaluation was performed. No `.env` values,
passwords, private/Tailscale addresses or real student data are reproduced.

## 1. Local versus remote Git state

| Item | Value |
| --- | --- |
| Current branch | `feat/orchestration-grounded-advisor` |
| Local HEAD | `fb58a668d952141df161cfe1bd1afb2a7c24628f` |
| `origin/...` tracking ref | `fb58a668d952141df161cfe1bd1afb2a7c24628f` |
| Live remote (`git ls-remote`) | `fb58a668d952141df161cfe1bd1afb2a7c24628f` |
| Expected remote HEAD | `fb58a668d952141df161cfe1bd1afb2a7c24628f` |
| Ahead/behind | 0 / 0 (in sync) |
| Staged changes | none |
| Stashes | none |
| HEAD commit | `feat: consolidate advisor hardening and evaluation baseline` (2026-10-20) |

The HEAD commit contains all B1-B11 code, tests, fixtures and the committed
docs `LIVE_INTEGRATION_READINESS_2026-10-20.md`, `TEAM_LIVE_TESTING_GUIDE.md`,
`ADVISOR_RUNTIME_POLICY.md`, `ADVISOR_ERROR_HANDLING.md` and
`ACADEMIC_GOLDEN_CASE_COVERAGE.md` (63 files, +14,724/-255).

## 2. Existing dirty and untracked files (preserved, untouched)

Unstaged tracked changes:

| File | State | Notes |
| --- | --- | --- |
| `docs/decisions/Desicions.md` | deleted | Legacy misspelled decisions file; content superseded by `Project_Decisions.md`. |
| `docs/decisions/Project_Decisions.md` | modified (+/- ~380 lines) | Rewritten project-wide decisions. |
| `docs/project/PROJECT_LOG.md` | modified (+203) | Adds B3/B4 through B9 log entries. |
| `docs/project/PROJECT_STATUS.md` | modified (+261) | Adds sections 14-22 (B3/B4 through B9). |

Untracked:

- `docs/audits/PLANNING_RAG_ARCHITECTURE_AUDIT.md`
- `docs/superpowers/plans/2026-09-28-local-llm-milestone-1.md`
- `docs/tasks/Backend_CI_Workflow_Task.md`
- `docs/tasks/Backend_QA_Regression_CI_Task_Omar.md`
- `docs/tasks/Frontend_Product_UX_Contract_v1.md`
- `docs/tasks/Local_LLM_Integration_Correction_and_Next_Steps.md`
- `docs/tasks/Local_LLM_Layer_Decisions_and_Implementation_Baseline.md`
- `docs/tasks/Orchestration_and_Grounded_Advisor_Response_Task.md`
- `evals/llm/results.json` (generated artifact, 2026-10-07)
- `docs/reviews/LOCAL_RESUME_SYNC_REPORT.md` (this report, new)

All dirty files are documentation or generated artifacts. No code file is
dirty, so the code under test equals the remote HEAD. CRLF warnings appear for
the three modified reference docs (line-ending only, no action taken).

### Stale documentation and conflicts with current code

1. **PROJECT_STATUS.md header is stale.** It still states status date
   2026-10-13 and "Current verified code HEAD `a326bbe`". Actual HEAD is
   `fb58a66` (two commits later).
2. **"Uncommitted" claims are now false.** Local STATUS sections 14-22 and the
   LOG entries repeatedly say B1-B9 "remain uncommitted pending owner review".
   All of that code is committed in `fb58a66`. Only the reference docs
   themselves are uncommitted.
3. **B10 and B11 are absent from STATUS/LOG.** The local STATUS/LOG stop at
   B9. B10 (synthetic pack) and B11 (golden coverage) and the 2026-10-20 live
   readiness checkpoint exist only in the committed audit/guide docs.
4. **Phase table (STATUS section 1) is stale.** It describes Big Iteration 3
   as current and the next step as "cloud-hosted Qwen evaluation". Current
   state is B1-B11 offline-complete with live B10 smoke testing blocked.
5. **"Cloud-hosted Qwen" conflicts with locked decisions.** STATUS lines 33,
   560, 689 mention cloud-hosted Qwen inference, while `Project_Decisions.md`
   section 14 locks "local/self-hosted only". The `.env` currently points at a
   self-hosted remote Ollama host over Tailscale, which is consistent with
   self-hosting but should be described as such, not as "cloud".
6. **Model default in the team guide conflicts with the local `.env`.**
   `TEAM_LIVE_TESTING_GUIDE.md` section 5 says "`qwen3.5:9b-q4_K_M` by
   default" (true for `.env.example`), but the local `.env` selects
   `qwen3.5:4b-q4_K_M`. The readiness audit reports the 4B value correctly.
7. **Readiness audit HEAD.** `LIVE_INTEGRATION_READINESS_2026-10-20.md`
   records HEAD `cbd7919` and "No commit was made"; its candidate scope was
   then committed as `fb58a66`. Historically accurate, but it should not be
   read as the current HEAD.
8. **`Project_Decisions.md` section 10 (development order)** does not mention
   B10/B11 or the pending live smoke test; acceptable as high-level order but
   it is silent about the current gate.
9. **Golden test dependency on gitignored data is resolved.** B11 uses the
   tracked `evals/academic/golden_cases.json` and `data/academic/normalized/`.
   Remaining references to `data/academic_foundation` in tests
   (`test_config.py`, `test_rag_cli_compatibility.py`) are path-string tests
   only and do not need the ignored package.

## 3. Actual implementation status (code inspected at `fb58a66`)

Offline regression executed during this audit (no caches/bytecode written,
HF offline flags set): B10 synthetic, B11 golden, independent oracle,
manifest, repetitions, verdicts, partial recovery, B8 deadlines and config
tests: **169 passed, 39 xfailed**. The B4 fingerprint of
`data/academic/normalized/` was recomputed:
`9c36fd9d43fe486c89dc82dac720aae07713a734fb4c9281e37f6eb317eeb1cc`
(matches the documented value).

| Item | Implemented (code evidence) | Still unverified |
| --- | --- | --- |
| B1/B1.2 deterministic verdict rendering | `orchestration/verdicts.py` (1,682 lines). `Orchestrator._response` always builds `AdvisorAcademicFacts` from executions and renders student text via `render_advisor_response`; LLM text is only a `supplementary_explanation` from an allowlist. `rendered_verdicts` added to the response. | Live Qwen prose quality, language-template quality on real model output. |
| B2 independent oracle | `evals/orchestration/independent_oracle.py` imports only contracts/facts; no eval module imports `protect_advisor_text`. Runtime grounding is recorded as observation only. | Original 12 CSE362 audit statements are not available; a labeled substitute corpus is used. |
| B3/B4 academic paths and fingerprint | `academic_data_adapter.py`, `academic_data_fingerprint.py`; explicit `ACADEMIC_DATA_PATH`, `NORMALIZED_DEVELOPMENT` mode, conflict guard between `ACADEMIC_DATA_PATH` and legacy `ACADEMIC_DATA_FOUNDATION_PATH`. Fingerprint recomputed and matches. | Authoritative (verified) dataset still not approved; data remains non-authoritative. |
| B5 manifests and repetitions | `evals/orchestration/manifest.py` (`orchestration-run-manifest-v1`); `live_eval.py --repetitions` default 3; aggregation excludes BLOCKED/SKIPPED from denominators, pass@one / pass@all; a BLOCKED repetition skips the rest. | Never produced from a live run. |
| B6/B7 error handling and recovery | `_validate_batch`: trusted-field injection is batch-level rejection; ordinary schema/course errors are per-call rejections with sibling execution and one repair. Provider failures, deadline expiry and context-budget failures all route through `_response` with existing executions, so **completed tool results are no longer hidden by a timeout**. Localized typed tool errors. | Live provider-timeout behavior with a real model. |
| B8 runtime controls | `AdvisorOrchestrationLimits.from_settings`: whole-turn deadline, phase output caps, thinking policy; Ollama narrows per-request timeout. All default unset. | No numerical values approved; soft (non-cancelling) deadline. |
| B9 usage metrics and context budget | `llm/context_budget.py`, `GenerationUsage` parsing in `providers/ollama.py`; mode `off` by default, `diagnostic`/`enforce` optional. | No live token counts measured; heuristic estimator not calibrated. |
| B10 synthetic personas and 40 cases | `evals/academic/synthetic_{students,personas,evaluation_cases}.json`; 40 cases (16 VERIFIED_STRUCTURAL, 20 ACADEMIC_EXPECTATION_LIMITED, 4 UNSUPPORTED_OR_REVIEW); profile binding via `--student-id` and `ToolExecutionContext`. Offline tests pass. | No live case has ever executed. |
| B11 golden coverage | `golden_case_coverage.json`: 41 cases, 17 executed, 24 blocked, **0 fully verified**, 10 expectation conflicts, 14 owner-review. | All academic correctness claims remain limited. |

Prior audit findings (2026-10-18, `cbd7919`) versus current code:

| Prior finding | Status |
| --- | --- |
| Grounding guard weak | Mitigated by design: guard is now a secondary diagnostic; student-visible decisions come only from deterministic rendering (B1/B1.2). Guard itself not strengthened. |
| Evaluator shared the guard as oracle | Addressed (B2). |
| Timeout hid tool results | Addressed (B1 + B8): failure paths render completed facts. |
| Whole-batch rejection | Addressed (B6), except deliberate batch rejection for trusted-context injection. |
| Tests needed gitignored `data/academic_foundation` | Addressed (B3/B4, B11 tracked fixtures). |

### LLM, Ollama, orchestrator, Planning, RAG and tool composition

- **LLM/Ollama:** single provider `providers/ollama.py` behind `LLMProvider`;
  `httpx.Client` created in app lifespan with `LLM_TIMEOUT_SECONDS`.
- **Orchestrator:** bounded loop (3 tool rounds, 5 executions, one repair,
  duplicate-call protection), backend-bound student identity.
- **Planning:** static dependencies (`build_advisor_static_dependencies`) built
  once at app startup from the tracked normalized dataset; no DB needed.
- **RAG:** `rag/provider.get_retriever` builds a `PgVectorRetriever` with a
  `LazyEmbeddingProvider`; SQLAlchemy session is lazy, so no DB connection or
  embedding load happens unless a search is executed.
- **Embedding loader:** `SentenceTransformer(model, cache_folder=...)` with no
  `local_files_only`; without `HF_HUB_OFFLINE=1` it contacts Hugging Face
  even when the cache is present. This explains the 2026-10-20 probe stall.
- **Tool composition:** `build_academic_tool_registry` registers eligibility,
  course information, degree audit and RAG search tools with a shared
  `ToolExecutionContext`.

## 4. Docker / PostgreSQL readiness

| Check | Result |
| --- | --- |
| Docker client | 29.6.2 installed |
| Docker engine | **Unavailable**: `dockerDesktopLinuxEngine` pipe missing; context `desktop-linux` |
| `com.docker.service` | Stopped |
| WSL distro `docker-desktop` | Stopped |
| Containers / health | Cannot be listed (no daemon) |
| Ports 5432 / 8000 | Not listening |
| PostgreSQL + pgvector | Not verifiable; image `pgvector/pgvector:pg16` declared in compose with healthcheck |
| Alembic | Revisions `0001_enable_pgvector`, `0002_create_rag_storage` present; host Python lacks the Alembic package (it is installed in the backend image); current DB revision unknown |
| RAG tables (`rag_sources`, `rag_chunks`) | Unknown row counts/dimension |

## 5. Ollama / Qwen readiness

| Check | Result |
| --- | --- |
| Configured model (`.env`) | `qwen3.5:4b-q4_K_M` (`.env.example`: `qwen3.5:9b-q4_K_M`) |
| Configured timeout | 60 s |
| Configured context | `LLM_NUM_CTX` not set in `.env`, so code default 8192 applies |
| B8/B9 | Not set: no turn deadline, no output caps, model-default thinking, context budget `off` |
| Configured endpoint | `.env` `LLM_BASE_URL` targets a **remote self-hosted host on a Tailscale-range address** (port 11434), not localhost. Address not reproduced. |
| Configured endpoint reachability | `/api/version` and `/api/tags` **timed out** |
| Tailscale | Service running, 2 peers, **0 online** — the remote Ollama host is offline |
| Local Ollama | Client 0.24.0 installed; no server running on 127.0.0.1:11434 |
| Local model inventory (on-disk manifests) | Only `qwen2.5:1.5b` and `qwen2.5-coder:7b` (~5.3 GB). **Neither `qwen3.5:4b-q4_K_M` nor `qwen3.5:9b-q4_K_M` is present locally.** |
| Model digest / runtime version | Unavailable |

## 6. RAG readiness

| Check | Result |
| --- | --- |
| Official documents | `data/academic_foundation/raw/documents/` present, 19 files (ignored path) |
| Prepared corpus | `data/academic_foundation/rag/` (`chunks.jsonl`, `chunk_manifest.json`, `source_registry.json`) and `data/prepared_rag/` present; no embeddings in prepared chunks |
| bge-m3 cache | `data/model-cache/models--BAAI--bge-m3`: `refs/main` → snapshot `5617a9f…` with `pytorch_model.bin` (2.27 GB), tokenizer, sentencepiece, `modules.json`, `1_Pooling/config.json`, `sentence_bert_config.json`; all symlinks resolve. A second snapshot (`refs/pr/130`) holds `model.safetensors`. |
| Cache completeness | **Appears complete for sentence-transformers offline loading** (all files a `SentenceTransformer` load needs are present). Not load-tested in this audit. The earlier failure was online revision resolution, not missing files. |
| pgvector index state | Unknown (engine down) |
| Official RAG evidence/citation | Not claimable |
| `.env` path convention | `DOCUMENTS_PATH`, `EMBEDDING_CACHE_DIR`, `ACADEMIC_DATA_FOUNDATION_PATH` use backend-relative `../data/...`; the guide overrides them with absolute per-process values for host runs. `.env` has no `ACADEMIC_DATA_PATH` or `STUDENT_DATA_PATH` (defaults apply: real `data/students/students.json`, which must be overridden for B10). |

## 7. B10-001 prerequisites

Case definition (`evals/academic/synthetic_evaluation_cases.json`) confirmed:

| Field | Value | Expected | OK |
| --- | --- | --- | --- |
| `persona_id` | `SYN-R23-NEW-001` (R2023, CAIE, empty history) | SYN-R23-NEW-001 | yes |
| `expected_tool` | `check_course_eligibility` | same | yes |
| `expected_arguments.course_code` / `course_code` | `CSE121` | CSE121 | yes |
| `rag_expectation` | `NOT_APPLICABLE` | same | yes |
| `authority_expectation.planning` | `NON_AUTHORITATIVE` (fact field `authoritative: false`) | same | yes |
| `evaluation_class` | `ACADEMIC_EXPECTATION_LIMITED` (B11 ref `GT23-002`) | — | note: a PASS is not verified academic correctness |
| `requires` | not present | — | — |

Runner (`evals/orchestration/live_eval.py`):

- `--repetitions` defaults to 3; `--case-id B10-001 --student-id
  SYN-R23-NEW-001` is the profile-matched selection. Three repetitions are
  supported; if one repetition is BLOCKED the remaining ones are recorded as
  SKIPPED (`previous_repetition_blocked`).
- Output: `--output` path (guide uses
  `evals/orchestration/results/b10-001.json`, gitignored); default is
  `evals/orchestration/results/orchestration-<UTC>.json`. Top level:
  `schema_version` (`orchestration-live-eval-v3`), `status`, `model`,
  `generated_at`, `discovery`, `cases[]` (per repetition, with
  `repetition_index`, `persona_id`, `latency_ms`, `provider_call_latencies_ms`,
  `generation_usage`, `academic_facts`, `grounding`,
  `independent_evaluation`), `summary` (incl. `repetitions`) and `manifest`.
- Manifest (`orchestration-run-manifest-v1`) fields include: repository
  (`commit_sha`, `working_tree_dirty`), model (`configured_model`,
  `ollama_model_name`, `ollama_digest`, `ollama_runtime_version`,
  `actual_response_models`, `num_ctx`, `sampling`, `thinking_policy`,
  `generation_caps`, `turn_timeout_seconds`, `context_budget`),
  `academic_data` (`source_mode`, `version`, `revision` fingerprint,
  `non_authoritative`), prompt (`advisor_prompt_version`, `prompt_hash_scope`),
  case set (`case_schema_version`, `selected_case_ids`, `selection_mode`,
  `repetitions_per_case`), `environment` (python/platform),
  `started_at`/`ended_at`, `unavailable_dependencies`, `usage_metrics`, and
  `metadata_unavailable` flags.
- Note: `working_tree_dirty` will be `true` because of the dirty docs.

### Does the runner do unnecessary RAG discovery for Planning-only cases?

**Yes.** `_discover()` always calls `_discover_rag()` after selecting the
profile, regardless of the selected cases. `_discover_rag()` runs a real
`RAGService.search` for regulation evidence, which loads bge-m3 (2.27 GB on
CPU) and then queries pgvector. Its result is only consumed by
`_missing_prerequisites()` for cases listing `rag_available` in `requires`, and
**none of the 40 B10 cases lists `requires`**, so for B10 the probe is purely
diagnostic (it feeds `discovery.rag_available/rag_reason` and the manifest's
`unavailable_dependencies`). Any exception is caught and reported as
`dependency_unavailable`, so it does not block B10-001 by itself, but:

- without `HF_HUB_OFFLINE=1` it attempts Hugging Face resolution and can stall
  on network retries (the 2026-10-20 probe was stopped here);
- with the DB down it still pays the full embedding-model load before failing.

Per case, `_run_case` opens a request-scoped RAG service, but the DB session
and embedder are lazy, so B10-001 itself only touches RAG if the model chooses
the search tool. Discovery also executes `check_course_eligibility` probes
(offline, Planning-only) to fill template courses. No change was made.

Inference (not executed): B10-001 could in principle run host-side with only a
reachable Ollama serving `qwen3.5:4b-q4_K_M`, with RAG recorded as unavailable.
The guide's full-stack path (Docker/PostgreSQL) remains the intended setup.

## 8. Blockers

| # | Blocker | Class | Blocks B10-001? |
| --- | --- | --- | --- |
| 1 | Docker Desktop Linux engine / service / WSL distro stopped | Infrastructure | Not strictly (Planning-only), but blocks the documented path, RAG and all DB checks |
| 2 | Configured remote Ollama host offline (Tailscale peer offline; endpoint timed out) | Infrastructure | **Yes** |
| 3 | No local Ollama server and no `qwen3.5:4b` / `9b` model locally | Infrastructure | Yes, if falling back to local Ollama (model download needs owner approval) |
| 4 | Embedding loader not offline-safe (no `local_files_only`; guide does not set `HF_HUB_OFFLINE`) | Configuration | Stall risk during discovery |
| 5 | Runner always performs RAG discovery even for Planning-only selections | Implementation | Indirectly (cost / stall) |
| 6 | `.env` lacks `ACADEMIC_DATA_PATH` / `STUDENT_DATA_PATH`, legacy relative paths | Configuration | Handled by guide's per-process overrides; must not run with real students file |
| 7 | Migration state / pgvector rows / vector dimension unknown | Infrastructure | No (needed for RAG cases) |
| 8 | Model choice 4B vs 9B undecided; guide text inconsistent | Configuration | No, but manifest must record the actual model |
| 9 | Normalized data non-authoritative; B11 0 fully verified, 24 blocked; B10-001 is `ACADEMIC_EXPECTATION_LIMITED` | Academic-data limitation | No, but limits what a PASS means |
| 10 | Reference docs stale and uncommitted (STATUS/LOG/Decisions) | Documentation | No |

## 9. Exact recommended next actions

1. **Bring up the LLM endpoint (choose one, owner decision):**
   a. Power on / reconnect the self-hosted Ollama host so its Tailscale peer is
      online, then verify read-only from this machine:
      `Invoke-RestMethod <LLM_BASE_URL>/api/tags` and confirm
      `qwen3.5:4b-q4_K_M` is listed with a digest; or
   b. Run Ollama locally (`ollama serve`) and, only with approval, pull
      `qwen3.5:4b-q4_K_M`; then override `LLM_BASE_URL=http://127.0.0.1:11434`
      per process (do not edit `.env`).
2. **Start Docker Desktop (Linux engine)**, then `docker version`,
   `docker compose up -d postgres` (or the full stack), `docker compose ps`,
   and the read-only checks from the readiness audit
   (`alembic current`, `pg_extension`, `rag_sources`/`rag_chunks` counts).
   Do not run ingestion or `down -v` without approval.
3. **Set offline embedding flags for every live run:**
   `$env:HF_HUB_OFFLINE="1"` and `$env:TRANSFORMERS_OFFLINE="1"`, alongside the
   guide's `STUDENT_DATA_PATH`, `ACADEMIC_DATA_PATH`,
   `ACADEMIC_DATA_FOUNDATION_PATH`, `DOCUMENTS_PATH`, `EMBEDDING_CACHE_DIR`
   overrides, so the bge-m3 cache is used without network resolution.
4. **Optionally verify embedding load once** (read-only, offline flags set):
   `python -m app.rag.validation.verify_embedding` from `backend/` and confirm
   model `BAAI/bge-m3`, dimension 1024.
5. **Re-run offline gates** before the live run:
   `python -m pytest ../evals/orchestration/test_b10_synthetic.py tests/planning/test_academic_golden_cases.py -q`
   and recompute the fingerprint (expected `9c36fd9d…eb1cc`).
6. **Run B10-001 with three repetitions** using the guide's host command
   (section 5) plus step 3 flags:
   `python evals/orchestration/live_eval.py --cases evals/academic/synthetic_evaluation_cases.json --case-id B10-001 --student-id SYN-R23-NEW-001 --repetitions 3 --output evals/orchestration/results/b10-001.json`.
   Inspect `manifest` (model/digest, fingerprint, `working_tree_dirty`),
   per-repetition `independent_evaluation`, and `summary.repetitions`. Treat a
   PASS as structural only (class `ACADEMIC_EXPECTATION_LIMITED`).
7. **Follow-up implementation (separate, needs approval):** make
   `_discover_rag()` conditional on any selected case requiring
   `rag_available` (or add a skip flag), and pass `local_files_only` / honor an
   offline setting in `SentenceTransformerEmbeddingProvider`.
8. **Documentation sync (separate, needs approval):** update
   `PROJECT_STATUS.md` header to `fb58a66`, remove "uncommitted" wording for
   B1-B9, add B10/B11 and the 2026-10-20 readiness checkpoint, replace
   "cloud-hosted Qwen" with "self-hosted remote Ollama", fix the guide's model
   default sentence, decide on deleting `Desicions.md`, then commit the docs.
