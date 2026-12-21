"""FastAPI dependency wiring: route -> service -> retriever -> database."""

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.rate_limit import SignInLimiter
from app.db.session import get_db
from app.llm.context_budget import ContextBudgetPolicy
from app.llm.interface import LLMProvider
from app.llm.providers import build_llm_provider
from app.orchestration.composition import (
    AdvisorApplication,
    AdvisorStaticDependencies,
    build_advisor_application,
    build_advisor_static_dependencies,
)
from app.orchestration.composer import ResponseCompositionPolicy
from app.orchestration.doc_summary import RagSummaryPolicy
from app.orchestration.orchestrator import AdvisorOrchestrator
from app.orchestration.orchestrator import AdvisorOrchestrationLimits
from app.rag import provider as rag_provider
from app.rag.interface import Retriever
from app.repositories.health_repository import HealthRepository
from app.services.health_service import HealthService
from app.services.chat_service import (
    ChatIdentityUnavailableError,
    ChatOrchestration,
    ChatService,
    UsageRecordingProvider,
)
from app.services.auth_service import (
    AuthDisabledError,
    AuthenticationError,
    AuthService,
    DemoAccount,
    ForbiddenRoleError,
    load_demo_accounts,
)
from app.services.llm_service import LLMService
from app.repositories.review_case_store import (
    InMemoryReviewCaseStore,
    ReviewCaseStore,
    SqlReviewCaseStore,
)
from app.services.review_case_service import ReviewCaseService
from app.sis_import.errors import RecordStoreUnavailableError
from app.sis_import.service import AcademicDataCatalog, SisImportService
from app.services.student_plan_service import StudentPlanService
from app.services.student_summary_service import StudentSummaryService
from app.planning.repositories.adapters.semester_load_policy_adapter import (
    AcademicLoadRuleSource,
    SemesterLoadPolicyAdapter,
)
from app.tools.degree_audit import DegreeAuditTool
from app.tools.eligibility import CheckCourseEligibilityTool
from app.tools.semester_basket import CheckSemesterBasketTool
from app.services.rag_service import RAGService

DbSession = Annotated[Session, Depends(get_db)]


def get_health_service(db: DbSession) -> HealthService:
    return HealthService(HealthRepository(db))


def get_llm_provider(request: Request) -> LLMProvider:
    return build_llm_provider(
        get_settings(),
        client=request.app.state.llm_http_client,
    )


LLMProviderDependency = Annotated[LLMProvider, Depends(get_llm_provider)]


def get_llm_service(provider: LLMProviderDependency) -> LLMService:
    return LLMService(provider)


LLMServiceDependency = Annotated[LLMService, Depends(get_llm_service)]


def get_retriever(db: DbSession) -> Retriever:
    return rag_provider.get_retriever(db)


RetrieverDependency = Annotated[Retriever, Depends(get_retriever)]


def get_rag_service(retriever: RetrieverDependency) -> RAGService:
    return RAGService(retriever=retriever)


RAGServiceDependency = Annotated[RAGService, Depends(get_rag_service)]


def get_advisor_static_dependencies(request: Request) -> AdvisorStaticDependencies:
    """Return app-owned Planning/academic dependencies, building them once."""

    dependencies = getattr(request.app.state, "advisor_static_dependencies", None)
    if dependencies is None:
        dependencies = build_advisor_static_dependencies(get_settings())
        request.app.state.advisor_static_dependencies = dependencies
    return dependencies


AdvisorStaticDependenciesDependency = Annotated[
    AdvisorStaticDependencies,
    Depends(get_advisor_static_dependencies),
]


def get_advisor_application(
    llm_service: LLMServiceDependency,
    rag_service: RAGServiceDependency,
    static_dependencies: AdvisorStaticDependenciesDependency,
) -> AdvisorApplication:
    """Compose one request boundary around static and request-scoped services."""

    settings = get_settings()
    return build_advisor_application(
        llm_service=llm_service,
        planning_service=static_dependencies.planning_service,
        rag_service=rag_service,
        student_repository=static_dependencies.student_repository,
        academic_data=static_dependencies.academic_data,
        orchestration_limits=AdvisorOrchestrationLimits.from_settings(settings),
        context_budget_policy=ContextBudgetPolicy.from_settings(settings),
        composition_policy=ResponseCompositionPolicy.from_settings(settings),
        rag_summary_policy=RagSummaryPolicy.from_settings(settings),
    )


AdvisorApplicationDependency = Annotated[
    AdvisorApplication,
    Depends(get_advisor_application),
]


def get_advisor_orchestrator(
    application: AdvisorApplicationDependency,
) -> AdvisorOrchestrator:
    """Expose the composed orchestrator for a future chat route."""

    return application.orchestrator


