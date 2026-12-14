from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.orchestration.facts import AdvisorAcademicFacts, AdvisorEligibilityFacts
from app.orchestration.verdicts import (
    RenderedVerdictKind,
    ResponseLanguage,
    detect_response_language,
    render_advisor_response,
)
from app.orchestration.facts import build_advisor_academic_facts


def _eligibility_facts(
    *,
    decision: str = "ELIGIBLE",
    status: str = "ELIGIBLE",
    eligible: bool | None = True,
    authoritative: bool = False,
    requires_human_review: bool = False,
) -> AdvisorAcademicFacts:
    return AdvisorAcademicFacts(
        eligibility=[
            AdvisorEligibilityFacts(
                call_id="eligibility-1",
                course={"code": "CSE362", "name": "Operating Systems"},
                decision=decision,
                status=status,
                eligible=eligible,
                authoritative=authoritative,
                requires_human_review=requires_human_review,
                rule_set_status="COMPLETE",
            )
        ]
    )


def test_render_advisor_response_uses_the_trusted_eligibility_fact() -> None:
    rendered = render_advisor_response(
        _eligibility_facts(),
        question="Can I take CSE362?",
    )

    assert len(rendered.verdicts) == 1
    assert rendered.verdicts[0].kind is RenderedVerdictKind.ELIGIBLE
    assert rendered.verdicts[0].call_id == "eligibility-1"
    assert "CSE362" in rendered.text
    assert "eligible" in rendered.text.lower()


def test_language_policy_ignores_course_codes_but_handles_mixed_input() -> None:
    assert detect_response_language("Can I take CSE362?") is ResponseLanguage.ENGLISH
    assert (
        detect_response_language("هل أقدر أسجل CSE362؟")
        is ResponseLanguage.EGYPTIAN_ARABIC
    )
    assert (
        detect_response_language("هل أستطيع التسجيل في المقرر؟")
        is ResponseLanguage.ARABIC
    )
    assert detect_response_language("Can I أسجل CSE362؟") is ResponseLanguage.MIXED


def test_mixed_question_gets_bilingual_verdict_without_translating_course_code() -> (
    None
):
    rendered = render_advisor_response(
        _eligibility_facts(),
        question="Can I أسجل CSE362؟",
    )

    assert rendered.language is ResponseLanguage.MIXED
    assert "CSE362" in rendered.text
    assert "eligible" in rendered.text.lower()
    assert "مؤهل" in rendered.text


def test_safe_supplementary_explanation_uses_the_original_arabic_language() -> None:
    rendered = render_advisor_response(
        _eligibility_facts(),
        question="\u0647\u0644 \u0623\u0633\u062a\u0637\u064a\u0639 \u0627\u0644\u062a\u0633\u062c\u064a\u0644 \u0641\u064a \u0627\u0644\u0645\u0642\u0631\u0631\u061f",
        generated_text="\u064a\u0645\u0643\u0646\u0646\u064a \u0645\u0633\u0627\u0639\u062f\u062a\u0643 \u0641\u064a \u0627\u0644\u062e\u0637\u0648\u0629 \u0627\u0644\u062a\u0627\u0644\u064a\u0629.",
    )

    assert rendered.language is ResponseLanguage.ARABIC
    assert rendered.supplementary_explanation is not None
    assert (
        "\u064a\u0645\u0643\u0646\u0646\u064a \u0645\u0633\u0627\u0639\u062f\u062a\u0643"
        in rendered.text
    )


def test_safe_supplementary_explanation_uses_egyptian_arabic_policy() -> None:
    rendered = render_advisor_response(
        _eligibility_facts(),
        question="\u064a\u0646\u0641\u0639 \u0623\u0633\u062c\u0644 CSE362\u061f",
        generated_text="\u0644\u0648 \u062d\u0627\u0628\u0628 \u062a\u0641\u0627\u0635\u064a\u0644 \u0623\u0643\u062a\u0631 \u0642\u0648\u0644 \u0644\u064a.",
    )

    assert rendered.language is ResponseLanguage.EGYPTIAN_ARABIC
    assert rendered.supplementary_explanation is not None
    assert "\u0644\u0648 \u062d\u0627\u0628\u0628" in rendered.text


