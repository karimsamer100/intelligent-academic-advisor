"""Explicit application composition for the grounded advisor."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.planning.audit.service import DegreeAuditService
from app.planning.domain.version import DatasetVersion
from app.planning.eligibility.service import EligibilityService
from app.planning.engine import PlanningEngine
from app.planning.policy import ExecutionMode, ExecutionPolicy
from app.planning.repositories.adapters.academic_data_adapter import (
    JsonAcademicDataAdapter,
)
from app.planning.repositories.adapters.academic_data_types import (
    AcademicDataConfig,
    AcademicDataSourceMode,
)
from app.planning.repositories.adapters.semester_load_policy_adapter import (
    AcademicLoadRuleSource,
    SemesterLoadPolicyAdapter,
)
from app.planning.repositories.adapters.student_json_repository import (
    JsonStudentRepository,
)
from app.planning.repositories.student_repository import StudentRepository
from app.sis_import.repository import ImportedRecordStudentRepository
from app.sis_import.store import (
    ImportedRecordStore,
    InMemoryImportedRecordStore,
    SqlImportedRecordStore,
)
from app.planning.rules.evaluator import RuleEvaluator
from app.planning.semester.service import SemesterValidator
from app.services.llm_service import LLMService
from app.services.planning_service import PlanningService
from app.services.rag_service import RAGService
from app.llm.context_budget import ContextBudgetDecision, ContextBudgetPolicy
from app.tools.degree_audit import AcademicAuditDataSource
from app.sis_import.service import AcademicDataCatalog
from app.tools.errors import ToolCompositionError
from app.tools.factory import build_academic_tool_registry
from app.tools.registry import ToolRegistry

from app.orchestration.course_names import build_course_hint_provider
from app.orchestration.direct_answers import StandingLookup, build_direct_answer_provider
from app.orchestration.composer import ResponseCompositionPolicy
from app.orchestration.doc_summary import RagSummaryPolicy
from app.orchestration.orchestrator import (
    AdvisorOrchestrationLimits,
    AdvisorOrchestrator,
)


@dataclass(frozen=True, slots=True)
class AdvisorStaticDependencies:
    """Application-owned dependencies that are safe to reuse across requests."""

    planning_service: PlanningService
    student_repository: StudentRepository
    academic_data: JsonAcademicDataAdapter
    imported_record_store: ImportedRecordStore | None = None


@dataclass(frozen=True, slots=True)
class AdvisorApplication:
    """One explicitly composed advisor boundary for a request."""

    llm_service: LLMService
    planning_service: PlanningService
    rag_service: RAGService
    student_repository: StudentRepository
    academic_data: AcademicAuditDataSource
    tool_registry: ToolRegistry
    orchestrator: AdvisorOrchestrator


def build_advisor_static_dependencies(
    settings: Settings,
) -> AdvisorStaticDependencies:
    """Build the reusable Planning and academic-data dependencies once.

    The adapter is deliberately loaded in normalized development mode.  A
    missing dataset version receives an explicit development-only identity;
    this preserves the adapter's incomplete/unapproved semantics and never
    upgrades the data to an authoritative source.
    """

    if not isinstance(settings, Settings):
        raise TypeError("settings must be a Settings instance")
    academic_data_path = settings.resolved_academic_data_path

    try:
        load_result = JsonAcademicDataAdapter.load(
            AcademicDataConfig(
                package_root=academic_data_path,
                source_mode=AcademicDataSourceMode.NORMALIZED_DEVELOPMENT,
                requested_execution_mode=ExecutionMode.DEVELOPMENT,
            )
        )
    except (OSError, TypeError, ValueError) as exc:
        raise ToolCompositionError(
            f"failed to load normalized development dataset at "
            f"{academic_data_path}: {exc}"
        ) from None

    academic_data = load_result.value
    if academic_data is None:
        diagnostics = "; ".join(
            f"{diagnostic.code.value}: {diagnostic.detail}"
            for diagnostic in load_result.diagnostics
            if diagnostic.detail
        )
        detail = (
            f"normalized development dataset unavailable at {academic_data_path}"
        )
        if diagnostics:
            detail = f"{detail}; {diagnostics}"
        raise ToolCompositionError(detail)

    dataset_version = load_result.dataset_version or DatasetVersion(
        "academic-data-normalized-development",
        source="normalized",
    )
    policy = ExecutionPolicy.development()
    eligibility_service = EligibilityService(RuleEvaluator(policy, dataset_version))
    # Only the explicit-basket validator is wired; candidate generation,
    # single/multi-semester planning and what-if remain unconfigured.
    planning_engine = PlanningEngine(
        eligibility_service=eligibility_service,
        degree_audit_service=DegreeAuditService(policy, dataset_version),
        semester_validator=SemesterValidator(eligibility_service),
    )

    record_store = _build_record_store(settings)
    return AdvisorStaticDependencies(
        planning_service=PlanningService(planning_engine),
        # A confirmed SIS import wins; students without one use the JSON fixtures.
        student_repository=ImportedRecordStudentRepository(
            JsonStudentRepository(settings.student_data_path), record_store
        ),
        academic_data=academic_data,
        imported_record_store=record_store,
    )


def _build_record_store(settings: Settings) -> ImportedRecordStore:
    if settings.student_record_store_backend == "postgres":
        from app.db.session import get_session_factory

        return SqlImportedRecordStore(get_session_factory())
    return InMemoryImportedRecordStore()


def build_advisor_application(
    *,
    llm_service: LLMService,
    planning_service: PlanningService,
    rag_service: RAGService,
    student_repository: StudentRepository,
    academic_data: AcademicAuditDataSource,
    orchestration_limits: AdvisorOrchestrationLimits | None = None,
    context_budget_policy: ContextBudgetPolicy | None = None,
    context_observer: Callable[[ContextBudgetDecision], None] | None = None,
    composition_policy: ResponseCompositionPolicy | None = None,
    rag_summary_policy: RagSummaryPolicy | None = None,
    standing_lookup: StandingLookup | None = None,
    progress_lookup: Callable[[str], dict[str, Any]] | None = None,
) -> AdvisorApplication:
    """Compose the existing services into one grounded advisor boundary.

    ``rag_service`` is supplied by the request-scoped dependency graph.  The
    function therefore creates no retriever, database session, or RAG service;
    it only wires the already-owned objects into the frozen tool registry.
    """

    if not isinstance(llm_service, LLMService):
        raise TypeError("llm_service must be an LLMService")
    if not isinstance(planning_service, PlanningService):
        raise TypeError("planning_service must be a PlanningService")
    if not isinstance(rag_service, RAGService):
        raise TypeError("rag_service must be an RAGService")
    if not isinstance(student_repository, StudentRepository):
        raise ToolCompositionError()
    if not isinstance(academic_data, AcademicAuditDataSource):
        raise ToolCompositionError()

    load_policy = (
        SemesterLoadPolicyAdapter(academic_data)
        if isinstance(academic_data, AcademicLoadRuleSource)
        else None
    )
    tool_registry = build_academic_tool_registry(
        planning_service=planning_service,
        rag_service=rag_service,
        student_repository=student_repository,
        academic_data=academic_data,
        semester_load_policy=load_policy,
    )
    orchestrator = AdvisorOrchestrator(
        llm_service,
        tool_registry,
        limits=orchestration_limits,
        context_policy=context_budget_policy,
        context_observer=context_observer,
        composition_policy=composition_policy,
        rag_summary_policy=rag_summary_policy,
        course_hint_provider=build_course_hint_provider(
            student_repository=student_repository, academic_data=academic_data
        ),
        direct_answer_provider=(
            build_direct_answer_provider(
                student_repository=student_repository, load_policy=load_policy,
                standing_lookup=standing_lookup, academic_data=academic_data,
                training_weeks=AcademicDataCatalog(academic_data).required_training_weeks,
            )
            if load_policy is not None
            else None
        ),
        progress_lookup=progress_lookup,
    )
    return AdvisorApplication(
        llm_service=llm_service,
        planning_service=planning_service,
        rag_service=rag_service,
        student_repository=student_repository,
        academic_data=academic_data,
        tool_registry=tool_registry,
        orchestrator=orchestrator,
    )


__all__ = [
    "AdvisorApplication",
    "AdvisorStaticDependencies",
    "build_advisor_application",
    "build_advisor_static_dependencies",
]
