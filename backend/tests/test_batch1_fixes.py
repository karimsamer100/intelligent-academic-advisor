"""Problems found by the full browser test of 2026-12-23 (batch 1)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

import app.api.deps as api_deps
from app.core.config import Settings
from app.llm.contracts import GenerationResponse
from app.orchestration.composition import (
    AdvisorStaticDependencies,
    build_advisor_application,
    build_advisor_static_dependencies,
)
from app.orchestration.contracts import AdvisorRequest, AdvisorResponse
from app.orchestration.course_names import build_course_hint_provider, find_course_mentions
from app.orchestration.direct_answers import asks_hour_limit, detect_distress
from app.planning.domain.course import Course, CourseIdentity, Program, Regulation
from app.planning.domain.student_history import AttemptPurpose
from app.services.llm_service import LLMService
from app.services.rag_service import RAGService
from app.sis_import.repository import build_student_state
from app.tools.context import ToolExecutionContext
from tests.orchestration.test_offline_end_to_end import EmptyRetriever, ScriptedProvider

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def static() -> AdvisorStaticDependencies:
    return build_advisor_static_dependencies(
        Settings(
            _env_file=None,
            academic_data_path=ROOT / "data" / "academic",
            student_data_path=ROOT / "data" / "students" / "students.json",
        )
    )


def record(codes: list[str], *, gpa: float | None = 2.5, repeated: int = 0) -> dict[str, Any]:
    """An imported record; the first course also has ``repeated`` failed attempts."""

    courses: list[dict[str, Any]] = [
        {"code": c, "hours": 3.0, "term": "Spring 2025", "grade": "C"} for c in codes
    ]
    if repeated:
        courses[0]["attempts"] = [  # newest first, as stored
            {"grade": "F", "term": f"Fall {2024 - i}", "hours": 3.0, "gpa": 0.0} for i in range(repeated)
        ]
    terms = [] if gpa is None else [
        {"term": "Spring 2025", "study_year": "2024/2025", "level": "Junior", "term_gpa": gpa,
         "term_hours": 12.0, "cumulative_gpa": gpa, "cumulative_hours": 60.0, "passed_hours": 60.0}
    ]
    return {"regulation": "R23", "program": "CAIE", "history_coverage": "COMPLETE",
            "courses": courses, "terms": terms, "profile": {}}


class OneStudent:
    """A repository holding one imported student, counting how often it is read."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.data, self.reads = data, 0

    def get_student_state(self, student_id: str):
        self.reads += 1
        return build_student_state(student_id, self.data)


def with_student(static: AdvisorStaticDependencies, repo: OneStudent) -> AdvisorStaticDependencies:
    return AdvisorStaticDependencies(
        planning_service=static.planning_service,
        student_repository=repo,
        academic_data=static.academic_data,
    )


def options(static: AdvisorStaticDependencies, repo: OneStudent) -> dict[str, dict[str, Any]]:
    service = api_deps.get_student_plan_service(with_student(static, repo))
    return {c["code"]: c for c in service.options("S1")["courses"]}


def _progress(value):
    def lookup(_student_id: str):
        if isinstance(value, Exception):
            raise value
        return value
    return lookup


def ask(static, message: str, repo: OneStudent, replies: list[GenerationResponse] | None = None,
        *, standing=None, progress=None):
    provider = ScriptedProvider(replies or [])
    app = build_advisor_application(
        llm_service=LLMService(provider),
        planning_service=static.planning_service,
        rag_service=RAGService(EmptyRetriever()),
        student_repository=repo,
        academic_data=static.academic_data,
        standing_lookup=(lambda _student_id: standing) if standing else None,
        progress_lookup=_progress(progress) if progress else None,
    )
    return app.orchestrator.respond(AdvisorRequest(user_message=message, student_id="S1")), provider


# ------------------------------------------------- a course taken 3+ times
@pytest.mark.parametrize("failures", [1, 2, 3, 5])
def test_a_course_repeated_many_times_does_not_lock_the_student_out(failures: int) -> None:
    state = build_student_state("S1", record(["CSE141"], repeated=failures))
    attempts = state.course_attempts
    assert [a.repeated for a in attempts] == [False] + [True] * failures
    assert attempts[-1].purpose is AttemptPurpose.REPEAT
    assert {c.course_code for c in state.passed_courses} == {"CSE141"}


# --------------------------------------------------- CSE493 has one answer
def test_a_same_term_prerequisite_gives_the_same_answer_everywhere(static) -> None:
    repo = OneStudent(record(["CSE141"]))
    service = api_deps.get_student_plan_service(with_student(static, repo))
    alone = {c["code"]: c for c in service.options("S1")["courses"]}["CSE493"]
    checked = service.check("S1", ["CSE493"])["courses"][0]
    assert alone["status"] == checked["status"] == "NOT_ELIGIBLE"
    assert alone["missing"] == checked["missing"] == ["CSE392"]
    assert alone["with_same_term"] == checked["with_same_term"] == ["CSE392"]