AdvisorOrchestratorDependency = Annotated[
    AdvisorOrchestrator,
    Depends(get_advisor_orchestrator),
]


_DEV_IDENTITY_ENVIRONMENTS = frozenset({"development", "test"})


def get_auth_service(request: Request) -> AuthService:
    """Demo-mode auth service; ``AUTH_MODE=off`` has no auth endpoints."""

    settings = get_settings()
    if settings.auth_mode != "demo" or settings.auth_secret is None:
        raise AuthDisabledError()
    store = get_advisor_static_dependencies(request).imported_record_store
    return AuthService(
        accounts=load_demo_accounts(str(settings.demo_accounts_path)),
        secret=settings.auth_secret.get_secret_value(),
        has_confirmed_import=store.has_active if store is not None else None,
    )


AuthServiceDependency = Annotated[AuthService, Depends(get_auth_service)]


def get_sign_in_limiter(request: Request) -> SignInLimiter:
    """One failed-sign-in limiter per app (in-process)."""

    limiter = getattr(request.app.state, "sign_in_limiter", None)
    if limiter is None:
        settings = get_settings()
        limiter = SignInLimiter(
            max_failures=settings.sign_in_max_failures,
            window_seconds=settings.sign_in_window_seconds,
            address_max_failures=settings.sign_in_max_failures_per_address,
        )
        request.app.state.sign_in_limiter = limiter
    return limiter


