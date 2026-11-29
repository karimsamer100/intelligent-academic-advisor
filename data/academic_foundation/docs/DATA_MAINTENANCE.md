# Data Maintenance / Update Procedure

## Add or update a source document

1. Preserve the original file under `raw/documents/`.
2. Add/update its entry in `configs/documents.yaml` with stable `source_id`, version, effective year, role, page count and SHA-256.
3. Run `python pipeline.py extract`.
4. If the source hash changed, review `reports/source_review_queue.json`.
5. Update only affected records in `raw/extracted/structured_draft.json` after source review.
6. Update the structured draft source snapshot after the curation is complete.
7. Run `python pipeline.py transform` and `python pipeline.py validate`.
8. If academic meaning changed, obtain approval and increment `VERSION`.

## Add a course

Add the source-derived course record to the curated structured draft with source file/page. Do not add it directly to `verified/`. Rebuild normalized data, validate references/prerequisites, obtain academic approval, then export.

## Add/change a prerequisite

Store the relation in the curated draft and represent final logic through the prerequisite expression schema. Use `AND`/`OR`/nested conditions as required. If the source is incomplete or conflicting, use a conflict record or `UNRESOLVED_CONDITION`; never infer a missing course.

## Add/change an academic rule

The normalized rule must contain `conditions` and `result`. The Planning Engine should not parse prose to discover the rule. Preserve source text and provenance alongside the executable representation.

## Resolve a conflict

Record it in `configs/approvals.yaml`; do not delete conflict history. A resolved conflict requires reviewer, date, resolution text, and any exact record patches needed to make the normalized value authoritative.
