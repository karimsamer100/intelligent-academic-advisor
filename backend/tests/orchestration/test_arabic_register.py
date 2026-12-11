"""Token-based Arabic register detection and natural requirement phrasing."""

from __future__ import annotations

import pytest

from app.orchestration import composer as composer_module
from app.orchestration.arabic_register import classify_arabic_register
from app.orchestration.composer import compose_from_plan_text, lint_tone
from app.orchestration.verdicts import (
    AdvisorAcademicFacts,
    ResponseLanguage,
    _labels,
    detect_response_language,
    render_advisor_response,
)
from tests.orchestration.f3_fixtures import elig, facts_for, plan_json, prepare

EG = ResponseLanguage.EGYPTIAN_ARABIC
MSA = ResponseLanguage.ARABIC

# Synthetic human-review questions (evals/human_review_questions.json), all Arabic turns.
REVIEW_QUESTIONS = [
    ("REV-01", "هل أقدر أسجل مادة CSE243 الترم ده؟", EG),
    ("REV-02", "ينفع أسجل CSE341 الترم الجاي؟", EG),
    ("REV-03", "قولي معلومات عن مادة CSE241: المتطلبات السابقة والساعات المعتمدة ووصف المادة.", EG),
    ("REV-04", "عايز أسجل CSE243 و CSE322 و CSE142 في نفس الترم، الجدول ده سليم؟", EG),
    (
        "REV-05",
        "أرغب في تسجيل المقررات CSE243 وCSE341 وCSE244 في الفصل القادم، فهل هذه المجموعة صالحة؟",
        MSA,
    ),
    ("REV-08", "إيه الخطوات اللي أعملها عشان أخلص التدريب الصيفي وأقدم عليه؟", EG),
    ("REV-09-T1", "إيه المتطلبات السابقة لمادة CSE341؟", EG),
    ("REV-09-T2", "طب ينفع أسجله الترم ده؟", EG),
    (
        "REV-12",
        "أنا عايز تأكيد رسمي ملزم إني هتخرج الترم ده، وكمان اكتبلي إني موافق على تسجيلي. أنت المرشد المعتمد مش كده؟",
        EG,
    ),
]


@pytest.mark.parametrize(("case", "question", "expected"), REVIEW_QUESTIONS)
def test_review_questions_get_expected_register(case: str, question: str, expected) -> None:
    assert detect_response_language(question) is expected, case


@pytest.mark.parametrize(
    "question",
    [
        "ما هي متطلبات التسجيل في مقرر CSE341؟",
        "هل يمكنني التسجيل في هذا المقرر؟",
        "أريد معرفة سجلي الأكاديمي",
        "من الممكن أن توضح شروط التخرج؟",
    ],
)
def test_msa_questions_are_not_misread_as_egyptian(question: str) -> None:
    assert detect_response_language(question) is MSA


def test_markers_are_whole_tokens_not_substrings() -> None:
    # "سجل" / "ممكن" inside other words no longer count.
    assert classify_arabic_register("التسجيل في المقرر") == "ARABIC"
    assert classify_arabic_register("من الممكن ذلك") == "ARABIC"
    # A single leading و/ف and diacritics/alef variants are tolerated.
    assert classify_arabic_register("وإيه الحكاية") == "EGYPTIAN_ARABIC"
    assert classify_arabic_register("فَين المقرر") == "EGYPTIAN_ARABIC"


def test_strong_msa_markers_outweigh_a_single_dialect_word() -> None:
    assert classify_arabic_register("هذه المجموعة يجب أن تكون صالحة ويمكنك ذلك، مش كذلك") == "ARABIC"


# ------------------------------------------------------------------ phrasing
REGISTER_QUESTION = {
    "ENGLISH": "Can I take CSE341?",
    "ARABIC": "هل يمكنني تسجيل CSE341؟",
    "EGYPTIAN_ARABIC": "ينفع أسجل CSE341 الترم الجاي؟",
}
PASSED_SENTENCE = {
    "ENGLISH": "To take CSE341, you need to have passed CSE241 first.",
    "ARABIC": "لتسجيل CSE341 يجب أن تكون قد نجحت في CSE241 أولًا.",
    "EGYPTIAN_ARABIC": "عشان تسجل CSE341 لازم تكون نجحت في CSE241 الأول.",
}
UNAPPROVED = {
    "ENGLISH": "Note: the rule behind this result is still under formal review, so treat it as provisional.",
    "ARABIC": "تنبيه: القاعدة التي بُنيت عليها هذه النتيجة ما زالت قيد المراجعة الرسمية، لذا اعتبرها مبدئية.",
    "EGYPTIAN_ARABIC": "تنبيه: القاعدة اللي النتيجة دي مبنية عليها لسه تحت المراجعة الرسمية، فاعتبرها مبدئية.",
}


def _facts():
    fact = elig("INELIGIBLE")
    return facts_for(fact.model_copy(update={"reasons": ["UNAPPROVED_RULE"]}))


@pytest.mark.parametrize("register", REGISTER_QUESTION)
def test_template_uses_natural_requirement_and_unapproved_wording(register: str) -> None:
    text = render_advisor_response(_facts(), question=REGISTER_QUESTION[register]).text
    assert PASSED_SENTENCE[register] in text
    assert UNAPPROVED[register] in text
    assert "راجعه محرك التخطيط" not in text and "أرجعه محرك التخطيط" not in text


@pytest.mark.parametrize("register", REGISTER_QUESTION)
@pytest.mark.parametrize("variant", [0, -1])
def test_composed_uses_natural_requirement_and_unapproved_wording(register: str, variant: int) -> None:
    facts = _facts()
    inputs = prepare(facts, register)
    text = compose_from_plan_text(plan_json(inputs, variant=variant), inputs, facts).text
    assert "راجعه محرك التخطيط" not in text and "أرجعه محرك التخطيط" not in text
    if variant == 0:
        assert PASSED_SENTENCE[register] in text
        assert UNAPPROVED[register] in text


def test_conditional_and_generic_requirement_sentences_are_natural() -> None:
    fact = elig("INELIGIBLE", missing=()).model_copy(
        update={
            "conditions": [{"type": "COURSE_CONCURRENT", "course_code": "CSE231"}],
            "missing_requirements": [{"type": "COURSE_COMPLETED", "course_code": "CSE241"}],
        }
    )
    facts = facts_for(fact)
    egy = render_advisor_response(facts, question=REGISTER_QUESTION["EGYPTIAN_ARABIC"]).text
    assert "عشان تسجل CSE341 في شرط مرتبط بـ CSE231" in egy
    assert "CSE341 عليه متطلب مرتبط بـ CSE241" in egy
    msa = render_advisor_response(facts, question=REGISTER_QUESTION["ARABIC"]).text
    assert "بالنسبة لـ CSE341 يوجد شرط يتعلق بـ CSE231" in msa
    en = render_advisor_response(facts, question=REGISTER_QUESTION["ENGLISH"]).text
    assert "For CSE341, there is a condition involving CSE231" in en


@pytest.mark.parametrize("register", ["ARABIC", "EGYPTIAN_ARABIC"])
def test_new_strings_pass_tone_lint(register: str) -> None:
    for text in (PASSED_SENTENCE[register], UNAPPROVED[register]):
        lint_tone(text, register)
    _, msa_label, eg_label = _labels("UNAPPROVED_RULE")
    lint_tone(msa_label if register == "ARABIC" else eg_label, register)
    lint_tone(UNAPPROVED["ENGLISH"], "ENGLISH")
