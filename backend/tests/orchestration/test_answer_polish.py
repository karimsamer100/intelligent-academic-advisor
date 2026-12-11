"""Round-2 human-review polish: shorter, answer-first planning answers."""

from __future__ import annotations

import json

import pytest

from app.orchestration.composer import (
    CompositionFailure,
    MOVE_POOLS,
    build_footer_lines,
    compose_from_plan_text,
    prepare_composition,
)
from app.orchestration.facts import (
    AdvisorDegreeAuditFacts,
    AdvisorRequirementFacts,
    AdvisorRequirementSummary,
)
from app.orchestration.verdicts import ResponseLanguage, render_advisor_response
from tests.orchestration.f3_fixtures import (
    QUESTIONS,
    audit,
    basket,
    course_info,
    elig,
    facts_for,
    plan_json,
    prepare,
)

REGISTERS = ["ENGLISH", "ARABIC", "EGYPTIAN_ARABIC"]
REMAINING_QUESTIONS = {
    "ENGLISH": "Run a degree audit for me and tell me how many credit hours I still have left.",
    "ARABIC": "كم ساعة معتمدة متبقية لي في تدقيق الدرجة؟",
    "EGYPTIAN_ARABIC": "اعمل تدقيق للدرجة وقولي فاضلي كام ساعة؟",
}
LEAD = {
    "ENGLISH": "You have 132 credit hours left out of 144 (completed 12).",
    "ARABIC": "متبقٍ لك 132 ساعة معتمدة من 144 (أنجزت 12).",
    "EGYPTIAN_ARABIC": "فاضلك 132 ساعة معتمدة من 144 (خلّصت 12).",
}
SUMMARY = {
    "ENGLISH": "Modeled requirements: 1 of 10 satisfied, 1 not satisfied, 8 need advisor review.",
    "ARABIC": "المتطلبات المحسوبة: 1 من 10 مستوفى، 1 غير مستوفى، و8 تحتاج إلى مراجعة من المرشد.",
    "EGYPTIAN_ARABIC": "المتطلبات المحسوبة: 1 من 10 مستوفي، 1 مش مستوفي، و8 محتاجين مراجعة من المرشد.",
}


def _rev06_audit(credits=None) -> AdvisorDegreeAuditFacts:
    details = [
        AdvisorRequirementFacts(id="REQ23-001", outcome="UNSATISFIED", requires_human_review=False),
        *[
            AdvisorRequirementFacts(id=f"REQ23-{n:03d}", outcome="INDETERMINATE", requires_human_review=True)
            for n in range(3, 11)
        ],
        AdvisorRequirementFacts(id="REQ23-002", outcome="SATISFIED", requires_human_review=False),
    ]
    return AdvisorDegreeAuditFacts(
        call_id="a1", status="HUMAN_REVIEW_REQUIRED", requirement_set_status="COMPLETE",
        authoritative=False, requires_human_review=True,
        credits=credits or {"completed": 12, "required": 144, "remaining": 132},
        requirements=AdvisorRequirementSummary(satisfied_count=1, total_count=10, details=details),
    )


def _compose(facts, register, question, **plan):
    inputs = prepare_composition(facts, register, question)
    return inputs, compose_from_plan_text(plan_json(inputs, **plan), inputs, facts)


# ------------------------------------------------------------ 1. one advisor ask
@pytest.mark.parametrize("register", REGISTERS)
def test_advisor_move_is_not_allowed_when_footer_already_asks(register: str) -> None:
    facts = facts_for(elig("INELIGIBLE", review=True))
    inputs = prepare(facts, register)
    assert "adv" not in {v.gate for v in inputs.moves["NEXT_STEP"]}
    with pytest.raises(CompositionFailure) as caught:
        compose_from_plan_text(plan_json(inputs, variant=0, next_step=True), inputs, facts)
    assert caught.value.reason == "MOVE_NOT_ALLOWED"
    adv_texts = {v.text for v in MOVE_POOLS[register]["NEXT_STEP"] if v.gate == "adv"}
    _, composed = _compose(facts, register, QUESTIONS[register], variant=0)
    assert not any(t in composed.text for t in adv_texts)
    assert composed.text.count(build_footer_lines(facts, register)[-1]) == 1


@pytest.mark.parametrize("register", REGISTERS)
def test_advisor_move_still_available_when_footer_has_no_advisor_line(register: str) -> None:
    facts = facts_for(elig("INELIGIBLE", review=False))
    inputs = prepare(facts, register)
    assert "adv" in {v.gate for v in inputs.moves["NEXT_STEP"]}
    composed = compose_from_plan_text(plan_json(inputs, variant=0, next_step=True), inputs, facts)
    assert any(v.text in composed.text for v in MOVE_POOLS[register]["NEXT_STEP"] if v.gate == "adv")


