# Project Status

**Project:** Local Intelligent Academic Advisor
**Status date:** 2026-12-14
**Repository:** `karimsamer100/intelligent-academic-advisor`
**Integration branch:** `main` (all feature work is merged there through pull requests; CI runs on every PR)

---

## 0. Current state (2026-12-14)

```text
Academic Data Foundation      DONE / open items being fixed (missing ASUx11/12/48, open conflicts)
Backend + Planning + RAG      DONE
Orchestration + responses     DONE (Gemini, composed mode; human review REV-01..12 passed)
Chat API / Persistence        DONE (Postgres; history kept CHAT_HISTORY_RETENTION_DAYS, default 180)
Sign-in, roles, SIS import    DONE (demo accounts, Bearer token, failed sign-in throttling)
Advisor review cases          DONE (queue with search/sort, reply thread, private notes)
Semester plan board           DONE (GET /student/plan/options, POST /student/plan/check)
Frontend                      DONE (redesign merged, wired to the real API, EN + AR/RTL)
CI                            DONE (.github/workflows/ci.yml: Postgres migrations, backend, evals, frontend build)
Deployment guide              docs/deployment.md
Final end-to-end test         PENDING (incl. live Gemini chat -> ask advisor -> reply)
Evaluation report / defense   DEFERRED
```

Sections 1 onwards are the historical record up to 2026-11-29 and are kept as written.

---

## 1. Current Phase

The core backend foundations are integrated.

```text
Academic Data Foundation      DONE / known unresolved academic items remain
Backend Foundation            DONE
Planning Engine               DONE
RAG Pipeline                  DONE
Local LLM Foundation          DONE
Real Local LLM Validation     DONE
Pre-Orchestration Hardening   DONE
Orchestration                 COMPLETE OFFLINE / LIVE QWEN EVALUATION PENDING
Final Grounded Responses      CHECKPOINT 2 + ITERATION 3 VERIFIED OFFLINE / LIVE QUALITY PENDING
Grounding / Evaluation V3     VERIFIED OFFLINE / LIVE QWEN EVALUATION PENDING
Chat API / Persistence        NOT STARTED
Frontend Implementation       DESIGN IN PROGRESS
CI Workflow                   NOT IMPLEMENTED YET
```

**Immediate technical phase:** Big Iteration 3 is complete and stopped for
review. The next iteration is limited to cloud-hosted Qwen evaluation and
benchmarking; do not begin it without explicit project-owner approval.

---

## 2. Core Architecture

```text
Student
  ↓
Web App
  ↓
Backend / Orchestrator
  ├─ Trusted Student Context
  ├─ Planning Engine
  ├─ RAG
  └─ Local LLM
  ↓
Grounded student-facing response
```

Locked responsibility split:

- **LLM:** conversation, intent understanding, clarification, tool selection, explanation.
- **Planning Engine:** deterministic academic decisions.
- **Structured academic data:** computational academic truth.
- **RAG:** official textual evidence and citations.
- **Trusted student context:** student-specific facts.
- **Human advisor:** unresolved / exceptional cases.

The LLM must not override deterministic academic truth.

---

## 3. Current Backend / Planning / RAG State

### Backend

Implemented:

- Python + FastAPI
- PostgreSQL
- pgvector
- SQLAlchemy
- Alembic
- Docker Compose
- central typed configuration
- structured errors and logging
- health/readiness infrastructure

### Planning Engine

Implemented deterministic capabilities include:

- eligibility
- degree audit
- program progress
- semester validation
- candidate generation
- ranking
- single-semester planning
- multi-semester planning
- what-if evaluation
- UEL progress evaluation
- provenance / decision trace
- fail-closed handling for unknown academic truth

Planning scope is currently **frozen** unless a real integration need requires a change.

### RAG

Implemented:

- extraction / cleaning / chunking
- metadata
- local embeddings
- PostgreSQL + pgvector persistence
- filtered retrieval
- citation-ready results
- regulation/program scoping
- RAG scope hardening for general documents
- per-course corequisite coverage fix
- LLM-facing language filter removed

Known retrieval decisions should remain evaluation-driven; do not invent a similarity threshold without evidence.

---

## 4. Local LLM State

### Provider architecture

Implemented:

```text
caller
  ↓
LLMService
  ↓
LLMProvider
  ↓
OllamaProvider
  ↓
Ollama
  ↓
Qwen
```

FastAPI owns one shared `httpx.Client`; the provider reuses it and application shutdown closes it.

### Current validated model

Validated development candidate:

```text
qwen3.5:4b-q4_K_M
```

Validated remotely on Omar's laptop through a private network connection.

The original stronger target remains:

```text
qwen3.5:9b-q4_K_M
```

The 4B model is a validated development candidate; it has not permanently replaced 9B.

Do not commit private network addresses. Runtime endpoints belong in `.env`.

### Current runtime policy

