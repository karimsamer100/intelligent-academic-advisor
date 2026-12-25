"""check_semester_basket on the real Planning engine and synthetic students.

Nothing here mocks Planning: the tracked normalized development dataset, the
real semester validator, and the real eligibility service produce every result.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.core.config import Settings
from app.orchestration.composition import (
    AdvisorStaticDependencies,
    build_advisor_static_dependencies,
)
from app.planning.repositories.adapters.semester_load_policy_adapter import (
    SemesterLoadPolicyAdapter,
)
from app.planning.repositories.adapters.student_json_repository import (
    JsonStudentRepository,
)
from app.services.rag_service import RAGService
from app.tools.context import ToolExecutionContext
from app.tools.errors import (
    ToolAcademicDataIncompleteError,
    ToolArgumentValidationError,
    ToolContextRequiredError,
    ToolCourseNotFoundError,
    ToolMalformedCourseCodeError,
)
from app.tools.factory import build_academic_tool_registry
from app.tools.projections import (
    SEMESTER_BASKET_PROJECTION_MAX_CHARS,
    _fit_basket_projection,
)
from app.tools.registry import ToolRegistry
from app.tools.semester_basket import CheckSemesterBasketTool
from tests.planning.test_rule_coverage_adapter import _unreviewed

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
SYNTHETIC_STUDENTS = REPOSITORY_ROOT / "evals" / "academic" / "synthetic_students.json"
TOOL = "check_semester_basket"


@pytest.fixture(scope="module")
def static_dependencies() -> AdvisorStaticDependencies:
    return _static_dependencies(REPOSITORY_ROOT / "data" / "academic")


def _static_dependencies(academic_data: Path) -> AdvisorStaticDependencies:
    return build_advisor_static_dependencies(
        Settings(
            _env_file=None,
            academic_data_path=academic_data,
            student_data_path=REPOSITORY_ROOT / "data" / "students" / "students.json",
        )
    )


@pytest.fixture(scope="module")
def registry(static_dependencies: AdvisorStaticDependencies) -> ToolRegistry:
    return _registry(static_dependencies)


def _registry(static_dependencies: AdvisorStaticDependencies) -> ToolRegistry:
    return build_academic_tool_registry(
        planning_service=static_dependencies.planning_service,
        rag_service=RAGService(),
        student_repository=JsonStudentRepository(SYNTHETIC_STUDENTS),
        academic_data=static_dependencies.academic_data,
        semester_load_policy=SemesterLoadPolicyAdapter(static_dependencies.academic_data),
    )


def basket(registry: ToolRegistry, student_id: str, *codes: str) -> dict[str, Any]:
    return registry.execute(
        TOOL, {"course_codes": list(codes)}, ToolExecutionContext(student_id=student_id)
    )


def by_code(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {course["course_code"]: course for course in result["courses"]}


# --- schema --------------------------------------------------------------------


def test_tool_schema_exposes_only_a_bounded_course_code_list(registry: ToolRegistry) -> None:
    definition = registry.get(TOOL).definition

    assert definition.name == TOOL
    schema = definition.input_schema
    assert set(schema["properties"]) == {"course_codes"}
    assert schema["required"] == ["course_codes"]
    assert schema["additionalProperties"] is False
    codes = schema["properties"]["course_codes"]
    assert codes["type"] == "array"
    assert codes["minItems"] == 1
    assert codes["maxItems"] == 8
    assert codes["items"] == {"type": "string"}


# --- real Planning outcomes ----------------------------------------------------


def test_mixed_r23_basket_is_invalid_with_per_course_eligibility(registry) -> None:
    result = basket(registry, "SYN-R23-PROGRESS-001", "CSE243", "CSE322", "CSE341")

    assert result["status"] == "INVALID"
    courses = by_code(result)
    assert courses["CSE243"]["decision"] == "ELIGIBLE"
    assert courses["CSE322"]["decision"] == "ELIGIBLE"
    assert courses["CSE341"]["decision"] == "INELIGIBLE"
    assert courses["CSE341"]["missing_requirements"] == [
        {"type": "COURSE_PASSED", "course_code": "CSE242"}
    ]
    assert result["violations"][0] == {
        "code": "ELIGIBILITY_FAILED",
        "course_code": "CSE341",
        "reason_codes": ["UNAPPROVED_RULE"],
    }


def test_all_eligible_r23_basket_is_valid_under_the_owner_approved_load_policy(
    registry,
) -> None:
    result = basket(registry, "SYN-R23-PROGRESS-001", "CSE243", "CSE322")

    assert [course["decision"] for course in result["courses"]] == ["ELIGIBLE", "ELIGIBLE"]
    assert all(course["eligible"] is True for course in result["courses"])
    assert result["status"] == "VALID"
    assert result["authoritative"] is False
    load = result["load"]
    assert load["status"] == "VALID"
    assert load["policy_status"] == "AVAILABLE"
    assert load["total_credit_hours"] == 6
    assert load["course_count"] == 2
    assert (load["max_credit_hours"], load["max_course_count"]) == (21, 8)
    assert load["band_id"] == "R23-006"
    assert result["review_items"] == []
    assert {item["rule_id"] for item in result["citations"]} >= {
        "R23-006",
        "R23-007",
        "R23-008",
    }


def test_fully_ineligible_r23_basket(registry) -> None:
    result = basket(registry, "SYN-R23-NEW-001", "CSE221", "CSE341")

    assert result["status"] == "INVALID"
    assert [course["decision"] for course in result["courses"]] == [
        "INELIGIBLE",
        "INELIGIBLE",
    ]
    assert {issue["course_code"] for issue in result["violations"]} == {"CSE221", "CSE341"}


def test_human_review_r23_basket(tmp_path: Path) -> None:
    # Two electives nobody reviewed: prerequisite coverage UNKNOWN.
    data = _unreviewed(
        tmp_path,
        REPOSITORY_ROOT / "data" / "academic",
        "R23:CAIE:ASUx24",
        "R23:CAIE:MDP114",
    )
    result = basket(_registry(_static_dependencies(data)), "SYN-R23-NEW-001", "ASUx24", "MDP114")

    assert result["status"] == "HUMAN_REVIEW_REQUIRED"
    assert result["requires_human_review"] is True
    assert all(course["eligible"] is None for course in result["courses"])
    assert all(course["requires_human_review"] for course in result["courses"])
    assert result["coverage"]["eligibility_rules"] == "INCOMPLETE"
    assert {item["code"] for item in result["review_items"]} == {
        "ELIGIBILITY_UNRESOLVED",
    }


def test_r18_basket_uses_r18_scope_only(registry) -> None:
    result = basket(registry, "SYN-R18-HIGH-001", "CSE332", "CSE131")

    assert result["status"] == "INVALID"
    courses = by_code(result)
    assert courses["CSE131"]["status"] == "ALREADY_COMPLETED"
    assert result["load"]["policy_status"] == "AVAILABLE"
    assert result["load"]["band_id"] == "R18-023"
    assert not any(
        str(item.get("rule_id", "")).startswith(("R23", "PRE-R23"))
        for item in result["citations"]
    )
    assert all(
        str(item.get("rule_id", "")).startswith(("PRE-R18", "R18-"))
        for item in result["citations"]
        if item.get("rule_id")
    )


def test_r18_low_gpa_student_basket(registry) -> None:
    result = basket(registry, "SYN-R18-LOW-001", "CSE131", "CSE112", "CSE211")

    assert result["status"] == "INVALID"
    # CSE131 has no prerequisite (CESS Bylaw 2018 p.9 study plan).
    assert by_code(result)["CSE131"]["decision"] == "ELIGIBLE"
    assert result["load"]["total_credit_hours"] == 10


def test_no_cross_regulation_course_resolution(registry) -> None:
    # CSE111 exists only in R18/CESS; CSE243 exists only in R23/CAIE.
    with pytest.raises(ToolCourseNotFoundError) as r23_error:
        basket(registry, "SYN-R23-PROGRESS-001", "CSE243", "CSE111")
    assert r23_error.value.course_code == "CSE111"

    with pytest.raises(ToolCourseNotFoundError) as r18_error:
        basket(registry, "SYN-R18-HIGH-001", "CSE332", "CSE243")
    assert r18_error.value.course_code == "CSE243"


@pytest.mark.parametrize(
    ("student_id", "codes"),
    [
        ("SYN-R23-PROGRESS-001", ("CSE243", "CSE322", "CSE341")),
        ("SYN-R23-NEW-001", ("CSE121", "CSE141", "CSE221")),
        ("SYN-R18-HIGH-001", ("CSE332", "CSE131")),
        ("SYN-R18-LOW-001", ("CSE131", "CSE112", "CSE211")),
    ],
)
def test_per_course_basket_eligibility_matches_the_single_course_tool(
    registry, student_id: str, codes: tuple[str, ...]
) -> None:
    # Students without current registrations: the projected horizon cannot
    # change any decision, so each basket entry equals the single-course check.
    result = by_code(basket(registry, student_id, *codes))
    context = ToolExecutionContext(student_id=student_id)
    compared = 0
    for code in codes:
        try:
            single = registry.execute(
                "check_course_eligibility", {"course_code": code}, context
            )
        except ToolAcademicDataIncompleteError:
            # The single-course tool refuses UNAVAILABLE rule sets outright.
            continue
        assert result[code]["decision"] == single["decision"]
        assert result[code]["status"] == single["status"]
        assert result[code]["eligible"] == single["eligible"]
        assert result[code]["missing_requirements"] == single["missing_requirements"]
        compared += 1
    assert compared >= 2


def test_course_code_formatting_is_normalized(registry) -> None:
    result = basket(registry, "SYN-R23-PROGRESS-001", "cse 243", "CSE-322")

    assert [course["course_code"] for course in result["courses"]] == ["CSE243", "CSE322"]


def test_single_course_basket_is_allowed(registry) -> None:
    result = basket(registry, "SYN-R23-PROGRESS-001", "CSE243")

    assert result["load"]["course_count"] == 1


# --- argument validation and security ---------------------------------------


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"course_codes": []},
        {"course_codes": "CSE243"},
        {"course_codes": ["CSE243", ""]},
        {"course_codes": ["CSE243", 243]},
        {"course_codes": [f"CSE{100 + index}" for index in range(9)]},
        {"course_codes": ["CSE243", "CSE243"]},
        {"course_codes": ["CSE243", "cse 243"]},
        {"course_codes": ["CSE243"], "student_id": "SYN-R18-HIGH-001"},
        {"course_codes": ["CSE243"], "regulation": 2018},
        {"course_codes": ["CSE243"], "program": "CESS"},
        {"course_codes": ["CSE243"], "gpa": 4.0},
        {"course_codes": ["CSE243"], "term_type": "SUMMER"},
    ],
)
def test_invalid_or_spoofed_arguments_are_rejected(registry, arguments) -> None:
    with pytest.raises(ToolArgumentValidationError):
        registry.execute(
            TOOL, arguments, ToolExecutionContext(student_id="SYN-R23-PROGRESS-001")
        )


def test_malformed_course_code_is_rejected(registry) -> None:
    with pytest.raises(ToolMalformedCourseCodeError):
        basket(registry, "SYN-R23-PROGRESS-001", "CSE243", "12-AB!")


def test_unknown_course_code_is_rejected(registry) -> None:
    with pytest.raises(ToolCourseNotFoundError) as error:
        basket(registry, "SYN-R23-PROGRESS-001", "CSE243", "CSE999")
    assert error.value.course_code == "CSE999"


def test_trusted_student_context_is_required(registry) -> None:
    with pytest.raises(ToolContextRequiredError):
        registry.execute(TOOL, {"course_codes": ["CSE243"]}, ToolExecutionContext())


def test_identity_comes_only_from_trusted_context(registry) -> None:
    r23 = basket(registry, "SYN-R23-PROGRESS-001", "CSE243")
    r18 = basket(registry, "SYN-R18-HIGH-001", "CSE332")

    assert r23["courses"][0]["course_code"] == "CSE243"
    assert r18["courses"][0]["course_code"] == "CSE332"
    assert r23["load"]["policy_status"] == r18["load"]["policy_status"] == "AVAILABLE"
    assert r23["load"]["band_id"].startswith("R23-")
    assert r18["load"]["band_id"].startswith("R18-")
    assert "R23-006" not in json.dumps(r18)


# --- projection contract -----------------------------------------------------


def test_projection_contract_and_caveats(registry) -> None:
    result = basket(registry, "SYN-R23-PROGRESS-001", "CSE243", "CSE322")

    assert set(result) == {
        "term_type",
        "status",
        "authoritative",
        "requires_human_review",
        "courses",
        "load",
        "violations",
        "review_items",
        "reasons",
        "coverage",
        "citations",
    }
    assert result["term_type"] == "MAIN"
    assert result["authoritative"] is False
    assert result["coverage"] == {
        "eligibility_rules": "COMPLETE",
        "load_policy": "AVAILABLE",
        "offering": "UNAVAILABLE",
    }
    assert set(result["courses"][0]) == {
        "course_code",
        "course_name",
        "credit_hours",
        "decision",
        "status",
        "eligible",
        "requires_human_review",
        "rule_set_status",
        "reasons",
        "missing_requirements",
        "conditions",
    }
    assert "trace" not in json.dumps(result)


def test_eight_course_projection_stays_within_the_size_cap(registry) -> None:
    codes = ("CSE243", "CSE322", "CSE341", "CSE221", "CSE121", "CSE141", "CSE281", "CSE242")
    result = basket(registry, "SYN-R23-NEW-001", *codes)
    size = len(json.dumps(result, ensure_ascii=False, separators=(",", ":")))

    assert len(result["courses"]) == 8
    assert size <= SEMESTER_BASKET_PROJECTION_MAX_CHARS
    assert SEMESTER_BASKET_PROJECTION_MAX_CHARS == 6000


def test_oversized_projection_is_trimmed_and_flagged() -> None:
    requirement = {"type": "COURSE_PASSED", "course_code": "CSE000"}
    payload: dict[str, Any] = {
        "status": "INVALID",
        "courses": [
            {
                "course_code": f"CSE{100 + index}",
                "course_name": "A long course title " * 5,
                "reasons": ["UNAPPROVED_RULE", "MISSING_REQUIRED_DATA", "UNVERIFIED_RULE"],
                "missing_requirements": [requirement] * 6,
                "conditions": [requirement] * 6,
            }
            for index in range(8)
        ],
        "review_items": [{"code": "X", "reason_codes": ["A", "B"]}] * 8,
        "violations": [{"code": "Y", "reason_codes": ["A", "B"]}] * 8,
        "reasons": ["UNAPPROVED_RULE"] * 10,
        "citations": [{"source_id": "SRC-X", "page": 1, "rule_id": "R-1"}] * 20,
    }

    trimmed = _fit_basket_projection(payload)

    assert trimmed["truncated"] is True
    assert len(json.dumps(trimmed, ensure_ascii=False, separators=(",", ":"))) <= 6000
    assert len(trimmed["courses"]) == 8


# --- composition -------------------------------------------------------------


def test_factory_registers_the_basket_tool_only_with_a_load_policy(
    static_dependencies: AdvisorStaticDependencies,
) -> None:
    common = dict(
        planning_service=static_dependencies.planning_service,
        rag_service=RAGService(),
        student_repository=static_dependencies.student_repository,
        academic_data=static_dependencies.academic_data,
    )
    without = build_academic_tool_registry(**common)
    with_basket = build_academic_tool_registry(
        **common,
        semester_load_policy=SemesterLoadPolicyAdapter(static_dependencies.academic_data),
    )

    assert TOOL not in [definition.name for definition in without.definitions]
    assert [definition.name for definition in with_basket.definitions] == [
        "check_course_eligibility",
        "check_semester_basket",
        "degree_audit",
        "get_course_information",
        "search_official_documents",
    ]
    assert isinstance(with_basket.get(TOOL), CheckSemesterBasketTool)


def test_composition_wires_only_the_semester_validator(
    static_dependencies: AdvisorStaticDependencies,
) -> None:
    engine = static_dependencies.planning_service._engine

    assert engine.semester_validator is not None
    assert engine.semester_validator.eligibility_service is engine.eligibility_service
    assert engine.degree_audit_service is not None
    assert engine.candidate_generator is None
    assert engine.priority_ranker is None
    assert engine.single_semester_planner is None
    assert engine.multi_semester_planner is None
    assert engine.what_if_service is None
    assert engine.uel_progress_service is None
