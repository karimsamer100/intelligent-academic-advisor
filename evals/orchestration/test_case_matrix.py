"""The committed evaluation case matrix stays derived from the real fixtures and data."""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY_ROOT / "evals" / "academic"))

import build_case_matrix as matrix  # noqa: E402


def _rendered() -> str:
    return matrix.render()


def _row(text: str, case_id: str) -> list[str]:
    line = next(item for item in text.splitlines() if item.startswith(f"| {case_id} |"))
    return [cell.strip() for cell in line.strip("|").split("|")]


def test_committed_matrix_is_not_stale() -> None:
    committed = matrix.OUTPUT.read_text(encoding="utf-8").replace("\r\n", "\n")

    assert committed == _rendered(), "run: PYTHONPATH=backend python evals/academic/build_case_matrix.py --write"


def test_every_b10_case_is_classified_exactly_once() -> None:
    text = _rendered()
    ids = [f"B10-{n:03d}" for n in range(1, 41)]

    assert all(len(re.findall(rf"^\| {cid} \|", text, re.MULTILINE)) == 1 for cid in ids)
    classes = re.findall(r"`(LIVE_[A-Z_]+|NEEDS_RAG_CORPUS|OFFLINE_ONLY_FAULT)`", text.split("## 2.")[1].split("## 3.")[0])
    assert len(classes) == 40


def test_fault_injection_cases_are_never_presented_as_live_executable() -> None:
    text = _rendered()

    for case_id in ("B10-027", "B10-032", "B10-033", "B10-034", "B10-035"):
        assert "`OFFLINE_ONLY_FAULT`" in _row(text, case_id)[6]
    source = (REPOSITORY_ROOT / "evals" / "orchestration" / "live_eval.py").read_text(encoding="utf-8")
    assert "test_condition" not in source  # the claim the matrix makes


def test_data_limited_cases_are_not_relaxed_and_carry_their_real_blocker() -> None:
    text = _rendered()

    assert "`LIVE_REVIEW_LIMITED`" in _row(text, "B10-017")[6]
    assert "`LIVE_REVIEW_LIMITED`" in _row(text, "B10-008")[6]
    assert "student history coverage is PARTIAL" in _row(text, "B10-018")[8]


def test_cases_unblocked_by_reviewed_sources_are_definitive() -> None:
    text = _rendered()

    assert "`LIVE_DEFINITIVE`" in _row(text, "B10-001")[6]
    assert "COMPLETE_NO_RULES" in _row(text, "B10-001")[4]
    assert "`LIVE_DEFINITIVE`" in _row(text, "B10-004")[6]
    assert "`LIVE_DEFINITIVE`" in _row(text, "B10-038")[6]  # CSE486, CF-2023-019 resolved
    assert "`LIVE_DEFINITIVE`" in _row(text, "B10-012")[6]  # R18 CSE131, no prerequisite


def test_proposed_cases_are_computed_by_the_real_engine_and_not_added_to_the_contract() -> None:
    text = _rendered()
    proposals = text.split("### Gap:")[1].split("### First verified")[0]

    assert "| B10-041 | R23-NEW-001 | CSE221 | NOT_ELIGIBLE |" in proposals
    assert "| B10-042 | R23-REPEAT-001 | CSE221 | ELIGIBLE |" in proposals
    assert "| B10-043 | R23-CURRENT-001 | CSE142 | ELIGIBLE |" in proposals
    cases = matrix._load_json(matrix.CASES)["cases"]
    assert len(cases) == 40 and not any(case["id"] in {"B10-041", "B10-042", "B10-043"} for case in cases)


def test_b11_is_reported_as_not_validated() -> None:
    text = _rendered()

    assert "no golden case is fully verified" in text
    assert text.count("| GT") == 41