# ------------------------------------------------------------ 2. no provenance sentence
@pytest.mark.parametrize("register", REGISTERS)
def test_provenance_sentence_is_gone_but_citations_remain(register: str) -> None:
    facts = facts_for(elig("INELIGIBLE"), course_info())
    rendered = render_advisor_response(facts, question=QUESTIONS[register])
    assert "provenance" not in rendered.text.lower() and "بيانات مصدر" not in rendered.text
    assert any(v.citations for v in rendered.verdicts)
    _, composed = _compose(facts_for(elig("INELIGIBLE")), register, QUESTIONS[register], variant=0)
    assert "provenance" not in composed.text.lower() and "بيانات مصدر" not in composed.text


# ------------------------------------------------------------ 3. no CLOSE with a follow-up
@pytest.mark.parametrize("register", REGISTERS)
def test_close_move_is_dropped_when_a_follow_up_is_emitted(register: str) -> None:
    facts = facts_for(elig("INELIGIBLE"))
    close_texts = {v.text for v in MOVE_POOLS[register]["CLOSE"]}
    _, with_follow_up = _compose(facts, register, QUESTIONS[register], variant=0, close=True, follow_up="OFFER_AUDIT")
    assert not any(t in with_follow_up.text for t in close_texts)
    assert any(span.kind == "follow_up" for span in with_follow_up.spans)
    _, without = _compose(facts, register, QUESTIONS[register], variant=0, close=True)
    assert any(t in without.text for t in close_texts)


# ------------------------------------------------------------ 4. degree audit answer-first
@pytest.mark.parametrize("register", REGISTERS)
def test_template_leads_with_remaining_hours_and_one_summary_line(register: str) -> None:
    facts = facts_for(_rev06_audit())
    text = render_advisor_response(facts, question=REMAINING_QUESTIONS[register]).text
    lines = [line.strip() for line in text.splitlines()]
    assert lines[1] == "- " + LEAD[register]
    assert lines.count(SUMMARY[register]) == 1
    assert sum("المتطلبات المحسوبة:" in l or l.startswith("Modeled requirements:") for l in lines) == 1
    assert "REQ23-" not in text
    assert "Modeled credits" not in text and "الساعات المحسوبة" not in text  # restated by the lead


@pytest.mark.parametrize("register", REGISTERS)
@pytest.mark.parametrize("opened", [False, True])
def test_composed_leads_with_remaining_hours(register: str, opened: bool) -> None:
    facts = facts_for(_rev06_audit())
    inputs = prepare_composition(facts, register, REMAINING_QUESTIONS[register])
    prefix = {"ENGLISH": "en", "ARABIC": "ar", "EGYPTIAN_ARABIC": "eg"}[register]
    open_ack = f"{prefix}.neu1" if opened else None
    composed = compose_from_plan_text(
        plan_json(inputs, variant=0, open_ack=open_ack), inputs, facts
    )
    lines = composed.text.splitlines()
    assert lines[1 if opened else 0] == LEAD[register]
    assert SUMMARY[register] in lines
    assert [a.kind for a in inputs.atoms].count("requirement_summary") == 1


def test_without_a_remaining_question_credits_keep_their_own_line() -> None:
    text = render_advisor_response(facts_for(_rev06_audit()), question=QUESTIONS["ENGLISH"]).text
    assert "Modeled credits: completed 12, required 144, remaining 132." in text
    assert "left out of" not in text


@pytest.mark.parametrize("register", REGISTERS)
def test_null_credits_say_unavailable_and_never_compute(register: str) -> None:
    fact = _rev06_audit({"completed": 84, "required": None, "remaining": None})
    text = render_advisor_response(facts_for(fact), question=REMAINING_QUESTIONS[register]).text
    first = text.splitlines()[1]
    assert any(w in first for w in ("unavailable", "غير متاحة", "مش متاحة"))
    for computed in ("60", "144"):
        assert computed not in text
    _, composed = _compose(facts_for(fact), register, REMAINING_QUESTIONS[register], variant=0)
    assert composed.text.splitlines()[0] in {
        "The remaining credit hours are unavailable in the modeled data.",
        "الساعات المتبقية غير متاحة في البيانات المحسوبة.",
        "الساعات المتبقية مش متاحة في البيانات المحسوبة.",
    }


# ------------------------------------------------------------ 5. basket load reason
CODES = ("CSE142", "CSE243", "CSE322")