```text
Runtime: Ollama
LLM_NUM_CTX: 8192 default
Normal generation: model default thinking
Structured generation: think=false
```

8K and 16K runtime context settings were successfully probed. Practical semantic retention was validated at roughly 4K prompt tokens; full 8K semantic retention has not been benchmarked.

### Current Planning/RAG tool set

Checkpoint 1 adds the fourth read-only Planning-facing tool:

```text
check_course_eligibility
degree_audit
get_course_information
search_official_documents
```

get_course_information accepts only course_code, resolves regulation and
program from trusted student context, and returns static typed course facts
without evaluating student history. Its projection preserves scoped identity,
name, credit hours, the complete typed prerequisite expression when available,
rule IDs, provenance, approval/verification state, data-source metadata, and
explicit incomplete/unavailable/unsupported coverage.

The current normalized development data is still non-authoritative. The
current corequisite artifact does not expose complete typed corequisite
definitions, so the new tool reports corequisites as unavailable rather than
claiming that none exist.

The versioned advisor prompt routes standalone course facts and prerequisites
to get_course_information, student-specific registration questions to
check_course_eligibility, and policy/document wording to RAG. It permits
compound use only when each tool serves an independently requested
responsibility.

Trusted academic/student fields are server-controlled and are not accepted from the LLM as authoritative input.

Current RAG tool exposes only:

```text
query
document_types
```

Trusted regulation/program scope is injected by the backend.

### Tool hardening already completed

- course-code normalization at the tool boundary
- canonical Planning identities preserved internally
- compact LLM-facing Planning projections
- RAG general-document scope fix
- per-course corequisite coverage
- safe expected/unexpected tool-error boundary
- existing services are injected into tool composition
- static course-information projection with preserved AND/OR expression trees
- explicit Planning-first routing for course facts versus policy evidence

---

## 5. Live LLM Validation Results

Last reported live evaluation:

```text
Status:               PASS
Failures:             0
Tool selection:       13 / 13
Valid tool arguments: 13 / 13
Structured JSON:       2 / 2
Semantic matches:      2 / 2
```

Validated:

- English
- Arabic
- mixed Arabic/English
- eligibility routing
- degree-audit routing
- official-document search
- ambiguous academic requests
- out-of-scope requests
- trusted-student-data boundary
- structured JSON
- context probes
- thinking-mode probes

Important limitation:

> These tests validated understanding, tool selection, arguments, structured output, and runtime behavior. They did **not** execute the complete tool → final grounded answer loop.

### Reported performance on the validated 4B host

Tool-selection evaluation:

```text
Mean latency: ~23.13 s
Min latency:  ~15.83 s
Max latency:  ~44.65 s
```

Structured JSON:

```text
Mean latency: ~7.34 s
Min latency:  ~5.84 s
Max latency:  ~8.83 s
```

Representative generation speed:

```text
~6.7–8.3 tokens/sec
```

One transient Ollama worker crash was observed and recovered after restart. Treat this as a runtime-reliability concern to monitor, not as a proven application-code defect.

---

## 6. Regression / QA State

Last reported local regression after the LLM/RAG hardening:

```text
Full backend: 650 passed
RAG:          56 passed
LLM:          53 passed
Tools:        57 passed
Planning:     430 passed
Compileall:   passed
git diff --check: passed
```

A populated-database RAG test-isolation issue was fixed by isolating test rows with:

```text
official_status="TEST_ONLY"
```

Current repository HEAD includes that test-only fix.

Bounded multi-tool orchestration V2 is now implemented offline. The current
defaults are a maximum of 3 tool rounds and 5 total tool executions per user
turn. Tool batches are validated before execution, repeated calls are rejected,
trusted student context remains backend-owned, and ordered provider-neutral
execution records/transcripts preserve each tool result. These are current
implementation limits, not a new permanent product decision.

Backend QA/regression work has already been carried out substantially.

Checkpoint 1 deterministic verification on 2026-10-09:

```text
Commit:                         dfb1323514baa2a5909decd86183f0af58082559
Push:                           origin/feat/orchestration-grounded-advisor
Orchestration focused tests: 11 passed
LLM + tool regression:       110 passed
Full local backend:          650 passed, 10 skipped, 1 pre-existing failure
Compileall:                  passed
```

The full local-suite failure is the existing Windows path assertion in
`tests/test_config.py`; the orchestration change does not touch configuration.
The remote Ollama server was unavailable, so no live orchestration evaluation
was run or claimed. Checkpoint 1 is complete; the later Docker-required
regression is recorded below.

Orchestration Checkpoint 2 offline composition verification on 2026-10-09:

```text
Commit:                             af7cfec990decc7400ae1395281a2ec8f41ca2af
Push:                               origin/feat/orchestration-grounded-advisor
Composition + orchestration tests: 18 passed
LLM + tool regression:             110 passed
Combined focused run:              128 passed
Docker DB-required backend:        668 passed
Compileall:                        passed
Ruff for changed Python files:     passed
```

