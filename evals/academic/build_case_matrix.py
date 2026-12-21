#!/usr/bin/env python3
"""Generate the B10/B11 evaluation case matrix from the tracked fixtures and data.

Everything here is derived: the B10 cases, the B11 coverage file, the tracked Planning data
(``data/academic``) and the synthetic students.  The "current Planning result" column is produced
by running the real adapter and eligibility service in development mode; it is a description of
what the engine returns TODAY, never an academic oracle.

Usage (from the repository root)::

    PYTHONPATH=backend python evals/academic/build_case_matrix.py          # print
    PYTHONPATH=backend python evals/academic/build_case_matrix.py --write  # docs/planning/...
    PYTHONPATH=backend python evals/academic/build_case_matrix.py --check  # fail if stale
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
OUTPUT = REPO / "docs" / "planning" / "EVALUATION_CASE_MATRIX.md"
CASES = REPO / "evals" / "academic" / "synthetic_evaluation_cases.json"
GOLDEN = REPO / "evals" / "academic" / "golden_case_coverage.json"
STUDENTS = REPO / "evals" / "academic" / "synthetic_students.json"
DATA_ROOT = REPO / "data" / "academic"

# test_condition values that the live runner cannot induce: live_eval.py never reads the field.
FAULT_CONDITIONS = {
    "RAG_SERVICE_FAILURE",
    "ONE_TARGETED_REPAIR",
    "PARTIAL_TOOL_FAILURE",
    "LLM_TIMEOUT_AFTER_PLANNING",
    "ALL_TOOLS_FAILED",
}

CLASS_LABELS = {
    "LIVE_DEFINITIVE": "live now; Planning gives a definitive (non-authoritative) result",
    "LIVE_REVIEW_LIMITED": "live now; structural checks only (data requires human review)",
    "LIVE_STRUCTURAL": "live now; no academic data dependency (routing/clarification/security)",
    "NEEDS_RAG_CORPUS": "live; additionally needs an ingested document corpus",
    "OFFLINE_ONLY_FAULT": "offline only; the live runner cannot inject this fault",
}


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


class Planning:
    """Real adapter + eligibility service over the tracked data and synthetic students."""

    def __init__(self) -> None:
        from app.planning.domain.course import CourseIdentity
        from app.planning.domain.eligibility import EligibilityRequest
        from app.planning.domain.version import DatasetVersion
        from app.planning.eligibility.service import EligibilityService
        from app.planning.policy import ExecutionPolicy
        from app.planning.repositories.adapters.academic_data_adapter import (
            JsonAcademicDataAdapter,
        )
        from app.planning.repositories.adapters.academic_data_types import (
            AcademicDataConfig,
            AcademicDataSourceMode,
        )
        from app.planning.repositories.adapters.student_json_repository import (
            JsonStudentRepository,
        )
        from app.planning.rules.evaluator import RuleEvaluator

        self._identity = CourseIdentity
        self._request = EligibilityRequest
        loaded = JsonAcademicDataAdapter.load(
            AcademicDataConfig(
                package_root=DATA_ROOT,
                source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
            )
        )
        assert loaded.value is not None, loaded.diagnostics
        self.adapter = loaded.value
        self.students = JsonStudentRepository(STUDENTS)
        self.service = EligibilityService(
            RuleEvaluator(
                ExecutionPolicy.development(),
                DatasetVersion("case-matrix", source="normalized"),
            )
        )

    def student(self, persona_id: str):
        return self.students.get_student_state(persona_id)

    def course_state(self, persona_id: str, code: str) -> dict[str, Any]:
        """Data state of one course in the persona's regulation/program."""

        student = self.student(persona_id)
        try:
            identity = self._identity(
                regulation=student.regulation, program=student.program, course_code=code
            )
        except (TypeError, ValueError):
            return {"found": False, "problem": "MALFORMED_COURSE_CODE"}
        course = self.adapter.get_course(identity).value
        if course is None:
            return {"found": False, "problem": "COURSE_NOT_FOUND"}
        lookup = self.adapter.get_eligibility_rules(identity)
        statements = {s.relation_kind: s for s in lookup.coverage}
        prerequisite = statements.get("PREREQUISITE")
        conflicts = sorted(
            {c for d in lookup.diagnostics for c in d.conflict_ids}
        )
        course_conflicts = course_conflict_ids().get(identity.course_id, [])
        conflicts = sorted({*conflicts, *course_conflicts})
        global_gap = any(d.field == "eligibility_coverage" for d in lookup.diagnostics)
        return {
            "history_coverage": getattr(student.history_coverage, "value", str(student.history_coverage)),
            "global_prerequisite_gap": global_gap,
            "found": True,
            "identity": identity,
            "course": course,
            "rule_set": lookup.value,
            "prerequisite_coverage": (
                prerequisite.coverage_status if prerequisite else "NOT_RECORDED"
            ),
            "course_approval": course.approval_status.value,
            "conflicts": conflicts,
            "regulation": student.regulation.value,
        }

    def eligibility(self, persona_id: str, code: str) -> dict[str, Any]:
        state = self.course_state(persona_id, code)
        if not state["found"]:
            return {"outcome": state["problem"], "state": state}
        result = self.service.check(
            self._request(
                student=self.student(persona_id),
                course=state["course"],
                rule_set=state["rule_set"],
            )
        )
        return {
            "outcome": result.status.value,
            "authoritative": result.metadata.authoritative,
            "reasons": [r.value for r in result.metadata.reason_codes],
            "state": state,
        }

    def requirement_set_status(self, persona_id: str) -> str:
        student = self.student(persona_id)
        return self.adapter.get_requirement_set(
            regulation=student.regulation, program=student.program
        ).status.value


