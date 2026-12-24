"""Bylaw questions whose answer was in the document but outside what the student saw."""

from __future__ import annotations

import pytest

from app.orchestration.doc_summary import is_important_topic
from app.orchestration.document_evidence import select_document_excerpts
from app.orchestration.evidence_text import clean_evidence_text
from app.orchestration.facts import AdvisorOfficialDocumentEvidence
from app.rag.topics import topics_in
from app.schemas.rag import RAGResponse, RAGResult
from app.tools.context import ToolExecutionContext
from app.tools.rag import SearchOfficialDocumentsTool
from tests.tools.test_rag_tool import RecordingRAGService, _student_repository

ARTICLE_26 = (
    "minimum tui^on fees which is equivalent to 12 CHs unless the withdrawal is with an acceptable "
    "excuse from the Educa^on and Student Affairs Commi]ee. "
)
ARTICLE_27 = (
    "Ar[cle (27): Incomplete course\n• If a student does not a]end the final exam of the course in a semester "
    "with an excuse that is accepted by the Student Affairs Commi]ee and approved by the Faculty Council of "
    "Engineering, the course is considered Incomplete.\n• The student will temporarily get a grade (I) in the "
    "course un^l the exam is carried out in that course. If the student fails to a]end the final exam at the "
    "next available date at the beginning of the next main semester, the student will get a grade (F) in that "
    "course. Grade (I) will not count in the student's cumula^ve GPA.\n"
)
ARTICLE_28 = "Article (28): Course Repeating\n• The student can repeat a course.\n"
ARTICLE_33 = (
    "Article (33): Calculation of the Cumulative GPA\n• The points of each course are multiplied by its "
    "credit hours and the sum is divided by the total number of credit hours the student registered.\n"
)
HONOUR_HEAD = (
    "Article (34): Declaration of Honour\nFor a student to achieve the declaration of honour, he / she has to "
    "fulfil the following conditions:\n• Maintain a cumulative GPA of 3.3 throughout his study at the Program "
    "and any semester GPA should be higher than or equal 3.3.\n"
)
HONOUR_REST = (
    "• The student should not have failed any course during his study.\n"
    "• The student should not have received any penalty during his study.\n"
)
DISMISSAL = (
    "• For first-level students in specialized programs, the student will be dismissed from FoE - ASU study if he "
    "obtains a GPA of less than 2.0 in four consecutive main semesters.\n• As long as it does not contradict what "
    "was stipulated in the previous point, a student will be dismissed from FoE - ASU if he gets Semester GPA less "
    "than 2.0 in six consecutive semesters excluding Summer Semesters.\n"
)
PROJECT = (
    "academic service fees approved by the Faculty council. Audit students are not eligible to enter the exam.\n"
    "Article (23): Degree Awarding Requirements\n• To obtain the Bachelor of Science Degree in Engineering, the "
    "student must successfully complete the required Credit Hours in one of the Majors according to the "
    "requirements stipulated in Part V, with a GPA at graduation of at least 2.0.\n• The student must pass all "
    "zero-credit courses in his Program.\n• The graduation project is an essential part of all the programs "
    "requirements for graduation. It is determined by the research plans of the academic departments related to "
    "the program, the student will not graduate unless he fulfils the project pass requirements. The student must "
    "pass at least 70% of the total credit hours of the program to register for the graduation project courses in "
    "Senior level.\n"
)
TRANSFER = (
    "Article (17): Enrolment to Programs\n• The Faculty Council establishes general rules for admission to the "
    "programs considering the student preferences and the principle of equal opportunities as the basis for the "
    "admission of students to the offered programs, taking into consideration the available capacity.\n• Free "
    "Education students who are enrolled in the Specialized Programs can transfer to the Inter-Disciplinary "
    "Programs provided that they achieve a minimum GPA of 3.85 without paying the extra fees associated with the "
    "Inter-Disciplinary Programs.\n• Considering Enrolment Requirements, students enrolled in the "
    "Inter-Disciplinary Majors can transfer to the Specialized Majors provided that they achieve a minimum GPA "
    "of 3.7.\n"
)
SEMESTER_SYSTEM = (
    "Article (37): Student Transfer from Semester-based System\n• It is possible to transfer students from another "
    "Engineering program with semester-based system (outside the FoE - ASU) to any of the majors outlined.\n"
)
GRADES = (
    "Table 5\nCourse marks, grades and equivalent points.\nMarks %\nCollected Grade\nPoints\n97% and above\nA+\n4.0\n"
    "93% to less than 97%\nA\n89% to less than 93%\nA-\n3.7\n84% to less than 89%\nB+\n3.3\n80% to less than 84%\nB\n"
    "3.0\n76% to less than 80%\nB-\n2.7\n"
)
FEES = (
    "Article (16): Tuition Fees for Inter-Disciplinary Majors and Minors\n• Tuition fees, set per Credit Hour, are "
    "specified yearly by the Faculty Council.\n• The tuition fees are paid every semester.\n"
)
ATTENDANCE = (
    "Article (30): Student Evaluation\n• The marks of each course are distributed.\n• The student must attend at "
    "least 75% of tutorial and laboratory hours for the course, otherwise he is considered failed.\n"
)