The composed application now reuses app-owned Planning and Academic Data
dependencies, injects the request-scoped RAG service, and exercises real
eligibility, degree-audit, and RAG tools with deterministic fake providers.
Normalized development data remains non-authoritative; incomplete and
human-review outcomes remain explicit. The remote Ollama server was not
contacted, so live final-answer quality remains pending.

Live grounded-response evaluation remains pending.

Orchestration evaluation harness verification on 2026-10-09:

```text
Harness commit:                     0fa4c5ec02ec4b180780241e5560b386c925ede3
Narrative grading fix:              493d384c587419b9ccd79cfce486e350883fb2ec
Citation/language grading fix:      c82f0f04d33d4519ced0cf953f932f4ef94536ee
Report redaction fix:               9a91e0a5fb6f519682d3633ffb4679d47cca2a2d
Evaluator tests:                    17 passed
Focused orchestration/LLM/tools:   128 passed
Docker DB-required backend:        668 passed
Compileall:                        passed
Ruff for changed Python files:     passed
```

The non-CI harness uses real application composition and real Planning/RAG
dependencies when run later. It was not run against Ollama in this checkpoint.
The report persists redacted prompts and answers; original prompts are retained
only in memory for the request sent to the LLM. The runner CLI import path was
verified offline. Live grounded-response evaluation remains pending, and no
final grounded-response quality approval has been granted.

Bounded multi-tool orchestration V2 verification on 2026-10-09:

```text
Production commit:                  b13e704697f79009d279b339aa0ba652a7d9b5ec
Evaluation commit:                  c9aa843330638f9b9e48981a912cc30232273f6e
Focused backend LLM/tools/orchestration: 146 passed
Evaluator tests:                    27 passed
Docker DB-required backend:         686 passed
Compileall:                         passed
Ruff for changed Python files:      passed
```

The V2 evaluator preserves the earlier real Qwen report as the baseline and
adds bounded multi-tool history, zero-evidence distinction, source/page and
degree-audit consistency checks, Arabic technical-token handling, and
case-ID selection. The live Ollama server was not contacted during this work.
Live grounded-response evaluation remains pending; no final grounded-response
quality approval has been granted.

**Remaining QA infrastructure gap:** GitHub Actions CI workflow is not yet present; `.github/workflows/` currently contains only `.gitkeep`.

Course-information Checkpoint 1 verification on 2026-10-13:

~~~text
Implementation commit:                         c596e7f039bba6ab3a5a7e689a64fe3a6da80d2c
Focused backend tools/planning/orchestration/llm: 588 passed, 1 skipped
Deterministic orchestration evaluator:          29 passed
Full local backend:                             687 passed, 11 skipped, 1 pre-existing failure
Changed-file Ruff:                              passed
Compileall:                                     passed
Docker DB-required backend:                     not run; Docker API unavailable
Live Ollama evaluation:                         not run by checkpoint scope
~~~

The local full-suite failure is the pre-existing Windows path assertion in
`tests/test_config.py`; Checkpoint 1 does not modify configuration. Full Ruff
still reports five unrelated pre-existing unused-import findings. `git
diff --check` also reports the pre-existing trailing whitespace in the dirty
`docs/decisions/Project_Decisions.md` change. The Docker/PostgreSQL
`REQUIRE_DB_TESTS=1` regression could not run because the Docker Desktop Linux
engine pipe was unavailable. No live Ollama evaluation was run.

Checkpoint 1 is complete for review. Checkpoint 2 remains deferred:
grounded final-answer validation, degree-audit projection redesign,
cross-tool citation validation, frontend response-schema redesign, and
answer-repair/claim-verification pipelines.

Course-information projection safety follow-up verified on 2026-10-13:

~~~text
Fix commit:                                  15d7e2aa0b93e43ba5fe21e76904e86eb1626949
Focused course-information tests:             13 passed
Focused backend tools/planning/orchestration/llm: 590 passed, 1 skipped
Deterministic orchestration evaluator:        29 passed
Full local backend:                           689 passed, 11 skipped, 1 pre-existing failure
Docker DB-required backend:                   701 passed
Changed-file Ruff:                            passed
Compileall:                                   passed
Scoped git diff --check:                      passed
~~~

The follow-up hardens the static course-information projection without
changing Planning algorithms, academic data, RAG retrieval, or orchestration
budgets. A complete empty rule set or a rule with a missing/unsupported
expression is not reported as complete prerequisite coverage. Top-level
`authoritative` now means the complete course-information response and also
requires available corequisite coverage plus approved, source-verified
course/rule data. SOURCE_VERIFIED remains distinct from APPROVED, and no
eligibility or human-review fields are derived from this authority signal.
The full local failure and five full-Ruff findings remain the pre-existing
issues recorded above; the dirty working-tree diff check still reports only
the unrelated Project_Decisions.md whitespace. Checkpoint 2 remains deferred.

