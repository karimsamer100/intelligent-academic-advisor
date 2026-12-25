"""get_course_information must understand the five rule-coverage states.

The projection runs against the real adapter so the adapter statement, the
projection status, and the authority flag are tested end to end.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from app.planning.domain.course import CourseIdentity
from app.planning.domain.eligibility import CourseEligibilityRuleSet, RuleSetStatus
from app.planning.repositories.adapters.academic_data_adapter import (
    JsonAcademicDataAdapter,
)
from app.planning.repositories.adapters.academic_data_types import (
    AcademicDataSourceMode,
)
from app.tools.projections import (
    _course_information_is_authoritative,
    project_course_information,
)
from tests.planning.test_rule_coverage_adapter import (
    CSE121,
    CSE142,
    _approved,
    _coreq,
    _load,
    _no_rules_pair,
    _package,
    _record,
    _reviewed_no_rules,
    _shipped,
    _unreviewed,
    _verified,
    _with,
)


def _project(adapter: JsonAcademicDataAdapter, course_id: str) -> dict[str, Any]:
    identity = CourseIdentity.parse(course_id)
    return project_course_information(
        course_lookup=adapter.get_course(identity),
        rule_lookup=adapter.get_eligibility_rules(identity),
        source_mode=adapter.source_mode,
        dataset_version=adapter.dataset_version,
        coverage_statements=adapter.get_eligibility_rules(identity).coverage,
    )


# --------------------------------------------------------------------------
# Prerequisite coverage states
# --------------------------------------------------------------------------


def test_unknown_is_reported_as_unknown_never_as_absence(
    tmp_path: Path, academic_data_root: Path
) -> None:
    result = _project(_load(_unreviewed(tmp_path, academic_data_root)), CSE121)

    assert result["prerequisites"]["status"] == "UNKNOWN"
    assert result["coverage"]["prerequisites"] == "UNKNOWN"
    assert result["prerequisites"]["rules"] == []
    assert result["prerequisites"]["expression"] is None
    assert result["authoritative"] is False


def test_complete_with_rules_keeps_the_ordinary_complete_status(
    academic_data_root: Path,
) -> None:
    result = _project(_load(academic_data_root), CSE142)

    assert result["prerequisites"]["status"] == "COMPLETE"
    assert result["prerequisites"]["rules"]
    assert result["coverage"]["prerequisites"] == "COMPLETE"


def test_reviewed_no_rules_is_a_distinct_status_and_stays_non_authoritative(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    coverage = _with(shipped, _reviewed_no_rules(_record(shipped, CSE121)))
    result = _project(_load(_package(tmp_path, academic_data_root, coverage)), CSE121)

    assert result["prerequisites"]["status"] == "COMPLETE_NO_RULES"
    assert result["coverage"]["prerequisites"] == "COMPLETE_NO_RULES"
    assert result["prerequisites"]["rules"] == []
    assert result["prerequisites"]["status"] != "COMPLETE"
    assert result["authoritative"] is False
    # Coverage completeness never implies approval: the lifecycle stays visible.
    assert "UNAPPROVED_RULE" in result["prerequisites"]["reason_codes"]
    assert result["course"]["approval_status"] != "APPROVED"
    # Corequisites are independent and still not established.
    assert result["coverage"]["corequisites"] == "UNAVAILABLE"


@pytest.mark.parametrize(
    "overrides",
    [{"reviewed_by": None}, {"coverage_basis": None}, {"source_page": None}],
)
def test_unevidenced_no_rules_is_not_reported_as_complete_no_rules(
    tmp_path: Path, academic_data_root: Path, overrides: dict[str, Any]
) -> None:
    shipped = _shipped(academic_data_root)
    coverage = _with(
        shipped, _reviewed_no_rules(_record(shipped, CSE121), **overrides)
    )
    result = _project(_load(_package(tmp_path, academic_data_root, coverage)), CSE121)

    assert result["prerequisites"]["status"] == "INCOMPLETE"
    assert result["authoritative"] is False


@pytest.mark.parametrize(
    ("status", "expected"),
    [("INCOMPLETE", "INCOMPLETE"), ("UNSUPPORTED", "UNSUPPORTED"), ("UNKNOWN", "UNKNOWN")],
)
def test_non_complete_statements_are_projected_with_their_own_status(
    tmp_path: Path, academic_data_root: Path, status: str, expected: str
) -> None:
    shipped = _shipped(academic_data_root)
    record = _record(shipped, CSE142)
    record["coverage_status"] = status
    result = _project(
        _load(_package(tmp_path, academic_data_root, _with(shipped, record))), CSE142
    )

    assert result["prerequisites"]["status"] == expected
    assert result["prerequisites"]["rules"]  # visible, never dropped


def test_ordinary_complete_empty_rule_set_is_never_confirmed_absence(
    academic_data_root: Path,
) -> None:
    adapter = _load(academic_data_root)
    identity = CourseIdentity.parse(CSE121)
    empty_complete = CourseEligibilityRuleSet(
        target_course=identity, status=RuleSetStatus.COMPLETE
    )
    from app.planning.repositories.adapters.academic_data_types import (
        AcademicDataLookup,
    )

    result = project_course_information(
        course_lookup=adapter.get_course(identity),
        rule_lookup=AcademicDataLookup(
            value=empty_complete, dataset_version=adapter.dataset_version
        ),
        source_mode=adapter.source_mode,
        dataset_version=adapter.dataset_version,
    )

    assert result["prerequisites"]["status"] == "INCOMPLETE"


# --------------------------------------------------------------------------
# Corequisites are independent
# --------------------------------------------------------------------------


def test_corequisite_statements_project_independently(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    unknown = _project(
        _load(_package(tmp_path / "u", academic_data_root, [*shipped, _coreq(shipped, CSE142)])),
        CSE142,
    )
    none_confirmed = _project(
        _load(
            _package(
                tmp_path / "n",
                academic_data_root,
                [*shipped, _reviewed_no_rules(_coreq(shipped, CSE142))],
            )
        ),
        CSE142,
    )

    assert unknown["coverage"]["corequisites"] == "UNKNOWN"
    assert unknown["coverage"]["prerequisites"] == "COMPLETE"
    assert none_confirmed["coverage"]["corequisites"] == "COMPLETE_NO_RULES"
    assert none_confirmed["corequisites"]["reason_codes"] == []
    assert none_confirmed["coverage"]["prerequisites"] == "COMPLETE"


# --------------------------------------------------------------------------
# Authority
# --------------------------------------------------------------------------


def test_only_approved_no_rules_on_both_kinds_supports_authority(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)

    both = _project(
        _verified(tmp_path / "a", academic_data_root, _no_rules_pair(shipped)), CSE121
    )
    assert both["prerequisites"]["status"] == "COMPLETE_NO_RULES"
    assert both["coverage"]["corequisites"] == "COMPLETE_NO_RULES"
    assert both["authoritative"] is True

    for name, kwargs in (
        ("pre", {"approve_prerequisite": False}),
        ("co", {"approve_corequisite": False}),
    ):
        partial = _project(
            _verified(
                tmp_path / name,
                academic_data_root,
                _no_rules_pair(shipped, **kwargs),
            ),
            CSE121,
        )
        assert partial["authoritative"] is False, name


def test_missing_corequisite_coverage_blocks_authority_in_authoritative_mode(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    coverage = _with(shipped, _approved(_reviewed_no_rules(_record(shipped, CSE121))))
    result = _project(_verified(tmp_path, academic_data_root, coverage), CSE121)

    assert result["coverage"]["corequisites"] == "INCOMPLETE"
    assert result["authoritative"] is False


def test_authority_function_keeps_its_legacy_contract(
    academic_data_root: Path,
) -> None:
    adapter = _load(academic_data_root)
    identity = CourseIdentity.parse(CSE142)
    course = adapter.get_course(identity).value
    rule_set = adapter.get_eligibility_rules(identity).value

    # Development data is never authoritative, whatever the corequisite status.
    assert (
        _course_information_is_authoritative(
            course,
            rule_set,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
            corequisite_status="AVAILABLE",
        )
        is False
    )


# --------------------------------------------------------------------------
# Eligibility projections explain rule coverage consistently with course information
# --------------------------------------------------------------------------


def _eligibility_projection(adapter: JsonAcademicDataAdapter, course_id: str) -> dict[str, Any]:
    from app.tools.projections import project_eligibility
    from tests.planning.test_rule_coverage_adapter import _check

    identity = CourseIdentity.parse(course_id)
    return project_eligibility(
        _check(adapter, course_id),
        course=adapter.get_course(identity).value,
        coverage_statements=adapter.get_eligibility_rules(identity).coverage,
    )


def test_eligibility_projection_reports_unknown_coverage_explicitly(
    tmp_path: Path, academic_data_root: Path
) -> None:
    projection = _eligibility_projection(_load(_unreviewed(tmp_path, academic_data_root)), CSE121)

    assert projection["rule_coverage"] == {"prerequisites": "UNKNOWN", "corequisites": "NOT_RECORDED"}
    assert projection["decision"] == "HUMAN_REVIEW_REQUIRED"


def test_eligibility_projection_reports_complete_rules_and_confirmed_no_rules(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    rules = _eligibility_projection(_load(academic_data_root), CSE142)
    confirmed = _eligibility_projection(
        _load(
            _package(
                tmp_path / "c",
                academic_data_root,
                [*_with(shipped, _reviewed_no_rules(_record(shipped, CSE121))), _reviewed_no_rules(_coreq(shipped, CSE121))],
            )
        ),
        CSE121,
    )
    unevidenced = _eligibility_projection(
        _load(
            _package(
                tmp_path / "u",
                academic_data_root,
                _with(shipped, _reviewed_no_rules(_record(shipped, CSE121), reviewed_by=None)),
            )
        ),
        CSE121,
    )

    assert rules["rule_coverage"]["prerequisites"] == "COMPLETE_WITH_RULES"
    assert confirmed["rule_coverage"] == {"prerequisites": "COMPLETE_NO_RULES", "corequisites": "COMPLETE_NO_RULES"}
    assert unevidenced["rule_coverage"]["prerequisites"] == "INCOMPLETE"  # never reported as confirmed


def test_eligibility_and_course_information_agree_on_every_prerequisite_state(
    tmp_path: Path, academic_data_root: Path
) -> None:
    shipped = _shipped(academic_data_root)
    for status in ("INCOMPLETE", "UNKNOWN", "UNSUPPORTED"):
        record = _record(shipped, CSE142)
        record["coverage_status"] = status
        adapter = _load(_package(tmp_path / status, academic_data_root, _with(shipped, record)))

        eligibility = _eligibility_projection(adapter, CSE142)["rule_coverage"]["prerequisites"]
        information = _project(adapter, CSE142)["coverage"]["prerequisites"]

        assert eligibility == information == status