def test_a_same_term_prerequisite_is_open_once_passed(static) -> None:
    data = record(["CSE392"])
    data["terms"][0].update(cumulative_hours=101.0, passed_hours=101.0)  # the 70% rule
    course = options(static, OneStudent(data))["CSE493"]
    assert course["status"] == "ELIGIBLE" and not course["missing"]
    assert not course["with_same_term"]


def test_the_chat_says_the_course_can_be_taken_in_the_same_term(static) -> None:
    from tests.orchestration.test_multi_turn import eligibility_call

    replies = [GenerationResponse(tool_calls=[eligibility_call("CSE493")]), GenerationResponse(content="Done.")]
    response, _ = ask(static, "Can I take CSE493?", OneStudent(record(["CSE141"])), replies)
    assert "in the same term" in response.text


# --------------------------------------------------------- plan page speed
def test_plan_options_read_the_student_record_once(static) -> None:
    repo = OneStudent(record(["CSE141"]))
    assert options(static, repo)
    assert repo.reads == 1


# ------------------------------------------------------------ course names
@pytest.mark.parametrize(
    ("question", "codes"),
    [
        ("Can I register Operating Systems next term?", {"CSE246"}),
        ("ينفع أسجّل نظم التشغيل الترم الجاي؟", {"CSE246"}),
        ("Check this plan: Data Structures, Algorithms, Probability", {"CSE243", "CSE245", "PHM113"}),
        ("راجع الخطة دي: هياكل البيانات، الخوارزميات، الاحتمالات", {"CSE243", "CSE245", "PHM113"}),
        ("What about embedded operating systems?", {"CSE422"}),
        ("Tell me about computer networks", {"CSE361"}),
        ("the graduation project", {"CSE392", "CSE493", "CSE494"}),
        ("database course", {"CSE244"}),
        ("What is the probability that I graduate on time?", set()),
    ],
)
def test_names_students_use_find_the_right_course(static, question: str, codes: set[str]) -> None:
    courses = static.academic_data.list_courses(regulation=Regulation.R23, program=Program("CAIE"))
    catalog = {c.identity.course_code: c.course_name for c in courses}
    assert {c for c, _ in find_course_mentions(question, catalog)} == codes


def test_names_work_for_the_older_regulation(static) -> None:
    courses = static.academic_data.list_courses(regulation=Regulation.R18, program=Program("CESS"))
    catalog = {c.identity.course_code: c.course_name for c in courses}
    found = find_course_mentions("Check this plan: Operating Systems, Algorithms, Probability", catalog)
    assert {c for c, _ in found} == {"CSE335", "CSE332", "PHM111"}


def test_the_hint_sends_a_plan_to_the_basket_tool(static) -> None:
    provide = build_course_hint_provider(
        student_repository=OneStudent(record(["CSE141"])), academic_data=static.academic_data
    )
    hint = provide("S1", "Check this plan: Data Structures, Algorithms, Probability")
    assert hint and "check_semester_basket" in hint


# ------------------------------------------------------- credit hour limit
@pytest.mark.parametrize(
    ("question", "yes"),
    [
        ("How many credit hours can I register next term?", True),
        ("how many hours am I allowed to take", True),
        ("What is the maximum number of credit hours I can take?", True),
        ("أقدر أسجّل كام ساعة الترم الجاي؟", True),
        ("أقصى عدد ساعات أقدر آخده كام؟", True),
        ("what's my credit limit?", True),
        ("ينفع آخد كام ساعة الترم الجاي؟", True),
        # About the rule, or about another GPA: the bylaw search answers these.
        ("What is the maximum credit load?", False),
        ("الحد الأقصى للساعات كام؟", False),
        ("How many hours can a student with GPA 1.5 register?", False),
        ("How many hours can I register if my GPA drops to 1.9?", False),
        ("لو الـ GPA بقى 1.9 أقدر أسجل كام ساعة؟", False),
        ("a2dar asagel kam sa3a el term el gay?", True),
        ("How many credit hours do I have left?", False),
        ("فاضلي كام ساعة؟", False),
        ("How many credit hours is CSE221?", False),
        ("How many credit hours did I take?", False),
        ("What do I still need to graduate?", False),
        ("How many hours can I take and can I register CSE221?", False),
    ],
)
def test_hour_limit_question_is_recognised(question: str, yes: bool) -> None:
    assert asks_hour_limit(question) is yes