---

## 7. Known Academic / Product Limitations

Do not guess fixes for these.

### Regulation 2018

`R18-016` remains an academic-data / sign-off gap related to identifying the correct "Faculty requirements" membership.

This is not a Planning bug.

### Academic authority

Development data can be source-verified while still pending formal academic approval.

Never equate:

```text
SOURCE_VERIFIED == APPROVED
```

### Live term offerings

Recommended semester placement is not the same as actual term offering.

### Final advisor answers

The offline bounded multi-tool grounded response loop is implemented and
deterministic tests pass. Real Ollama final-answer quality remains unevaluated.

---

## 8. Current Team Work

### Karim / project integration

Current focus:

- Local LLM work is validated.
- Orchestration Checkpoint 2 and Big Iteration 3 application composition,
  trusted facts, grounding protection, and evaluator V3 are verified offline;
  real Qwen final-response evaluation remains pending until the next approved
  iteration.
- Orchestration implementation checkpoint:
  `user → LLM → tool execution → Planning/RAG → tool result → final grounded LLM response`.
- After the Ollama host is available, run full final-response evaluation.

### Youssef

Current focus:

- frontend/product page design
- visual system and page flows are being reviewed with Karim
- implementation should continue against stable frontend contracts/mocks until backend chat contracts are ready

### CI task

A team member is assigned the backend CI workflow task.

Target:

- GitHub Actions
- Python 3.12
- PostgreSQL + pgvector
- Alembic
- `REQUIRE_DB_TESTS=1`
- full existing backend regression suite

### Omar

Omar's laptop is currently being used as the remote Ollama/model host.

Previous backend QA/regression testing has already been performed; do not assign duplicate QA work without checking what is already complete.

---

## 9. Immediate Next Technical Step

In the next approved iteration, run the smallest bounded orchestration loop
against the configured Ollama model when the remote host is available:

```text
User
  ↓
LLM selects zero or more useful approved tools within the bounded limits
  ↓
Tool executes with trusted context
  ↓
Planning/RAG returns structured result
  ↓
Result is returned to the LLM
  ↓
LLM produces a grounded final answer
```

Then evaluate:

- Planning decision preserved exactly
- `INDETERMINATE` never silently becomes yes/no
- `requires_human_review` preserved
- missing prerequisites explained correctly
- RAG evidence/citations used correctly
- no invented academic facts
- English / Arabic / mixed final answer quality
- tool-error behavior
- latency

Do not begin the cloud/live Qwen iteration without explicit project-owner
approval. No live model request was made in Big Iteration 3; final-answer
quality remains pending.

---

## 10. Deferred High-Value Enhancements

Keep these for enhancement planning after the core end-to-end advisor flow works:

- **Computed / Cited / Escalated** answer principle
- deterministic decision cards from Planning results
- one-click Planning provenance → exact official evidence
- plain-RAG-vs-engine baseline evaluation
- "why not / how do I get there?" unlock paths
- critical-path / bottleneck analysis
- advisor escalation packets
- claim/faithfulness guard
- Arabic / mixed-language / Arabizi evaluation
- evaluation/regression dashboard

Do not start these merely because they sound impressive; prioritize the end-to-end advisor flow first.

---

## 11. Current Rule for New Work

Before starting a new task:

1. Read `docs/project/README.md`.
2. Read this file.
3. Read `docs/decisions/Project_Decisions.md`.
4. Read component-specific decision docs if relevant.
5. Inspect the current branch and exact code.
6. Do not rely on old roadmaps when current code/status says otherwise.

---

## 12. Checkpoint 2 — Grounded Response Reliability

Checkpoint 2 implementation is verified offline and stopped for review.

Implementation commit:

```text
b1bb5c7a67b21c6c4163b64d81d3c5041a6d7f47
feat(orchestration): add grounded academic response facts
```

The additive `AdvisorResponse` contract now exposes deterministic
`academic_facts` and a `grounding` assessment alongside the existing `text`,
legacy single-tool fields, execution history, and transcript. Facts are built
only from successful trusted tool projections and are never parsed from LLM
text. Eligibility, course information, degree-audit, and official-document
facts remain separate. Planning authority and formal review flags are copied
from their corresponding tool only; they are not derived from one another.

Degree-audit projections now preserve bounded requirement-level IDs, outcomes,
review flags, reason codes, and provenance, while retaining the existing
aggregate fields for compatibility. The v4 advisor prompt states the
cross-tool boundaries and the distinction between unavailable coverage and a
verified absence. Narrow deterministic checks protect against detectable
eligibility, review-attribution, numeric, coverage, authority, and source/page
metadata contradictions. They do not claim semantic quote verification.

Verification:

