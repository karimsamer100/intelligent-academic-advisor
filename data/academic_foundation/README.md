# Academic Data Foundation — Final Development Package

**Project:** Local Intelligent Academic Advisor\
**Scope:** Regulation 2018 / CESS + Regulation 2023 / CAIE + UEL mapping\
**Dataset version:** `0.9.0`\
**Engineering validation:** `PASS`\
**Academic runtime release:** `BLOCKED` until the required human academic approvals are recorded

## 1. Purpose

This repository is the academic source-of-truth pipeline for the Planning Engine. It is deliberately designed so the backend does **not** depend on manual Excel copy/paste and does **not** guess unresolved academic facts.

The data lifecycle is:

```text
Official source documents
        ↓
Deterministic file/hash/text extraction
        ↓
Curated structured draft
        ↓
Deterministic normalization
        ↓
Schema + semantic validation
        ↓
Conflict detection / review queue
        ↓
Human academic approval
        ↓
APPROVED-only verified export
        ↓
Planning Engine / backend database
```

## 2. Current dataset contents

- 19 source documents, all included under `raw/documents/` and hash-verified.
- 188 course/study-plan records.
  - 99 Regulation 2018 / CESS.
  - 89 Regulation 2023 / CAIE.
- 140 machine-readable prerequisite/entry-requirement rules built from 165 extracted relation rows.
- 70 machine-readable academic rules.
- 22 program/graduation requirements.
- 12 elective-pool definitions.
- 48 UEL modules.
- 73 UEL ↔ ASU weighted mappings.
- 24 synthetic student profiles.
- 41 golden academic cases.
- 20 tracked source conflicts/academic ambiguities.
- 11 RAG-recommended sources and a deterministic RAG chunk manifest.

## 2b. Rule coverage (new)

A missing prerequisite row, an empty array or a null text field **never** means "no prerequisites".
`normalized/rule_coverage.json` states, per course and per relation kind, whether rules are
`COMPLETE_WITH_RULES`, `COMPLETE_NO_RULES` (only after a recorded human review), `INCOMPLETE`,
`UNKNOWN` or `UNSUPPORTED`. See `docs/ACADEMIC_RULE_COVERAGE.md`; the review queue is
`reports/rule_coverage_review_queue.csv`.

### Reproducing from a clean clone

Only sources are tracked (see `docs/ACADEMIC_RULE_COVERAGE.md` section 8). Without the source PDFs:

```text
python -m pip install -r requirements.txt
python pipeline.py repro          # regenerate + validate offline
python pipeline.py check-repro --mode index   # pre-commit: snapshot = Git index only
python pipeline.py check-repro --mode head    # post-commit/CI: snapshot = committed HEAD only
python pipeline.py sync-backend   # publish regenerated datasets into data/academic/
```

## 3. Folder structure

```text
data-foundation/
├── README.md
├── TASK_OWNER_GUIDE.md
├── VERSION
├── Makefile
├── pipeline.py
├── requirements.txt
├── configs/
│   ├── regulations.yaml
│   ├── programs.yaml
│   ├── documents.yaml
│   ├── validation.yaml
│   ├── coverage.yaml
│   ├── approvals.yaml
│   ├── expected_counts.yaml
│   └── rag.yaml
├── schemas/
│   ├── course.schema.json
│   ├── prerequisite.schema.json
│   ├── rule_coverage.schema.json
│   ├── academic_rule.schema.json
│   ├── program_requirement.schema.json
│   ├── elective_pool.schema.json
│   ├── source.schema.json
│   ├── student_history.schema.json
│   ├── golden_case.schema.json
│   ├── conflict.schema.json
│   ├── uel_module.schema.json
│   ├── uel_mapping.schema.json
│   ├── dataset_manifest.schema.json
│   ├── database.sql
│   └── postgresql.sql
├── raw/
│   ├── source_inventory.csv
│   ├── documents/                 # all 19 supplied source files
│   ├── extracted_text/            # deterministic PDF/DOCX extraction snapshots
│   └── extracted/structured_draft.json
├── normalized/
│   ├── courses.json / .csv
│   ├── prerequisites.json / .csv
│   ├── rule_coverage.json         # explicit prerequisite/corequisite coverage (see docs/ACADEMIC_RULE_COVERAGE.md)
│   ├── corequisites.json
│   ├── academic_rules.json / .csv
│   ├── program_requirements.json / .csv
│   ├── elective_pools.json / .csv
│   ├── uel_modules.json / .csv
│   ├── uel_asu_mapping.json / .csv
│   ├── dependency_edges.json / .csv
│   ├── dependency_summary.json / .csv
│   ├── source_registry.json / .csv
│   └── synthetic_student_profiles.json
├── verified/                      # APPROVED-only runtime export
│   ├── courses.json / .csv
│   ├── prerequisites.json / .csv
│   ├── corequisites.json / .csv
│   ├── academic_rules.json / .csv
│   ├── program_requirements.json / .csv
│   ├── elective_pools.json / .csv
│   ├── uel_modules.json / .csv
│   ├── uel_asu_mapping.json / .csv
│   ├── source_registry.json / .csv
│   ├── dataset_manifest.json
│   └── runtime.sqlite
├── rag/
│   ├── source_registry.json
│   ├── chunk_manifest.json
│   └── chunks.jsonl
├── golden_tests/
│   ├── all_cases.json
│   ├── eligibility.json
│   ├── prerequisites.json
│   ├── credit_rules.json
│   ├── graduation.json
│   ├── electives.json
│   ├── special_cases.json
│   └── conflicts_and_unsupported.json
├── scripts/
│   ├── extract/
│   ├── transform/
│   ├── validate/
│   └── export/
├── tests/
├── docs/
└── reports/
```