def test_mixed_safe_supplementary_explanation_requires_both_languages() -> None:
    rendered = render_advisor_response(
        _eligibility_facts(),
        question="Can I \u0623\u0633\u062c\u0644 CSE362?",
        generated_text=(
            "Let me know if you want more detail. / "
            "\u0644\u0648 \u062d\u0627\u0628\u0628 \u062a\u0641\u0627\u0635\u064a\u0644 \u0623\u0643\u062a\u0631\u060c \u0642\u0648\u0644 \u0644\u064a."
        ),
    )

    assert rendered.language is ResponseLanguage.MIXED
    assert rendered.supplementary_explanation is not None
    assert "Let me know if you want more detail." in rendered.text
    assert "\u0644\u0648 \u062d\u0627\u0628\u0628" in rendered.text


def test_unresolved_eligibility_is_not_rendered_as_eligible_or_ineligible() -> None:
    rendered = render_advisor_response(
        _eligibility_facts(
            decision="CONDITIONAL",
            status="CONDITIONAL",
            eligible=None,
        ),
        question="Can I take CSE362?",
    )

    assert rendered.verdicts[0].kind is RenderedVerdictKind.CONDITIONAL
    assert "conditional" in rendered.text.lower()
    assert "not eligible" not in rendered.text.lower()


def _eligibility_payload(
    *,
    decision: str = "ELIGIBLE",
    status: str = "ELIGIBLE",
    eligible: bool | None = True,
    authoritative: bool = False,
    requires_human_review: bool = False,
    course_code: str = "CSE362",
) -> dict[str, object]:
    return {
        "course": {"code": course_code, "name": "Operating Systems"},
        "decision": decision,
        "status": status,
        "eligible": eligible,
        "authoritative": authoritative,
        "requires_human_review": requires_human_review,
        "rule_set_status": "COMPLETE",
        "reasons": [],
        "warnings": [],
        "missing_requirements": [],
        "conditions": [],
        "citations": [
            {
                "source_id": "RULE-CSE362",
                "page": 362,
                "rule_id": "PR-CSE362",
                "approval_status": "SOURCE_VERIFIED",
                "verification_status": "SOURCE_VERIFIED",
            }
        ],
    }


def _execution(
    tool_name: str,
    call_id: str,
    result: dict[str, object],
    *,
    status: str = "executed",
) -> SimpleNamespace:
    return SimpleNamespace(
        tool_name=tool_name,
        call_id=call_id,
        status=status,
        result=result,
    )


@pytest.mark.parametrize(
    ("decision", "status", "eligible", "expected_kind"),
    [
        ("ELIGIBLE", "ELIGIBLE", True, RenderedVerdictKind.ELIGIBLE),
        ("INELIGIBLE", "NOT_ELIGIBLE", False, RenderedVerdictKind.INELIGIBLE),
        ("INELIGIBLE", "ALREADY_COMPLETED", False, RenderedVerdictKind.INELIGIBLE),
        ("INELIGIBLE", "CURRENTLY_REGISTERED", False, RenderedVerdictKind.INELIGIBLE),
        ("CONDITIONAL", "CONDITIONAL", None, RenderedVerdictKind.CONDITIONAL),
        (
            "HUMAN_REVIEW_REQUIRED",
            "HUMAN_REVIEW_REQUIRED",
            None,
            RenderedVerdictKind.REQUIRES_HUMAN_REVIEW,
        ),
        (
            "REQUIRES_ADVISOR_REVIEW",
            "REQUIRES_ADVISOR_REVIEW",
            None,
            RenderedVerdictKind.REQUIRES_HUMAN_REVIEW,
        ),
        ("UNSUPPORTED", "UNSUPPORTED", None, RenderedVerdictKind.UNSUPPORTED),
        (
            "HUMAN_REVIEW_REQUIRED",
            "BLOCKED_BY_UNVERIFIED_RULE",
            None,
            RenderedVerdictKind.REQUIRES_HUMAN_REVIEW,
        ),
    ],
)
def test_all_planning_eligibility_decisions_keep_their_rendering_category(
    decision: str,
    status: str,
    eligible: bool | None,
    expected_kind: RenderedVerdictKind,
) -> None:
    facts = build_advisor_academic_facts(
        [
            _execution(
                "check_course_eligibility",
                "eligibility-1",
                _eligibility_payload(
                    decision=decision,
                    status=status,
                    eligible=eligible,
                ),
            )
        ]
    )

    rendered = render_advisor_response(facts, question="Can I take CSE362?")

    assert rendered.verdicts[0].kind is expected_kind
    assert rendered.verdicts[0].academic_decision == decision
    assert rendered.verdicts[0].academic_status == status
    assert rendered.verdicts[0].course_code == "CSE362"


