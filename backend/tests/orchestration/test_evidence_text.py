"""RAG evidence display cleanup (REV-07/REV-08): deterministic, evidence-only."""

from __future__ import annotations

import re

import pytest

from app.orchestration.evidence_text import clean_evidence_excerpt, document_label
from app.orchestration.facts import (
    AdvisorAcademicFacts,
    AdvisorOfficialDocumentEvidence,
    AdvisorOfficialDocumentFacts,
)
from app.orchestration.verdicts import render_advisor_response


def test_ligatures_and_ocr_artifacts_are_fixed() -> None:
    assert clean_evidence_excerpt(
        "Educa5on & Student Aﬀairs handle the registration of every student each term."
    ).startswith("Education & Student Affairs handle")
    assert "stipulated" in clean_evidence_excerpt(
        "Credit hours are s^pulated in the bylaw for every engineering student in the faculty."
    )


def test_table_rows_are_removed_but_codes_and_years_survive() -> None:
    text = (
        "Course CSE341 is offered under the 2023 bylaw to all eligible students here.\n"
        "0 0 0 0 0\n3 5 125 2 2 0 4\n"
    )
    cleaned = clean_evidence_excerpt(text)
    assert cleaned is not None
    assert "CSE341" in cleaned and "2023" in cleaned
    assert "0 0 0" not in cleaned and "125" not in cleaned


def test_long_text_is_cut_at_a_sentence_end() -> None:
    sentence = "The student must complete the required credit hours before graduation."
    cleaned = clean_evidence_excerpt((sentence + " ") * 12, max_chars=200)
    assert cleaned is not None and cleaned.endswith(".…") and len(cleaned) <= 201


def test_long_text_without_sentence_end_is_cut_at_a_word() -> None:
    cleaned = clean_evidence_excerpt("word " * 200, max_chars=100)
    assert cleaned is not None and cleaned.endswith("word…")


def test_pure_table_text_and_tiny_text_return_none() -> None:
    table = "Code\nCourse Title\nWeight\n3\n5\n125\n2\n2\n0\n4\n3\n5\n125\n2\n1\n0\n3\n0\n0\n0\n0\n0\n0\n0"
    assert clean_evidence_excerpt(table) is None
    assert clean_evidence_excerpt("0 0 0 0 0") is None
    assert clean_evidence_excerpt("Too short.") is None


# --------------------------------------------------------------- rendering
PROSE = "Registration of courses for each semester is handled by Educa5on & Student Aﬀairs under the bylaw."
TABLE = "0\n0\n0 0 0 0 0\nCode\nCourse Title\n3\n5\n125\n2\n2\n0\n4\n3\n5\n125\n2\n1\n0\n3"
DISTINCT_PROSE = [
    PROSE,
    "A student who fails a course must repeat it in the next regular semester unless excused by the council.",
    "The graduation project requires passing at least seventy percent of the total credit hours of the program.",
    "Field training must be completed according to the rules stipulated in these bylaws before graduation.",
    "Courses taken at another university need prior approval from the faculty council before transfer.",
]
QUESTIONS = {
    "en": "What do the official regulations say about registering courses?",
    "ar": "هل أستطيع تسجيل CSE221؟ اشرح نتيجة التخطيط مع الحفاظ على أي عدم يقين.",
    "eg": "قولي إيه اللي في اللايحة الرسمية عن تسجيل المواد؟",
}


def _facts(texts: list[str]) -> AdvisorAcademicFacts:
    results = [
        AdvisorOfficialDocumentEvidence(
            source_id="SRC-BYLAW_2023_PDF", text=text, page_start=10 + i,
            chunk_id=f"c{i}", file_name="Bylaw 2023.pdf",
        )
        for i, text in enumerate(texts)
    ]
    return AdvisorAcademicFacts(
        official_documents=[
            AdvisorOfficialDocumentFacts(
                call_id="rag-1", results=results, evidence_available=True,
                coverage_status="AVAILABLE",
            )
        ]
    )


@pytest.mark.parametrize("lang", QUESTIONS)
def test_five_results_show_at_most_three_clean_bullets(lang: str) -> None:
    rendered = render_advisor_response(
        _facts([TABLE, *DISTINCT_PROSE]),
        question=QUESTIONS[lang],
    )
    bullets = [line for line in rendered.text.splitlines() if "•" in line]
    assert len(bullets) == 3
    for artifact in ("Educa5on", "Aﬀairs", "0 0 0", "Course Title"):
        assert artifact not in rendered.text
    assert all("Bylaw 2023" in b and "SRC-BYLAW" not in b for b in bullets)
    # citations cover exactly the shown excerpts (pages 11, 12, 13), not the table chunk
    assert sorted(c.page for c in rendered.verdicts[0].citations) == [11, 12, 13]
    assert "Education & Student Affairs" in rendered.text


