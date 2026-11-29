# Final Submission Report

## Executive result

The Academic Data Foundation has been converted from an extraction workbook into a **self-contained, reproducible, versioned development package**. All 19 supplied academic/UEL source files are included and hash-checked. The normalized data can be regenerated without the Excel workbook.

### Pipeline verification

- Source files configured: **19**
- Source files unchanged: **19**
- Missing source files: **0**
- Extracted source characters: **4,299,428**
- Courses: **188**
- Machine-readable prerequisite rules: **140**
- Academic rules: **70**
- Program requirements: **22**
- Elective pools: **12**
- UEL modules: **48**
- UEL-ASU mappings: **73**
- RAG sources: **11**
- RAG chunks: **3712**
- Golden cases: **41**
- Structural validation: **PASS**
- Structural errors: **0**
- Warnings: **0**
- Active academic conflicts/ambiguities: **20**
- Academically approved records currently recorded: **0**

## Why release status is BLOCKED

The package is intentionally strict. The task specification explicitly prohibits guessing or treating source verification as academic approval. Since no qualified reviewer identity/date was supplied, critical records remain `SOURCE_VERIFIED` or `BLOCKED`, so the production `verified/` export is empty/incomplete by design.

This is a **governance gate, not an engineering failure**. Structural validation passes with zero errors.

## Important unresolved academic decisions

1. Regulation 2023 full-bylaw vs 23P course-tree conflicts.
2. `CSE486` incomplete prerequisite.
3. CAIE technical electives: 18 CH vs 21 CH.
4. Regulation 2018 exact level-boundary interpretation.
5. Academic sign-off of critical rules/prerequisites and golden expected answers.

All are listed in `reports/academic_review_decisions_template.csv`.

## Demonstrated reproducibility

The pipeline now works without Excel:

```bash
python pipeline.py all
```

After human approvals are recorded:

```bash
python pipeline.py release
```

The release pipeline applies reviewer decisions, validates them, excludes any unresolved/unapproved academic data, creates verified JSON/CSV, and regenerates the runtime SQLite database.

## Submission recommendation

Submit the entire repository package, not only the workbook. During review, show:

1. `docs/REQUIREMENTS_TRACEABILITY.md`
2. `reports/validation_report.json`
3. `reports/conflicts.csv`
4. `reports/academic_review_decisions_template.csv`
5. `normalized/` vs `verified/` separation
6. `pipeline.py`

This demonstrates that uncertainty is deliberately governed rather than hidden.