## 4. Reproducible commands

Create an environment and install dependencies:

```bash
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell
# .venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Run the complete engineering pipeline:

```bash
python pipeline.py all
```

That executes:

1. Source hash verification and text extraction.
2. Source-review staleness check.
3. Normalized dataset rebuild from `raw/extracted/structured_draft.json`.
4. Dependency graph generation.
5. RAG manifest/chunk generation.
6. Structural/schema/semantic validation.
7. Golden-case validation.
8. Review/approval/conflict report generation.
9. APPROVED-only verified export.
10. Development + runtime SQLite exports.
11. Unit/integrity tests.
12. Package checksum manifest.

Individual commands are also available:

```bash
python pipeline.py check-sources
python pipeline.py extract
python pipeline.py transform
python pipeline.py rag
python pipeline.py validate
python pipeline.py reports
python pipeline.py export
python pipeline.py sqlite
```

After academic decisions are entered in `configs/approvals.yaml`, use:

```bash
python pipeline.py release
```

`release` reruns the pipeline, applies human decisions, validates them, and regenerates the verified export.

## 5. Important maintenance rule

The Excel workbook in `reports/academic_data_master_reference.xlsx` is a review artifact only. The pipeline no longer depends on it.

The canonical maintenance flow is:

```text
raw/documents
→ raw/extracted_text
→ raw/extracted/structured_draft.json
→ normalized/
→ verified/
```

If a source file changes, `pipeline.py extract` detects the changed hash and stops the release. `reports/source_review_queue.json` identifies which curated records are affected. The task owner reviews only those records; there is no need to rebuild the workbook from zero.

## 6. Approval lifecycle

Allowed states:

```text
EXTRACTED
SOURCE_VERIFIED
ACADEMICALLY_REVIEWED
APPROVED
BLOCKED
SUPERSEDED
```

`SOURCE_VERIFIED` means the value was traced to the supplied source. It does **not** mean a university academic reviewer approved it.

The Planning Engine production export accepts only:

```text
approval_status = APPROVED
```

Critical entities include courses, prerequisites/co-requisites, academic rules, program requirements, and elective pools.

## 7. Conflict policy

No academic conflict is auto-resolved.

The package preserves both source values, source IDs/pages, conflict status, and resolution history. Human decisions are entered only in `configs/approvals.yaml`.

Key current blockers include:

- Regulation 2023 full-bylaw vs 23P course-tree differences.
- `CSE486` incomplete prerequisite (`PHM113 AND ...`).
- CAIE technical electives: `18 CH` vs seven `3 CH` slots (`21 CH`).
- Regulation 2018 exact study-level boundary interpretation.

See `reports/academic_review_decisions_template.csv` for the reviewer-facing queue.

## 8. Prerequisites/co-requisites

`normalized/prerequisites.json` stores logical expression trees rather than relying on free-text strings. The schema supports:

- `AND`
- `OR`
- nested expressions
- `COURSE_PASSED`
- `CONDITIONAL_COURSE_PASSED`
- `CONCURRENT_COURSE`
- `MIN_EARNED_CREDITS`
- `MIN_GRADE`
- `ENTRY_REQUIREMENT`
- `UNRESOLVED_CONDITION`

No unambiguous corequisite rule was found in the current normalized source set, so `normalized/corequisites.json` is intentionally empty rather than fabricated. The disputed CSE493 concurrent-registration wording remains a tracked conflict until academic review.

## 9. RAG boundary

This package prepares source metadata and chunks only. It does not implement embeddings, pgvector, retrieval ranking, reranking, or LLM generation.

The RAG owner receives:

- stable `source_id`
- file hash
- regulation/program tags
- document type/version
- source/page mapping
- chunk hashes
- chunk text in `rag/chunks.jsonl`

## 10. Backend/database use

For development, use `reports/development_dataset.sqlite` or `normalized/`.

For academic computation in production, use **only `verified/`**.

Database references:

- SQLite: `schemas/database.sql`
- PostgreSQL: `schemas/postgresql.sql`
- Integration guidance: `docs/BACKEND_INTEGRATION.md`

## 11. Validation meaning

A normal pre-approval run should show:

```text
structural_status = PASS
release_status    = BLOCKED
errors            = 0
```

That is correct. `BLOCKED` means the package refuses to present source-derived academic facts as human-approved facts.

See `reports/validation_report.json` for the complete result.

## 12. Student privacy

Only synthetic student profiles are included. Real student records must not be committed to this repository. Production history should conform to `schemas/student_history.schema.json` and the corresponding database tables.

## 13. Submission evidence

Use these files when reviewing or presenting the task:

- `docs/REQUIREMENTS_TRACEABILITY.md`
- `docs/SUBMISSION_REPORT.md`
- `TASK_OWNER_GUIDE.md`
- `reports/validation_report.json`
- `reports/conflicts.csv`
- `reports/approval_report.csv`
- `reports/package_manifest.json`
