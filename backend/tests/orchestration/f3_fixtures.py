"""Shared synthetic facts and helpers for F3 composition tests (no live LLM)."""

from __future__ import annotations

import json
from typing import Any

from app.llm.contracts import GenerationRequest, GenerationResponse, ToolCall
from app.orchestration.atoms import REGISTER_PREFIX
from app.orchestration.composer import CompositionInputs, prepare_composition
from app.orchestration.facts import (
    AdvisorAcademicFacts,
    AdvisorBasketCourseFacts,
    AdvisorBasketLoadFacts,
    AdvisorCourseInformationFacts,
    AdvisorDegreeAuditFacts,
    AdvisorEligibilityFacts,
    AdvisorPlanningCitation,
    AdvisorRequirementFacts,
    AdvisorRequirementSummary,
    AdvisorSemesterBasketFacts,
)

REGISTERS = ("ENGLISH", "ARABIC", "EGYPTIAN_ARABIC")
QUESTIONS = {
    "ENGLISH": "Can I register for CSE341 next semester?",
    "ARABIC": "هل أستطيع تسجيل CSE341 في الفصل القادم؟",
    "EGYPTIAN_ARABIC": "ينفع آخد CSE341 الترم الجاي؟",
}
_CITATION = AdvisorPlanningCitation(source_id="SRC-BYLAW-2023", page=12)


def elig(
    decision: str = "INELIGIBLE",
    *,
    code: str = "CSE341",
    call_id: str = "e1",
    missing: tuple[str, ...] = ("CSE241",),
    review: bool = False,
    complete: bool = True,
) -> AdvisorEligibilityFacts:
    eligible = {"ELIGIBLE": True, "INELIGIBLE": False}.get(decision)
    return AdvisorEligibilityFacts(
        call_id=call_id,
        course={"code": code, "name": "Software Engineering"},
        decision=decision,
        status="ELIGIBLE" if eligible else decision,
        eligible=eligible,
        authoritative=False,
        requires_human_review=review,
        rule_set_status="COMPLETE" if complete else "INCOMPLETE",
        reasons=[] if eligible else ["MISSING_PREREQUISITE"],
        missing_requirements=[
            {"type": "COURSE_PASSED", "course_code": item} for item in missing
        ],
        citations=[_CITATION],
        rule_coverage={"prerequisites": "COMPLETE"} if complete else {"prerequisites": "UNKNOWN"},
    )


def course_info() -> AdvisorCourseInformationFacts:
    return AdvisorCourseInformationFacts(
        call_id="i1",
        course={"code": "CSE341", "name": "Software Engineering", "credit_hours": 3},
        prerequisites={
            "expression": {
                "type": "AND",
                "children": [
                    {"type": "COURSE_PASSED", "course_code": "CSE241"},
                    {"type": "MIN_EARNED_CREDITS", "minimum": 60},
                ],
            }
        },
        corequisites={"rules": []},
        coverage={"prerequisites": "COMPLETE", "corequisites": "COMPLETE_NO_RULES"},
        data_source={"source_mode": "normalized"},
        course_provenance=[_CITATION],
        authoritative=False,
    )


def audit() -> AdvisorDegreeAuditFacts:
    return AdvisorDegreeAuditFacts(
        call_id="a1",
        status="ACADEMIC_REQUIREMENTS_NOT_SATISFIED",
        requirement_set_status="COMPLETE",
        authoritative=False,
        requires_human_review=False,
        credits={"completed": 84, "required": 144, "remaining": 60},
        requirements=AdvisorRequirementSummary(
            satisfied_count=18,
            total_count=25,
            details=[
                AdvisorRequirementFacts(
                    id="REQ-CORE-12",
                    outcome="UNSATISFIED",
                    requires_human_review=False,
                    course_code="CSE341",
                )
            ],
        ),
        mandatory_missing_courses=["CSE341", "CSE499"],
        citations=[_CITATION],
    )


def basket(
    status: str = "VALID",
    *,
    codes: tuple[str, ...] = ("CSE221", "CSE231", "MTH201"),
    credit_hours: float = 8,
    load_status: str = "VALID",
    policy: str = "AVAILABLE",
    review: bool = False,
    decision: str = "ELIGIBLE",
) -> AdvisorSemesterBasketFacts:
    eligible = {"ELIGIBLE": True, "INELIGIBLE": False}.get(decision)
    return AdvisorSemesterBasketFacts(
        call_id="b1",
        term_type="MAIN",
        status=status,
        authoritative=False,
        requires_human_review=review,
        courses=[
            AdvisorBasketCourseFacts(
                course_code=code,
                credit_hours=3,
                decision=decision,
                status=decision,
                eligible=eligible,
                requires_human_review=review,
                rule_set_status="COMPLETE",
            )
            for code in codes
        ],
        load=AdvisorBasketLoadFacts(
            status=load_status,
            policy_status=policy,  # type: ignore[arg-type]
            term_type="MAIN",
            total_credit_hours=credit_hours,
            course_count=len(codes),
            max_credit_hours=21,
            max_course_count=7,
        ),
        coverage={"eligibility_rules": "COMPLETE", "offering": "UNAVAILABLE"},
        citations=[_CITATION],
    )


