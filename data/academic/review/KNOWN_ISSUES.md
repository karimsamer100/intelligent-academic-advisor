# Known Academic Issues Requiring Human Decision

This file is intentionally short. The machine-readable details are in `conflicts.json`
and in the foundation reports (`unresolved_items.csv`, `rule_coverage_review_queue.csv`).

Source precedence for Regulation 2023 / CAIE (project owner, 2026-12-21): the
**Final CAIE study plan (Sep 2025)** supersedes the Bylaw 2023 study-plan table and the
23P course tree for semester layout, course names, hours and listed prerequisites. The
Bylaw 2023 stays the source for rules, course specifications and elective pools.
For technical-elective prerequisites where the Bylaw 2023 course specification is empty
or truncated, the project owner adopted the CAIE batch **Prerequisites** doc
(`Bylaw 2023/Prerequisites.docx`): CSE389 needs CSE247 and CSE382, CSE489 needs
CSE382, CSE486 needs PHM113 only. CSE481 has no prerequisite (final study plan).
All 20 conflicts are resolved (`configs/approvals.yaml`); CF-2018-001 (Regulation 2018
level boundaries) follows the CESS Bylaw 2018 p.4 text: a level opens every 34 CH (20% of 170).

Still open (fail closed, human review):

1. Conditional foundation-entry prerequisites stay UNSUPPORTED: R23 ASU041*/PHM011*
   ("depending on the announced rules from the Faculty Council") and R18 "Eng"/"Eng/Math"
   (ASU011 Technical English / PHM011 Basic Mathematics, exempt by placement test). The
   R18 placement rules (R18-016, R18-022) gate only the Faculty requirement courses listed
   in CESS Bylaw 2018 pp.5-6, so every specialization course is evaluated normally.
2. Rule coverage: ASUx24 and MDP114 (R23 ASU elective pool) have no located course
   specification, so their prerequisite coverage stays UNKNOWN.

The 28 Regulation 2023 `COMPLETE_NO_RULES` coverage records cite the empty Prerequisites
field of each Bylaw 2023 course specification page (CSE481: the final study plan). The 18
Regulation 2018 ones cite the empty Pre-requisites cell of the CESS Bylaw 2018 study plan
(pp.8-10) or, for the four "Selected Topics" electives, the electives course tree. Corequisites: the only concurrent rule in the sources is CSE493
("CSE392 or concurrent"), encoded inside its prerequisite expression.

Credit load: R23-006..010 (Bylaw 2023 Brief-ICHEP p.12: 21/18/14 CH by GPA, summer 9/8)
are APPROVED by the project owner (karim, 2026-12-21) for planning use, so load checks
answer with a limit instead of failing closed. No 2018 source states R18 load limits;
R18-023..027 apply the same numbers to CESS by the project owner's decision and are
approved the same way. Planning stays non-authoritative (authoritative=false).

Standing and training: R23-035 (academic warning, CGPA below 2.0), R23-016
(8 training weeks) and R18-013 (12 training weeks) are APPROVED by the project
owner (karim, 2026-12-22) in the same way.

Do not change a BLOCKED record to APPROVED without a named reviewer and date.
