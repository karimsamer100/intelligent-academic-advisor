# Known Academic Issues Requiring Human Decision

This file is intentionally short. The machine-readable details are in `conflicts.csv` and `unresolved_items.csv`.

1. Regulation 2023 full bylaw vs 23P course-tree differences.
2. CSE486 incomplete prerequisite expression.
3. CAIE technical-elective credit total: 18 CH vs 21 CH.
4. Regulation 2018 exact academic-level boundaries.
5. 2018 elective prerequisite arrows require academic sign-off after visual cross-check.
6. Conditional foundation-entry prerequisites require confirmation of applicability semantics.

7. Rule coverage: 29 courses (11 in Regulation 2023 / CAIE: ASUx31, CSE121, CSE141, CSE361, CSE392,
   CSE449, CSE464, CSE485, CSE489, EPM111, PHM114) have no prerequisite row and `UNKNOWN` coverage.
   None may be treated as "no prerequisites" until a reviewer records an explicit coverage review.
   Corequisite coverage is `NOT_RECORDED` for every course (the source tables have no corequisite
   column). See `ACADEMIC_RULE_COVERAGE.md` and `rule_coverage_review_queue.csv`.

Do not change a BLOCKED record to APPROVED without a named reviewer and date.
