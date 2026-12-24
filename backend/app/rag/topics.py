"""Bylaw topics students ask about, in their words and in the words of the bylaw.

"Honours" is "Declaration of Honour" in the bylaw and "الفصل من الكلية" is "Study
Dismissal": the search missed those articles, and an excerpt cut from the start of a
passage stopped before the rule.  A topic adds a search in the official words and
marks where the answer starts.  It never states a rule itself.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.text import any_phrase, normalize


@dataclass(frozen=True, slots=True)
class BylawTopic:
    name: str
    asked: re.Pattern[str]
    # Search text in the wording of the document.
    official_wording: str
    # Where the answer is, inside a cleaned passage.
    answer: re.Pattern[str]
    unless: re.Pattern[str] | None = None


def _answer(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


_TOPICS = (
    BylawTopic(
        "honours",
        any_phrase(r"honou?rs?", r"(?:ال|لل|ل|ب)?(?:مرتبه|مرتبت) (?:ال)?شرف|(?:ال|بال|لل)شرف"),
        "Declaration of Honour: conditions for a student to achieve the declaration of honour",
        _answer(r"to achieve the declaration of honou?r"),
    ),
    BylawTopic(
        "dismissal",
        # "الفصل" alone is also a term.
        any_phrase(
            r"dismiss\w*|expel\w*|expulsion|kicked out",
            r"(?:ال|لل|ب|بال)?فصل من (?:ال)?(?:كليه|جامعه|دراسه)|(?:[اينتهح]|هي|هت|بي|بت|ها|بات|هات)*تفصل\w*",
            r"افصل|مفصول|(?:ال)?فصل (?:ال)?نهائي|(?:ا|ي|هي|بي|ه|ب)?ترفد\w*",
        ),
        "Study Dismissal and Academic Warning: the student will be dismissed from study if he obtains a GPA",
        _answer(r"Study Dismissal and Academic Warning|will be dismissed"),
    ),
    BylawTopic(
        "incomplete",
        any_phrase(
            r"(?:an|the) incomplete|incomplete (?:grades?|courses?|polic(?:y|ies)|exams?|marks?|rules?)",
            r"(?:ال)?انكمبليت|غير مكتمله?",
        ),
        "Incomplete course: temporary grade I when the final exam is missed with an accepted excuse",
        _answer(r"Incomplete course|considered Incomplete|get a grade \(I\)"),
    ),
    BylawTopic(
        "grade_points",
        any_phrase(
            r"grade points?|points? (?:for|of|is|does) (?:an? )?[abcdf]|grad(?:e|ing) (?:scale|system|table)",
            r"كام نقط\w*|(?:ال)?نقاط (?:ال)?(?:تقدير\w*|درجات)|(?:جدول|سلم) (?:ال)?(?:تقديرات|درجات|نقاط)",
        ),
        "Course marks, grades and equivalent points table",
        _answer(r"Course marks, grades and equivalent points"),
    ),
    BylawTopic(
        "project",
        any_phrase(r"(?:graduation|senior|capstone) projects?", r"(?:ال|ل|لل|ب)?مشروع (?:ال)?تخرج\w*"),
        "Degree Awarding Requirements: graduation project, percentage of the total credit hours to register for it",
        _answer(
            r"graduation project is an essential|\d+% of the total credit hours[^.]{0,60}graduation project"
        ),
    ),
    BylawTopic(
        "transfer",
        any_phrase(
            r"(?:transfer\w*|switch\w*|chang\w+|mov(?:e|ing))(?: \w+){0,4} (?:programs?|programmes?|majors?|departments?)",
            r"(?:ال|لل|[اينت]|هي|هت|ه)*(?:تحويل|حول)(?: \w+){0,3} "
            r"(?:ال|ل|لل|بال)?(?:برنامج|برامج|تخصص|تخصصات|قسم|اقسام|program|major)",
        ),
        "Enrolment to Programs: transfer between Specialized Majors and Inter-Disciplinary Programs, minimum GPA",
        _answer(r"Enrolment to Programs|enrolled in the [\w-]+ (?:Programs|Majors) can transfer to|can transfer to the"),
        unless=any_phrase(r"university|faculty|college", r"(?:ال|ل|لل)?(?:جامعه|كليه)"),
    ),
    BylawTopic(
        "withdrawal",
        any_phrase(r"withdraw\w*", r"(?:ال|لل|ل|ب)?[اإ]?نسحاب\w*|(?:[انيت]|ه|بي|هي)?نسحب\w*|اسحب"),
        "Withdrawal from a course: the student may withdraw from any course within the first weeks, grade W",
        _answer(r"Withdrawal from a course|may withdraw from any course"),
    ),
    BylawTopic(
        "repeat",
        any_phrase(
            r"repeat\w*|retak\w*|retook",
            r"(?:ال)?اعاده(?: \w+)?|(?:ا|ن|ي|ت|ه|بي|هي)?(?:عيد|عيدها|عدتها|عدته|عيده)|(?:ال)?تحسين",
        ),
        "Course Repeating: the maximum grade of the repeated course, repeating a course for improvement",
        _answer(r"Course Repeating|maximum grade of the repeated course"),
    ),
    BylawTopic(
        "attendance",
        any_phrase(r"attend(?:ance)?|absen\w*|miss(?:ed|ing)? (?:classes|lectures)", r"(?:ال|لل|ل)?(?:غياب|حضور)\w*|اغيب|غبت"),
        "Student Evaluation: the student must attend tutorial and laboratory hours, otherwise he is considered failed",
        _answer(r"must attend at least|attendance should not be less"),
    ),
    BylawTopic(
        "fees",
        any_phrase(r"fees?|tuition", r"(?:ال|لل|ل|ب)?(?:مصاريف|مصروفات|رسوم)\w*"),
        "Tuition Fees: tuition fees set per credit hour and paid every semester",
        _answer(r"Tuition Fees for|Tuition fees,? set per|tuition fees are paid"),
    ),
    BylawTopic(
        "training",
        any_phrase(r"(?:field |summer |industrial )?training", r"(?:ال|لل|ل|ب)?تدريب\w*"),
        "Field Training: the student must perform Field Training for weeks in an industrial or service facility",
        _answer(r"must perform Field Training for"),
    ),
)
MAX_TOPICS = 2


def topics_in(question: str | None) -> list[BylawTopic]:
    """The topics a question names, at most two, in the order they were written."""

    if not question:
        return []
    text = normalize(question)
    found = [
        (match.start(), topic)
        for topic in _TOPICS
        if (match := topic.asked.search(text)) and not (topic.unless and topic.unless.search(text))
    ]
    return [topic for _, topic in sorted(found, key=lambda item: item[0])][:MAX_TOPICS]


__all__ = ["BylawTopic", "topics_in"]