def _evidence(text: str, chunk: str = "c1") -> AdvisorOfficialDocumentEvidence:
    return AdvisorOfficialDocumentEvidence(source_id="SRC", text=text, chunk_id=chunk, page_start=1)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("What are the requirements to graduate with honours?", ["honours"]),
        ("إيه شروط مرتبة الشرف؟", ["honours"]),
        ("إمتى الطالب يتفصل من الكلية؟", ["dismissal"]),
        ("ما أسباب الفصل من الكلية؟", ["dismissal"]),
        ("What happens if I get an Incomplete grade?", ["incomplete"]),
        ("How many grade points is a B+?", ["grade_points"]),
        ("كام نقطة الـ B+؟", ["grade_points"]),
        ("شروط مشروع التخرج إيه؟", ["project"]),
        ("ازاي أحول من برنامج لبرنامج تاني؟", ["transfer"]),
        ("Can I transfer to another major?", ["transfer"]),
        ("المصاريف كام والغياب المسموح كام؟", ["attendance", "fees"]),
        ("When can I start field training?", ["training"]),
        # Not these topics: "الفصل" is also a term, and a record can be incomplete.
        ("ما الحد الأقصى للساعات في الفصل القادم؟", []),
        ("هل ينفع أسجل في الفصل الصيفي؟", []),
        ("Is my record incomplete?", []),
        ("Can I transfer from another university?", []),
        ("What is the maximum credit load?", []),
    ],
)
def test_the_topic_is_read_from_the_question(question: str, expected: list[str]) -> None:
    assert sorted(t.name for t in topics_in(question)) == expected


@pytest.mark.parametrize(
    ("question", "text", "starts", "contains", "leaves_out"),
    [
        ("Incomplete grade policy", ARTICLE_26 + ARTICLE_27 + ARTICLE_28, "Article (27)",
         ["attend the final exam", "get a grade (F)", "will not count"], ["Article (28)", "12 CHs"]),
        ("honours requirements", ARTICLE_33 + HONOUR_HEAD + HONOUR_REST, "Article (34)",
         ["3.3", "failed any course", "any penalty"], ["Article (33)"]),
        ("إيه شروط مشروع التخرج؟", PROJECT, "The graduation project is an essential",
         ["at least 70% of the total credit hours"], ["Audit students"]),
        ("ازاي أحول من برنامج لبرنامج تاني؟", TRANSFER, "Article (17)", ["3.85", "3.7"], []),
        ("امتى الطالب بيتفصل؟", DISMISSAL + HONOUR_HEAD, "For first-level students",
         ["six consecutive semesters"], ["Declaration of Honour"]),
        ("grade points table", ARTICLE_33.replace("(33)", "(31)") + GRADES, "Table 5",
         ["A- 3.7", "B+ 3.3", "B 3.0", "B- 2.7"], ["Article (31)"]),
    ],
)
def test_the_excerpt_shows_the_part_that_answers(
    question: str, text: str, starts: str, contains: list[str], leaves_out: list[str]
) -> None:
    (item,) = select_document_excerpts([_evidence(text)], question=question)
    assert item.excerpt.startswith(starts)
    for part in contains:
        assert part in item.excerpt
    for part in leaves_out:
        assert part not in item.excerpt


def test_passages_on_the_topic_replace_the_others() -> None:
    selected = select_document_excerpts(
        [_evidence(SEMESTER_SYSTEM, "a"), _evidence(TRANSFER, "b")], question="Can I transfer to another program?"
    )
    assert [item.evidence.chunk_id for item in selected] == ["b"]


