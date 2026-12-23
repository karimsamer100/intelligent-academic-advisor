# Testing and evaluation

## Offline: run these before every pull request

```bash
cd backend
python -m pytest -q            # backend, Planning, tools, orchestration
python -m pytest -q ../evals   # golden cases and evaluator checks
cd ../frontend && npm test && npm run build
```

No LLM is called. CI runs the same with `REQUIRE_DB_TESTS=1`, so database tests cannot be skipped there.
`xfailed` tests are known gaps kept visible on purpose; they are not passes.

## What is here

| Path | Content |
|---|---|
| `academic/` | 41 golden academic cases, 40 live-evaluation cases, synthetic students |
| `orchestration/` | Live evaluation of the whole advisor, plus its offline checks ([details](orchestration/README.md)) |
| `llm/` | Live check of the local model alone ([details](llm/README.md)) |
| `rag/` | Document search calibration cases |
| `human_review_questions.json` | Questions for the human review report |

[`EVALUATION_CASE_MATRIX.md`](../docs/planning/EVALUATION_CASE_MATRIX.md) says which of the 40 cases are worth running
live. Rebuild it from the repository root with
`PYTHONPATH=backend python evals/academic/build_case_matrix.py --write`. The status of each golden case is in
`academic/golden_case_coverage.json`.

## Live: needs PostgreSQL, the document index and a model

A report people can read, through the real chat API:

```bash
python scripts/run_human_review.py --list
python scripts/run_human_review.py --provider gemini --mode composed
```

One automated case, from the repository root in PowerShell:

```powershell
$repo = (Get-Location).Path
$env:PYTHONPATH = "backend"
$env:STUDENT_DATA_PATH = "$repo/evals/academic/synthetic_students.json"
$env:ACADEMIC_DATA_PATH = "$repo/data/academic"
$env:ACADEMIC_DATA_FOUNDATION_PATH = "$repo/data/academic"
$env:EMBEDDING_CACHE_DIR = "$repo/data/model-cache"
python evals/orchestration/live_eval.py `
  --cases evals/academic/synthetic_evaluation_cases.json `
  --case-id B10-001 --student-id SYN-R23-NEW-001 --repetitions 3 `
  --output evals/orchestration/results/b10-001.json
```

- One `--student-id` per run; repeat `--case-id` for cases of the same student.
- Do not run the five `OFFLINE_ONLY_FAULT` cases live; the runner cannot cause their faults.
- Synthetic students only. Reports in `results/` and `human_review_reports/` are ignored by Git; keep them that way.

## Reading a result

- `PASS` means the right tools ran, the facts were kept and the answer is grounded. It does not prove the academic
  answer is right: check `independent_evaluation` too.
- `SAFE_FALLBACK` means the backend caught a model mistake and served the fixed wording. Add `--capture-model-answer`
  to one repetition to see why.
- `NEEDS_MANUAL_REVIEW`, blocked and skipped are not passes.
- `latency_breakdown_ms` shows where the time went. Expect the model calls to take most of it.
