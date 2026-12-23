# Documentation map

Start here. Each file covers one topic; if two disagree, the code wins, then `Project_Decisions.md`.

| I want to know... | Read |
|---|---|
| What the product is and how to run it | [`README.md`](../README.md) |
| What is done, what is left, known limits | [`project/PROJECT_STATUS.md`](project/PROJECT_STATUS.md) |
| What the team decided and must not change silently | [`decisions/Project_Decisions.md`](decisions/Project_Decisions.md) |
| How a question becomes an answer (tools, safety, errors, limits) | [`architecture/README.md`](architecture/README.md) |
| Endpoints, demo accounts, request and response shapes | [`backend-api-handoff.md`](backend-api-handoff.md) |
| Running it for real users, and the final checklist | [`deployment.md`](deployment.md) |
| Screens, mock mode, frontend code layout | [`frontend/README.md`](../frontend/README.md) |
| Where the academic data comes from and how to change it | [`data/README.md`](../data/README.md) |
| How the Planning Engine works inside | [`backend/app/planning/README.md`](../backend/app/planning/README.md) |
| What academic terms and rules mean (retake, warning, load, UEL) | [`planning/Planning_Domain_Semantics_Decisions_v2.md`](planning/Planning_Domain_Semantics_Decisions_v2.md) |
| How to test and evaluate the advisor | [`evals/README.md`](../evals/README.md) |

Generated files, never edit by hand:

- [`planning/EVALUATION_CASE_MATRIX.md`](planning/EVALUATION_CASE_MATRIX.md), written by `evals/academic/build_case_matrix.py`
- [`planning/ACADEMIC_REVIEW_EVIDENCE_R23_CAIE.md`](planning/ACADEMIC_REVIEW_EVIDENCE_R23_CAIE.md), written by `data/academic_foundation/scripts/export/build_review_evidence.py`

## Keeping it clean

- One topic, one file. Update the file above instead of adding a new report, handoff or task file.
- Task briefs, reviews and AI prompts do not belong in the repository. Put them in the pull request or keep them locally.
- Never commit `.env`, keys, private network addresses or real student data.
- New to the code (person or AI)? Read this page, the status and the decisions, then check the real code. Surface a conflict; do not guess an academic or architecture decision.

The old task briefs, checkpoint reviews, audits and project log were removed in December 2026. They are still in Git
history, for example `git show 989de64:docs/project/PROJECT_LOG.md`, or `git ls-tree -r --name-only 989de64 docs` for the list.