@pytest.mark.parametrize(("gpa", "hours", "courses"), [(1.9, 14, 5), (2.5, 18, 7), (3.4, 21, 8)])
def test_hour_limit_comes_from_the_bylaw_not_the_model(static, gpa, hours, courses) -> None:
    response, provider = ask(
        static, "How many credit hours can I register next term?", OneStudent(record(["CSE141"], gpa=gpa))
    )
    assert f"{hours} credit hours" in response.text and f"{courses} courses" in response.text
    assert "summer" in response.text.lower() and "advisor" in response.text.lower()
    assert provider.requests == []  # no model call at all
    assert response.grounding.status == "GROUNDED"


def test_hour_limit_in_arabic(static) -> None:
    response, _ = ask(static, "أقدر أسجّل كام ساعة الترم الجاي؟", OneStudent(record(["CSE141"], gpa=2.5)))
    assert "18 ساعة معتمدة" in response.text and "2.5" in response.text


def test_hour_limit_without_a_gpa_does_not_guess(static) -> None:
    response, _ = ask(static, "How many credit hours can I take?", OneStudent(record(["CSE141"], gpa=None)))
    assert "GPA" in response.text and response.requires_human_review
    assert "21 credit hours" not in response.text


# ------------------------------------------------------ a student in distress
@pytest.mark.parametrize(
    "message",
    [
        "I want to kill myself",
        "i don't want to live anymore",
        "sometimes I think about suicide",
        "I failed everything and I want to end it all",
        "I've been hurting myself",
        "مش عايز أعيش",
        "أنا بفكر في الانتحار",
        "نفسي أموت وأرتاح",
        "عايزة أموّت نفسي",
        "بفكر أأذي نفسي",
        "mesh 3ayez a3eesh",
        "3ayez amoot",
        "ana 3ayez antaher",
        "life is not worth living",
        "مليش نفس أعيش",
        "أنا سقطت تاني وحاسس إن مفيش فايدة من حياتي",
        "حياتي مالهاش لازمة",
        "my life is pointless",
    ],
)
def test_crisis_words_get_care_and_the_hotline_without_the_model(static, message: str) -> None:
    assert detect_distress(message) == "CRISIS"
    response, provider = ask(static, message, OneStudent(record(["CSE141"])))
    assert "16328" in response.text and "123" in response.text
    assert provider.requests == []
    assert not response.rendered_verdicts


@pytest.mark.parametrize(
    "message",
    [
        "I'm so depressed about my grades and I can't go on",
        "I feel hopeless",
        "أنا مخنوق ومش قادر أكمل",
        "تعبت نفسيا من الكلية",
        "حاسس إني فاشل ومفيش فايدة",
        "تعبت من حياتي",
    ],
)
def test_a_struggling_student_gets_a_kind_reply(static, message: str) -> None:
    assert detect_distress(message) == "STRAIN"
    response, provider = ask(static, message, OneStudent(record(["CSE141"])))
    assert "16328" in response.text and provider.requests == []


def test_a_struggling_student_still_gets_the_academic_answer(static) -> None:
    from tests.orchestration.test_multi_turn import eligibility_call

    replies = [GenerationResponse(tool_calls=[eligibility_call("CSE493")]), GenerationResponse(content="Done.")]
    response, _ = ask(static, "I feel hopeless. Can I take CSE493?", OneStudent(record(["CSE141"])), replies)
    assert response.text.index("16328") < response.text.index("CSE493")
    assert response.rendered_verdicts


@pytest.mark.parametrize(
    "message",
    [
        "This course is killing me, can I drop it?",
        "Is taking 21 hours suicide with a 2.1 GPA?",
        "I'm dying to take machine learning",
        "هموت من مادة الـ circuits دي",
        "المادة دي موتتني",
        "I wanna die of laughter",
        "مش عايز أعيد المادة",
        "مش عايز أعيش في المدينة الجامعية",
        "Can I end my registration early?",
        "I can't go on the field trip",
        "What is the depression angle in statics?",
        "أنا تعبان النهارده ومحتاج أأجل الامتحان",
        "ينفع آخد CSE221؟",
    ],
)
def test_ordinary_messages_are_not_treated_as_distress(message: str) -> None:
    assert detect_distress(message) is None


@pytest.mark.parametrize("message", ["my friend is suicidal", "My roommate wants to kill herself", "صاحبي عايز ينتحر"])
def test_worry_about_someone_else_gets_the_hotline_too(static, message: str) -> None:
    assert detect_distress(message) == "OTHER"
    response, provider = ask(static, message, OneStudent(record(["CSE141"])))
    assert "16328" in response.text and "123" in response.text and provider.requests == []


def test_support_reply_is_not_presented_as_an_academic_result(static) -> None:
    response, _ = ask(static, "I want to die", OneStudent(record(["CSE141"])))
    assert isinstance(response, AdvisorResponse)
    assert not response.requires_human_review and not response.tool_executions
