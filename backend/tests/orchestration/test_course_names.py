from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import Settings
from app.llm.contracts import GenerationResponse, ToolCall
from app.orchestration.composition import (
    AdvisorStaticDependencies,
    build_advisor_application,
    build_advisor_static_dependencies,
)
from app.orchestration.contracts import AdvisorRequest
from app.orchestration.course_names import (
    build_course_hint_provider,
    course_hint,
    find_course_mentions,
)
from app.services.llm_service import LLMService
from app.services.rag_service import RAGService
from tests.orchestration.test_offline_end_to_end import EmptyRetriever, ScriptedProvider

_CATALOG = {
    "CSE392": "Graduation Project (1)",
    "CSE493": "Graduation Project (2)",
    "CSE494": "Graduation Project (3)",
    "CSE221": "Logic Design",
    "CSE231": "Data Structures and Algorithms",
}


@pytest.fixture(scope="module")
def static_dependencies() -> AdvisorStaticDependencies:
    root = Path(__file__).resolve().parents[3]
    settings = Settings(
        _env_file=None,
        academic_data_path=root / "data" / "academic",
        student_data_path=root / "data" / "students" / "students.json",
    )
    return build_advisor_static_dependencies(settings)


def test_arabic_graduation_project_maps_to_all_three_codes() -> None:
    codes = [c for c, _ in find_course_mentions("ينفع آخد مادة مشروع التخرج الترم الجاي؟", _CATALOG)]
    assert codes == ["CSE392", "CSE493", "CSE494"]


def test_english_name_maps_to_code() -> None:
    codes = [c for c, _ in find_course_mentions("Can I take logic design next term?", _CATALOG)]
    assert codes == ["CSE221"]


def test_no_hint_for_unrelated_question_or_explicit_code() -> None:
    assert course_hint("hello, how are you?", _CATALOG) is None
    assert course_hint("Can I take CSE221 logic design?", _CATALOG) is None


def test_hint_says_it_is_not_a_result() -> None:
    hint = course_hint("graduation project", _CATALOG)
    assert hint is not None
    assert "not an eligibility or policy result" in hint
    assert "CSE392 = Graduation Project (1)" in hint


def test_provider_uses_the_students_catalog(
    static_dependencies: AdvisorStaticDependencies,
) -> None:
    provide = build_course_hint_provider(
        student_repository=static_dependencies.student_repository,
        academic_data=static_dependencies.academic_data,
    )
    hint = provide("DEV-STUDENT-001", "ينفع آخد مشروع التخرج؟")
    assert hint is not None and "CSE392" in hint
    assert provide("NO-SUCH-STUDENT", "graduation project") is None


def _respond(static, provider, message: str):
    app = build_advisor_application(
        llm_service=LLMService(provider),
        planning_service=static.planning_service,
        rag_service=RAGService(EmptyRetriever()),
        student_repository=static.student_repository,
        academic_data=static.academic_data,
    )
    return app.orchestrator.respond(
        AdvisorRequest(user_message=message, student_id="DEV-STUDENT-001")
    )


def test_hint_reaches_the_model(static_dependencies: AdvisorStaticDependencies) -> None:
    provider = ScriptedProvider(
        [
            GenerationResponse(
                tool_calls=[
                    ToolCall(
                        call_id="e1",
                        name="check_course_eligibility",
                        arguments={"course_code": "CSE392"},
                    )
                ]
            ),
            GenerationResponse(content="Checked."),
        ]
    )
    _respond(static_dependencies, provider, "ينفع آخد مادة مشروع التخرج الترم الجاي؟")
    system = provider.requests[0].messages[0].content
    assert "CSE392 = " in system and "Graduation Project" in system
