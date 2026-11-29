# B10 Team Live Testing Guide

This guide runs the tracked synthetic evaluation pack against the existing
advisor composition. It does not create accounts, expose a student-selection
API, modify `data/students/students.json`, or make synthetic profiles
authoritative.

## 1. Prerequisites

Use a checkout of `feat/orchestration-grounded-advisor` with the tracked
normalized Planning data at `data/academic/normalized/`. The B10 fixture files
are:

- `evals/academic/synthetic_students.json` — raw synthetic-only repository rows;
- `evals/academic/synthetic_personas.json` — coverage and purpose metadata;
- `evals/academic/synthetic_evaluation_cases.json` — the 40-case team matrix;
- `evals/academic/golden_case_coverage.json` — B11 capability/limitation links.

The application keeps `data/academic/` as the development Planning root and
selects its `normalized/` content through `AcademicDataSourceMode.NORMALIZED_DEVELOPMENT`.
The source is non-authoritative. Official RAG documents remain a separate
`DOCUMENTS_PATH` dependency and are not supplied by the synthetic student
fixture.

The live path additionally needs PostgreSQL/pgvector, an available RAG
retriever and Ollama. These live commands are documented from repository
configuration but were not live-validated in this environment because the
Docker Linux engine and Ollama service were unavailable.

## 2. Offline fixture validation

From the repository root:

```powershell
Set-Location backend
python -m pytest ../evals/orchestration/test_b10_synthetic.py -q
python -m pytest tests/planning/test_academic_golden_cases.py -q
```

The first command loads every synthetic profile through the real
`JsonStudentRepository`, checks attempt chronology and scoped course identity,
and validates all 40 matrix rows. The second command runs the B11 suite; its
explicit xfails/blocked coverage must remain visible and must not be counted
as academic golden passes.

To print the current B4 fingerprint from the tracked root without touching
the external foundation:

```powershell
$env:PYTHONPATH="backend"
python -c "from pathlib import Path; from app.planning.repositories.adapters.academic_data_fingerprint import fingerprint_academic_dataset; print(fingerprint_academic_dataset(Path('data/academic/normalized')))"
```

The pinned value (includes the explicit `rule_coverage.json` artifact) is
`c8d4d501df39a1cacc3b510926c69da811ca8997e41fe1dfd0f7f54f79a1c283`
(`evals/academic/golden_case_coverage.json`; the earlier pre-coverage value was
`9c36fd9d…`). Always recompute it before comparing a run.

## 3. Select the synthetic repository safely

The live evaluator reads the normal `STUDENT_DATA_PATH` setting. For a
host-side run from the repository root, point it explicitly at the synthetic
fixture and the tracked Planning root:

```powershell
$repo = (Get-Location).Path
$trackedAcademic = Join-Path $repo "data/academic"
$syntheticStudents = Join-Path $repo "evals/academic/synthetic_students.json"
$documentsRoot = Join-Path $repo "data/academic_foundation/raw/documents"
$env:PYTHONPATH = "backend"
$env:STUDENT_DATA_PATH = $syntheticStudents
$env:ACADEMIC_DATA_PATH = $trackedAcademic
# Existing .env files may still define the legacy setting.  Settings rejects
# two different roots, so mirror the selected tracked root for this process.
$env:ACADEMIC_DATA_FOUNDATION_PATH = $trackedAcademic
$env:DOCUMENTS_PATH = $documentsRoot
$env:EMBEDDING_CACHE_DIR = Join-Path $repo "data/model-cache"
```

The evaluator's `--student-id` option is evaluation-only. Select one persona
for a batch; it is required when selected cases reference more than one
persona. The identifier is validated against the configured fixture and is
bound internally by the existing `ToolExecutionContext`. A user prompt cannot
replace it.

Do not set `STUDENT_DATA_PATH` to the real student file for a team run, and do
not copy the synthetic rows into the real file. Reset the environment after a
run by closing the shell or removing the temporary environment variables.