def facts_for(*items: Any) -> AdvisorAcademicFacts:
    values: dict[str, list[Any]] = {
        "eligibility": [], "course_information": [], "degree_audit": [], "semester_basket": []
    }
    for item in items:
        key = {
            AdvisorEligibilityFacts: "eligibility",
            AdvisorCourseInformationFacts: "course_information",
            AdvisorDegreeAuditFacts: "degree_audit",
            AdvisorSemesterBasketFacts: "semester_basket",
        }[type(item)]
        values[key].append(item)
    return AdvisorAcademicFacts(**values)


def plan_json(
    inputs: CompositionInputs,
    *,
    variant: int = -1,
    open_ack: str | None = None,
    close: bool = False,
    next_step: bool = False,
    follow_up: str | None = None,
    skip: tuple[str, ...] = (),
) -> str:
    blocks: list[dict[str, str]] = []
    if open_ack:
        blocks.append({"move": "OPEN_ACK", "variant": open_ack})
    for atom in inputs.atoms:
        if atom.atom_id in skip:
            continue
        blocks.append({"atom_id": atom.atom_id, "variant": list(atom.variants)[variant]})
    prefix = REGISTER_PREFIX[inputs.register]
    if next_step:
        blocks.append({"move": "NEXT_STEP", "variant": f"{prefix}.adv1"})
    if close:
        blocks.append({"move": "CLOSE", "variant": f"{prefix}.neu1"})
    payload: dict[str, Any] = {"blocks": blocks}
    if follow_up:
        payload["follow_up"] = follow_up
    return json.dumps(payload, ensure_ascii=False)


def prepare(facts: AdvisorAcademicFacts, register: str) -> CompositionInputs:
    return prepare_composition(facts, register, QUESTIONS[register])


class ScriptedProvider:
    """Fake provider: each item is a response or an exception to raise."""

    def __init__(self, script: list[GenerationResponse | Exception]) -> None:
        self.script = list(script)
        self.requests: list[GenerationRequest] = []

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        self.requests.append(request)
        if not self.script:
            raise AssertionError("scripted provider exhausted")
        item = self.script.pop(0)
        if callable(item):
            item = item(request)
        if isinstance(item, Exception):
            raise item
        return item

    def generate_structured(self, request: Any, response_model: Any) -> Any:
        raise AssertionError("structured generation is not part of orchestration")


def tool_call_response(course: str = "CSE341") -> GenerationResponse:
    return GenerationResponse(
        tool_calls=[
            ToolCall(
                call_id="c1",
                name="check_course_eligibility",
                arguments={"course_code": course},
            )
        ]
    )


def text_response(text: str) -> GenerationResponse:
    return GenerationResponse(content=text)


def plan_from_request(request: GenerationRequest, **kwargs: Any) -> GenerationResponse:
    """Build a complete valid plan from the catalog the orchestrator sent."""

    catalog = json.loads(request.messages[1].content or "{}")
    blocks = [
        {"atom_id": atom["id"], "variant": list(atom["variants"])[-1]}
        for atom in catalog["atoms"]
    ]
    return GenerationResponse(content=json.dumps({"blocks": blocks, **kwargs}))


def more_tools_response() -> GenerationResponse:
    return GenerationResponse(content='{"needs_more_tools": true, "blocks": []}')


def planning_registry(eligibility_payload: dict[str, Any] | None = None):
    """A registry exposing all four composable Planning tools (fake results)."""

    from pydantic import BaseModel, ConfigDict

    from app.tools.interface import AcademicTool
    from app.tools.registry import ToolRegistry

    class CodeArgs(BaseModel):
        model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
        course_code: str

    class NoArgs(BaseModel):
        model_config = ConfigDict(extra="forbid")

    class BasketArgs(BaseModel):
        model_config = ConfigDict(extra="forbid")
        course_codes: list[str]

    def result(model: Any) -> dict[str, Any]:
        return model.model_dump(mode="json", exclude={"call_id"})

    class Elig(AcademicTool[CodeArgs]):
        name = "check_course_eligibility"
        description = "eligibility"
        arguments_model = CodeArgs

        def _execute(self, arguments: CodeArgs, trusted_context: Any) -> dict[str, Any]:
            return eligibility_payload or result(elig("INELIGIBLE", code=arguments.course_code))

    class Info(AcademicTool[CodeArgs]):
        name = "get_course_information"
        description = "course information"
        arguments_model = CodeArgs

        def _execute(self, arguments: CodeArgs, trusted_context: Any) -> dict[str, Any]:
            data = result(course_info())
            data["course"] = {**data["course"], "code": arguments.course_code}
            return data

    class Audit(AcademicTool[NoArgs]):
        name = "degree_audit"
        description = "degree audit"
        arguments_model = NoArgs

        def _execute(self, arguments: NoArgs, trusted_context: Any) -> dict[str, Any]:
            return result(audit())

    class Basket(AcademicTool[BasketArgs]):
        name = "check_semester_basket"
        description = "basket"
        arguments_model = BasketArgs

        def _execute(self, arguments: BasketArgs, trusted_context: Any) -> dict[str, Any]:
            return result(basket("VALID", codes=tuple(arguments.course_codes)))

    return ToolRegistry([Elig(), Info(), Audit(), Basket()])


def call(name: str, arguments: dict[str, Any], call_id: str = "c1") -> GenerationResponse:
    return GenerationResponse(tool_calls=[ToolCall(call_id=call_id, name=name, arguments=arguments)])