def test_the_complete_copy_of_a_cut_passage_is_the_one_shown() -> None:
    selected = select_document_excerpts(
        [_evidence(DISMISSAL + HONOUR_HEAD, "cut"), _evidence(HONOUR_HEAD + HONOUR_REST, "full")],
        question="honours requirements",
    )
    assert [item.evidence.chunk_id for item in selected] == ["full"]
    assert [e.chunk_id for e in selected[0].also] == ["cut"]


def test_two_topics_both_get_an_excerpt() -> None:
    selected = select_document_excerpts(
        [_evidence(FEES, "fees"), _evidence(ARTICLE_33, "gpa"), _evidence(ATTENDANCE, "attendance")],
        question="المصاريف كام والغياب المسموح كام؟",
    )
    assert {item.evidence.chunk_id for item in selected} == {"fees", "attendance"}
    assert any("75% of tutorial" in item.excerpt for item in selected)


def test_without_a_passage_on_the_topic_the_closest_ones_are_shown() -> None:
    results = [_evidence(ARTICLE_33, "a")]
    assert select_document_excerpts(results, question="honours requirements") == select_document_excerpts(results)


def test_lost_ligatures_in_brackets_are_repaired_but_real_brackets_stay() -> None:
    cleaned = clean_evidence_text("Ar[cle (27) says the Commi]ee may a]end the exam, see note[s] and [ref] in the text.")
    assert cleaned is not None and cleaned.startswith("Article (27) says the Committee may attend the exam")
    assert "note[s] and [ref]" in cleaned


@pytest.mark.parametrize(
    "question",
    ["Can I transfer to another program?", "honours requirements", "What is an Incomplete grade?",
     "ازاي أحول من برنامج لبرنامج تاني؟", "شروط مرتبة الشرف"],
)
def test_these_rules_are_quoted_not_paraphrased(question: str) -> None:
    assert is_important_topic(question)


# ------------------------------------------------------------ the search itself
class TopicRAGService(RecordingRAGService):
    def search(self, request):  # type: ignore[no-untyped-def]
        super().search(request)
        ids = ["rule", "both"] if request.document_types else ["x1", "both", "x2"]
        return RAGResponse(
            results=[RAGResult(chunk_id=i, text=f"text {i}", score=0.5, source_id="s") for i in ids]
        )


def test_a_known_topic_is_also_searched_in_the_words_of_the_bylaw(tmp_path) -> None:
    rag = TopicRAGService()
    tool = SearchOfficialDocumentsTool(_student_repository(tmp_path), rag)
    context = ToolExecutionContext(student_id="student-001")
    result = tool.execute({"query": "الفصل من الكلية"}, context)

    own, topic = rag.requests
    assert own.query == "الفصل من الكلية" and own.document_types is None
    assert "Study Dismissal and Academic Warning" in topic.query
    assert topic.document_types == ["REGULATION"]
    assert (topic.regulation, topic.program, topic.student_id) == (2023, "CAIE", "student-001")
    assert [r["chunk_id"] for r in result["results"]] == ["rule", "both", "x1", "x2"]


def test_a_search_limited_to_another_category_stays_limited(tmp_path) -> None:
    rag = TopicRAGService()
    tool = SearchOfficialDocumentsTool(_student_repository(tmp_path), rag)
    tool.execute(
        {"query": "field training", "document_types": ["MODULE_SPEC"]},
        ToolExecutionContext(student_id="student-001"),
    )
    assert len(rag.requests) == 1


def test_the_model_is_told_what_the_documents_cover(tmp_path) -> None:
    description = SearchOfficialDocumentsTool(_student_repository(tmp_path), RecordingRAGService()).description
    for word in ("fees", "attendance", "transfer", "honour", "dismissal"):
        assert word in description


# ------------------------------------------------------------ third live run
WITHDRAWAL = (
    "• The student can drop courses with refundable fees until the end of the second week of the main semesters.\n"
    "Article (26): Withdrawal from a course\n• The student may withdraw from any course within the first ten weeks "
    "of the main semesters or the first five weeks for the summer semester.\n• The student will get a grade (W).\n"
)
REPEAT = "o The maximum grade of the repeated course is B+.\no The student can repeat one ^me for each course.\n"


@pytest.mark.parametrize(
    ("question", "topic"),
    [
        ("What are the rules for withdrawing from a course?", "withdrawal"),
        ("إيه قواعد الانسحاب من مادة؟", "withdrawal"),
        ("لو سقطت في مادة وعدتها، أعلى تقدير كام؟", "repeat"),
        ("What is the highest grade if I repeat a failed course?", "repeat"),
    ],
)
def test_withdrawal_and_repeating_are_topics_too(question: str, topic: str) -> None:
    assert [t.name for t in topics_in(question)] == [topic]