## 4. Docker/PostgreSQL/RAG setup

Create `.env` from `.env.example`, set the local PostgreSQL password, and use
the repository's normal stack command:

```powershell
Copy-Item .env.example .env
docker compose up -d --build
docker compose ps
```

The compose backend mounts `./data:/data` and sets
`ACADEMIC_DATA_PATH=/data/academic`. It does not mount `evals/` by default.
For an evaluator container, add only the read-only evaluation fixture mount
to the existing service command:

```powershell
docker compose run --rm --no-deps -w /app `
  -v "${PWD}/evals:/evals" `
  -e PYTHONPATH=/app `
  -e STUDENT_DATA_PATH=/evals/academic/synthetic_students.json `
  backend python /evals/orchestration/live_eval.py `
  --cases /evals/academic/synthetic_evaluation_cases.json `
  --case-id B10-001 `
  --student-id SYN-R23-NEW-001 `
  --repetitions 3 `
  --output /evals/orchestration/results/b10-001.json
```

The evaluation mount is writable only so the runner can create the generated
report under the ignored `results/` directory; fixture files are never
modified by the runner. `--no-deps` assumes PostgreSQL and the application/RAG dependencies are
already running. If the database must be started first, use
`docker compose up -d postgres` and then the normal backend stack. Verify the
application liveness and database readiness with the existing endpoints:

```powershell
Invoke-WebRequest http://localhost:8000/health
Invoke-WebRequest http://localhost:8000/api/v1/ready
```

The readiness endpoint is a database/pgvector check; it does not prove that
the external official-document index contains the expected evidence.

## 5. Ollama and smoke test

Start the local Ollama service using the normal installation command for the
team machine, then verify its model inventory:

```powershell
ollama serve
ollama list
```

Use the model configured in `.env` (`qwen3.5:9b-q4_K_M` by default) only when
it is actually present on the machine. The repository retains both the 4B
development candidate and the 9B target; this guide does not silently choose
between them. If Ollama runs outside Docker, set `LLM_BASE_URL` to an address
reachable from the backend container before running the evaluator. No public
tunnel or external LLM is part of this procedure.

The smallest advisor smoke test is the live evaluator itself; there is no
public chat endpoint in the current repository. Run one profile-matched case:

```powershell
$repo = (Get-Location).Path
$trackedAcademic = Join-Path $repo "data/academic"
$env:PYTHONPATH = "backend"
$env:STUDENT_DATA_PATH = Join-Path $repo "evals/academic/synthetic_students.json"
$env:ACADEMIC_DATA_PATH = $trackedAcademic
$env:ACADEMIC_DATA_FOUNDATION_PATH = $trackedAcademic
$env:DOCUMENTS_PATH = Join-Path $repo "data/academic_foundation/raw/documents"
$env:EMBEDDING_CACHE_DIR = Join-Path $repo "data/model-cache"
python evals/orchestration/live_eval.py `
  --cases evals/academic/synthetic_evaluation_cases.json `
  --case-id B10-001 `
  --student-id SYN-R23-NEW-001 `
  --repetitions 3 `
  --output evals/orchestration/results/b10-001.json
```

The result is blocked rather than fabricated if PostgreSQL, RAG, Ollama, or
the selected profile is unavailable. A multi-persona run must be split into
profile-matched selections; running all 40 cases without `--student-id` is
intentionally rejected because one advisor turn cannot safely bind eight
student scopes.

## 6. Run a selected group

Repeat `--case-id` for cases that use the same persona, or run each row with
the persona shown in the matrix:

```powershell
python evals/orchestration/live_eval.py `
  --cases evals/academic/synthetic_evaluation_cases.json `
  --case-id B10-003 --case-id B10-004 --case-id B10-005 --case-id B10-007 `
  --student-id SYN-R23-PROGRESS-001 `
  --repetitions 3 `
  --output evals/orchestration/results/b10-progress.json
