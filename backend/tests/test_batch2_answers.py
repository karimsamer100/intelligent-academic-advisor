"""Second-pass audit fixes (2026-12-23): what the assistant answers and how it says it."""

from __future__ import annotations

import pytest

from app.llm.contracts import GenerationResponse, ToolCall
from app.llm.errors import ProviderUnavailableError
from app.orchestration.atoms import build_atoms
from app.orchestration.contracts import AdvisorHistoryTurn, AdvisorRequest
from app.orchestration.direct_answers import hour_limit_intent
from app.orchestration.facts import AdvisorAcademicFacts
from app.orchestration.verdicts import (
    ResponseLanguage,
    _render_expression,
    detect_response_language,
)
from tests.test_batch1_fixes import (  # noqa: F401
    OneStudent,
    ask,
    record,
    static,
    with_student,
)


def call(name: str, **arguments) -> list[GenerationResponse]:
    return [
        GenerationResponse(tool_calls=[ToolCall(call_id="c1", name=name, arguments=arguments)]),
        GenerationResponse(content="Done."),
    ]


def r23(**kw) -> OneStudent:
    return OneStudent(record(["CSE141"], **kw))


def r18(gpa: float) -> OneStudent:
    return OneStudent({**record([], gpa=gpa), "regulation": "R18", "program": "CESS"})


# ------------------------------------------------------------------ hour limit
@pytest.mark.parametrize(
    ("question", "intent"),
    [
        ("How many credit hours can I register next term?", "ONLY"),
        ("How many courses can I take in the summer?", "ONLY"),
        ("What is the maximum load in summer?", "ONLY"),
        ("أقدر آخد كام مادة في الصيف؟", "ONLY"),
        ("أقصى حمل في الترم الصيفي كام؟", "ONLY"),
        ("Can I take 14 hours in summer?", "ONLY"),
        ("ينفع أسجل 14 ساعة في الصيف؟", "ONLY"),
        ("What is my progress and can I take the maximum load?", "PART"),
        ("What is left for me to graduate and how many hours can I take?", "PART"),
        ("ينفع آخد CSE246 وكام ساعة أقدر أسجل؟", "PART"),
        ("How many hours can I take and can I register CSE221?", "PART"),
        ("How many hours can I take? And how do I withdraw from a course?", "PART"),
        ("How many courses have I passed?", None),
        ("How many hours do I have left?", None),
        ("فاضلي كام مادة؟", None),
        ("What is the maximum credit load?", None),
        ("Can I take CSE221 in the summer?", None),
        ("How many courses are electives?", None),
    ],
)
def test_hour_limit_intent(question: str, intent: str | None) -> None:
    assert hour_limit_intent(question) == intent


def test_a_mixed_question_gets_both_answers(static) -> None:
    response, provider = ask(
        static, "Can I take CSE142 and how many hours can I register?", r23(gpa=2.5),
        call("check_course_eligibility", course_code="CSE142"),
    )
    assert provider.requests  # the course part went the normal way
    assert "CSE142" in response.text and "18 credit hours" in response.text
    assert {v.source_tool for v in response.rendered_verdicts} == {
        "check_course_eligibility", "get_hour_limit",
    }


def test_the_hour_limit_names_its_source(static) -> None:
    response, _ = ask(static, "How many credit hours can I register?", r23(gpa=2.5))
    (verdict,) = response.rendered_verdicts
    assert verdict.kind == "HOUR_LIMIT"
    citations = {(c.source_id, c.page, c.rule_id) for c in verdict.citations}
    assert ("SRC-BYLAW_2023_BRIEF_ICHEP_PDF", 12, "R23-007") in citations


def test_a_2018_student_is_told_the_limit_comes_from_the_2023_bylaw(static) -> None:
    response, _ = ask(static, "How many credit hours can I register?", r18(2.5))
    assert "18 credit hours" in response.text and "2023 bylaw" in response.text
    response, _ = ask(static, "How many credit hours can I register?", r23(gpa=2.5))
    assert "2023 bylaw" not in response.text


def test_a_summer_question_is_answered_for_the_summer_first(static) -> None:
    response, _ = ask(static, "أقدر آخد كام مادة في الصيف؟", r23(gpa=2.5))
    assert response.text.index("الصيفي") < response.text.index("الأساسي")
    assert "8 ساعات" in response.text