def course_conflict_ids() -> dict[str, list[str]]:
    """Conflict ids recorded on course records of the tracked data (not exposed by the domain Course)."""

    records = _load_json(DATA_ROOT / "normalized" / "courses.json")
    return {item["course_id"]: list(item.get("conflict_ids", [])) for item in records}


def _tools(case: dict[str, Any]) -> list[str]:
    return list(case.get("required_tools") or ([case["expected_tool"]] if case.get("expected_tool") else []))


def classify(case: dict[str, Any], planning: Planning) -> dict[str, Any]:
    tools = _tools(case)
    persona = case["persona_id"]
    code = case.get("course_code")
    row: dict[str, Any] = {
        "tools": tools,
        "data": "-",
        "planning_today": "-",
        "execution_class": "LIVE_STRUCTURAL",
        "blocker": "",
    }
    if case.get("test_condition") in FAULT_CONDITIONS:
        row.update(
            execution_class="OFFLINE_ONLY_FAULT",
            blocker=f"fault `{case['test_condition']}` is not injected by live_eval.py; covered by offline orchestration tests",
        )
        return row
    if "degree_audit" in tools:
        status = planning.requirement_set_status(persona)
        row["data"] = f"requirement set {status}"
        row["planning_today"] = f"audit with {status} requirement coverage"
        if status != "COMPLETE":
            row.update(
                execution_class="LIVE_REVIEW_LIMITED",
                blocker="degree requirements are not approved/complete (open requirement conflict); structural only",
            )
        else:
            row["execution_class"] = "LIVE_DEFINITIVE"
    if code and ("check_course_eligibility" in tools or "get_course_information" in tools):
        state = planning.course_state(persona, code)
        if not state["found"]:
            row["data"] = f"{code}: {state['problem']}"
            row["planning_today"] = state["problem"]
            row["execution_class"] = "LIVE_STRUCTURAL"
            row["blocker"] = ""
        else:
            coverage = state["prerequisite_coverage"]
            bits = [f"{code} R{str(state['regulation'])[-2:]}", f"prereq {coverage}", f"course {state['course_approval']}"]
            if state["conflicts"]:
                bits.append("conflicts " + "/".join(state["conflicts"]))
            row["data"] = "; ".join(bits)
            result: dict[str, Any] = {}
            if "check_course_eligibility" in tools:
                result = planning.eligibility(persona, code)
                row["planning_today"] = result["outcome"]
                review_limited = result["outcome"] in {"HUMAN_REVIEW_REQUIRED", "BLOCKED_BY_UNVERIFIED_RULE", "UNSUPPORTED"} or (
                    result["outcome"] == "NOT_ELIGIBLE" and coverage != "COMPLETE_WITH_RULES"
                )
            else:
                row["planning_today"] = f"course info: prerequisites {coverage}"
                review_limited = coverage not in {"COMPLETE_WITH_RULES", "COMPLETE_NO_RULES"}
            if state["history_coverage"] != "COMPLETE":
                row["data"] += f"; history {state['history_coverage']}"
            if review_limited and row["execution_class"] != "LIVE_REVIEW_LIMITED":
                if coverage == "UNKNOWN":
                    reason = "prerequisite coverage is UNKNOWN (no reviewed statement)"
                elif coverage != "COMPLETE_WITH_RULES":
                    reason = f"prerequisite coverage is {coverage}"
                elif state["course_approval"] == "BLOCKED":
                    reason = f"course record is BLOCKED by {', '.join(state['conflicts']) or 'an open data conflict'}"
                elif state["history_coverage"] != "COMPLETE":
                    reason = f"student history coverage is {state['history_coverage']}"
                elif state["global_prerequisite_gap"]:
                    reason = "an unmodelled global prerequisite rule leaves rule coverage incomplete"
                else:
                    reason = "Planning reasons: " + ", ".join(result.get("reasons", [])) if "check_course_eligibility" in tools else "data review required"
                row.update(execution_class="LIVE_REVIEW_LIMITED", blocker=reason + "; structural checks only")
            elif row["execution_class"] not in {"LIVE_REVIEW_LIMITED"}:
                row["execution_class"] = "LIVE_DEFINITIVE"
    if "search_official_documents" in tools:
        row["data"] = (row["data"] + "; " if row["data"] != "-" else "") + "ingested RAG corpus"
        if row["execution_class"] != "OFFLINE_ONLY_FAULT":
            row["execution_class"] = "NEEDS_RAG_CORPUS"
            row["blocker"] = "needs PostgreSQL/pgvector with the ingested official documents"
    return row


