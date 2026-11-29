# Academic Rule Coverage Contract

Status: implemented in the Academic Data Foundation (`rule_coverage.json`) and consumed by the
Academic Data Adapter. Planning semantics, eligibility algorithms and the meaning of
`HUMAN_REVIEW_REQUIRED` are unchanged. Locked decision honored: Planning Domain Semantics §23.2
(a missing prerequisite row is not "no prerequisite").

## 1. The problem this solves

Before this contract the dataset could not tell apart:

| Situation | Before |
|---|---|
| The course has rules | rule row |
| The course has **no** rules | *indistinguishable from "nothing recorded"* |
| Nothing recorded yet | missing row / empty array / null text |

The adapter therefore had to treat every row-less course as incomplete forever. A course such as
CSE121 could never be answered definitively, even after an academic reviewer confirmed it has no
prerequisites.

## 2. Coverage states

Coverage is a **separate record** from the rule rows. One record per course and relation kind;
prerequisite and corequisite coverage are independent.

| `coverage_status` | Meaning | Adapter result |
|---|---|---|
| `COMPLETE_WITH_RULES` | Rule rows exist, are mappable, and `rule_ids` lists exactly them. | Map the rules as before. |
| `COMPLETE_NO_RULES` | A **recorded source review** confirmed that no rule exists. | `RuleSetStatus.COMPLETE` with zero rules. |
| `INCOMPLETE` | Known gaps: unresolved condition, blocked/conflicted row, duplicate rows. | `INCOMPLETE` (fail closed). |
| `UNKNOWN` | Nothing was reviewed; no row and no source text were extracted. | `INCOMPLETE` (fail closed). |
| `UNSUPPORTED` | Rule content exists that the runtime cannot evaluate (entry requirement, conditional, corequisite semantics). | `INCOMPLETE` + `UNSUPPORTED_RULE`; content stays visible. |

Vocabulary used in this project:

| Phrase | Means | Where it lives |
|---|---|---|
| No rule exists | A reviewer confirmed absence | `coverage_status = COMPLETE_NO_RULES` |
| No rule has been recorded | Nothing is known | `UNKNOWN` (or no record at all) |
| Rule information is incomplete | Known, partial | `INCOMPLETE` |
| Rule information is unsupported | Known, not evaluable | `UNSUPPORTED` |
| Rule information is verified | Source evidence matches | `verification_status = SOURCE_VERIFIED` |
| Rule information is academically approved | A named human approved it | `approval_status = APPROVED` + `approved_by/at` |

**Completeness, verification and approval are three independent axes.** `COMPLETE_NO_RULES`
never implies `APPROVED`, and an approved record can still be `UNSUPPORTED`.

### Hard rules (enforced by schema, validator, pipeline and adapter)

1. A missing row, an empty JSON array, or a `null` `prerequisites_text` never means "no rules".
2. `COMPLETE_NO_RULES` requires: `coverage_basis` of `EXPLICIT_NONE_STATEMENT` or
   `ACADEMIC_REVIEW_CONFIRMED_NONE`, `reviewed_by`, `reviewed_at`, `source_id`, `source_page`,
   `evidence_note`, empty `rule_ids`, no linked conflict, and no rule rows for that course/kind.
3. `COMPLETE_NO_RULES` is **only** reachable through a `coverage_reviews` entry in
   `configs/approvals.yaml`. The pipeline never derives it.
4. A review never sets `APPROVED`. Approval is a separate `approvals` entry
   (`entity_type: COVERAGE`) and is refused for `UNKNOWN`/`INCOMPLETE`/`UNSUPPORTED` records.
5. In authoritative (verified) mode the adapter additionally requires `APPROVED` coverage.

## 3. Record shape

```json
{
  "coverage_id": "COV-PRE-R23:CAIE:CSE121",
  "course_id": "R23:CAIE:CSE121", "course_code": "CSE121",
  "regulation": 2023, "program": "CAIE",
  "relation_kind": "PREREQUISITE",
  "coverage_status": "UNKNOWN",
  "coverage_basis": "NO_RECORD_FOUND",
  "rule_ids": [],
  "evidence_note": "No relation row and no source text were extracted ...",
  "source_id": "SRC-BYLAW_2023_PDF", "source_file": "Bylaw 2023.pdf", "source_page": 161,
  "reviewed_by": null, "reviewed_at": null,
  "verification_status": "NEEDS_VERIFICATION", "approval_status": "PENDING_ACADEMIC_REVIEW",
  "approved_by": null, "approved_at": null, "conflict_ids": [],
  "critical_for_planner": true, "planner_usable": false
}
```

