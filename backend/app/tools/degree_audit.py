"""Read-only degree-audit tool adapter."""

from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict

from app.planning.audit.degree_groups import degree_groups, pool_specs, remaining_credits
from app.planning.domain.academic_state import AcademicHistoryCoverage
from app.planning.domain.audit import DegreeAuditRequest
from app.planning.domain.course import Program, Regulation
from app.planning.domain.electives import ElectivePool
from app.planning.domain.requirements import (
    ProgramRequirementSet,
    RequirementSetStatus,
    RequirementStage,
)
from app.planning.repositories.adapters.academic_data_source import (
    AcademicEligibilityDataSource,
)
from app.planning.repositories.student_repository import StudentRepository
from app.services.planning_service import PlanningService
from app.tools.context import ToolExecutionContext, resolve_student_state
from app.tools.errors import ToolDataUnavailableError
from app.tools.interface import AcademicTool
from app.tools.projections import project_degree_audit


class AcademicAuditDataSource(AcademicEligibilityDataSource, Protocol):
    """Typed slice of the existing academic adapter needed by degree audit."""

    def get_requirement_set(
        self,
        *,
        regulation: Regulation,
        program: Program,
        stage: RequirementStage | None = None,
    ) -> ProgramRequirementSet: ...

    def list_elective_pools(
        self,
        *,
        regulation: Regulation,
        program: Program,
    ) -> tuple[ElectivePool, ...]: ...


class DegreeAuditArguments(BaseModel):
    """The first audit tool has no LLM-controlled academic inputs."""

    model_config = ConfigDict(extra="forbid")


class DegreeAuditTool(AcademicTool[DegreeAuditArguments]):
    name = "degree_audit"
    description = "Audit the trusted student's modeled program requirements."
    arguments_model = DegreeAuditArguments

    def __init__(
        self,
        *,
        student_repository: StudentRepository,
        academic_data: AcademicAuditDataSource,
        planning_service: PlanningService,
    ) -> None:
        self._student_repository = student_repository
        self._academic_data = academic_data
        self._planning_service = planning_service

    def _execute(
        self,
        arguments: DegreeAuditArguments,
        trusted_context: ToolExecutionContext,
    ) -> dict[str, Any]:
        del arguments
        student = resolve_student_state(
            trusted_context,
            self._student_repository,
            self.name,
        )

        requirement_set = self._academic_data.get_requirement_set(
            regulation=student.regulation,
            program=student.program,
            stage=RequirementStage.PROGRAM_COMPLETION,
        )
        pools = self._academic_data.list_elective_pools(
            regulation=student.regulation,
            program=student.program,
        )

        if (
            not isinstance(requirement_set, ProgramRequirementSet)
            or requirement_set.status is RequirementSetStatus.UNAVAILABLE
        ):
            raise ToolDataUnavailableError(self.name)

        pools = tuple(pools)
        request = DegreeAuditRequest(
            student=student,
            requirement_set=requirement_set,
            stage=RequirementStage.PROGRAM_COMPLETION,
            pools=pools,
        )
        result = self._planning_service.audit(request)
        payload = project_degree_audit(result)
        self._count_only_useful_credits(payload, student, pools)
        return payload

    def _count_only_useful_credits(
        self, payload: dict[str, Any], student: Any, pools: tuple[ElectivePool, ...]
    ) -> None:
        """Raise ``credits.remaining`` when extra electives hide credits still needed.

        A student can hold 144 hours and still miss a required group; the plain
        total would then say 0 remaining while the progress page does not.
        """

        credits = payload.get("credits")
        if (
            not pools
            or not isinstance(credits, dict)
            or not isinstance(credits.get("remaining"), (int, float))
            or student.history_coverage is not AcademicHistoryCoverage.COMPLETE
            or student.passed_courses is None
        ):
            return
        catalog = {
            c.identity.course_code: float(c.credit_hours)
            for c in self._academic_data.list_courses(
                regulation=student.regulation, program=student.program
            )
            if c.identity.course_code != "-" and c.credit_hours is not None
        }
        groups = degree_groups(
            catalog=catalog,
            pools=pool_specs(pools),
            passed=(c.course_code for c in student.passed_courses),
        )
        if not any(group.surplus for group in groups):
            return
        left = remaining_credits(groups)
        if left is not None and left > credits["remaining"]:
            credits["remaining"] = int(left) if float(left).is_integer() else left


__all__ = [
    "AcademicAuditDataSource",
    "DegreeAuditArguments",
    "DegreeAuditTool",
]