def test_lead_line_is_localized_and_evidence_only() -> None:
    en = render_advisor_response(_facts([PROSE]), question=QUESTIONS["en"]).text
    assert "Here is what the official documents say (quoted from the source). This is evidence only" in en
    assert "• Bylaw 2023, page 10: “" in en
    ar = render_advisor_response(_facts([PROSE]), question=QUESTIONS["ar"]).text
    assert "هذا ما تذكره الوثائق الرسمية (مقتبس بالإنجليزية من المصدر)" in ar
    assert "• Bylaw 2023، صفحة 10: “" in ar
    eg = render_advisor_response(_facts([PROSE]), question=QUESTIONS["eg"]).text
    assert "ده اللي مكتوب في الوثائق الرسمية (منقول بالإنجليزي من المصدر)" in eg


@pytest.mark.parametrize("lang", QUESTIONS)
def test_all_unreadable_results_list_citations_and_never_claim_no_evidence(lang: str) -> None:
    rendered = render_advisor_response(_facts([TABLE, TABLE]), question=QUESTIONS[lang])
    text = rendered.text
    assert "Bylaw 2023" in text and "10" in text and "11" in text
    assert "0 0 0" not in text and "Course Title" not in text
    assert not re.search(r"No official-document evidence|لم تُرجع|مفيش دليل", text)
    assert rendered.verdicts[0].uncertainty == ["EVIDENCE_NOT_DISPLAYABLE"]
    assert sorted(c.page for c in rendered.verdicts[0].citations) == [10, 11]


# ------------------------------------------------------- labels and running headers
@pytest.mark.parametrize(
    ("file_name", "label"),
    [
        ("Training_Handbook_.pdf", "Training Handbook"),
        ("IMS Training Tutorial_Students_.pdf", "IMS Training Tutorial Students"),
        ("Bylaw 2023.pdf", "Bylaw 2023"),
        ("Registration__Rules.docx", "Registration Rules"),
    ],
)
def test_document_label_is_clean(file_name: str, label: str) -> None:
    assert document_label(file_name, "SRC-X") == label


def test_document_label_falls_back_to_source_id() -> None:
    assert document_label(None, "SRC-X") == "SRC-X"
    assert document_label("___.pdf", "SRC-X") == "SRC-X"


ARABIC_HEADER = "جامعة عي ن شمس–\nكلية الهندسة\nالئحة الدراسة لمرحلة البكالوريوس\nPage 61 of 828\n"
CLAUSE = "A student who fails a course must repeat it in the next regular semester unless excused by the council."


def test_arabic_bylaw_running_header_is_stripped() -> None:
    cleaned = clean_evidence_excerpt(ARABIC_HEADER + CLAUSE)
    assert cleaned == CLAUSE
    assert not re.search(r"[\u0600-\u06ff]", cleaned) and "Page 61" not in cleaned


def test_education_student_affairs_sector_header_is_stripped() -> None:
    cleaned = clean_evidence_excerpt(
        "Educa5on & Student Aﬀairs Sector 13 " + CLAUSE + " EDUCATION & STUDENT AFFAIRS SECTOR 14"
    )
    assert cleaned == CLAUSE


@pytest.mark.parametrize("lang", QUESTIONS)
def test_bullet_label_has_no_trailing_underscores(lang: str) -> None:
    facts = _facts([PROSE]).model_copy(deep=True)
    facts.official_documents[0].results[0].file_name = "Training_Handbook_.pdf"
    text = render_advisor_response(facts, question=QUESTIONS[lang]).text
    assert "• Training Handbook" in text and "Handbook_" not in text


def test_lost_ft_ligature_is_fixed_only_for_known_words() -> None:
    text = (
        "Aber the add/drop period, a student may withdraw from a course aber "
        "paying the fee. The abernoon section uses lab sobware. Herbert stays."
    )
    cleaned = clean_evidence_excerpt(text)
    assert "After the add/drop period" in cleaned
    assert "from a course after paying" in cleaned
    assert "afternoon section uses lab software" in cleaned
    assert "Herbert" in cleaned


def test_flattened_bullet_noise_is_removed() -> None:
    cleaned = clean_evidence_excerpt(
        "Up to 14 Credit Hours or 5 courses for a student with a Cumulative GPA < 2.0 :) • o o • o"
    )
    assert cleaned.endswith("GPA < 2.0")
    kept = clean_evidence_excerpt("Rule 5 – the limit applies to every student in the first item o list.")
    assert "–" in kept and " o " in kept