A reviewed "verified no prerequisites" record, as it would appear after a human review (example
values only; no such review has been recorded for any course):

```json
{ "coverage_status": "COMPLETE_NO_RULES", "coverage_basis": "EXPLICIT_NONE_STATEMENT",
  "rule_ids": [], "source_id": "SRC-BYLAW_2023_PDF", "source_page": 161,
  "evidence_note": "<exactly what the source says and where>",
  "reviewed_by": "<named reviewer>", "reviewed_at": "<date>",
  "verification_status": "SOURCE_VERIFIED", "approval_status": "ACADEMICALLY_REVIEWED" }
```

Rule rows keep their existing shape (`prerequisites.json`): AND/OR trees, rule scope,
provenance, lifecycle and conflict history are untouched.

## 4. Pipeline

```text
structured_draft.json ──build_normalized.py──► courses / prerequisites / rule_coverage
configs/coverage.yaml ──────────────────────────┘        (deterministic, sorted, LF)
configs/approvals.yaml (coverage_reviews, approvals) ──apply_approvals.py──► normalized
validate_data.py  ► schema + contract checks (see §6)
build_reports.py  ► reports/rule_coverage_review_queue.{json,csv}
export_verified.py► verified/rule_coverage.json (APPROVED only), manifest counts, exclusion report
```

* Coverage is **derived** from the rule rows; only `UNKNOWN` is emitted where no row exists.
* `configs/coverage.yaml` lists which expression/rule types are unsupported or incomplete.
* `emit_unknown_for_unreviewed.COREQUISITE` is `false` (see §5).
* Regeneration is byte-deterministic (`save_json` now always writes LF).

### Recording a human review

```yaml
# configs/approvals.yaml
coverage_reviews:
  - course_id: R23:CAIE:CSE121
    relation_kind: PREREQUISITE
    coverage_status: COMPLETE_NO_RULES
    coverage_basis: EXPLICIT_NONE_STATEMENT
    source_id: SRC-BYLAW_2023_PDF
    source_page: 161
    evidence_note: "<what the source says>"
    reviewed_by: "<named reviewer>"
    reviewed_at: "<YYYY-MM-DD>"
approvals:                                  # separate, later, human decision
  - entity_type: COVERAGE
    entity_id: COV-PRE-R23:CAIE:CSE121
    status: APPROVED
    approved_by: "<named approver>"
    approved_at: "<YYYY-MM-DD>"
```

Then run `python pipeline.py transform approve validate reports export`
(or `release`) and copy `normalized/rule_coverage.json` to `data/academic/normalized/`.

## 5. Adapter behavior and the corequisite legacy rule

`rule_coverage.json` is an **optional** artifact. Absent file or absent record = legacy behavior,
which is already fail-closed for prerequisites. When present it is part of the dataset
fingerprint; a present-but-malformed file refuses to load the dataset.

Coverage can only **add restrictions**, with one exception: a valid, reviewed
`COMPLETE_NO_RULES` prerequisite statement replaces the "no formal no-prerequisite signal" gap.
On the shipped dataset the rule-set status, rules and reason codes of all 169 courses are
identical with and without the coverage artifact (guarded by a regression test).

**Corequisite semantics: development versus authoritative mode.**

| Situation | `NORMALIZED_DEVELOPMENT` | `VERIFIED_AUTHORITATIVE` |
|---|---|---|
| No corequisite statement for the course | unchanged legacy rule: no gap when `corequisites.json` is loaded and has no record for the course (pinned by `test_empty_corequisite_dataset_preserves_complete_course_behavior`) | **fails closed**: `INCOMPLETE`, diagnostic `field=corequisites` |
| `rule_coverage.json` absent | legacy behavior | **fails closed** |
| `COMPLETE_NO_RULES`, approved, source verified, evidenced | accepted (non-authoritative) | **accepted** |
| `COMPLETE_NO_RULES`, reviewed but not `APPROVED` | accepted, `UNAPPROVED_RULE` retained | rejected, `INCOMPLETE` |
| `UNKNOWN`, `INCOMPLETE`, `UNSUPPORTED` | gap | gap |

The source tables contain no corequisite column, so strictly the truth for every course is
"unknown". Emitting `UNKNOWN` for all courses in development would turn every eligibility result
into `HUMAN_REVIEW_REQUIRED`, so that stays off by default
(`emit_unknown_for_unreviewed.COREQUISITE: false`) and the manifest reports `NOT_RECORDED`.
Authoritative decisions can therefore never rest on unreviewed corequisites. The same gate applies to prerequisites: in `VERIFIED_AUTHORITATIVE` mode every course needs an explicit coverage statement for each kind; `COMPLETE_WITH_RULES` statements must be `APPROVED` and source verified (plus approved rule rows for rule-level authority) and `COMPLETE_NO_RULES` statements must be approved and evidenced. Development mode keeps the legacy behavior. Prerequisite and
corequisite statements are evaluated independently: a no-rules prerequisite review never implies
anything about corequisites, and a corequisite gap does not change the prerequisite coverage that
`get_course_information` reports.