def _bearer_token(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthenticationError()
    return token.strip()


def get_current_account(request: Request, auth: AuthServiceDependency) -> DemoAccount:
    """Authenticated demo account from the Bearer token (never from the body)."""

    return auth.authenticate(_bearer_token(request))


def get_current_student_id(request: Request) -> str:
    """Backend-bound student identity.

    ``AUTH_MODE=off``: dev-only ``DEV_STUDENT_ID`` (fails closed outside
    development/test or when unset).  ``AUTH_MODE=demo``: the student bound to
    the Bearer token; advisor tokens are refused.  Never read from the request
    body or query.
    """

    settings = get_settings()
    if settings.auth_mode == "demo":
        account = get_current_account(request, get_auth_service(request))
        if account.role != "student" or account.student_id is None:
            raise ForbiddenRoleError()
        return account.student_id
    if (
        settings.app_env not in _DEV_IDENTITY_ENVIRONMENTS
        or settings.dev_student_id is None
    ):
        raise ChatIdentityUnavailableError()
    return settings.dev_student_id


def get_expected_university_id(request: Request) -> str | None:
    """Demo mode: the signed-in student's university code (from the token only).

    A pasted SIS profile must belong to that account.  ``AUTH_MODE=off`` has no
    account, so there is nothing to compare against.
    """

    if get_settings().auth_mode != "demo":
        return None
    account = get_current_account(request, get_auth_service(request))
    return account.account_id if account.role == "student" else None


def get_current_advisor(
    account: Annotated[DemoAccount, Depends(get_current_account)],
) -> DemoAccount:
    if account.role != "advisor":
        raise ForbiddenRoleError()
    return account


def require_document_search_access(request: Request) -> None:
    """Who may call the raw ``POST /rag/search`` endpoint.

    It takes caller-chosen scope (regulation, program, filters), so it is a staff
    tool: with ``AUTH_MODE=demo`` only a signed-in advisor may use it.  Students
    search the bylaws through chat, where the scope comes from their own record.
    With ``AUTH_MODE=off`` it stays open only in development/test.
    """

    settings = get_settings()
    if settings.auth_mode != "demo":
        if settings.app_env not in _DEV_IDENTITY_ENVIRONMENTS:
            raise AuthenticationError()
        return
    account = get_current_account(request, get_auth_service(request))
    if account.role != "advisor":
        raise ForbiddenRoleError()


CurrentAdvisorDependency = Annotated[DemoAccount, Depends(get_current_advisor)]
CurrentStudentIdDependency = Annotated[str, Depends(get_current_student_id)]


def get_student_summary_service(
    static_dependencies: AdvisorStaticDependenciesDependency,
) -> StudentSummaryService:
    return StudentSummaryService(
        student_repository=static_dependencies.student_repository,
        audit_tool=DegreeAuditTool(
            student_repository=static_dependencies.student_repository,
            academic_data=static_dependencies.academic_data,
            planning_service=static_dependencies.planning_service,
        ),
    )


def get_sis_import_service(
    static_dependencies: AdvisorStaticDependenciesDependency,
) -> SisImportService:
    store = static_dependencies.imported_record_store
    if store is None:
        raise RecordStoreUnavailableError()
    return SisImportService(
        catalog=AcademicDataCatalog(static_dependencies.academic_data), store=store
    )


SisImportServiceDependency = Annotated[SisImportService, Depends(get_sis_import_service)]


def get_student_plan_service(
    static_dependencies: AdvisorStaticDependenciesDependency,
) -> StudentPlanService:
    academic_data = static_dependencies.academic_data
    common = {
        "student_repository": static_dependencies.student_repository,
        "academic_data": academic_data,
        "planning_service": static_dependencies.planning_service,
    }
    return StudentPlanService(
        student_repository=static_dependencies.student_repository,
        academic_data=academic_data,
        eligibility_tool=CheckCourseEligibilityTool(**common),
        basket_tool=(
            CheckSemesterBasketTool(**common, load_policy=SemesterLoadPolicyAdapter(academic_data))
            if isinstance(academic_data, AcademicLoadRuleSource)
            else None
        ),
    )


StudentPlanServiceDependency = Annotated[StudentPlanService, Depends(get_student_plan_service)]
ExpectedUniversityIdDependency = Annotated[str | None, Depends(get_expected_university_id)]

StudentSummaryServiceDependency = Annotated[
    StudentSummaryService, Depends(get_student_summary_service)
]


def get_chat_service(request: Request) -> ChatService:
    """Return the app-owned chat service (sessions live on ``app.state``)."""

    service = getattr(request.app.state, "chat_service", None)
    if service is None:
        service = ChatService.from_settings(get_settings())
        request.app.state.chat_service = service
    return service


ChatServiceDependency = Annotated[ChatService, Depends(get_chat_service)]


def get_chat_orchestration(
    request: Request,
    rag_service: RAGServiceDependency,
    static_dependencies: AdvisorStaticDependenciesDependency,
) -> ChatOrchestration:
    """Compose the standard advisor with a usage-recording provider wrapper."""

    settings = get_settings()
    recorder = UsageRecordingProvider(get_llm_provider(request))
    application = build_advisor_application(
        llm_service=LLMService(recorder),
        planning_service=static_dependencies.planning_service,
        rag_service=rag_service,
        student_repository=static_dependencies.student_repository,
        academic_data=static_dependencies.academic_data,
        orchestration_limits=AdvisorOrchestrationLimits.from_settings(settings),
        context_budget_policy=ContextBudgetPolicy.from_settings(settings),
        composition_policy=ResponseCompositionPolicy.from_settings(settings),
        rag_summary_policy=RagSummaryPolicy.from_settings(settings),
    )
    return ChatOrchestration(orchestrator=application.orchestrator, usage=recorder.usage)


ChatOrchestrationDependency = Annotated[
    ChatOrchestration,
    Depends(get_chat_orchestration),
]


def get_review_case_store(request: Request) -> ReviewCaseStore:
    """App-owned case store (memory by default, PostgreSQL when configured)."""

    store = getattr(request.app.state, "review_case_store", None)
    if store is None:
        if get_settings().review_case_store_backend == "postgres":
            from app.db.session import get_session_factory

            store = SqlReviewCaseStore(get_session_factory())
        else:
            store = InMemoryReviewCaseStore()
        request.app.state.review_case_store = store
    return store


def get_review_case_service(
    request: Request,
    chat: ChatServiceDependency,
    static_dependencies: AdvisorStaticDependenciesDependency,
    summary_service: StudentSummaryServiceDependency,
) -> ReviewCaseService:
    settings = get_settings()
    try:
        accounts = list(load_demo_accounts(str(settings.demo_accounts_path)).values())
    except (OSError, ValueError, KeyError):
        accounts = []
    record_store = static_dependencies.imported_record_store
    sis = (
        SisImportService(
            catalog=AcademicDataCatalog(static_dependencies.academic_data), store=record_store
        )
        if record_store is not None
        else None
    )

    def profile(student_id: str) -> dict | None:
        try:
            return sis.profile(student_id) if sis is not None else None
        except Exception:  # noqa: BLE001 - no import / store down: snapshot fields stay null
            return None

    def summary(student_id: str) -> dict | None:
        try:
            return summary_service.summarize(student_id)
        except Exception:  # noqa: BLE001 - unknown student: snapshot fields stay null
            return None

    return ReviewCaseService(
        store=get_review_case_store(request),
        chat=chat,
        student_accounts={
            a.student_id: a for a in accounts if a.role == "student" and a.student_id
        },
        advisor_accounts=[a for a in accounts if a.role == "advisor"],
        profile_provider=profile,
        summary_provider=summary,
        require_assigned_advisor=settings.auth_mode == "demo",
    )


ReviewCaseServiceDependency = Annotated[ReviewCaseService, Depends(get_review_case_service)]