```text
Focused backend tools/planning/orchestration/LLM: 606 passed, 1 skipped
Deterministic orchestration evaluator:            29 passed
Full local backend:                               705 passed, 11 skipped, 1 pre-existing failure
Changed-file Ruff:                                passed
Compileall:                                       passed
Scoped staged diff check:                         passed
Docker/PostgreSQL REQUIRE_DB_TESTS=1:             blocked; Docker Desktop paused
```

The full local failure is the pre-existing Windows path assertion in
`tests/test_config.py::test_values_are_loaded_from_environment` (`/tmp/docs`
versus Windows `\\tmp\\docs`). Full Ruff retains five unrelated pre-existing
unused-import findings. No Ollama or live evaluation was run.

Known Checkpoint 2 limitations remain: normalized development academic data is
non-authoritative, typed corequisite coverage is unavailable, citation checks
validate source/page metadata only, and the frontend/HTTP response surface is
unchanged. Checkpoint 3 work remains deferred, including broader claim
verification, cross-tool citation validation, frontend response redesign, and
general answer repair.

---

## 13. Big Iteration 3 - Backend Reliability and Offline Evaluation

Big Iteration 3 is implemented and verified offline in commit
`a326bbed827e296725fc5893bb64002e6e6f6d1b`, which was pushed to
`origin/feat/orchestration-grounded-advisor`.

The implementation keeps the four-tool registry, Planning/RAG responsibility
split, trusted backend context, and the existing 3-round/5-execution
orchestration bounds. It adds narrow grounding protections for negated,
quoted, interrogative, Arabic, mixed-language, multi-course, review-flag, and
source/page-mapping cases. It also upgrades the offline evaluator to report
provider generations separately from tool rounds, preserve structured facts in
sanitized reports, and classify runtime fallback as protection rather than as
proof of a correct generated narrative.

The real-composition offline suite now exercises course information,
eligibility, degree audit, RAG no-evidence, compound and sequential tool use,
partial failures, provider failures, and trusted-context override rejection.

Final verification for this iteration:

```text
Focused backend tools/planning/orchestration/LLM + evaluator: 660 passed, 1 skipped
Grounding/offline-composition/evaluator subset:                68 passed
Full local backend:                                            723 passed, 11 skipped, 1 pre-existing failure
Changed-file Ruff:                                             passed
Full Ruff:                                                      5 pre-existing F401 findings only
Compileall:                                                     passed
Scoped git diff checks:                                         passed
Docker/PostgreSQL REQUIRE_DB_TESTS=1:                          blocked; Docker Desktop manually paused
Live Ollama/Qwen evaluation:                                   not run by scope
```

The full local failure remains the unrelated Windows path assertion in
`tests/test_config.py::test_values_are_loaded_from_environment` (`/tmp/docs`
versus `\\tmp\\docs`). The five full-Ruff findings and the dirty-tree
`Project_Decisions.md` whitespace finding are pre-existing and unrelated.

The next approved iteration is cloud-hosted Qwen inference, latency/quality
benchmarking, and live academic-answer validation. It must not change the
Planning algorithms, academic data, RAG retrieval, or bounded orchestration
architecture without a new decision.

## 14. Checkpoint 01 - Reproducible Academic Data and Content Fingerprint

The approved B3/B4 implementation is complete in the working tree and remains
uncommitted pending owner review. Development and offline Planning now select
the tracked `data/academic/normalized/` dataset through the explicit
`ACADEMIC_DATA_PATH` default, while an external Academic Data Foundation must
be selected explicitly. Normalized data remains non-authoritative and the
adapter does not fall back between normalized and verified roots.

Normalized development loads retain the human-readable
`DatasetVersion.version` and now carry the canonical SHA-256 of the nine
loader-consumed JSON files in `DatasetVersion.revision`. The legacy
authoritative manifest `source_hash` remains distinct and is preserved for
verified loads. The current tracked normalized content fingerprints to
`9c36fd9d43fe486c89dc82dac720aae07713a734fb4c9281e37f6eb317eeb1cc`.

Verification for this checkpoint: focused B3/B4 tests 59 passed, 1 skipped;
full local backend 742 passed, 11 skipped, 1 pre-existing Windows path
failure; changed-file Ruff passed; compileall passed. A clean archive without
the ignored foundation package passed the direct composition smoke test. Full
pytest in that archive was additionally affected by the host's Windows ACL
failure for pytest temporary directories. Docker/PostgreSQL verification was
blocked because the Docker Linux engine was unavailable.

## 15. Checkpoint 02 - Deterministic Verdict-First Advisor Responses

B1 is implemented in the working tree and remains uncommitted pending owner
review. The response layer now renders student-visible academic answers from
validated successful `AdvisorAcademicFacts` rather than unrestricted final LLM
prose. `AdvisorResponse.rendered_verdicts` is additive and preserves each
tool's decision/status, course or requirement identity, authority, approval or
verification metadata, review flag, coverage, uncertainty, and citations.

