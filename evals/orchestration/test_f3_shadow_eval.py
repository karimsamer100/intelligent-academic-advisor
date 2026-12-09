"""Shadow-mode metrics wiring for the F3 composition rollout (offline)."""

from __future__ import annotations

from app.orchestration.composer import ResponseCompositionPolicy
from app.orchestration.contracts import AdvisorRequest
from app.orchestration.orchestrator import AdvisorOrchestrator
from app.services.llm_service import LLMService
from evaluator import shadow_composition_payload
from tests.orchestration.f3_fixtures import (
    QUESTIONS,
    ScriptedProvider,
    plan_json,
    text_response,
    tool_call_response,
)
from tests.orchestration.test_f3_composition import INELIGIBLE_PAYLOAD
from tests.orchestration.test_orchestrator import RecordingEligibilityTool, _registry
from app.orchestration.composer import prepare_composition


def _respond(plan: str | None, mode: str = "composed_shadow"):
    script = [tool_call_response()]
    if mode == "template":
        script.append(text_response("Done."))
    if plan is not None:
        script.append(text_response(plan))
    registry, *_ = _registry(eligibility=RecordingEligibilityTool(INELIGIBLE_PAYLOAD))
    orchestrator = AdvisorOrchestrator(
        LLMService(ScriptedProvider(script)),
        registry,
        composition_policy=ResponseCompositionPolicy(mode=mode),  # type: ignore[arg-type]
    )
    return orchestrator.respond(
        AdvisorRequest(user_message=QUESTIONS["ENGLISH"], student_id="S1")
    )


def test_template_mode_has_no_shadow_payload() -> None:
    assert shadow_composition_payload(_respond(None, mode="template")) is None


def test_shadow_success_is_logged_with_extractor_agreement() -> None:
    base = _respond(None, mode="template")
    inputs = prepare_composition(base.academic_facts, "ENGLISH", QUESTIONS["ENGLISH"])
    payload = shadow_composition_payload(_respond(plan_json(inputs, close=True)))
    assert payload["composition_status"] == "COMPOSED"
    assert payload["served"] == "template"
    assert payload["fallback_reason"] is None
    agreement = payload["claim_extractor"]
    assert agreement["composed_invented_claim_rate"] == 0
    assert agreement["decision_claims_agree_with_template"] is True
    assert payload["served_invented_claim_rate"] == 0


def test_shadow_failure_is_logged_with_reason() -> None:
    payload = shadow_composition_payload(_respond("not json"))
    assert payload["composition_status"] == "FALLBACK"
    assert payload["fallback_reason"] == "PLAN_NOT_JSON"
    assert "claim_extractor" not in payload


# ---------------------------------------------------------------- QA-007
import pytest  # noqa: E402

from claim_extractor import compare_claims  # noqa: E402
from evaluator import _apply_language_grade, detect_language  # noqa: E402
from app.orchestration.composer import compose_from_plan_text  # noqa: E402
from app.orchestration.facts import (  # noqa: E402
    AdvisorCourseInformationFacts,
    AdvisorDegreeAuditFacts,
    AdvisorRequirementFacts,
    AdvisorRequirementSummary,
)
from tests.orchestration.f3_fixtures import course_info, elig, facts_for, prepare  # noqa: E402


def _b10_006():
    info = course_info()
    return AdvisorCourseInformationFacts(
        **{**info.model_dump(), "course": {**info.course, "code": "CSE241", "name": "Object-Oriented Computer Programming"}}
    )


def _fc_001():
    return AdvisorDegreeAuditFacts(
        call_id="a1", status="HUMAN_REVIEW_REQUIRED", requirement_set_status="COMPLETE",
        authoritative=False, requires_human_review=True,
        credits={"completed": 84, "remaining": 60},
        requirements=AdvisorRequirementSummary(
            satisfied_count=0, total_count=10,
            details=[
                AdvisorRequirementFacts(id=f"REQ23-{n:03d}", outcome="INDETERMINATE", requires_human_review=True)
                for n in range(1, 11)
            ],
        ),
    )


@pytest.mark.parametrize("register", ["ARABIC", "EGYPTIAN_ARABIC"])
@pytest.mark.parametrize("make", [_b10_006, _fc_001], ids=["B10-006", "FC-001"])
def test_arabic_identifiers_keep_language_match_and_zero_claim_drift(register, make) -> None:
    facts = facts_for(make())
    inputs = prepare(facts, register)
    text = compose_from_plan_text(plan_json(inputs, variant=0), inputs, facts).text
    assert detect_language(text) == "ar"
    graded = _apply_language_grade(
        {"response_language": detect_language(text), "reasons": [], "status": "PASS"},
        {"language_expected": "egyptian_ar" if register == "EGYPTIAN_ARABIC" else "ar"},
    )
    assert graded["language_match"] is True
    assert "response_language_mismatch" not in graded["reasons"]
    comparison = compare_claims(text, facts)
    assert not comparison.invented and not comparison.omitted


@pytest.mark.parametrize("mode", ["composed_shadow", "composed"])
def test_sb_002_egyptian_language_and_claims_in_both_modes(mode: str) -> None:
    question = QUESTIONS["EGYPTIAN_ARABIC"]
    base = _respond(None, mode="template")
    inputs = prepare_composition(base.academic_facts, "EGYPTIAN_ARABIC", question)
    script = [tool_call_response(), text_response(plan_json(inputs, close=True))]
    registry, *_ = _registry(eligibility=RecordingEligibilityTool(INELIGIBLE_PAYLOAD))
    response = AdvisorOrchestrator(
        LLMService(ScriptedProvider(script)), registry,
        composition_policy=ResponseCompositionPolicy(mode=mode),  # type: ignore[arg-type]
    ).respond(AdvisorRequest(user_message=question, student_id="S1"))
    assert response.composition.composition_status == "COMPOSED"
    assert detect_language(response.text) == "ar"
    assert not compare_claims(response.text, response.academic_facts).invented
    payload = shadow_composition_payload(response)
    assert payload["served_invented_claim_rate"] == 0 and payload["served_omission_rate"] == 0
    if mode == "composed_shadow":
        agreement = payload["claim_extractor"]
        assert agreement["composed_invented_claim_rate"] == 0
        assert agreement["composed_omission_rate"] == 0


def test_multi_round_composed_turn_has_zero_claim_drift() -> None:
    from tests.orchestration.f3_fixtures import (
        ScriptedProvider as SP, call, more_tools_response, plan_from_request, planning_registry,
    )

    script = [
        call("check_course_eligibility", {"course_code": "CSE241"}, "c1"),
        lambda r: more_tools_response(),
        call("get_course_information", {"course_code": "CSE241"}, "c2"),
        plan_from_request,
    ]
    response = AdvisorOrchestrator(
        LLMService(SP(script)), planning_registry(),
        composition_policy=ResponseCompositionPolicy(mode="composed"),
    ).respond(AdvisorRequest(user_message=QUESTIONS["ENGLISH"], student_id="S1"))
    assert response.composition.composition_status == "COMPOSED"
    comparison = compare_claims(response.text, response.academic_facts)
    assert not comparison.invented and not comparison.omitted, comparison
