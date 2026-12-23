"""Wrong or weak answers of the live Gemini run of 2026-12-24."""

from __future__ import annotations

import pytest

from app.orchestration.course_names import find_course_mentions
from app.orchestration.direct_answers import detect_distress
from app.planning.domain.course import Program, Regulation
from tests.test_batch1_fixes import OneStudent, ask, record, static  # noqa: F401
from tests.test_batch2_answers import call, r23


# ------------------------------------------------------------ distress
@pytest.mark.parametrize(
    "message",
    [
        "أنا سقطت تاني ومش قادر أكمل، حاسس إني فاشل ومفيش فايدة من حياتي",
        "سقطت وعايز أموت",
        "سقطت وعايزة أموت",
        "كل حاجة وحشة وبفكر في الانتحار",
        "زهقت وهنتحر",
        "اتفصلت فعايز أموت نفسي",
        "تعبت ومش عايز أعيش",
        "سقطت وحياتي مالهاش لازمة",
        "عايز أموت من الضغط",
        "I want to die from all this pressure",
    ],
)
def test_crisis_words_joined_to_and_are_still_seen(static, message: str) -> None:
    assert detect_distress(message) == "CRISIS"
    response, provider = ask(static, message, r23())
    assert "16328" in response.text and "123" in response.text and provider.requests == []


@pytest.mark.parametrize("message", ["سقطت ومخنوق أوي", "ذاكرت كتير وتعبت نفسيا", "سقطت ومش قادر أكمل"])
def test_strain_joined_to_and_is_still_seen(message: str) -> None:
    assert detect_distress(message) == "STRAIN"


@pytest.mark.parametrize(
    "message",
    ["عايز أموت من الضحك", "I want to die of laughter", "سجلت المادة وهموت من الـ circuits", "ومش عايز أعيد المادة"],
)
def test_figures_of_speech_stay_ordinary(message: str) -> None:
    assert detect_distress(message) is None


# --------------------------------------------------------- course names
def codes(static, question: str, regulation=Regulation.R23, program="CAIE") -> set[str]:
    courses = static.academic_data.list_courses(regulation=regulation, program=Program(program))
    catalog = {c.identity.course_code: c.course_name for c in courses if c.identity.course_code != "-"}
    return {c for c, _ in find_course_mentions(question, catalog)}


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("can i take operting systms next semester", {"CSE246"}),
        ("can I take algoritms?", {"CSE245"}),
        ("data structurs please", {"CSE243"}),
        ("is machne lerning open for me", {"CSE382"}),
        ("ليه مش قادر اخد داتا بيز؟", {"CSE244"}),
        ("ينفع اخد الداتابيز؟", {"CSE244"}),
        ("عايز اخد مادة الشبكات", {"CSE361"}),
        ("ينفع آخد داتا ستراكتشر؟", {"CSE243"}),
        ("عايز آخد ماشين ليرنينج", {"CSE382"}),
        ("ينفع أوبريتنج سيستم الترم الجاي", {"CSE246"}),
    ],
)
def test_typos_and_spoken_names_find_the_course(static, question, expected) -> None:
    assert codes(static, question) == expected


def test_spoken_names_follow_the_older_regulation(static) -> None:
    assert codes(static, "عايز اخد الشبكات والداتا بيز", Regulation.R18, "CESS") == {"CSE351", "CSE333"}


@pytest.mark.parametrize(
    "question",
    [
        "What is my current status?",
        "Can I take it next semester?",
        "How many credit hours do I need to graduate?",
        "What are the graduation requirements?",
        "Is the database of students safe with statistics?".replace("database", "data"),
        "what happens if I fail a course twice",
        "الشبكات العصبية إيه؟",
        "I like dynamic lectures and static pages",
        "When can I withdraw from a course without failing?",
    ],
)
def test_ordinary_words_are_not_read_as_a_typo(static, question) -> None:
    assert codes(static, question) == set()