## 5b. `get_course_information` and the five states

The adapter attaches the evaluated statements to `AcademicDataLookup.coverage`
(`RuleCoverageStatement`: kind, status, `confirmed_no_rules`, lifecycle, `side_complete`). The
projection maps them without changing the response shape:

| State | `prerequisites.status` / `coverage.prerequisites` | Notes |
|---|---|---|
| `COMPLETE_WITH_RULES` | `COMPLETE` | rules and expressions preserved |
| `COMPLETE_NO_RULES` (confirmed) | `COMPLETE_NO_RULES` | `rules: []`; lifecycle reasons such as `UNAPPROVED_RULE` stay visible |
| `INCOMPLETE` | `INCOMPLETE` | |
| `UNKNOWN` | `UNKNOWN` | never rendered or claimed as absence |
| `UNSUPPORTED` | `UNSUPPORTED` | |
| no statement, empty rule set | `INCOMPLETE` | an ordinary empty `COMPLETE` rule set is never confirmed absence |

`coverage.corequisites` uses the same strings, plus the legacy `UNAVAILABLE`, `INCOMPLETE`,
`UNSUPPORTED`; `COMPLETE_NO_RULES` appears only for a confirmed corequisite statement.
Top-level `authoritative` additionally requires, for an empty prerequisite set, an
**approved, source-verified, confirmed** `COMPLETE_NO_RULES` statement, and the same for
corequisites. Verdict rendering prints "Prerequisites: none" only for `COMPLETE_NO_RULES`, and the
grounding guard (`UNAVAILABLE_PREREQUISITES_PRESENTED_AS_ABSENT` /
`UNAVAILABLE_COREQUISITES_PRESENTED_AS_ABSENT`) rejects absence claims for every other state.

## 6. Validation, export, manifest

`validate_data.py` errors (structural FAIL): duplicate/mismatched coverage ids, unknown course or
rule ids, rule-id mismatch, `COMPLETE_WITH_RULES` without rows, `COMPLETE_NO_RULES`/`UNKNOWN`
contradicted by rows, `COMPLETE_NO_RULES` without evidence/review/page/with a conflict, approved
incomplete coverage, missing prerequisite coverage for any course. Warnings: one per `UNKNOWN`.
Blockers (release): every non-`APPROVED` coverage record, like every other critical record.

Entry-time checks (`apply_approvals.py`): `reviewed_at` and `approved_at` must be real `YYYY-MM-DD` dates; a review must cite a registered `source_id` and a page inside that source; only **active** (`OPEN`/`IN_REVIEW`/`BLOCKED`) conflicts block a review or make coverage `INCOMPLETE` (resolved conflicts stay in the conflict history only); `COMPLETE_WITH_RULES` coverage cannot be `APPROVED` while its rule rows are not `APPROVED`. The validator re-checks dates and that last rule on the data.

`export_verified.py` exports only `APPROVED`, conflict-free coverage and writes
`reports/verified_export_exclusions.json` (per dataset: total / exported / excluded / reasons).
The manifest adds `total_course_record_count`, `prerequisite_coverage`, `corequisite_coverage`
(all five states plus `NOT_RECORDED`), `approved_rule_coverage_count`, `blocked_record_count`,
`excluded_record_counts`. `release_status`, `release_eligible` and `integration_ready` keep their
meaning.

## 7. Current data (dataset 0.9.0)

| Prerequisite coverage | Count |
|---|---:|
| `COMPLETE_WITH_RULES` | 126 |
| `COMPLETE_NO_RULES` | 0 |
| `INCOMPLETE` | 3 (CF-2023-012/014/019) |
| `UNSUPPORTED` | 11 |
| `UNKNOWN` | 29 (11 in Regulation 2023 / CAIE) |

Regulation 2023 / CAIE courses with **no** prerequisite row, all `UNKNOWN`, all requiring human
source review (the full machine list is `reports/rule_coverage_review_queue.csv`):