The deterministic renderer covers all current eligibility decisions, degree
audit outcomes, structured course information, and RAG documentary evidence.
It preserves prerequisite `AND`/`OR`/`NOT` structure, does not infer missing
corequisites, keeps `SOURCE_VERIFIED` distinct from approval, and keeps review
flags scoped to their originating tool. The original question controls English,
Arabic, Egyptian Arabic, or mixed bilingual templates. Provider timeouts,
unsafe generated explanations, partial tool failures, and no-fact responses
return trusted results or localized uncertainty without invented decisions.

Verification for this checkpoint: B1-focused orchestration/grounding/
composition/offline tests 87 passed, 1 skipped; Planning/tool/LLM tests 576
passed; evaluator tests 36 passed; full local backend 765 passed, 11 skipped,
1 pre-existing Windows path failure. Changed-file Ruff and compileall passed;
B1 files are formatted. Docker /
PostgreSQL verification remains blocked because the local Docker Linux engine
is unavailable.

## 16. Checkpoint B1.2 - Safe Hybrid Advisor Responses

B1.2 is implemented in the working tree and remains uncommitted pending owner
review. The deterministic verdict renderer remains the only source of
student-visible academic decisions. The final LLM candidate is never appended
wholesale; the backend may expose an additive typed
`AdvisorResponse.supplementary_explanation` only for a short phrase from the
non-academic conversational allowlist. Contradictory, unsupported, uncertain,
or language-mismatched academic prose is suppressed. The existing grounding
assessment remains a secondary diagnostic and is not treated as universal
semantic verification.

The accepted supplement is selected using the original question's language:
English, standard Arabic, Egyptian Arabic, or bilingual mixed-language input.
Mixed-language supplements require safe phrases in both English and Arabic.
Planning verdicts, course/prerequisite expression structure, RAG documentary
evidence, authority/approval distinctions, review attribution, tool limits,
and provider fallbacks remain unchanged.

Verification for this checkpoint:

```text
Orchestration suite:                   95 passed, 1 skipped
Planning/tool/LLM regression:          576 passed
Evaluator tests:                       36 passed
B3/B4 focused regression:              59 passed, 1 skipped
Full local backend:                    773 passed, 11 skipped, 1 pre-existing failure
Changed-file Ruff:                     passed
Changed-file Ruff format check:        passed
Compileall:                            passed
Scoped git diff check:                 passed
Docker/PostgreSQL verification:        blocked; Docker Linux engine unavailable
Live Ollama/Qwen verification:         not run
```

The full local failure remains the unrelated Windows path assertion in
`tests/test_config.py::test_values_are_loaded_from_environment` (`/tmp/docs`
versus `\\tmp\\docs`). The full dirty-tree diff check retains the unrelated
trailing whitespace in `docs/decisions/Project_Decisions.md`.

## 17. Checkpoint B2 - Independent Academic Evaluation Oracle

B2 is implemented in the working tree and remains uncommitted. The
orchestration evaluator no longer calls the runtime `protect_advisor_text()`
guard to reconstruct expected behavior. Runtime grounding status/issues are
recorded as observations only. An additive `independent_evaluation` report
object now evaluates case-supplied structured academic expectations, raw model
claim occurrences, and final student-visible text as separate surfaces.

The independent oracle supports explicit per-tool/course/requirement fields,
authority/review/provenance and uncertainty/coverage expectations, exact
case-labeled required/forbidden claims, and privacy-safe manual-review
records. It distinguishes factual errors, guard misses/protection, runtime
false positives, structurally consistent but unverified narratives, and
genuinely case-proven PASS results without changing the existing V3 report
status contract. Raw model content is evaluated in memory and is not added to
persisted reports.

The original twelve CSE362 audit statements were not available locally. A
separate, explicitly labeled representative substitute corpus covers the
requested adversarial categories; it is not reported as an original-audit
reproduction and no target score is inferred from it.

Verification for this checkpoint: independent evaluator suite 69 passed with
existing dependency/cache warnings only; orchestration 95 passed, 1 skipped;
Planning/tool/LLM regression 576 passed; Planning evaluator tests 37 passed;
full local backend 773 passed, 11 skipped, 1 pre-existing Windows
path failure. B2 Ruff checks and new-file formatting passed; compileall and
scoped diff checks passed. Docker/PostgreSQL remained blocked because the
Docker Linux engine was unavailable, and no live Ollama/Qwen evaluation was
run.

## 18. Checkpoint B5 - Reproducible Live Evaluation Manifest

B5 is implemented in the working tree and remains uncommitted. The explicit
live evaluator now attaches a typed `orchestration-run-manifest-v1` to the
existing `orchestration-live-eval-v3` report. It records repository identity,
configured/observed model identity, optional Ollama digest and runtime
metadata, B4 academic dataset identity, prompt and selected-case hashes,
repetition selection, timestamps, and a sanitized runtime summary. Missing
metadata is represented with an availability flag and bounded reason; no
secrets, host identifiers, student IDs, histories, prompts, or transcripts
are persisted by the manifest.