@pytest.mark.parametrize("register", REGISTERS)
def test_basket_headline_names_credit_load_reason_when_courses_are_each_eligible(register: str) -> None:
    facts = facts_for(
        basket("HUMAN_REVIEW_REQUIRED", codes=CODES, policy="UNAVAILABLE", review=True, decision="ELIGIBLE")
    )
    rendered = render_advisor_response(facts, question=QUESTIONS[register])
    headline = rendered.verdicts[0].headline
    expected = {
        "ENGLISH": "Each course is eligible on its own, but I can't confirm taking CSE142, CSE243, CSE322 together because the credit-load limits",
        "ARABIC": "كل مقرر مؤهل بمفرده، لكن لا أستطيع تأكيد دراسة CSE142، CSE243، CSE322 معًا لأن حدود العبء الدراسي",
        "EGYPTIAN_ARABIC": "كل مادة لوحدها تمام، بس مقدرش أأكد إنك تاخد CSE142، CSE243، CSE322 مع بعض لأن حدود العبء الدراسي",
    }[register]
    assert headline.startswith(expected)
    inputs = prepare(facts, register)
    status = next(a for a in inputs.atoms if a.atom_id.endswith(".status"))
    assert next(iter(status.variants.values())).startswith(expected)
    compose_from_plan_text(plan_json(inputs, variant=0), inputs, facts)  # lint + verify pass


def test_basket_headline_is_unchanged_for_other_causes() -> None:
    ineligible = facts_for(
        basket("HUMAN_REVIEW_REQUIRED", codes=CODES, policy="UNAVAILABLE", review=True, decision="INELIGIBLE")
    )
    text = render_advisor_response(ineligible, question=QUESTIONS["ENGLISH"]).text
    assert "Planning could not confirm taking CSE142, CSE243, CSE322 together" in text
    valid = facts_for(basket("VALID", codes=CODES))
    assert "Planning found that you can take" in render_advisor_response(valid, question=QUESTIONS["ENGLISH"]).text


# ------------------------------------------------------------ 6. wording
CAUTION = {
    "ENGLISH": "Note: the rule behind this result is still under formal review, so treat it as provisional.",
    "ARABIC": "تنبيه: القاعدة التي بُنيت عليها هذه النتيجة ما زالت قيد المراجعة الرسمية، لذا اعتبرها مبدئية.",
    "EGYPTIAN_ARABIC": "تنبيه: القاعدة اللي النتيجة دي مبنية عليها لسه تحت المراجعة الرسمية، فاعتبرها مبدئية.",
}


@pytest.mark.parametrize("register", REGISTERS)
def test_unapproved_rule_on_an_eligible_result_is_a_caution(register: str) -> None:
    fact = elig("ELIGIBLE").model_copy(update={"reasons": ["UNAPPROVED_RULE"]})
    text = render_advisor_response(facts_for(fact), question=QUESTIONS[register]).text
    assert CAUTION[register] in text
    assert "Planning reason" not in text and "سبب نتيجة التخطيط" not in text
    inputs = prepare(facts_for(fact), register)
    composed = compose_from_plan_text(plan_json(inputs, variant=0), inputs, facts_for(fact))
    assert CAUTION[register] in composed.text


PREREQ_SENTENCE = {
    "ENGLISH": "To take CSE341, you need to have passed CSE241 first.",
    "ARABIC": "لتسجيل CSE341 يجب أن تكون قد نجحت في CSE241 أولًا.",
    "EGYPTIAN_ARABIC": "عشان تسجل CSE341 لازم تكون نجحت في CSE241 الأول.",
}


def _not_eligible_with_unapproved_rule():
    return facts_for(
        elig("INELIGIBLE").model_copy(update={"reasons": ["UNAPPROVED_RULE", "MISSING_PREREQUISITE"]})
    )


@pytest.mark.parametrize("register", REGISTERS)
def test_unapproved_rule_on_a_not_eligible_result_is_a_caution_after_the_prerequisite(register: str) -> None:
    facts = _not_eligible_with_unapproved_rule()
    text = render_advisor_response(facts, question=QUESTIONS[register]).text
    assert CAUTION[register] in text and PREREQ_SENTENCE[register] in text
    assert text.index(PREREQ_SENTENCE[register]) < text.index(CAUTION[register])
    # the other reason line also precedes the caution
    other = {"ENGLISH": "Missing prerequisite", "ARABIC": "متطلب سابق غير مستوفى", "EGYPTIAN_ARABIC": "متطلب سابق ناقص"}[register]
    assert text.index(other) < text.index(CAUTION[register])
    assert "Rule not yet formally approved" not in text