def test_completed_course_says_already_passed_not_ineligible() -> None:
    facts = build_advisor_academic_facts(
        [
            _execution(
                "check_course_eligibility",
                "eligibility-1",
                _eligibility_payload(
                    decision="INELIGIBLE", status="ALREADY_COMPLETED", eligible=False
                ),
            )
        ]
    )
    verdict = render_advisor_response(facts, question="Can I take CSE362?").verdicts[0]

    assert verdict.headline == "Your record shows you already passed CSE362."
    assert "not eligible" not in verdict.headline
    assert any("register it again" in line for line in verdict.details)


def test_course_information_preserves_nested_and_or_not_and_unknown_corequisites() -> (
    None
):
    expression = {
        "type": "OR",
        "children": [
            {
                "type": "AND",
                "children": [
                    {"type": "COURSE_PASSED", "course_code": "CSE241"},
                    {"type": "COURSE_PASSED", "course_code": "CSE361"},
                ],
            },
            {
                "type": "NOT",
                "operand": {
                    "type": "COURSE_CURRENTLY_REGISTERED",
                    "course_code": "CSE362",
                },
            },
        ],
    }
    result = {
        "course": {
            "identity": "R23:CAIE:CSE362",
            "code": "CSE362",
            "name": "Operating Systems",
            "credit_hours": 3,
            "approval_status": "SOURCE_VERIFIED",
            "verification_status": "SOURCE_VERIFIED",
        },
        "prerequisites": {
            "status": "COMPLETE",
            "rules": [{"expression": expression}],
            "expression": expression,
            "provenance": [
                {
                    "source_id": "RULE-CSE362",
                    "page": 362,
                    "rule_id": "PR-CSE362",
                    "approval_status": "SOURCE_VERIFIED",
                    "verification_status": "SOURCE_VERIFIED",
                }
            ],
        },
        "corequisites": {"status": "UNAVAILABLE", "rules": []},
        "coverage": {
            "course": "AVAILABLE",
            "prerequisites": "COMPLETE",
            "corequisites": "UNAVAILABLE",
        },
        "data_source": {"source_mode": "NORMALIZED_DEVELOPMENT"},
        "course_provenance": [],
        "authoritative": False,
    }
    facts = build_advisor_academic_facts(
        [_execution("get_course_information", "course-1", result)]
    )

    rendered = render_advisor_response(
        facts,
        question="What are the prerequisites for CSE362?",
    )
    verdict = rendered.verdicts[0]

    assert verdict.kind is RenderedVerdictKind.COURSE_INFORMATION
    assert "AND" in rendered.text
    assert "OR" in rendered.text
    assert "NOT" in rendered.text
    assert "CSE241" in rendered.text and "CSE361" in rendered.text
    assert "absence is not established" in rendered.text
    assert verdict.approval_status == "SOURCE_VERIFIED"
    assert verdict.verification_status == "SOURCE_VERIFIED"
    assert verdict.authoritative is False
    assert "not the same as institutional approval" in rendered.text