Each selected case runs three times by default and accepts `--repetitions N`.
Per-repetition B2 independent-oracle results, runtime guard observations,
final-answer status, provider failures, and latency remain separately
attributed. The additive summary reports attempted PASS/FAIL rates, manual or
unverified counts, guard misses/protections, provider failures, latency
distributions, variation, pass@one, and pass@all. Blocked/skipped repetitions
are excluded from verified denominators and incomplete case groups cannot
count as verified PASS.

Verification for this checkpoint: B5/evaluator offline suite 80 passed with
existing dependency/cache warnings; Planning/tool/LLM regression 578 passed;
orchestration 95 passed, 1 skipped; B3/B4 focused regression 59 passed, 1
skipped; full local backend 775 passed, 11 skipped, 1 pre-existing Windows
path failure. Changed-file Ruff and compileall passed. New manifest/provider
tests are formatted; the existing dirty `live_eval.py` retains prior
formatting drift to avoid unrelated B2 churn. Docker/PostgreSQL and live
Ollama/Qwen verification remain unavailable because the Docker Linux engine
is not running and no live model endpoint is available.

## 19. Checkpoint B6 - Partial Tool-Batch Recovery

B6 is implemented in the working tree and remains uncommitted. The bounded
orchestrator now performs a complete security preflight for each requested
batch, then validates calls independently. Ordinary schema and course-code
argument failures become sanitized per-call rejections; valid sibling calls
execute in request order. One targeted repair generation is allowed for a
user turn, with the existing three-round and five-execution limits and
repeated-call protection unchanged. Trusted student, regulation, program,
scope, GPA, credit, and history injection—including nested/camel-case key
forms—is a batch-level rejection with no execution or repair. Earlier trusted
facts remain available when a later batch is rejected.

The response transcript copy and B2/B5 persisted argument projections redact
trusted-context values, including nested values. No Planning algorithms,
academic records, approval states, RAG retrieval behavior, tool set, or public
response DTO fields were changed. A repair generation is visible only through
the existing provider-generation/latency accounting; it is not an additional
tool budget.

Verification for this checkpoint: B6-focused recovery tests 18 passed;
orchestration/grounding/composition tests 113 passed, 1 skipped; Planning/tool/
LLM regression 578 passed; B2/B5 evaluation suite 81 passed. The full local
backend suite reported 793 passed, 11 skipped, and the same pre-existing
Windows path assertion failure in `tests/test_config.py`.

## 20. Checkpoint B7 - Localized Tool Errors and Clarification

B7 is implemented in the working tree and remains uncommitted. The response
layer now renders sanitized, typed tool-error contexts through the existing
original-question language policy. Valid-format courses absent from the
trusted regulation/program scope are distinguished from malformed course
codes and from incomplete academic coverage. Unknown courses receive a
clarification rather than an eligibility verdict; incomplete data remains
uncertain and reviewable.

Successful B6 sibling calls and deterministic Planning verdicts remain in the
response when another tool fails. Empty official-document retrieval remains
`NO_EVIDENCE`, while retrieval failure is reported separately and never means
that a policy or requirement is absent. Provider failures preserve earlier
Planning facts, and unknown error codes use a localized safe fallback without
exposing exception text, raw arguments, or private identifiers. B6's one
repair, three-round, five-execution, duplicate-call, and security-preflight
policies remain unchanged.

Verification for this checkpoint: localized-error tests 11 passed;
orchestration suite 124 passed, 1 skipped; Planning/tool/LLM regression 579
passed; B2/B5 evaluation suite 81 passed. The full local backend suite
reported 805 passed, 11 skipped, and the same pre-existing Windows
configuration-path assertion failure in `tests/test_config.py`. Changed-file
Ruff, formatting, and compileall passed. Docker/PostgreSQL and live
Ollama/Qwen verification remain unavailable.

## 21. Checkpoint B8 - Whole-Turn Deadlines, Output Budgets, and Thinking Policy

B8 decision-independent infrastructure is implemented in the working tree and
remains uncommitted. `AdvisorOrchestrationLimits` now supports an optional
monotonic whole-turn deadline, phase-aware tool-selection/repair/final output
caps, and explicit model-default/enabled/disabled thinking policy. All new
settings are unset/model-default by default, so no new runtime timeout, token
cap, or thinking mode is activated. The API and explicit live evaluator use
the same typed settings mapping.

The orchestrator checks the deadline before each generation and tool execution,
passes remaining time through the provider-neutral request where available, and
keeps completed Planning facts and metadata on expiry. Ollama narrows its
existing per-request HTTP timeout only when the remaining deadline is tighter;
the synchronous provider/tool stack remains a soft boundary with no claim of
hard cancellation. Length/incomplete generations use deterministic fallback
rendering. B5 manifests now record configured or unspecified whole-turn and
phase-policy values without changing existing report fields.