@pytest.mark.parametrize("register", REGISTERS)
@pytest.mark.parametrize("variant", [0, -1])
def test_composed_places_the_caution_after_the_prerequisite_whatever_order_the_model_picks(
    register: str, variant: int
) -> None:
    facts = _not_eligible_with_unapproved_rule()
    inputs = prepare(facts, register)
    reversed_plan = json.loads(plan_json(inputs, variant=variant))
    reversed_plan["blocks"].reverse()  # the model puts the caution first
    composed = compose_from_plan_text(json.dumps(reversed_plan), inputs, facts)
    caution_variants = [
        text for atom in inputs.atoms if atom.trail for text in atom.variants.values()
    ]
    positions = {
        text: composed.text.index(text) for text in caution_variants if text in composed.text
    }
    assert len(positions) == 1
    other_atoms = [a for a in inputs.atoms if not a.trail and a.kind not in {"credits"}]
    last_other = max(
        composed.text.index(v) for a in other_atoms for v in a.variants.values() if v in composed.text
    )
    assert next(iter(positions.values())) > last_other


@pytest.mark.parametrize("register", REGISTERS)
def test_the_template_and_composed_text_show_the_same_caution(register: str) -> None:
    facts = _not_eligible_with_unapproved_rule()
    inputs = prepare(facts, register)
    composed = compose_from_plan_text(plan_json(inputs, variant=0), inputs, facts)
    assert CAUTION[register] in composed.text


# ------------------------------------------------ Arabic agreement in the basket load line
@pytest.mark.parametrize(
    ("register", "hours", "codes", "expected"),
    [
        ("ARABIC", 8, ("CSE221", "CSE231", "MTH201"), "العبء المقترح: 8 ساعات معتمدة موزعة على 3 مقررات."),
        ("EGYPTIAN_ARABIC", 8, ("CSE221", "CSE231", "MTH201"), "العبء المقترح: 8 ساعات معتمدة على 3 مقررات."),
        ("ARABIC", 2, ("CSE221", "CSE231"), "العبء المقترح: ساعتان معتمدتان موزعة على مقررين."),
        ("EGYPTIAN_ARABIC", 2, ("CSE221", "CSE231"), "العبء المقترح: ساعتين معتمدتين على مقررين."),
        ("ARABIC", 1, ("CSE221",), "العبء المقترح: ساعة معتمدة واحدة موزعة على مقرر واحد."),
        ("ARABIC", 12, tuple(f"CSE{n}" for n in (221, 231, 241, 251, 261, 271, 281, 291, 301, 311, 321, 331)),
         "العبء المقترح: 12 ساعة معتمدة موزعة على 12 مقرر."),
    ],
)
def test_template_basket_load_line_uses_arabic_number_agreement(
    register: str, hours: int, codes: tuple[str, ...], expected: str
) -> None:
    facts = facts_for(basket("HUMAN_REVIEW_REQUIRED", codes=codes, credit_hours=hours, policy="UNAVAILABLE", review=True))
    lines = [l.strip() for l in render_advisor_response(facts, question=QUESTIONS[register]).text.splitlines()]
    assert expected in lines
    assert f"{hours} ساعة معتمدة" not in " ".join(lines) or hours > 10


def test_english_basket_load_line_is_unchanged() -> None:
    facts = facts_for(basket("VALID", codes=("CSE221", "CSE231", "MTH201"), credit_hours=8))
    text = render_advisor_response(facts, question=QUESTIONS["ENGLISH"]).text
    assert "Proposed load: 8 credit hours across 3 courses." in text or "8 credit hours across 3 courses" in text


@pytest.mark.parametrize(
    ("register", "sentence"),
    [
        ("ENGLISH", "This course record is on hold pending academic review."),
        ("ARABIC", "بيانات هذا المقرر معلّقة لحين المراجعة الأكاديمية."),
        ("EGYPTIAN_ARABIC", "بيانات المادة دي لسه معلّقة لحد ما تتراجع أكاديميًا."),
    ],
)
def test_blocked_course_record_uses_hold_wording(register: str, sentence: str) -> None:
    info = course_info()
    info = info.model_copy(update={"course": {**info.course, "approval_status": "BLOCKED"}})
    facts = facts_for(info)
    assert sentence in render_advisor_response(facts, question=QUESTIONS[register]).text
    assert sentence in " ".join(build_footer_lines(facts, register))
    inputs = prepare(facts, register)
    compose_from_plan_text(plan_json(inputs, variant=0), inputs, facts)


def test_no_leftover_robotic_english_in_student_text() -> None:
    fact = elig("INELIGIBLE").model_copy(update={"reasons": ["UNAPPROVED_RULE"]})
    for register in REGISTERS:
        text = render_advisor_response(facts_for(fact), question=QUESTIONS[register]).text
        assert "Requirement reported by Planning" not in text
        assert "Planning reason: Unapproved rule" not in text