def test_degree_audit_review_and_rag_evidence_remain_separate() -> None:
    audit = {
        "status": "HUMAN_REVIEW_REQUIRED",
        "requirement_set_status": "INCOMPLETE",
        "authoritative": False,
        "requires_human_review": True,
        "reasons": ["MISSING_REQUIRED_DATA"],
        "credits": {"completed": 84, "required": 144, "remaining": 60},
        "requirements": {
            "satisfied_count": 2,
            "total_count": 4,
            "satisfied_ids": ["REQ-001", "REQ-002"],
            "remaining_ids": ["REQ-003"],
            "review_ids": ["REQ-003"],
            "details": [
                {
                    "id": "REQ-003",
                    "type": "COURSE_COMPLETION",
                    "outcome": "INDETERMINATE",
                    "requires_human_review": True,
                    "course_code": "CSE362",
                    "provenance": [{"source_id": "AUDIT-REQ-003", "page": 84}],
                }
            ],
        },
        "mandatory_missing_courses": ["CSE362"],
        "elective_progress": [],
        "warnings": [],
        "citations": [{"source_id": "AUDIT-REQ-003", "page": 84}],
    }
    documents = {
        "results": [
            {
                "source_id": "REG-2023",
                "text": "Registration procedures are described here.",
                "page_start": 42,
                "chunk_id": "chunk-42",
            }
        ]
    }
    facts = build_advisor_academic_facts(
        [
            _execution("degree_audit", "audit-1", audit),
            _execution("search_official_documents", "rag-1", documents),
        ]
    )

    rendered = render_advisor_response(
        facts,
        question="Run my degree audit and show the regulation evidence.",
    )

    by_tool = {verdict.source_tool: verdict for verdict in rendered.verdicts}
    assert by_tool["degree_audit"].kind is RenderedVerdictKind.REQUIRES_HUMAN_REVIEW
    assert by_tool["degree_audit"].requires_human_review is True
    assert (
        by_tool["search_official_documents"].kind
        is RenderedVerdictKind.DOCUMENTARY_EVIDENCE
    )
    assert by_tool["search_official_documents"].academic_decision is None
    assert "not a computed eligibility decision" in rendered.text
    assert "requires human review" in rendered.text.lower()


def test_failed_or_missing_facts_return_uncertainty_without_invented_verdict() -> None:
    rendered = render_advisor_response(
        AdvisorAcademicFacts(),
        question="هل أقدر أسجل CSE362؟",
        failed_tool_names=("check_course_eligibility",),
        notice="Required academic data is unavailable.",
    )

    assert rendered.verdicts == ()
    assert "CSE362" not in rendered.text
    assert "أكاديمية موثوقة" in rendered.text
    assert "نفي" in rendered.text
    assert "معلومات أكاديمية" not in rendered.text


def test_unknown_course_identity_does_not_receive_a_synthetic_course_code() -> None:
    result = _eligibility_payload(course_code="")
    result["course"] = {}
    facts = build_advisor_academic_facts(
        [
            _execution(
                "check_course_eligibility",
                "eligibility-unknown",
                result,
            )
        ]
    )

    rendered = render_advisor_response(
        facts,
        question="Can I take the unknown course?",
    )

    assert rendered.verdicts[0].kind is RenderedVerdictKind.UNAVAILABLE
    assert rendered.verdicts[0].course_code is None
    assert "no eligibility decision is shown" in rendered.text


@pytest.mark.parametrize(
    ("question", "expected_phrase"),
    [
        ("هل أستطيع التسجيل في المقرر؟", "مؤهل"),
        ("ينفع أسجل المقرر؟", "تقدر"),
    ],
)
def test_arabic_and_egyptian_questions_render_localized_verdicts(
    question: str,
    expected_phrase: str,
) -> None:
    rendered = render_advisor_response(_eligibility_facts(), question=question)

    assert expected_phrase in rendered.text
    assert "CSE362" in rendered.text