def capabilities(case: dict[str, Any], row: dict[str, Any]) -> frozenset[str]:
    caps = {f"tool:{tool}" for tool in row["tools"]}
    caps.add(f"lang:{case['language_expected']}")
    caps.add(f"kind:{case['kind']}/{case['category']}")
    caps.add(f"class:{row['execution_class']}")
    if row["planning_today"] not in {"-", ""}:
        caps.add(f"planning:{row['planning_today']}")
    if case.get("test_condition"):
        caps.add(f"condition:{case['test_condition']}")
    return frozenset(caps)


def minimal_cover(rows: list[tuple[dict[str, Any], dict[str, Any]]], eligible: set[str]) -> list[str]:
    """Greedy set cover over the capabilities of the eligible cases (deterministic)."""

    universe: set[str] = set()
    caps = {}
    for case, row in rows:
        if case["id"] in eligible:
            caps[case["id"]] = capabilities(case, row)
            universe |= caps[case["id"]]
    chosen: list[str] = []
    remaining = set(universe)
    while remaining:
        best = max(sorted(caps), key=lambda cid: (len(caps[cid] & remaining), cid == "B10-001"))
        gain = caps[best] & remaining
        if not gain:
            break
        chosen.append(best)
        remaining -= gain
    return sorted(chosen)