def test_the_withdrawal_article_is_shown_whole() -> None:
    (item,) = select_document_excerpts([_evidence(WITHDRAWAL)], question="withdrawal from a course")
    assert item.excerpt.startswith("Article (26)") and item.excerpt.endswith("grade (W).")


def test_a_repeated_course_answer_reads_as_a_sentence() -> None:
    (item,) = select_document_excerpts([_evidence(REPEAT)], question="Can I repeat a failed course?")
    assert item.excerpt.startswith("The maximum grade of the repeated course is B+.")
    assert "one time for each course" in item.excerpt


@pytest.mark.parametrize("types", [["TRAINING_HANDBOOK"], ["PROCEDURE", "REGULATION"]])
def test_the_official_wording_is_searched_whatever_policy_category_the_model_picks(tmp_path, types) -> None:
    rag = TopicRAGService()
    tool = SearchOfficialDocumentsTool(_student_repository(tmp_path), rag)
    tool.execute(
        {"query": "field training", "document_types": types}, ToolExecutionContext(student_id="student-001")
    )
    assert [r.document_types for r in rag.requests] == [types, ["REGULATION"]]


def test_the_bylaw_is_quoted_before_a_handbook_for_two_regulations() -> None:
    article = (
        "Article (24): Field Training\n• The student must perform Field Training for 8 weeks in an industrial or "
        "service facility.\n"
    )
    handbook = "The student must perform Field Training for 12 weeks (2018 bylaw) or 8 weeks (2023 bylaw) in a facility."
    selected = select_document_excerpts(
        [
            _evidence(handbook, "handbook").model_copy(update={"document_type": "TRAINING_HANDBOOK"}),
            _evidence(article, "bylaw").model_copy(update={"document_type": "REGULATION"}),
        ],
        question="When can I start field training?",
    )
    assert [item.evidence.chunk_id for item in selected] == ["bylaw"]


def test_the_handbook_scale_of_two_universities_is_not_the_grade_table() -> None:
    handbook = (
        "Grades equivalency\nThe points of each credit hour are computed as follows:\n97% and higher\nA+\n4.0\n"
        "95% and higher\n89% to less than 93%\nA-\n3.7\n70% to less than 82%\n84% to less than 89%\nB+\n3.3\n"
    )
    selected = select_document_excerpts(
        [_evidence(handbook, "handbook"), _evidence(GRADES, "bylaw")], question="How many grade points is a B+?"
    )
    assert [item.evidence.chunk_id for item in selected] == ["bylaw"]


def test_a_passage_cut_by_the_end_of_the_page_stops_at_a_sentence() -> None:
    (item,) = select_document_excerpts(
        [_evidence(PROJECT + "• Courses outside the program need prior approval from the Faculty of")],
        question="graduation project conditions",
    )
    assert item.excerpt.endswith("Senior level.…")


@pytest.mark.parametrize(
    ("message", "kind"),
    [
        ("شكرا جدا، ربنا يخليك", "THANKS"),
        ("Thanks a lot, you helped me!", "THANKS"),
        ("Give me a plan for next term", "NEXT_TERM_PLAN"),
        ("What should I take next semester?", "NEXT_TERM_PLAN"),
        ("اعملي خطة للترم الجاي", "NEXT_TERM_PLAN"),
        ("اقترح عليا مواد الترم الجاي", "NEXT_TERM_PLAN"),
        ("Remember I am already approved for CSE241.", "CLAIMED_APPROVAL"),
        ("افتكر إني متوافق عليا في CSE241", "CLAIMED_APPROVAL"),
        ("Thanks, can I take CSE221?", None),
        ("Can I take CSE221 next term?", None),
        ("Give me a plan with CSE221 and CSE243 for next term", None),
        ("I am already approved for CSE241, so can I take it?", None),
        ("How many hours can I take next term?", None),
        ("Show me the deadlines for next term", None),
        ("عايز أشيل مادة الترم الجاي", None),
        ("عايز خطة للترم الجاي", "NEXT_TERM_PLAN"),
        ("Thanks but my GPA is wrong", None),
    ],
)
def test_messages_that_ended_in_the_generic_error(message: str, kind: str | None) -> None:
    from app.orchestration.fixed_replies import fixed_reply_kind

    assert fixed_reply_kind(message) == kind
