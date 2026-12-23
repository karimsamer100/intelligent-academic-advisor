"""Application entry point.

Run with:  uvicorn app.main:app
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.router import api_router
from app.api.routes import health
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.db.session import dispose_engine
from app.orchestration.composition import build_advisor_static_dependencies
from app.services.chat_service import ChatService

logger = logging.getLogger(__name__)


async def _warm_up_embeddings() -> None:
    """Best-effort model warm-up; a failure never prevents startup."""

    from app.rag.provider import warm_up_embedding_provider

    try:
        await asyncio.to_thread(warm_up_embedding_provider)
        logger.info("embedding model warmed up")
    except Exception:
        logger.warning("embedding warm-up failed; the model loads on first use", exc_info=True)


def log_academic_data(settings: Settings) -> None:
    """Say which dataset answers come from: an old one gives wrong answers quietly."""
    logger.info(
        "academic data", extra={"academic_data": str(settings.resolved_academic_data_path)}
    )
    if settings.uses_other_academic_data:
        logger.warning(
            "ACADEMIC_DATA_FOUNDATION_PATH points at %s, not at the data in this "
            "repository. Remove it unless that is what you want.",
            settings.resolved_academic_data_path,
        )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    llm_http_client = httpx.Client(timeout=settings.llm_timeout_seconds)
    app.state.llm_http_client = llm_http_client
    # No database connection is made here: /api/v1/ready reports DB state.
    try:
        # Planning and academic data do not depend on a request-scoped
        # resource, so compose them once for the application. Development
        # settings resolve to the tracked normalized dataset by default.
        app.state.advisor_static_dependencies = build_advisor_static_dependencies(
            settings
        )
        # Chat sessions: in-memory by default, PostgreSQL when configured.
        app.state.chat_service = ChatService.from_settings(
            settings,
            student_repository=app.state.advisor_static_dependencies.student_repository,
        )
        log_academic_data(settings)
        if settings.rag_warmup_on_startup:
            await _warm_up_embeddings()
        logger.info(
            "application starting",
            extra={
                "environment": settings.app_env,
                "database": settings.redacted_database_url,
                "log_level": settings.log_level,
            },
        )
        yield
    finally:
        try:
            dispose_engine()
        finally:
            llm_http_client.close()
        logger.info("application stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )

    # Middleware added last runs first: CORS wraps everything, including errors.
    app.add_middleware(RequestContextMiddleware)
    origins = settings.cors_origin_list
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials="*" not in origins,
        allow_methods=["*"],
        # Browsers do not cover Authorization with the "*" wildcard.
        allow_headers=["Authorization", "Content-Type", "Accept", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )

    register_exception_handlers(app)
    app.include_router(health.root_router)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    _settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=_settings.app_host,
        port=_settings.app_port,
        reload=_settings.app_env == "development",
    )