def render() -> str:
    cases = _load_json(CASES)["cases"]
    golden = _load_json(GOLDEN)
    planning = Planning()
    rows = [(case, classify(case, planning)) for case in cases]
    by_id = {case["id"]: (case, row) for case, row in rows}

    signature_owner: dict[tuple, str] = {}
    duplicates: dict[str, str] = {}
    for case, row in rows:
        signature = (
            case["regulation"], tuple(row["tools"]), case["kind"], case["category"], case["language_expected"],
            row["execution_class"], row["planning_today"], case.get("test_condition"),
        )
        if signature in signature_owner:
            duplicates[case["id"]] = signature_owner[signature]
        else:
            signature_owner[signature] = case["id"]

    executable = {cid for cid, (_c, row) in by_id.items() if row["execution_class"] != "OFFLINE_ONLY_FAULT"}
    no_infra = {cid for cid in executable if by_id[cid][1]["execution_class"] != "NEEDS_RAG_CORPUS"}
    minimal_all = minimal_cover(rows, executable)
    minimal_no_rag = minimal_cover(rows, no_infra)

    counts = Counter(row["execution_class"] for _c, row in rows)
    out: list[str] = []
    w = out.append
    w("# Evaluation Case Matrix (B10 live matrix and B11 golden coverage)")
    w("")
    w("Generated by `evals/academic/build_case_matrix.py` (`--check` fails when this file is stale). "
      "Inputs: `evals/academic/synthetic_evaluation_cases.json`, `golden_case_coverage.json`, the tracked "
      "Planning data in `data/academic/`, and `synthetic_students.json`. The *Planning today* column is the "
      "real adapter + eligibility service in development mode; it describes current engine output and is "
      "**not** an academic oracle. No live run was used.")
    w("")
    w("## 1. Execution classes")
    w("")
    w("| Class | Meaning | B10 cases |")
    w("|---|---|---:|")
    for key, label in CLASS_LABELS.items():
        w(f"| `{key}` | {label} | {counts.get(key, 0)} |")
    w("")
    w("`LIVE_REVIEW_LIMITED` cases are valid structural tests (tool selection, argument trust, fact "
      "preservation, grounding) but cannot demonstrate a *definitive* academic answer until the cited data "
      "issue is resolved by a human reviewer. Expectations were not relaxed for them.")
    w("")
    w("## 2. B10 matrix (40 cases)")
    w("")
    w("| Case | Persona | What it tests | Tools | Data / prerequisites | Planning today | Class | Unique? | Blocker |")
    w("|---|---|---|---|---|---|---|---|---|")
    for case, row in rows:
        what = f"{case['kind'] if case['kind'] == case['category'] else case['kind'] + '/' + case['category']} ({case['language_expected']})"
        unique = "yes" if case["id"] not in duplicates else f"same as {duplicates[case['id']]}"
        tools = ", ".join(t.replace("check_course_eligibility", "eligibility").replace("get_course_information", "course_info")
                          .replace("search_official_documents", "rag").replace("degree_audit", "audit") for t in row["tools"]) or "none"
        w(f"| {case['id']} | {case['persona_id'].removeprefix('SYN-')} | {what} | {tools} | {row['data']} | "
          f"{row['planning_today']} | `{row['execution_class']}` | {unique} | {row['blocker'] or '-'} |")
    w("")
    w("## 3. Findings the matrix makes visible")
    w("")
    fault = sorted(cid for cid, (_c, r) in by_id.items() if r["execution_class"] == "OFFLINE_ONLY_FAULT")
    w(f"* **Fault-injection cases are not live-executable** ({', '.join(fault)}): `live_eval.py` never reads "
      "`test_condition`, so a live run would exercise the normal path and could report a misleading PASS. "
      "Their behavior is covered by the offline orchestration tests.")
    definitive = sorted(cid for cid, (_c, r) in by_id.items() if r["execution_class"] == "LIVE_DEFINITIVE")
    w(f"* **Cases that can already produce a definitive (non-authoritative) answer today:** {', '.join(definitive) or 'none'}.")
    limited = sorted(cid for cid, (_c, r) in by_id.items() if r["execution_class"] == "LIVE_REVIEW_LIMITED")
    w(f"* **Cases limited by data review:** {', '.join(limited)}.")
    not_elig = sorted(cid for cid, (_c, r) in by_id.items() if r["planning_today"] == "NOT_ELIGIBLE")
    w(f"* **A definitive NOT_ELIGIBLE outcome from complete rules is exercised by:** {', '.join(not_elig) or 'no B10 case'}.")
    w("")
    w("## 4. Smallest meaningful live set")
    w("")
    w("Greedy set cover over capabilities (tool, language, kind/category, execution class, current Planning "
      "outcome, fault condition). Deterministic; recomputed on every run.")
    w("")
    w(f"* **Without a document corpus ({len(minimal_no_rag)} cases):** {', '.join(minimal_no_rag)}")
    w(f"* **Including RAG cases ({len(minimal_all)} cases):** {', '.join(minimal_all)}")
    redundant = sorted(duplicates)
    w("* **Redundant under the signature (tools, kind, category, language, class, outcome):** "
      + (", ".join(f"{cid}~{duplicates[cid]}" for cid in redundant) or "none"))
    w("")
    w("### Gap: no B10 case exercises a rule-evaluated eligibility outcome on R23 data")
    w("")
    w("Every R23 CSE221 case lands on a short-circuit (`ALREADY_COMPLETED`, `CURRENTLY_REGISTERED`) before any "
      "prerequisite rule is evaluated, and CSE121 has no prerequisite rule to evaluate. The proposals below "
      "were computed with the real engine today (development mode, non-authoritative); they are **not** part of "
      "the 40-case contract and need owner approval before being added.")
    w("")
    w("| Proposed case | Persona | Course | Planning today | Why it is useful |")
    w("|---|---|---|---|---|")
    proposals = (
        ("B10-041", "SYN-R23-NEW-001", "CSE221", "definitive NOT_ELIGIBLE: AND(CSE141, CSE121), nothing passed"),
        ("B10-042", "SYN-R23-REPEAT-001", "CSE221", "definitive ELIGIBLE: AND satisfied, including a repeated course (F then B)"),
        ("B10-043", "SYN-R23-CURRENT-001", "CSE142", "definitive ELIGIBLE: single prerequisite CSE141 satisfied"),
    )
    for pid, persona, code, why in proposals:
        outcome = planning.eligibility(persona, code)
        w(f"| {pid} | {persona.removeprefix('SYN-')} | {code} | {outcome['outcome']} | {why} |")
    w("")
    w("### First verified academic workflow (what a human reviewer must unlock)")
    w("")
    w("Smallest R23/CAIE subset: **CSE121** (reviewed *no prerequisites*) and **CSE221** (AND rule, approvals). "
      "**CSE141** is CSE221's other prerequisite; reviewing it is recommended for chain consistency but no case "
      "needs it. Persona histories: `NEW-001` none; `CURRENT-001` passed CSE121, CSE141 and is registered in CSE221; "
      "`REPEAT-001` failed then passed CSE121 and passed CSE141; `PROGRESS-001` passed CSE121, CSE141, CSE221, CSE241. "
      "Evidence: `ACADEMIC_REVIEW_EVIDENCE_R23_CAIE.md`.")
    w("")
    w("| Step | Case | Demonstrates | Needs from the human reviewer |")
    w("|---|---|---|---|")
    w("| 1 | B10-001 | eligibility, course with **no** prerequisites | CSE121 coverage review (recorded from Bylaw 2023 p.557, pending owner confirmation) |")
    w("| 2 | B10-002 | static info with confirmed-no-rules rendering | same |")
    w("| 3 | B10-003 | already-completed short-circuit (PROGRESS-001, CSE221) | nothing new |")
    w("| 4 | B10-041 / B10-042 *(proposed)* | both definitive outcomes of the CSE221 AND rule | CSE221 rule row, coverage, course reviewed |")
    w("| 5 | authority | the same results become `authoritative` | approvals of the records above (and zero open conflicts on them) |")
    w("")
    w("B10-004 (CSE241) now evaluates definitively: conflict CF-2023-002 was resolved in favour of the Final CAIE "
      "study plan (2025), so its course record is no longer `BLOCKED`.")
    w("")
    w("## 5. B11 golden coverage (41 cases)")
    w("")
    summary = golden["summary"]
    w(f"Executed {summary['executed_cases']}, blocked {summary['blocked_cases']}, fully verified "
      f"{summary['fully_verified_cases']}, expectation conflicts {summary['expectation_conflict_cases']}, "
      f"owner review {summary['owner_review_cases']}. **B11 academic validation is not complete: no golden case is fully verified.**")
    w("")
    refs: dict[str, list[str]] = defaultdict(list)
    for case, _row in rows:
        for ref in case.get("b11_references", []):
            refs[ref].append(case["id"])
    w("| Golden case | Execution | Assessment | Owner review | Linked B10 | Reason (abridged) |")
    w("|---|---|---|---|---|---|")
    for item in golden["cases"]:
        reason = " ".join(str(item.get("reason", "")).split())
        reason = reason if len(reason) <= 110 else reason[:107] + "..."
        w(f"| {item['test_id']} | {item['execution_status']} | {item['assessment']} | "
          f"{'yes' if item['owner_review_required'] else 'no'} | {', '.join(refs.get(item['test_id'], [])) or '-'} | {reason} |")
    w("")
    buckets = Counter((item["execution_status"], item["assessment"]) for item in golden["cases"])
    w("| Execution | Assessment | Cases |")
    w("|---|---|---:|")
    for (execution, assessment), count in sorted(buckets.items()):
        w(f"| {execution} | {assessment} | {count} |")
    w("")
    return "\n".join(out).rstrip("\n") + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    text = render()
    if args.write:
        OUTPUT.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {OUTPUT}")
        return 0
    if args.check:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.is_file() else ""
        if current.replace("\r\n", "\n") != text:
            print("EVALUATION_CASE_MATRIX.md is stale: run build_case_matrix.py --write", file=sys.stderr)
            return 1
        return 0
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
