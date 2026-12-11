"""Consolidated governance lines: <= 3 lines, every flag disclosed, one source of truth."""

from __future__ import annotations

import pytest

from app.orchestration.composer import build_footer_lines, compose_from_plan_text
from app.orchestration.verdicts import (
    ResponseLanguage,
    build_governance_lines,
    governance_flags_from_facts,
    render_advisor_response,
)
from tests.orchestration.f3_fixtures import audit, basket, elig, facts_for, plan_json, prepare

REGISTERS = {
    "ENGLISH": (ResponseLanguage.ENGLISH, "Can I take CSE341 and run my degree audit?"),
    "ARABIC": (
        ResponseLanguage.ARABIC,
        "هل أستطيع تسجيل CSE221؟ اشرح نتيجة التخطيط مع الحفاظ على أي عدم يقين.",
    ),
    "EGYPTIAN_ARABIC": (
        ResponseLanguage.EGYPTIAN_ARABIC,
        "اعمل مراجعة تخرج لسجلي الدراسي ووضّح لي عدد الساعات المكتملة والمتطلبات المتبقية وأي قيود.",
    ),
}

# flag -> keywords (any one) per register
KEYWORDS: dict[str, dict[str, tuple[str, ...]]] = {
    "non_authoritative": {
        "ENGLISH": ("non-authoritative",),
        "ARABIC": ("غير سلطوية",),
        "EGYPTIAN_ARABIC": ("مش نهائية", "مش موافقة"),
    },
    "registration_not_approval": {
        "ENGLISH": ("not a registration approval",),
        "ARABIC": ("ليست موافقة على التسجيل",),
        "EGYPTIAN_ARABIC": ("مش موافقة على التسجيل",),
    },
    "gap_offering": {
        "ENGLISH": ("offered this semester",),
        "ARABIC": ("مطروحة في هذا الفصل",),
        "EGYPTIAN_ARABIC": ("مطروحة الترم ده",),
    },
    "gap_load": {
        "ENGLISH": ("credit-load limits",),
        "ARABIC": ("حدود العبء الدراسي",),
        "EGYPTIAN_ARABIC": ("حدود العبء الدراسي",),
    },
    "gap_rules": {
        "ENGLISH": ("eligibility rule coverage",),
        "ARABIC": ("تغطية قواعد الأهلية",),
        "EGYPTIAN_ARABIC": ("تغطية قواعد الأهلية",),
    },
    "gap_prerequisites": {
        "ENGLISH": ("prerequisite rule coverage",),
        "ARABIC": ("تغطية قواعد المتطلبات السابقة",),
        "EGYPTIAN_ARABIC": ("تغطية قواعد المتطلبات السابقة",),
    },
    "gap_requirement_set": {
        "ENGLISH": ("requirement set",),
        "ARABIC": ("مجموعة المتطلبات",),
        "EGYPTIAN_ARABIC": ("مجموعة المتطلبات",),
    },
    "gap_truncated": {
        "ENGLISH": ("shortened",),
        "ARABIC": ("اختصارها",),
        "EGYPTIAN_ARABIC": ("اتختصرت",),
    },
    "human_review": {
        "ENGLISH": ("advisor review",),
        "ARABIC": ("مراجعة بشرية",),
        "EGYPTIAN_ARABIC": ("مراجعة بشرية",),
    },
    "has_citation": {
        "ENGLISH": ("provenance",),
        "ARABIC": ("بيانات مصدر",),
        "EGYPTIAN_ARABIC": ("بيانات مصدر",),
    },
}


def _basket_all_gaps():
    fact = basket("HUMAN_REVIEW_REQUIRED", policy="UNAVAILABLE", review=True)
    return fact.model_copy(
        update={"coverage": {"eligibility_rules": "INCOMPLETE", "offering": "UNAVAILABLE"}, "truncated": True}
    )


def _audit_incomplete_truncated():
    fact = audit()
    return fact.model_copy(
        update={
            "requirement_set_status": "INCOMPLETE",
            "requires_human_review": True,
            "requirements": fact.requirements.model_copy(update={"details_truncated": True}),
        }
    )


SCENARIOS = {
    "basket_all_gaps": lambda: facts_for(_basket_all_gaps()),
    "basket_complete_rules": lambda: facts_for(basket()),
    "eligibility_incomplete_review": lambda: facts_for(elig("INELIGIBLE", complete=False, review=True)),
    "audit_incomplete_truncated": lambda: facts_for(_audit_incomplete_truncated()),
    "eligibility_plus_basket": lambda: facts_for(
        elig("INELIGIBLE", complete=False, review=True), _basket_all_gaps()
    ),
}


@pytest.mark.parametrize("register", REGISTERS)
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_governance_lines_cap_and_cover_every_flag(register: str, scenario: str) -> None:
    language, _ = REGISTERS[register]
    facts = SCENARIOS[scenario]()
    flags = governance_flags_from_facts(facts)
    lines = build_governance_lines(flags, language)

    assert 1 <= len(lines) <= 3
    joined = "\n".join(lines)
    for name, keywords in KEYWORDS.items():
        if getattr(flags, name):
            assert any(k in joined for k in keywords[register]), (name, joined)


@pytest.mark.parametrize("register", REGISTERS)
@pytest.mark.parametrize("scenario", SCENARIOS)
def test_template_and_composed_governance_lines_are_identical(register: str, scenario: str) -> None:
    language, question = REGISTERS[register]
    facts = SCENARIOS[scenario]()
    expected = build_footer_lines(facts, register)
    assert expected == build_governance_lines(governance_flags_from_facts(facts), language)

    template = render_advisor_response(facts, question=question).text
    assert template.splitlines()[-len(expected):] == expected

    inputs = prepare(facts, register)
    composed = compose_from_plan_text(plan_json(inputs, variant=0), inputs, facts).text
    assert composed.splitlines()[-len(expected):] == expected


def test_offering_gap_phrase_is_negated_for_evals() -> None:
    # The evals treat "are offered this semester" as a positive claim unless
    # negated earlier in the same sentence; the gap line must stay negated.
    line = build_governance_lines(
        governance_flags_from_facts(facts_for(basket())), ResponseLanguage.ENGLISH
    )[1]
    assert line.startswith("Not checked or incomplete: whether these courses are offered this semester")


def test_no_flags_means_no_governance_lines() -> None:
    assert build_governance_lines(governance_flags_from_facts(facts_for()), ResponseLanguage.ENGLISH) == []


def test_unvalidated_load_always_requires_review_disclosure() -> None:
    fact = basket(policy="UNAVAILABLE", review=False)
    lines = build_governance_lines(governance_flags_from_facts(facts_for(fact)), ResponseLanguage.ENGLISH)
    assert any("advisor review" in line for line in lines)
