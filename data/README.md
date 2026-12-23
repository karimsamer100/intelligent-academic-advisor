# Data

| Folder | What it is | In Git? |
|---|---|---|
| `academic/` | The data the app uses: courses, prerequisites, rules, requirements. **Generated, do not edit** | Yes |
| `academic_foundation/` | The pipeline that builds `academic/` from the official sources | Sources only |
| `students/` | Fake demo accounts and fake SIS records | Yes |
| `prepared_rag/` | Document text split into chunks, ready to index | No |
| `model-cache/` | The BGE-M3 embedding model (about 4 GB) | No |
| `rag_debug/` | Extraction and calibration output | No |

Real student data never goes in this folder.

## Academic data

Two regulations, kept separate: 2018 (CESS) and 2023 (CAIE). The Final CAIE study plan (September 2025) wins over the
2023 bylaw for the study-plan layout and listed prerequisites; the bylaw stays the source for rules and electives.

- `SOURCE_VERIFIED` means "we found it in the document". `APPROVED` means "a named person accepted it". They are not the same.
- A missing prerequisite row never means "no prerequisites". Coverage says which it is.
- Open points and who approved what: [`academic/review/KNOWN_ISSUES.md`](academic/review/KNOWN_ISSUES.md).

### Change something

```bash
cd data/academic_foundation
# edit configs/approvals.yaml (decisions) or raw/extracted/structured_draft.json (facts from a source)
python pipeline.py repro                        # rebuild and validate, no PDFs needed
python pipeline.py sync-backend                 # publish into data/academic/
# update the fingerprint in evals/academic/golden_case_coverage.json
python pipeline.py check-repro --mode index     # before the commit
python pipeline.py check-repro --mode head      # after the commit
```

More: [`academic_foundation/README.md`](academic_foundation/README.md) (pipeline),
[`ACADEMIC_RULE_COVERAGE.md`](academic_foundation/docs/ACADEMIC_RULE_COVERAGE.md) (coverage and approvals),
[`DATA_DICTIONARY.md`](academic_foundation/docs/DATA_DICTIONARY.md) (every field, generated),
[`DATA_MAINTENANCE.md`](academic_foundation/docs/DATA_MAINTENANCE.md) (new document, course or rule).

## Document search index

The official PDFs and the filled index are not in Git. A fresh database has none, and `/api/v1/ready` does not check
for them. Either restore a dump of the `rag_sources` and `rag_chunks` tables, or index again from `prepared_rag/`:

```bash
docker compose exec backend python -m app.rag.ingestion.cli ingest-prepared --prepared-dir /data/prepared_rag
```

Indexing on a CPU is slow. Set `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` to be sure the cached model is used.
