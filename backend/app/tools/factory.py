"""Assembly boundary for the Checkpoint 1 academic tool set."""

from __future__ import annotations

from app.planning.repositories.student_repository import StudentRepository
from app.services.planning_service import PlanningService
from app.services.rag_service import RAGService
from app.tools.degree_audit import AcademicAuditDataSource, DegreeAuditTool
from app.tools.eligibility import CheckCourseEligibilityTool
from app.tools.course_information import GetCourseInformationTool
from app.tools.rag import SearchOfficialDocumentsTool
from app.tools.registry import ToolRegistry
from app.tools.semester_basket import CheckSemesterBasketTool, SemesterLoadPolicySource


def build_academic_tool_registry(
    *,
    planning_service: PlanningService,
    rag_service: RAGService,
    student_repository: StudentRepository,
    academic_data: AcademicAuditDataSource,
    semester_load_policy: SemesterLoadPolicySource | None = None,
) -> ToolRegistry:
    """Compose tools from already-created application dependencies.

    ``check_semester_basket`` is registered only when a load-policy source is
    supplied, so callers whose Planning engine has no semester validator keep
    the original four-tool set.
    """

    tools = [
        CheckCourseEligibilityTool(
            student_repository=student_repository,
            academic_data=academic_data,
            planning_service=planning_service,
        ),
        GetCourseInformationTool(
            student_repository=student_repository,
            academic_data=academic_data,
        ),
        DegreeAuditTool(
            student_repository=student_repository,
            academic_data=academic_data,
            planning_service=planning_service,
        ),
        SearchOfficialDocumentsTool(student_repository, rag_service),
    ]
    if semester_load_policy is not None:
        tools.append(
            CheckSemesterBasketTool(
                student_repository=student_repository,
                academic_data=academic_data,
                planning_service=planning_service,
                load_policy=semester_load_policy,
            )
        )
    return ToolRegistry(tools)


__all__ = ["build_academic_tool_registry"]