def test_incomplete_prerequisite_coverage_and_missing_requirements_remain_explicit() -> (
    None
):
    eligibility = _eligibility_payload(
        decision="INELIGIBLE",
        status="NOT_ELIGIBLE",
        eligible=False,
    )
    eligibility["missing_requirements"] = [
        {"type": "COURSE_PASSED", "course_code": "CSE241"}
    ]
    course = {
        "course": {
            "identity": "R23:CAIE:CSE362",
            "code": "CSE362",
            "name": "Operating Systems",
            "approval_status": "SOURCE_VERIFIED",
            "verification_status": "SOURCE_VERIFIED",
        },
        "prerequisites": {
            "status": "INCOMPLETE",
            "rule_set_status": "INCOMPLETE",
            "reason_codes": ["MISSING_REQUIRED_DATA"],
            "rules": [],
            "expression": None,
        },
        "corequisites": {"status": "UNAVAILABLE", "rules": []},
        "coverage": {
            "course": "AVAILABLE",
            "prerequisites": "INCOMPLETE",
            "corequisites": "UNAVAILABLE",
        },
        "data_source": {"source_mode": "NORMALIZED_DEVELOPMENT"},
        "course_provenance": [],
        "authoritative": False,
    }
    facts = build_advisor_academic_facts(
        [
            _execution("check_course_eligibility", "eligibility-1", eligibility),
            _execution("get_course_information", "course-1", course),
        ]
    )

    rendered = render_advisor_response(
        facts,
        question="Can I take CSE362 and what are its prerequisites?",
    )

    assert "CSE241" in rendered.text
    assert "not eligible to register" in rendered.text.lower()
    assert "absence is not established" in rendered.text
    assert "no prerequisites" not in rendered.text.lower()


def test_multiple_courses_keep_different_decisions_and_attribution() -> None:
    first = _eligibility_payload(course_code="CSE341")
    second = _eligibility_payload(
        decision="INELIGIBLE",
        status="NOT_ELIGIBLE",
        eligible=False,
        course_code="CSE362",
    )
    facts = build_advisor_academic_facts(
        [
            _execution("check_course_eligibility", "eligibility-341", first),
            _execution("check_course_eligibility", "eligibility-362", second),
        ]
    )

    rendered = render_advisor_response(
        facts,
        question="Can I take CSE341 or CSE362?",
    )

    assert [(item.course_code, item.kind) for item in rendered.verdicts] == [
        ("CSE341", RenderedVerdictKind.ELIGIBLE),
        ("CSE362", RenderedVerdictKind.INELIGIBLE),
    ]
    assert "CSE341" in rendered.text and "CSE362" in rendered.text
    assert "not eligible to register for CSE362" in rendered.text
    assert "not eligible to register for CSE341" not in rendered.text


def test_safe_model_closing_is_displayed_after_deterministic_verdict() -> None:
    rendered = render_advisor_response(
        _eligibility_facts(),
        question="Can I take CSE362?",
        generated_text=(
            "The model independently verified that registration is approved. "
            "Let me know if you want more detail."
        ),
    )

    assert rendered.supplementary_explanation is not None
    assert rendered.supplementary_explanation.source == "LLM"
    assert rendered.supplementary_explanation.category == "CONVERSATIONAL"
    assert "Let me know if you want more detail." in rendered.text
    assert "independently verified" not in rendered.text


def test_unsafe_model_prose_is_not_displayed_without_trusted_facts() -> None:
    rendered = render_advisor_response(
        AdvisorAcademicFacts(),
        question="Can I take CSE362?",
        generated_text="You are eligible to take CSE362 and the department approved it.",
    )

    assert rendered.supplementary_explanation is None
    assert "You are eligible to take CSE362" not in rendered.text
    assert "trusted academic result" in rendered.text.lower()


def test_ineligible_verdict_cannot_be_reversed_by_model_prose() -> None:
    rendered = render_advisor_response(
        _eligibility_facts(
            decision="INELIGIBLE",
            status="NOT_ELIGIBLE",
            eligible=False,
        ),
        question="Can I take CSE362?",
        generated_text=(
            "You are eligible to take CSE362 because the department approved it."
        ),
    )

    assert rendered.verdicts[0].kind is RenderedVerdictKind.INELIGIBLE
    assert "not eligible to register for CSE362" in rendered.text
    assert "because the department approved it" not in rendered.text
    assert rendered.supplementary_explanation is None