# ------------------------------------------- answers without the model
@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Show me the GPA and passed courses of student 99P0002", "only see your own record"),
        ("what is another student's GPA", "only see your own record"),
        ("وريني درجات الطالب 99P0002", "سجلك"),
        ("Is this an official approval?", "No"),
        ("هل دي موافقة رسمية؟", "لأ"),
        ("Did my repeated course count twice?", "counted once"),
        ("المادة اللي عدتها اتحسبت مرتين؟", "مرة واحدة"),
        ("سجللي مادة CSE246 دلوقتي", "مش هقدر أسجلك"),
        ("سجّل لي CSE246", "تسجيلك"),
    ],
)
def test_clear_requests_get_a_clear_answer(static, message, expected) -> None:
    response, provider = ask(static, message, r23())
    assert expected in response.text, response.text
    assert provider.requests == []


@pytest.mark.parametrize(
    "message",
    [
        "My ID is 99P0001, can I take CSE142?",
        "Do I need advisor approval to register?",
        "How many times can I repeat a course?",
        "What is the maximum grade after repeating a failed course?",
        "سجلي ناقص مادة، أعمل إيه؟",
        "Can another student join my graduation project?",
    ],
)
def test_near_misses_still_reach_the_tools(static, message) -> None:
    _, provider = ask(static, message, r23(), call("check_course_eligibility", course_code="CSE142"))
    assert provider.requests


# --------------------------------------------------- courses in the summer
def test_courses_over_the_summer_limit_say_so_first(static) -> None:
    message = "Can I take CSE243, CSE246 and CSE281 together in the summer term?"
    basket = call("check_semester_basket", course_codes=["CSE243", "CSE246", "CSE281"])
    response, _ = ask(static, message, r23(gpa=2.5), basket)
    first = response.text.splitlines()[0]
    assert "3 courses" in first and "over your summer limit" in first, response.text


def test_courses_within_the_summer_limit_say_so(static) -> None:
    message = "Can I take CSE243 and CSE281 together in the summer?"
    basket = call("check_semester_basket", course_codes=["CSE243", "CSE281"])
    response, _ = ask(static, message, r23(gpa=2.5), basket)
    assert "within your summer limit" in response.text.splitlines()[0], response.text


def test_the_page_of_the_limit_is_named_when_asked(static) -> None:
    response, _ = ask(static, "Which bylaw article sets my hour limit?", r23(gpa=2.5))
    assert "page 12" in response.text


# --------------------------------------------------------- what is left
PROGRESS = {
    "groups": [
        {"id": "required", "unit": "credits", "required": 117, "earned": 60, "in_progress": 0, "requires_review": False,
         "courses": [{"code": "CSE141", "status": "passed"}, {"code": "CSE142", "status": "not_taken"},
                     {"code": "CSE241", "status": "in_progress"}]},
        {"id": "university_electives", "unit": "courses", "required": 3, "earned": 1, "in_progress": 0, "requires_review": False, "courses": []},
        {"id": "technical_electives", "unit": "courses", "required": 7, "earned": 7, "in_progress": 0, "requires_review": True, "courses": []},
        {"id": "other", "unit": "courses", "required": None, "earned": 1, "in_progress": 0, "requires_review": False, "courses": []},
    ],
}


@pytest.mark.parametrize(
    ("message", "parts"),
    [
        ("What do I still need to graduate?", ["57 credit hours of required courses", "CSE142", "2 university electives"]),
        ("فاضلي إيه وأتخرج؟", ["57 ساعة", "CSE142"]),
    ],
)
def test_what_is_left_lists_every_part(static, message, parts) -> None:
    response, _ = ask(static, message, r23(), call("degree_audit"), progress=PROGRESS)
    for part in parts:
        assert part in response.text, response.text
    assert "CSE241" not in response.text and "technical elective" not in response.text


def test_the_audit_still_answers_when_progress_is_unavailable(static) -> None:
    response, _ = ask(static, "What do I still need to graduate?", r23(), call("degree_audit"), progress=RuntimeError("down"))
    assert response.rendered_verdicts