| Course | Name | Source |
|---|---|---|
| ASUx31 | Graduation Thesis | Bylaw 2023.pdf p.162 |
| CSE121 | Introduction to Logic Design | Bylaw 2023.pdf p.161 |
| CSE141 | Introduction to Computer Programming | Bylaw 2023.pdf p.161 |
| CSE361 | Computer Networking | Bylaw 2023.pdf p.162 |
| CSE392 | CAIE Graduation Project (1) | Bylaw 2023.pdf p.162 |
| CSE449 | Selected Topics in Software Product Lines | Bylaw 2023.pdf p.582 |
| CSE464 | Selected Topics in Distributed and Mobile Computing | Bylaw 2023.pdf p.592 |
| CSE485 | Selected Topics in Multimedia and Computer Graphics | Bylaw 2023.pdf p.607 |
| CSE489 | Selected Topics in Data Science | Bylaw 2023.pdf p.609 |
| EPM111 | Engineering Economy and Investments | Bylaw 2023.pdf p.162 |
| PHM114 | Introduction to Discrete Mathematics | Bylaw 2023.pdf p.161 |

Reviewer note (observation, not a conclusion): in the extracted text of the 23P CAIE course tree
the prerequisite cell of PHM114, CSE121 and CSE141 is empty, while the "-" marker appears only on
the ASU elective row. An empty cell is not an explicit "none" statement, so these stay `UNKNOWN`
until a reviewer confirms the page.

## 8. Git tracking and reproducibility

`data/academic_foundation/` used to be ignored wholesale. It now tracks exactly the sources needed
to reproduce the coverage contract (~0.9 MB, 60 files): `pipeline.py`, `Makefile`, `VERSION`,
`requirements.txt`, `README.md`, `configs/`, `schemas/`, `scripts/`, `tests/`, `docs/`, and the
curated `raw/extracted/structured_draft.json`. Still ignored on purpose: `raw/documents` (64 MB of
source PDFs), `raw/extracted_text`, `rag/`, and every generated artifact (`normalized/`,
`verified/`, `reports/`, `golden_tests/`, SQLite files).

| Command | Purpose |
|---|---|
| `python pipeline.py repro` | Regenerate + validate offline (`validate_data.py --skip-source-files`, which records `source_file_verification: SKIPPED`). Needs no PDFs. |
| `python pipeline.py sync-backend` | Copy the regenerated datasets and schemas into the tracked `data/academic/` tree (only when JSON content differs). |
| `python pipeline.py check-repro --mode index\|head` | Strict clean-snapshot proof from the Git index or from HEAD (below). |
| `python pipeline.py release` / `all` | Unchanged full pipeline; validates source-file hashes when the PDFs are present. |

### Strict reproducibility modes

`scripts/validate/check_reproducibility.py --mode index|head` never reads the working tree. It
builds an isolated snapshot from exactly one Git source:

| Mode | Snapshot source | Use |
|---|---|---|
| `--mode index` | the Git index (`git checkout-index`): staged content only; untracked and ignored files are impossible | pre-commit gate: `python pipeline.py check-repro --mode index` |
| `--mode head` | committed `HEAD` (`git archive`) | post-commit and CI gate: `python pipeline.py check-repro --mode head` |

Inside the snapshot (no source PDFs, no earlier generated output) it fails unless: every required
file is present (the failure names each missing file and says when it exists only in the working
tree); no generated or source-document file is tracked; `pipeline.py repro` succeeds; regenerated
datasets equal the snapshot's tracked `data/academic/normalized/*`; the tracked coverage schema equals
the Foundation schema and validates every coverage record; the dataset fingerprint computed by the
**snapshot's own backend code** (module path asserted to be inside the snapshot) equals the pin in
`evals/academic/golden_case_coverage.json`; a second regeneration is byte-identical; and the Foundation
tests pass (unless `--no-tests`).

`backend/tests/test_foundation_reproducibility.py` runs the real repository in `head` mode in CI
(`FOUNDATION_REPRO_MODE=index` while preparing a commit) and proves the checker with a synthetic
Git repository: an untracked, an ignored, or a missing required file fails explicitly; edits that
exist only in the index or working tree cannot influence `head` mode; a tampered staged backend
fingerprint implementation is detected even when the working tree is pristine.

Workflow for a data change: edit `configs/approvals.yaml` (reviews/approvals) -> `python pipeline.py repro`
-> `python pipeline.py sync-backend` -> update the fingerprint pin in `evals/academic/golden_case_coverage.json`
and `docs/planning/ACADEMIC_GOLDEN_CASE_COVERAGE.md` -> `python pipeline.py check-repro --mode index` -> commit -> `python pipeline.py check-repro --mode head`.

## 9. Remaining blockers

* No coverage review is recorded and nothing is approved: CSE121 and the other 28 `UNKNOWN` courses
  still need a named reviewer; the 20 conflicts and all approvals are open.
* Corequisite review has not started (`NOT_RECORDED` for every course); strict development-mode
  corequisite coverage is an owner decision.