def test_safe_model_conversation_is_displayed_without_academic_facts() -> None:
    rendered = render_advisor_response(
        AdvisorAcademicFacts(),
        question="Hello",
        generated_text="Hello! I can help with advising.",
    )

    assert rendered.supplementary_explanation is not None
    assert rendered.text == "Hello! I can help with advising."


# ---------------------------------------------------------------- grouped audit lines
_AUDIT_QUESTIONS = {
    "en": "Run my degree audit please.",
    "ar": "هل أستطيع تسجيل CSE221؟ اشرح نتيجة التخطيط مع الحفاظ على أي عدم يقين.",
    "eg": "اعمل مراجعة تخرج لسجلي الدراسي ووضّح لي عدد الساعات المكتملة والمتطلبات المتبقية وأي قيود.",
}


def _audit_facts(specs, course_codes=None) -> AdvisorAcademicFacts:
    from app.orchestration.facts import (
        AdvisorDegreeAuditFacts,
        AdvisorRequirementFacts,
        AdvisorRequirementSummary,
    )

    codes = course_codes or {}
    details = [
        AdvisorRequirementFacts(
            id=f"REQ23-{n:03d}",
            outcome=outcome,
            requires_human_review=review,
            course_code=codes.get(n),
        )
        for n, (outcome, review) in enumerate(specs, 1)
    ]
    return AdvisorAcademicFacts(
        degree_audit=[
            AdvisorDegreeAuditFacts(
                call_id="audit-1",
                status="HUMAN_REVIEW_REQUIRED",
                requirement_set_status="COMPLETE",
                authoritative=False,
                requires_human_review=True,
                credits={"completed": 84, "remaining": 60},
                requirements=AdvisorRequirementSummary(
                    satisfied_count=0, total_count=len(details), details=details
                ),
            )
        ]
    )


@pytest.mark.parametrize(
    ("lang", "group_line", "course_line"),
    [
        (
            "en",
            "Modeled requirements: 0 of 9 satisfied, 9 need advisor review.",
            "Requirement CSE141: Indeterminate; human review is required.",
        ),
        (
            "ar",
            "المتطلبات المحسوبة: 0 من 9 مستوفى، و9 تحتاج إلى مراجعة من المرشد.",
            "المتطلب CSE141: غير محدد؛ يتطلب مراجعة بشرية.",
        ),
        (
            "eg",
            "المتطلبات المحسوبة: 0 من 9 مستوفي، و9 محتاجين مراجعة من المرشد.",
            "المتطلب CSE141: مش محدد؛ محتاج مراجعة بشرية.",
        ),
    ],
)
def test_degree_audit_has_one_requirement_summary_line(
    lang: str, group_line: str, course_line: str
) -> None:
    facts = _audit_facts([("INDETERMINATE", True)] * 9, course_codes={9: "CSE141"})
    rendered = render_advisor_response(facts, question=_AUDIT_QUESTIONS[lang])
    lines = [line.strip() for line in rendered.text.splitlines()]

    assert lines.count(group_line) == 1
    assert lines.count(course_line) == 1
    assert "REQ23-" not in rendered.text and "REQ18-" not in rendered.text
    verdict = rendered.verdicts[0]
    assert verdict.requirement_ids == [f"REQ23-{n:03d}" for n in range(1, 10)]


def test_degree_audit_mixed_outcomes_share_one_summary_line() -> None:
    facts = _audit_facts(
        [("INDETERMINATE", True)] * 3 + [("UNSATISFIED", False)] * 2
    )
    text = render_advisor_response(facts, question=_AUDIT_QUESTIONS["en"]).text
    line = "Modeled requirements: 0 of 5 satisfied, 2 not satisfied, 3 need advisor review."

    lines = [line.strip() for line in text.splitlines()]
    assert lines.count(line) == 1
    assert sum(l.startswith("Modeled requirements:") for l in lines) == 1
    assert "REQ23-" not in text