Verification for B8: focused deadline/provider tests 19 passed; backend
orchestration/LLM/tools/Planning regression 722 passed, 1 skipped; full local
backend 830 passed, 11 skipped, and the same pre-existing Windows
configuration-path assertion failure. Evaluation suite verification remains
offline; Docker/PostgreSQL and live Ollama/Qwen execution are unavailable.
No production values were selected and no commit was created. Owner approval
is still required for numerical deadline/cap values and any non-default
thinking policy.

## 22. Checkpoint B9 - Ollama usage metrics and context budgeting

B9 decision-independent infrastructure is implemented in the working tree and
remains uncommitted. Ollama response usage fields are parsed into additive,
provider-neutral `GenerationUsage` metadata. Counts remain distinct from
nanosecond timing values; missing or invalid fields remain unavailable without
invalidating otherwise valid text or tool calls.

The optional context estimator accounts for messages, tool definitions,
structured/tool results, documentary evidence, provider overhead, and the
configured output reserve using a conservative character heuristic. `off` is
the default, `diagnostic` leaves requests unchanged, and explicit `enforce`
mode compacts only typed optional evidence/history and fails closed when
essential context cannot fit. Planning facts, approval/review qualifiers,
uncertainty, citations, and logical prerequisite expressions are never
lossily compacted. B5 reports now separate actual provider usage, estimates,
context actions, and independent-oracle results without storing raw prompts or
student data.

Verification for B9: focused usage/context/integration tests 18 passed;
orchestration/LLM regression 213 passed, 1 skipped; Planning/tool regression
524 passed; evaluation suite 84 passed; full local backend 845 passed, 11
skipped, and the same pre-existing Windows configuration-path assertion
failure. Compileall, changed-file Ruff, and scoped diff checks remain required
final gates. Docker/PostgreSQL and live Ollama/Qwen measurements are
unavailable. No context enforcement or new runtime defaults were activated.

## Academic rule coverage, reproducibility and live-testing readiness (2026-11-29)

Delivered on `feat/orchestration-grounded-advisor` (commits `f6c948f`, `18724db`, plus the documentation
commit): explicit prerequisite/corequisite rule coverage (`COMPLETE_WITH_RULES`, `COMPLETE_NO_RULES`,
`INCOMPLETE`, `UNKNOWN`, `UNSUPPORTED`) across the Foundation pipeline, adapter, course-information
projection, verdict rendering and grounding; authoritative mode requires approved coverage for both
relation kinds; development behavior is unchanged. The Foundation sources are tracked and a snapshot
taken from the Git index or from HEAD (never the working tree) regenerates the datasets without the
source PDFs (`python data/academic_foundation/pipeline.py check-repro --mode index|head`).

Verification of the committed state: backend 945 passed / 11 skipped (PostgreSQL unreachable) /
39 xfailed; evaluation 100 passed; Foundation 40 passed; strict index and HEAD reproducibility PASS.

Not done: no academic coverage review or approval has been recorded (CSE121 and 28 other courses are
`UNKNOWN`), 20 conflicts remain open, B11 academic validation is incomplete, and nothing has been run
against live PostgreSQL/Ollama. Next phase: Live End-to-End Integration & Realistic AI Advisor Evaluation;
operational checklist in `docs/planning/LIVE_TESTING_READINESS_CHECKLIST.md` (first runs: B10-001 x3,
B10-004 x1, B10-002 x1). Structural correctness is not academic correctness.

## Closure iteration state (2026-11-29)

Ready for live validation (engineering): strict reproducible Foundation, explicit rule coverage across Planning, course
information, eligibility, rendering and grounding, advisor-system-v8 routing, opt-in raw-answer diagnosis, timing fields,
lazy discovery, and a generated case matrix (`docs/planning/EVALUATION_CASE_MATRIX.md`). Not ready (academic): no coverage
review or approval is recorded, so CSE121 stays `UNKNOWN` and B10-001/B10-002 can only demonstrate structural correctness;
CSE241 is blocked by CF-2023-002; degree audit is limited by open requirement conflicts; fault-injection cases B10-027,
032-035 are offline-only. Reviewer package: `docs/planning/ACADEMIC_REVIEW_EVIDENCE_R23_CAIE.md`. Issue register:
`docs/planning/CLOSURE_ISSUE_REGISTER.md`. Latency plan: `docs/planning/LATENCY_ANALYSIS_AND_OPTIMIZATION_PLAN.md`.
Verified: backend 957 passed / 11 skipped (PostgreSQL) / 39 xfailed; evaluation 125; Foundation 52; strict index and HEAD
reproducibility PASS. Commits `433c04d`, `64066b6`.