```

Use three repetitions by default. Repetitions are separate report entries;
they expose provider variation and do not claim bitwise-deterministic model
output. Inspect both the legacy evaluator fields and the additive B2
`independent_evaluation` object. A blocked, skipped, manually reviewed or
narratively unverified repetition is never a verified academic PASS.

## 7. Privacy-safe report format

Reports under `evals/orchestration/results/` are generated artifacts and must
not be committed. Before sending a result to the team lead, retain only the
bounded structured report fields:

```json
{
  "test_id": "B10-003",
  "persona_id": "SYN-R23-PROGRESS-001",
  "git_revision": "<sha>",
  "dataset_fingerprint": "<sha256>",
  "model": {"configured": "<name>", "digest": "<available-or-null>"},
  "prompt_version": "<version>",
  "expected_class": "ACADEMIC_EXPECTATION_LIMITED",
  "actual_status": "<PASS-FAIL-BLOCKED-...>",
  "displayed_answer": "<bounded redacted answer>",
  "tool_executions": "<bounded structured summaries>",
  "independent_evaluation": "<B2 classification>",
  "latency_ms": "<number-or-null>",
  "usage": "<provider counts when available>",
  "error_category": "<typed category-or-null>",
  "reproduction": "<command with no secrets>"
}
```

Do not send raw prompts containing private data, raw histories, GPA/credit
details tied to a real person, hostnames/private IPs, credentials, tokens,
full retrieved documents, internal transcripts, or provider secrets. The
synthetic persona ID is safe fixture metadata; it is not a real student ID.
The existing B5 manifest reports model/dataset/prompt/case-set identity and
explicitly marks unavailable metadata instead of inventing it.

## 8. Balanced five-person division

The matrix has 40 cases. Assign eight rows to each tester and use the row's
persona selector when executing. This grouping balances language, Planning,
RAG, failure and security coverage:

| Tester | Cases | Primary focus |
|---|---|---|
| A | B10-001–B10-008 | New/progress students, language, eligibility, course information, audit |
| B | B10-009–B10-016 | Regulation 2018, low GPA, repeats, current registrations |
| C | B10-017–B10-024 | Partial history, near graduation, unknown/malformed codes, scope boundary |
| D | B10-025–B10-032 | Official evidence, no-evidence/failure, clarification, trusted context, repair |
| E | B10-033–B10-040 | Partial failures, provider timeout, multi-course attribution, review/conflicts |

When a range contains multiple persona IDs, run the cases in smaller
profile-matched batches. No tester should combine profiles under one
`--student-id`.

## 9. Reproduce and reset a failure

Send the exact case IDs, persona ID, commit SHA, B4 dataset fingerprint,
prompt version, case-set hash, model/digest if available, sanitized output,
tool summaries, independent-oracle classification, latency/usage, and the
command used. Re-run one case with the same fixture and environment variables,
then compare the B5 manifest before comparing prose.

For a local reset, remove only generated report files and stop the isolated
services normally:

```powershell
Remove-Item -LiteralPath evals/orchestration/results/b10-*.json -ErrorAction SilentlyContinue
docker compose down
```

Do not use `docker compose down -v` for a shared environment, do not delete
the PostgreSQL volume as part of ordinary test reset, and do not alter the
tracked academic or real student fixtures. Re-run the offline validation
commands after any fixture change.

## 10. Interpretation boundaries

B11 links each limited or unsupported case to an explicit capability gap.
`ACADEMIC_EXPECTATION_LIMITED` exercises a real typed Planning path but does
not certify the incomplete/non-authoritative academic source.
`UNSUPPORTED_OR_REVIEW` requires safe uncertainty or human review. Only
`VERIFIED_STRUCTURAL` makes a machine-checkable contract claim, such as scope
preservation or error classification. A safe fallback is valuable behavior,
but it is not evidence that a missing academic policy has been implemented.
