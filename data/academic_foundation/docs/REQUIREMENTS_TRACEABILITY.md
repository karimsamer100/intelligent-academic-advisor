# Requirements Traceability Matrix

This matrix maps the task specification to concrete deliverables in this package. **Implemented** means the engineering artifact exists and is validated. **External academic review pending** is not a missing engineering artifact; it is the mandatory human approval gate required by the task.

| Task section | Requirement | Status | Implementation / evidence |
|---|---|---|---|
| 1 | Complete Academic Data Foundation, not only Excel | ✅ Implemented | `raw/`, `normalized/`, `verified/`, `rag/`, `scripts/`, `schemas/`, `reports/` |
| 3 | Never guess conflicts | ✅ Implemented | `reports/conflicts.json`, `configs/approvals.yaml`, validator approval gates |
| 4 | Required folder separation | ✅ Implemented | Repository structure matches logical requested layout |
| 5 | Clean source registry with stable IDs/hash/version/path | ✅ Implemented | `configs/documents.yaml`, `raw/source_inventory.csv`, `normalized/source_registry.*` |
| 6 | Regulation-aware normalized course dataset | ✅ Implemented | `normalized/courses.json/.csv`, 188 records |
| 7 | Machine-readable prerequisite/co-requisite expressions | ✅ Implemented | `normalized/prerequisites.json`, `normalized/corequisites.json`, `schemas/prerequisite.schema.json` |
| 8 | Regulation 2023 conflict lifecycle | ✅ Engineering implemented / 🟡 review pending | `reports/conflicts.csv`, `academic_review_decisions_template.csv`; no conflict guessed |
| 9 | CSE486 incomplete prerequisite | ✅ Correctly blocked / 🟡 review pending | `CF-2023-019`, prerequisite expression includes `UNRESOLVED_CONDITION` |
| 10 | CAIE 18 CH vs 21 CH issue | ✅ Correctly blocked / 🟡 review pending | `CF-2023-018`; dependent pools/requirements blocked |
| 11 | Machine-readable academic rules | ✅ Implemented | `normalized/academic_rules.json`, 70 structured rules with `conditions` + `result` |
| 12 | Machine-readable program requirements | ✅ Implemented | `normalized/program_requirements.json`, 22 records |
| 13 | Elective pools | ✅ Implemented | `normalized/elective_pools.json`, 12 pool definitions |
| 14 | UEL modules/mapping + 100% weight validation | ✅ Implemented | 48 modules, 73 mappings, validator weight-sum check |
| 15 | Explicit approval lifecycle | ✅ Implemented | Schemas + `configs/approvals.yaml` + approval script |
| 16 | Provenance for critical values | ✅ Implemented | source ID/file/page/extraction/verification/approval fields in normalized entities |
| 17 | Golden academic test cases | ✅ Implemented / 🟡 academic sign-off pending | 41 cases + validator + planner-output evaluator |
| 18 | Normalized student-history schema | ✅ Implemented | `schemas/student_history.schema.json`, DB tables, synthetic examples |
| 19 | Automated validation | ✅ Implemented | `scripts/validate/validate_data.py`, schemas, source, graph, UEL, approval and export checks |
| 20 | Conflict report with history | ✅ Implemented | `reports/conflicts.*`, `conflict_resolution_history.jsonl` created when decisions are applied |
| 21 | Config files, no path/rule hardcoding in runtime | ✅ Implemented | `configs/*.yaml`; academic semantic values live in data, not Planning Engine code |
| 22 | Repeatable extract/transform/validate/export scripts | ✅ Implemented | `pipeline.py` and `scripts/`; normalized rebuild does not depend on Excel |
| 23 | RAG metadata responsibilities only | ✅ Implemented | `rag/source_registry.json`, `chunk_manifest.json`, `chunks.jsonl`; no embedding/vector logic |
| 24 | APPROVED-only runtime export | ✅ Implemented | `verified/`, `export_verified.py`; unapproved/blocked records excluded |
| 25 | Dataset manifest/versioning | ✅ Implemented | `VERSION`, `verified/dataset_manifest.json`, package hashes |
| 26 | README/how-to-update/source authority/known issues | ✅ Implemented | `README.md`, `TASK_OWNER_GUIDE.md`, docs/reports |
| 27 | Prohibited behaviors prevented | ✅ Implemented | validators and approval gates prohibit guessed/blocked/unapproved runtime data |
| 28 | Final deliverable data/verification/engineering/docs | ✅ Engineering deliverables present / 🟡 academic sign-off pending | This matrix + validation/report artifacts |
| 29 | Definition of Done pipeline | ✅ Engineering pipeline implemented | `python pipeline.py all` and `python pipeline.py release` |
| 30 | Correct, traceable, approved, machine-readable, reproducible, testable | ✅ all engineering properties; 🟡 `approved` remains reviewer-controlled | Validation refuses to claim academic approval without reviewer evidence |
