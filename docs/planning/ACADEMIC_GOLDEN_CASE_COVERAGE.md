# B11 — Academic Golden-Case Coverage

This report records the executable coverage of
`evals/academic/golden_cases.json` against the current typed Planning
interfaces. The machine-readable source of truth for the per-case reasons is
[`evals/academic/golden_case_coverage.json`](../../evals/academic/golden_case_coverage.json).

## Reproduction

From `backend/`:

```text
python -m pytest tests/planning/test_academic_golden_cases.py -q
```

The test loads the repository-tracked `data/academic/normalized/` dataset
directly. It does not use the ignored `data/academic_foundation/` directory or
the unavailable authoritative `verified/` tier.

## Classification rules

- `EXECUTED`: the case is sent through a real typed Planning Engine operation.
- `PARTIAL_COMPONENT`: a typed requirement component is evaluated, but the
  fixture's overall claim needs unsupported or incomplete requirements.
- `EXPECTATION_CONFLICT`: Planning executes, but the fixture's expected
  decision or overall semantics do not match the current fail-closed result.
- `ACADEMIC_RESULT_MATCH_METADATA_CONFLICT`: the decision matches, but the
  fixture's source/approval metadata differs from the current normalized
  record and is not silently rewritten.
- `OWNER_REVIEW`: the typed result correctly remains unresolved because the
  source is blocked or conflicted; it is not an academic PASS.
- `BLOCKED_*`: no current typed operation or safe typed input can evaluate the
  case. The case is an explicit xfail, not an ordinary skipped test.

No case is counted as a fully verified golden PASS. Component-level results
are reported separately from full-case verification.

## Inventory and current outcome

### Regulation 2018 — 15 cases

| ID | Category | Typed interface | Current result/classification |
| --- | --- | --- | --- |
| GT18-001 | Eligibility | `EligibilityService.check` | `INELIGIBLE`, review required; incomplete R18 coverage — expectation conflict |
| GT18-002 | Eligibility | `EligibilityService.check` | `HUMAN_REVIEW_REQUIRED`; visible prerequisite is insufficient to clear incomplete coverage |
| GT18-003 | Eligibility | `EligibilityService.check` | `INELIGIBLE`, review required; incomplete R18 coverage — expectation conflict |
| GT18-004 | Eligibility | `EligibilityService.check` | `HUMAN_REVIEW_REQUIRED`; incomplete R18 coverage |
| GT18-005 | Eligibility | `EligibilityService.check` | `INELIGIBLE`, review required; incomplete R18 coverage |
| GT18-006 | Eligibility | `EligibilityService.check` | `HUMAN_REVIEW_REQUIRED`; incomplete R18 coverage |
| GT18-007 | Graduation Project | None | Blocked: no typed graduation-project earned-credit threshold operation |
| GT18-008 | Graduation Project | None | Blocked: no typed graduation-project earned-credit threshold operation |
| GT18-009 | Graduation Project / eligibility | `EligibilityService.check` | `INELIGIBLE`, review required for CSE492's incomplete rule set |
| GT18-010 | Graduation | `DegreeAuditService.audit` | GPA/credit components execute; full graduation claim is unresolved by unsupported and incomplete requirements |
| GT18-011 | Graduation | `DegreeAuditService.audit` | GPA/credit components execute; full graduation claim is unresolved by unsupported and incomplete requirements |
| GT18-012 | Electives | None | Blocked: aggregate counts lack typed course identities and allocation |
| GT18-013 | Electives | None | Blocked: aggregate counts lack typed course identities and allocation |
| GT18-014 | Field Training | `DegreeAuditService.audit` | `REQ18-006` is `UNSATISFIED` (8/12); full audit remains review-required |
| GT18-015 | Credit Rules | None | Blocked: no typed transfer-credit-limit operation |

### Regulation 2023 — 26 cases

