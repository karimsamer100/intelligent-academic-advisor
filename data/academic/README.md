# Academic Data

This folder contains development academic data derived from official Regulations 2018 and 2023 sources.

The original official PDFs live outside the Git repository and are not copied into this repository.

`normalized/` is **not** automatically academically approved runtime truth. It is development data that remains subject to academic review.

Development Planning and offline orchestration explicitly load
`data/academic/normalized/` through `ACADEMIC_DATA_PATH` (default:
`./data/academic`). The adapter keeps `NORMALIZED_DEVELOPMENT` and
`ExecutionPolicy.development()` semantics, so SOURCE_VERIFIED and BLOCKED
records remain non-authoritative and are never promoted to APPROVED.

An external Academic Data Foundation package may be selected explicitly by
setting `ACADEMIC_DATA_PATH` to its package root. The legacy
`ACADEMIC_DATA_FOUNDATION_PATH` setting remains supported when the new setting
is omitted; conflicting values fail configuration validation. The adapter
always selects the requested `normalized/` or `verified/` child and never
falls back between them.

For normalized development data, `DatasetVersion.version` remains the
human-readable dataset identity, while `DatasetVersion.revision` is the
canonical SHA-256 fingerprint of the nine loader-consumed JSON files. A
manifest's historical `source_hash` is separate metadata and is not reused as
the normalized content fingerprint. Official RAG documents remain a separate
`DOCUMENTS_PATH` dependency.

From a clean checkout, run the offline Planning/orchestration tests from the
repository's `backend/` directory; they require only the tracked
`data/academic/` root and do not require `data/academic_foundation/`.

```text
cd backend
python -m pytest tests/planning/test_academic_data_adapter.py tests/planning/test_academic_data_fingerprint.py tests/orchestration/test_application_composition.py tests/orchestration/test_offline_end_to_end.py -q
```

Known unresolved academic conflicts are documented under `review/`.

Critical academic decisions must eventually use approved and verified data only.

The full original Academic Data Foundation delivery remains archived outside the Git repository under `_handoffs/academic-data/` in the intended workspace layout. In this checkout, the supplied ZIP was found at the GP workspace root and was not moved or modified.