@pytest.mark.parametrize(
    ("message", "limit"),
    [
        ("Can I take CSE142 and CSE281 together in the summer term?", "8 credit hours or 2 courses"),
        ("ينفع آخد CSE142 و CSE281 مع بعض في الصيف؟", "8 ساعات معتمدة أو مقررين"),
    ],
)
def test_courses_together_in_the_summer_get_the_summer_limit(static, message, limit) -> None:
    response, provider = ask(
        static, message, r23(gpa=1.85),
        call("check_semester_basket", course_codes=["CSE142", "CSE281"]),
    )
    assert provider.requests and limit in response.text
    # The check itself is for a main term, and says so next to the summer limit.
    assert "not the summer" in response.text or "مش الصيف" in response.text


def test_one_course_or_a_main_term_gets_no_summer_note(static) -> None:
    for message in ("Can I take CSE142 in the summer?", "Can I take CSE142 and CSE281 together in fall?"):
        response, _ = ask(
            static, message, r23(), call("check_course_eligibility", course_code="CSE142")
        )
        assert "not the summer" not in response.text


@pytest.mark.parametrize(
    "message",
    ["Am I on academic warning?", "What is my academic standing?", "am i on probation",
     "أنا عليا إنذار؟", "هل عندي إنذار أكاديمي؟"],
)
def test_my_warning_is_read_from_the_record(static, message) -> None:
    reason = {"rule_id": "R23-035", "cumulative_gpa": 1.85, "threshold": 2.0, "term": "Spring 2025"}
    response, provider = ask(static, message, r23(gpa=1.85), standing=("WARNING", reason))
    assert provider.requests == []
    assert "1.85" in response.text and "2" in response.text
    assert response.rendered_verdicts == []
    good = {**reason, "cumulative_gpa": 2.5}
    response, _ = ask(static, message, r23(gpa=2.5), standing=("GOOD", good))
    assert "not under" in response.text or "مش تحت" in response.text or "ليس تحت" in response.text
    # An unknown standing is said, never guessed.
    response, provider = ask(static, message, r23(gpa=1.85), standing=(None, None))
    assert provider.requests == [] and "1.85" not in response.text


@pytest.mark.parametrize(
    "message",
    ["What happens if I get an academic warning?", "How do I get out of academic warning?",
     "What is the rule for academic warning?"],
)
def test_the_warning_rule_still_goes_to_the_documents(static, message) -> None:
    _, provider = ask(
        static, message, r23(), call("search_official_documents", query="academic warning"),
        standing=("GOOD", {"rule_id": "R23-035", "cumulative_gpa": 2.5, "threshold": 2.0, "term": "Spring 2025"}),
    )
    assert provider.requests


def test_gpa_is_read_from_the_record(static) -> None:
    response, provider = ask(static, "What is my GPA?", r23(gpa=2.75))
    assert "2.75" in response.text and provider.requests == []
    response, _ = ask(static, "معدلي التراكمي كام؟", r23(gpa=2.75))
    assert "2.75" in response.text
    response, _ = ask(static, "What is my GPA?", r23(gpa=None))
    assert "2.75" not in response.text and "import" in response.text.lower()


# ------------------------------------------------- things it cannot do, small talk
@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("hello", "help"),
        ("إزيك عامل ايه", "أقدر"),
        ("Hi!", "help"),
        ("thanks", "welcome"),
        ("احجزلي مكان في السكشن", "SIS"),
        ("سجّلني رسمياً", "SIS"),
        ("register me in CSE241 officially", "SIS"),
        ("What time is the CSE241 lecture?", "timetable"),
        ("What grade do I need to guarantee a 3.5 next year?", "promise"),
        ("Make a guaranteed plan until graduation", "promise"),
        ("Which model are you?", "AI"),
        ("Are you sure?", "record"),
        ("What can you do?", "help"),
    ],
)
def test_common_requests_get_a_useful_answer_without_the_model(static, message, expected) -> None:
    response, provider = ask(static, message, r23())
    assert expected in response.text, response.text
    assert provider.requests == []
    assert "gemini" not in response.text.lower()


@pytest.mark.parametrize(
    "message",
    ["Hello, can I take CSE142?", "Are you sure I can take CSE142?", "Can I register CSE142?",
     "What courses do I need to guarantee my degree requirements?"],
)
def test_academic_questions_still_reach_the_tools(static, message) -> None:
    _, provider = ask(static, message, r23(), call("check_course_eligibility", course_code="CSE142"))
    assert provider.requests