| ID | Category | Typed interface | Current result/classification |
| --- | --- | --- | --- |
| GT23-001 | Eligibility | `EligibilityService.check` | `INELIGIBLE`; decision matches, but current source/approval metadata differs |
| GT23-002 | Eligibility | `EligibilityService.check` | `ELIGIBLE`; decision matches, but current source/approval metadata differs |
| GT23-003 | Eligibility | `EligibilityService.check` | `ELIGIBLE`; decision matches, but current source/approval metadata differs |
| GT23-004 | Registration Load | None for this fixture shape | Blocked: no course identities/per-course credits or case-specific load record |
| GT23-005 | Registration Load | None for this fixture shape | Blocked: no course identities/per-course credits |
| GT23-006 | Registration Load | None for this fixture shape | Blocked: no course identities/per-course credits |
| GT23-007 | Registration Load | None for this fixture shape | Blocked: no course identities/per-course credits for the summer proposal |
| GT23-008 | Graduation | `DegreeAuditService.audit` | GPA/credit components execute; full graduation claim is unresolved by blocked/incomplete requirements |
| GT23-009 | Graduation Project | None | Blocked: no typed completed-program-percentage threshold operation |
| GT23-010 | Graduation Project | None | Blocked: no typed completed-program-percentage threshold operation |
| GT23-011 | Field Training | `DegreeAuditService.audit` | `REQ23-005` is `UNSATISFIED` (7/8); full audit remains review-required |
| GT23-012 | Withdrawal | None | Blocked: no typed withdrawal-deadline operation |
| GT23-013 | Withdrawal | None | Blocked: no typed withdrawal-deadline operation |
| GT23-014 | Academic Standing | None | Blocked: no typed academic-standing operation |
| GT23-015 | Data Conflict | None | Blocked: 18 CH versus 21 CH conflict has no typed conflict decision; no value was selected |
| GT23-016 | Data Conflict | `EligibilityService.check` | `HUMAN_REVIEW_REQUIRED` for blocked/conflicted CSE493 source |
| GT23-017 | Course Repeat | None | Blocked: no typed repeat-grade-cap operation |
| GT23-018 | Course Repeat | None | Blocked: no typed improvement-repeat-limit operation |
| GT23-019 | Attendance | None | Blocked: attendance is not in the current StudentState/Planning contracts |
| GT23-020 | Assessment | None | Blocked: no typed assessment-threshold operation |
| GT23-021 | Assessment | None | Blocked: no typed assessment-threshold operation |
| GT23-022 | Academic Standing | None | Blocked: no typed academic-standing operation |
| GT23-023 | Dismissal | None | Blocked: no typed dismissal-condition operation |
| GT23-024 | Honours | None | Blocked: no typed honours-eligibility operation |
| GT23-025 | Add/Drop | None | Blocked: no typed add/drop-deadline operation |
| GT23-026 | Conflict / Unsupported | `EligibilityService.check` | `HUMAN_REVIEW_REQUIRED` for blocked/incomplete CSE486 prerequisite expression |

## Counts

The register contains 41 unique cases: 17 are executed through Planning and
24 are explicitly blocked. Of the executed cases, 10 have expectation
conflicts, 2 provide only a verified component, 3 have matching decisions but
fixture metadata conflicts, and 2 remain owner-review outcomes. Fourteen
cases are marked as requiring academic-owner review in the register. The
pytest run reports blocked and known-conflict cases as explicit xfails so they
remain visible in test output and cannot be mistaken for verified passes.

## Dataset and authority evidence

- Runtime/test root: `data/academic/normalized/` under the tracked
  `data/academic/` package.
- Loader-consumed files: `academic_rules.json`, `corequisites.json`,
  `courses.json`, `elective_pools.json`, `prerequisites.json`,
  `program_requirements.json`, `source_registry.json`, `uel_asu_mapping.json`,
  and `uel_modules.json`.
- Current canonical content fingerprint: `c8d4d501df39a1cacc3b510926c69da811ca8997e41fe1dfd0f7f54f79a1c283`.
- The pin includes `rule_coverage.json`. After any change to the tracked Planning datasets, recompute it and run `python data/academic_foundation/pipeline.py check-repro --mode index` (pre-commit) and `--mode head` (post-commit); both compare the snapshot-computed fingerprint with this value.
  The test recomputes this value and compares it with the register; it is not
  used as an unconditional academic expectation.
- Current normalized adapter snapshot: 169 typed courses and 49 adapter
  diagnostics during the focused load.
- Development execution remains `NORMALIZED_DEVELOPMENT` with
  `ExecutionPolicy.development()`. Results are non-authoritative even when a
  record is `SOURCE_VERIFIED`.
- `SOURCE_VERIFIED` is not `APPROVED`. CSE493 and CSE486 remain
  `BLOCKED`/`NEEDS_VERIFICATION`, and their Planning results remain review
  outcomes.

## Decisions and remaining work

The fixture should not be edited as part of B11. Before any case is promoted
to a verified golden PASS, an owner must decide how to handle the recorded
source/approval differences and the Regulation 2018 coverage gap. Completing
the blocked categories requires new typed Planning capabilities and approved
academic semantics; those are outside B11 and must not be simulated in tests.
