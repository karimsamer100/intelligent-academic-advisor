"""Hours of the courses a student is taking now, from the course catalog."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from app.planning.domain.course import Course
from app.planning.domain.student import FactStatus, StudentState


def with_registered_hours(student: StudentState, courses: Iterable[Course]) -> StudentState:
    """Fill ``registered_credit_hours`` when the record does not state it.

    Courses the student already passed add nothing, and one course with unknown
    hours leaves the total unknown.
    """

    if student.registered_credit_hours is not None or not student.current_courses:
        return student
    hours = {course.identity: course.credit_hours for course in courses}
    counted = [
        hours.get(course)
        for course in student.current_courses
        if student.pass_status(course) is not FactStatus.KNOWN_TRUE
    ]
    if any(value is None for value in counted):
        return student
    return replace(student, registered_credit_hours=sum(counted))


__all__ = ["with_registered_hours"]