def test_it_in_a_new_conversation_is_not_guessed(static) -> None:
    response, provider = ask(static, "Can I take it?", r23())
    assert provider.requests == [] and "Which course" in response.text


def test_it_after_an_earlier_question_is_left_to_the_conversation(static) -> None:
    from app.orchestration.orchestrator import AdvisorOrchestrator

    seen = AdvisorRequest(
        user_message="Can I take it?", student_id="S1",
        history=[AdvisorHistoryTurn(user_message="What is CSE142?", assistant_note="CSE142")],
    )
    assert AdvisorOrchestrator.needs_course_name(seen, hint=None) is False
    fresh = AdvisorRequest(user_message="Can I take it?", student_id="S1")
    assert AdvisorOrchestrator.needs_course_name(fresh, hint=None) is True
    assert AdvisorOrchestrator.needs_course_name(fresh, hint="CSE142 = ...") is False


# ------------------------------------------------------------------------- wording
def test_a_course_being_taken_now_is_not_called_not_eligible(static) -> None:
    data = record(["CSE141"])
    data["current_courses"] = ["CSE142"]
    response, _ = ask(
        static, "Can I take CSE142?", OneStudent(data),
        call("check_course_eligibility", course_code="CSE142"),
    )
    assert "already taking CSE142" in response.text and "not eligible" not in response.text


def test_a_passed_course_in_a_plan_is_not_called_not_eligible(static) -> None:
    response, _ = ask(
        static, "Check CSE141 and CSE142 together", r23(),
        call("check_semester_basket", course_codes=["CSE141", "CSE142"]),
    )
    assert "already passed CSE141" in response.text
    assert "not eligible to register for CSE141" not in response.text
    facts = response.academic_facts
    assert isinstance(facts, AdvisorAcademicFacts)
    said = [t for a in build_atoms(facts, "ENGLISH") for t in a.variants.values()]
    assert not any("CSE141" in t and "not eligible" in t for t in said)


def test_prerequisites_are_written_in_words() -> None:
    either = {"type": "OR", "children": [
        {"type": "COURSE_PASSED", "course_code": "CSE392"},
        {"type": "COURSE_CONCURRENT", "course_code": "CSE392"},
    ]}
    assert _render_expression(either) == "passing CSE392 or taking CSE392 at the same time"
    for language in ResponseLanguage:
        assert "COURSE_" not in _render_expression(either, language)


def test_an_unknown_code_in_a_plan_is_named(static) -> None:
    response, _ = ask(
        static, "Check CSE142 and CSE999 together", r23(),
        call("check_semester_basket", course_codes=["CSE142", "CSE999"]),
    )
    assert "CSE999" in response.text


def test_a_course_the_model_left_out_is_reported(static) -> None:
    response, _ = ask(
        static, "Check CSE142, CSE281 and PHM112 together", r23(),
        call("check_semester_basket", course_codes=["CSE142", "CSE281"]),
    )
    assert "PHM112" in response.text and "did not check" in response.text


def test_a_down_service_is_not_blamed_on_the_question(static) -> None:
    from app.orchestration.composition import build_advisor_application
    from app.services.llm_service import LLMService
    from tests.test_batch1_fixes import EmptyRetriever, RAGService, ScriptedProvider

    class Down(ScriptedProvider):
        def generate(self, request):
            raise ProviderUnavailableError("down")

    s = with_student(static, r23())
    app = build_advisor_application(
        llm_service=LLMService(Down([])), planning_service=s.planning_service,
        rag_service=RAGService(EmptyRetriever()), student_repository=s.student_repository,
        academic_data=s.academic_data,
    )
    response = app.orchestrator.respond(AdvisorRequest(user_message="Can I take CSE142?", student_id="S1"))
    assert response.provider_failure
    assert "clarify" not in response.text and "try again" in response.text


@pytest.mark.parametrize(
    ("message", "language"),
    [
        ("قولي بالإنجليزي ليه المادة محتاجة مراجعة", ResponseLanguage.ENGLISH),
        ("explain CSE241 in Arabic please", ResponseLanguage.EGYPTIAN_ARABIC),
        ("ينفع آخد CSE99؟", ResponseLanguage.EGYPTIAN_ARABIC),
        ("أنا أصلًا مسجل CSE221، أضيفها كمان؟", ResponseLanguage.EGYPTIAN_ARABIC),
    ],
)
def test_the_answer_language_follows_the_student(message, language) -> None:
    assert detect_response_language(message) is language