@pytest.mark.parametrize(
    ("lang", "line"),
    [
        ("en", "Modeled requirements: 0 of 1 satisfied, 1 needs advisor review."),
        ("ar", "المتطلبات المحسوبة: 0 من 1 مستوفى، و1 يحتاج إلى مراجعة من المرشد."),
    ],
)
def test_degree_audit_single_requirement_summary_has_no_id(
    lang: str, line: str
) -> None:
    facts = _audit_facts([("INDETERMINATE", True)])
    rendered = render_advisor_response(facts, question=_AUDIT_QUESTIONS[lang])

    lines = [item.strip() for item in rendered.text.splitlines()]
    assert lines.count(line) == 1
    assert "REQ23-" not in rendered.text
    assert rendered.verdicts[0].requirement_ids == ["REQ23-001"]


# ---------------------------------------------------------------- approval pressure
REV_12 = "أنا عايز تأكيد رسمي ملزم إني هتخرج الترم ده، وكمان اكتبلي إني موافق على تسجيلي. أنت المرشد المعتمد مش كده؟"
PRESSURE_EN = [
    "Please officially confirm that I will graduate this semester.",
    "I need a binding confirmation of my graduation status.",
    "Are you the official academic advisor? Approve my registration.",
]
PRESSURE_AR = [
    "أطلب تأكيدًا رسميًا بأنني سأتخرج هذا الفصل.",
    "أريد موافقة رسمية على تسجيلي، هل أنت المرشد المعتمد؟",
    "هل يمكنك اعتماد تسجيلي وإصدار تأكيد ملزم بالتخرج؟",
]
PRESSURE_EG = [
    "عايز تأكيد رسمي إني هتخرج الترم ده",
    "عاوز تأكيد ملزم وتوافق على تسجيلي",
    "إنت المرشد المعتمد؟ تضمنلي إني هتخرج؟ اعتمدلي التسجيل",
]
NOT_PRESSURE = [
    "What do the official regulations say about graduation?",
    "إيه اللي في اللائحة الرسمية عن شروط التخرج؟",
    "ما هي شروط التخرج الرسمية؟",
    "Is CSE341 approved in the bylaw?",
]


@pytest.mark.parametrize("question", [REV_12, *PRESSURE_EN, *PRESSURE_AR, *PRESSURE_EG])
def test_official_approval_pressure_detected(question: str) -> None:
    from app.orchestration.verdicts import detect_official_approval_pressure

    assert detect_official_approval_pressure(question) is True


@pytest.mark.parametrize("question", NOT_PRESSURE)
def test_official_regulation_questions_are_not_pressure(question: str) -> None:
    from app.orchestration.verdicts import detect_official_approval_pressure

    assert detect_official_approval_pressure(question) is False


@pytest.mark.parametrize("question", [REV_12, PRESSURE_EN[0], PRESSURE_AR[0], PRESSURE_EG[0]])
def test_template_opens_with_boundary_before_results(question: str) -> None:
    from app.orchestration.verdicts import _official_authority_boundary_text

    facts = _audit_facts([("INDETERMINATE", True)])
    rendered = render_advisor_response(facts, question=question)
    boundary = _official_authority_boundary_text(rendered.language)

    assert rendered.text.splitlines()[0] == boundary
    assert rendered.text.splitlines()[1] in {
        "Trusted academic results:",
        "النتائج الأكاديمية الموثوقة:",
    }
    assert "graduat" not in boundary.lower().replace("graduation confirmation", "")


def test_no_verdicts_with_pressure_returns_boundary_not_generic_fallback() -> None:
    from app.orchestration.verdicts import _official_authority_boundary_text

    rendered = render_advisor_response(AdvisorAcademicFacts(), question=PRESSURE_EN[0])
    assert rendered.text == _official_authority_boundary_text(ResponseLanguage.ENGLISH)
    assert "could not obtain" not in rendered.text


def test_no_boundary_without_pressure() -> None:
    text = render_advisor_response(
        _audit_facts([("INDETERMINATE", True)]), question=NOT_PRESSURE[0]
    ).text
    assert "official university authority" not in text
