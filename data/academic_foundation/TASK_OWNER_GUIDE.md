# Task Owner Guide — Exactly What Is Required From You

The engineering/data work is complete and reproducible. Your remaining responsibility is the **human academic governance step required by the task itself**.

## You do NOT need to do these again

Do not rebuild Excel, manually rewrite courses into JSON, recreate the UEL mapping, write schemas, create validation scripts, make the database, or copy records into backend tables by hand. Those are already included.

## What you need to take to the academic reviewer

Open:

```text
reports/academic_review_decisions_template.csv
```

It contains the current unresolved academic decisions. The highest-priority items are:

1. Which source/value is authoritative for each Regulation 2023 full-bylaw vs 23P course-tree conflict?
2. What is the complete official prerequisite for `CSE486`?
3. Is the CAIE technical-elective requirement 18 CH or 21 CH?
4. What are the exact inclusive/exclusive Regulation 2018 study-level boundaries?
5. Confirm the critical prerequisite/rule/requirement records.
6. Confirm the expected answers of the golden test cases.

## How to record decisions

Do not directly edit `verified/`.

Record the decisions in:

```text
configs/approvals.yaml
```

Each human approval must include:

```yaml
entity_type: COURSE
entity_id: R23:CAIE:CSE241
status: APPROVED
approved_by: "Reviewer name / identifier"
approved_at: "YYYY-MM-DD"
```

A conflict must first have a documented resolution with reviewer and date. The package rejects attempts to approve a record that still has an active conflict.

## After review

Run:

```bash
python pipeline.py release
```

Then check:

```text
reports/validation_report.json
verified/dataset_manifest.json
```

When all required records are approved and all blocking conflicts are resolved, change `VERSION` from `0.9.0` to the agreed production release such as `1.0.0` and rerun `python pipeline.py release`.

## What to hand to the backend team now

For development/testing:

```text
normalized/
reports/development_dataset.sqlite
schemas/database.sql
schemas/postgresql.sql
```

For production academic computation, tell them to wait for:

```text
verified/
```

The package deliberately prevents unapproved data from silently becoming runtime truth.

## Recording an academic coverage review (new)

A course whose prerequisite or corequisite information is `UNKNOWN` can only become "verified to have
no rules" through a named review. Edit `configs/approvals.yaml` (never the datasets):
add a `coverage_reviews` entry (course, relation kind, `COMPLETE_NO_RULES`, evidence basis, the source
page that states it, your name, a real `YYYY-MM-DD` date), then a separate `approvals` entry
(`entity_type: COVERAGE`) when the record should become `APPROVED`. The review queue is
`reports/rule_coverage_review_queue.csv` (regenerate with `python pipeline.py repro`). Then run
`python pipeline.py sync-backend` and update the fingerprint pin; see `docs/ACADEMIC_RULE_COVERAGE.md`
sections 4 and 8. Do not infer "none" from a blank table cell.
