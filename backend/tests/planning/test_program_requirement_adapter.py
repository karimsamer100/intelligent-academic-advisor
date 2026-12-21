from __future__ import annotations

from pathlib import Path

from app.planning.domain.course import Program, Regulation
from app.planning.domain.course import CourseIdentity
from app.planning.domain.electives import ElectivePoolType
from app.planning.domain.audit import DegreeAuditRequest, DegreeAuditStatus
from app.planning.domain.academic_state import (
    AcademicHistoryCoverage,
    RegistrationCoverage,
)
from app.planning.domain.student import StudentState
from app.planning.domain.version import DatasetVersion
from app.planning.audit.service import DegreeAuditService
from app.planning.domain.requirements import (
    ConcentrationRequirement,
    CourseCountFromPoolRequirement,
    EarnedCreditThresholdRequirement,
    ElectiveSlotRequirement,
    FieldTrainingRequirement,
    MinimumGPARequirement,
    TotalProgramCreditsRequirement,
    ZeroCreditCourseRequirement,
)
from app.planning.repositories.adapters.academic_data_adapter import (
    JsonAcademicDataAdapter,
)
from app.planning.repositories.adapters.academic_data_types import (
    AcademicDataConfig,
    AcademicDataSourceMode,
)
from app.planning.policy import ExecutionPolicy


def _adapter(academic_data_root: Path) -> JsonAcademicDataAdapter:
    result = JsonAcademicDataAdapter.load(
        AcademicDataConfig(
            package_root=academic_data_root,
            source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
        )
    )
    assert result.value is not None
    return result.value


def test_normalized_program_requirements_map_to_typed_definitions(
    academic_data_root: Path,
) -> None:
    requirements = _adapter(academic_data_root).list_requirements(
        regulation=Regulation.R23,
        program=Program("CAIE"),
    )
    by_id = {requirement.requirement_id: requirement for requirement in requirements}

    assert isinstance(by_id["REQ23-001"].definition, TotalProgramCreditsRequirement)
    assert by_id["REQ23-001"].definition.required_credit_hours == 144  # type: ignore[union-attr]
    assert isinstance(by_id["REQ23-002"].definition, MinimumGPARequirement)
    assert isinstance(by_id["REQ23-005"].definition, FieldTrainingRequirement)
    assert isinstance(by_id["REQ23-007"].definition, CourseCountFromPoolRequirement)
    assert isinstance(by_id["REQ23-010"].definition, ConcentrationRequirement)
    assert by_id["REQ23-008"].definition is None
    assert by_id["REQ23-009"].definition is None
    # 18 vs 21 CH resolved to 21 by the Final CAIE study plan (CF-2023-018).
    assert by_id["REQ23-008"].approval_status.value == "SOURCE_VERIFIED"
    assert by_id["REQ23-009"].approval_status.value == "SOURCE_VERIFIED"
    for slot in ("REQ23-011", "REQ23-012", "REQ23-013"):
        assert isinstance(by_id[slot].definition, ElectiveSlotRequirement)
    assert isinstance(by_id["REQ23-014"].definition, ZeroCreditCourseRequirement)
    assert by_id["REQ23-014"].definition.course == CourseIdentity.parse(  # type: ignore[union-attr]
        "R23:CAIE:ASUx11"
    )


def test_normalized_elective_pools_remain_scoped_and_lifecycle_aware(
    academic_data_root: Path,
) -> None:
    pools = _adapter(academic_data_root).list_elective_pools(
        regulation=Regulation.R23,
        program=Program("CAIE"),
    )
    technical = next(
        pool for pool in pools if pool.pool_id.value == "TECHNICAL_ELECTIVES"
    )

    assert technical.pool_type is ElectivePoolType.PROGRAM_TECHNICAL_ELECTIVES
    assert technical.required_course_count == 7
    assert technical.approval_status.value == "SOURCE_VERIFIED"
    assert all(
        course.regulation is Regulation.R23 and course.program == Program("CAIE")
        for course in technical.allowed_courses
    )
    concentration_names = {
        pool.pool_name
        for pool in pools
        if pool.pool_type is ElectivePoolType.CONCENTRATION
    }
    assert concentration_names == {
        "Multimedia and Computer Graphics",
        "Distributed and Mobile Computing",
        "Software Product Lines",
        "Data Science",
    }


def test_adapter_does_not_synthesize_absent_101_gate_and_loads_sourced_asux11(
    academic_data_root: Path,
) -> None:
    adapter = _adapter(academic_data_root)
    requirements = adapter.list_requirements(
        regulation=Regulation.R23,
        program=Program("CAIE"),
    )

    assert not any(
        isinstance(requirement.definition, EarnedCreditThresholdRequirement)
        and requirement.definition.minimum_earned_credit_hours == 101
        for requirement in requirements
    )
    # ASUx11 comes from Bylaw 2023 p.41 (Table 11), not from synthesis: 0 CH.
    asux11 = adapter.get_course(CourseIdentity.parse("R23:CAIE:ASUx11")).value
    assert asux11 is not None
    assert asux11.credit_hours == 0


def test_real_blocked_requirement_data_cannot_produce_authoritative_audit(
    academic_data_root: Path,
) -> None:
    adapter = _adapter(academic_data_root)
    requirement_set = adapter.get_requirement_set(
        regulation=Regulation.R23,
        program=Program("CAIE"),
    )
    result = DegreeAuditService(
        ExecutionPolicy.authoritative(),
        DatasetVersion("real-adapter-audit-test"),
    ).audit(
        DegreeAuditRequest(
            student=StudentState(
                student_id="real-adapter-student",
                regulation=Regulation.R23,
                program=Program("CAIE"),
                earned_credit_hours=144,
                gpa=4.0,
                history_coverage=AcademicHistoryCoverage.COMPLETE,
                registration_coverage=RegistrationCoverage.COMPLETE,
            ),
            requirement_set=requirement_set,
            pools=adapter.list_elective_pools(
                regulation=Regulation.R23,
                program=Program("CAIE"),
            ),
        )
    )

    assert requirement_set.status.value == "INCOMPLETE"
    assert result.status is not DegreeAuditStatus.ACADEMIC_REQUIREMENTS_SATISFIED
    assert result.metadata.authoritative is False
