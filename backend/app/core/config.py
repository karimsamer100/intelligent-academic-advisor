"""Single typed configuration layer.

Every setting is read here, once. The rest of the codebase must call
``get_settings()`` instead of touching ``os.getenv`` / ``os.environ``.
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

from app.llm.contracts import ThinkingPolicy
from app.llm.context_budget import ContextBudgetMode

# backend/app/core/config.py -> parents[3] is the repository root.
# Real environment variables always win over values in a .env file.
_REPO_ROOT = Path(__file__).resolve().parents[3]
_REPO_ROOT_ENV_FILE = _REPO_ROOT / ".env"
_DEFAULT_ACADEMIC_DATA_PATH = _REPO_ROOT / "data" / "academic"
_LEGACY_ACADEMIC_PATH_BASE = _REPO_ROOT / "backend"

# Its passwords are written in the documentation, so anyone can sign in with them.
_PUBLISHED_ACCOUNTS = _REPO_ROOT / "data" / "students" / "demo_accounts.json"

_VALID_LOG_LEVELS = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}


def _resolve_academic_path(value: Path, *, base: Path) -> Path:
    """Resolve one configured academic root independently of process CWD."""

    return (value if value.is_absolute() else base / value).resolve()


def _password_hashes(path: Path) -> set[str]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        people = [*raw.get("students", []), *raw.get("advisors", [])]
        return {str(person["password_hash"]) for person in people}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return set()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_REPO_ROOT_ENV_FILE, ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- application -------------------------------------------------------
    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_name: str = "Local Intelligent Academic Advisor"
    app_host: str = "0.0.0.0"
    app_port: int = Field(default=8000, ge=1, le=65535)
    api_v1_prefix: str = "/api/v1"

    # --- database ----------------------------------------------------------
    # DATABASE_URL wins when set. Otherwise the URL is built from POSTGRES_*.
    database_url: str | None = None
    postgres_db: str = "advisor"
    postgres_user: str = "advisor"
    postgres_password: SecretStr | None = None
    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)

    # --- RAG ---------------------------------------------------------------
    rag_top_k: int = Field(default=5, gt=0)
    rag_max_top_k: int = Field(default=20, gt=0)
    rag_min_score: float | None = None
    # Candidates fetched per document search; fewer are shown after the
    # relevance filters (garbled text, duplicates) have run.
    rag_candidate_top_k: int = Field(default=8, gt=0)
    # Load the embedding model and run one dummy embed at application startup,
    # so the first official-document question does not pay the load time.
    rag_warmup_on_startup: bool = True
    # ``ACADEMIC_DATA_PATH`` is the explicit Planning dataset root.  The
    # legacy foundation setting remains supported for external packages.
    academic_data_path: Path | None = None
    academic_data_foundation_path: Path | None = None
    student_data_path: Path = Path("../data/students/students.json")
    documents_path: Path = Path("./data/documents")
    embedding_model: str = "BAAI/bge-m3"
    embedding_device: str = "cpu"
    embedding_dimension: int = Field(default=1024, gt=0)
    embedding_batch_size: int = Field(default=16, gt=0)
    embedding_cache_dir: Path | None = None
    chunk_size: int = Field(default=1400, gt=0)
    chunk_overlap: int = Field(default=180, ge=0)
    chunk_min_chars: int = Field(default=80, gt=0)
    pipeline_version: str = "rag-v0.1.0"
    preserve_raw_extraction: bool = True
    raw_extract_dir: Path = Path("../data/rag_debug/extracted")

    # --- local LLM ---------------------------------------------------------
    llm_base_url: str = "http://localhost:11434"
    llm_model: str = "qwen3.5:9b-q4_K_M"
    llm_timeout_seconds: float = Field(default=60.0, gt=0)
    # 8K is the conservative development baseline documented by the local LLM
    # evaluation guidance; deployments can override it for their hardware.
    llm_num_ctx: int = Field(default=8192, gt=0)

    # --- LLM provider selection -------------------------------------------
    # ``ollama`` (default) uses the local LLM_* settings above.  ``gemini`` is
    # an optional cloud provider for fast tool-calling/orchestration testing
    # with synthetic test students only: the chat refuses any other student (see
    # ``is_synthetic_student`` in api/deps.py).  The key is only ever read from the
    # environment / local .env and is held as a SecretStr.
    llm_provider: Literal["ollama", "gemini"] = "ollama"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.5-flash"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_timeout_seconds: float = Field(default=60.0, gt=0)
    gemini_temperature: float = Field(default=0.0, ge=0, le=2)
    gemini_max_retries: int = Field(default=3, ge=0, le=6)
    # Hard cap on generations per provider instance (one advisor turn).
    gemini_max_calls_per_turn: int = Field(default=8, gt=0, le=32)

    # --- chat API (F1) ------------------------------------------------------
    # Dev-only backend-bound identity until authentication is decided.  It is
    # honoured only when APP_ENV is development or test; otherwise /chat fails
    # closed.  Never accepted from the request body.
    dev_student_id: str | None = None
    # In-memory store only: sessions vanish after this idle time (and on restart).
    chat_session_idle_seconds: float = Field(default=1800.0, gt=0)
    # PostgreSQL store: how long a conversation is kept after its last message.
    # Like a chat app, history stays and can be continued; the student can
    # delete a conversation at any time (DELETE /chat/sessions/{id}).
    chat_history_retention_days: float = Field(default=180.0, gt=0)
    chat_max_sessions: int = Field(default=1000, gt=0)
    chat_max_turns_per_session: int = Field(default=50, gt=0)
    # History window, identical for every LLM provider.
    chat_history_max_turns: int = Field(default=4, ge=0)
    chat_history_max_chars: int = Field(default=3000, ge=0)
    chat_message_max_chars: int = Field(default=2000, gt=0)
    # "memory" (default; lost on restart) or "postgres" (persistent).  With
    # "postgres" the store fails closed (503) if the database is unreachable;
    # it never falls back to memory.
    chat_session_store_backend: Literal["memory", "postgres"] = "memory"

    # --- SIS paste import (G2) ----------------------------------------------
    # Where confirmed imports live.  "memory" is lost on restart (and invisible
    # to the seed CLI); "postgres" needs migration 0004.  Never falls back.
    student_record_store_backend: Literal["memory", "postgres"] = "memory"

    # --- advisor review cases (G3) -------------------------------------------
    # "memory" is lost on restart; "postgres" needs migration 0005.  Never falls back.
    review_case_store_backend: Literal["memory", "postgres"] = "memory"

    # --- demo sign-in (G1) ---------------------------------------------------
    # "off" (default): today's behavior, the identity is DEV_STUDENT_ID.
    # "demo": identity comes from a signed Bearer token issued by /auth/sign-in
    # for the fake accounts in DEMO_ACCOUNTS_PATH.  AUTH_SECRET is then required.
    auth_mode: Literal["off", "demo"] = "off"
    auth_secret: SecretStr | None = None
    demo_accounts_path: Path = _PUBLISHED_ACCOUNTS
    # Failed sign-ins allowed per account and per client address inside the
    # window before /auth/sign-in answers 429.  In-process: one API worker.
    sign_in_max_failures: int = Field(default=5, gt=0)
    sign_in_max_failures_per_address: int = Field(default=50, gt=0)
    sign_in_window_seconds: float = Field(default=900.0, gt=0)

    # --- optional B8 advisor policy ---------------------------------------
    # The web client gives up after 60 seconds, so a turn must end before that:
    # otherwise the answer is saved after the student already saw an error.
    advisor_turn_timeout_seconds: float | None = Field(default=50.0, gt=0)
    # The other values are unset by default so current application behavior is
    # preserved until an owner-approved policy is explicitly configured.
    advisor_tool_selection_max_tokens: int | None = Field(default=None, gt=0)
    advisor_repair_max_tokens: int | None = Field(default=None, gt=0)
    advisor_final_max_tokens: int | None = Field(default=None, gt=0)
    advisor_tool_selection_thinking: ThinkingPolicy = ThinkingPolicy.MODEL_DEFAULT
    advisor_repair_thinking: ThinkingPolicy = ThinkingPolicy.MODEL_DEFAULT
    advisor_final_thinking: ThinkingPolicy = ThinkingPolicy.MODEL_DEFAULT

    # --- optional B9 context policy --------------------------------------
    # Context handling remains disabled unless an owner explicitly opts in.
    advisor_context_budget_mode: ContextBudgetMode = ContextBudgetMode.OFF
    advisor_context_reserved_output_tokens: int | None = Field(default=None, gt=0)
    advisor_context_max_evidence_chars: int | None = Field(default=None, gt=0)

    # --- F3 response composition (rollout flag) ---------------------------
    # "template" (default): deterministic text only.  "composed_shadow": run
    # structured composition, record it, still serve the template text.
    # "composed": serve the composed text when every fail-closed check passes.
    advisor_response_mode: Literal["template", "composed_shadow", "composed"] = (
        "template"
    )
    # Comma-separated allow-lists; only Planning tools / these registers compose.
    advisor_composed_tools: str = (
        "check_course_eligibility,get_course_information,degree_audit,"
        "check_semester_basket"
    )
    advisor_composed_languages: str = "ENGLISH,ARABIC,EGYPTIAN_ARABIC"
    # Constrained, validated summary of official-document evidence in the
    # student's language.  "off": legacy flow; "shadow": compute and report the
    # summary but serve the excerpts; "on" (default): serve the validated summary.
    advisor_rag_summary: Literal["off", "shadow", "on"] = "on"

    # --- logging / http ----------------------------------------------------
    log_level: str = "INFO"
    # Comma-separated list (or a JSON list) of allowed origins.
    # CORS_ALLOWED_ORIGINS is the setting to use; the older CORS_ORIGINS name
    # is still honoured (and wins) when it is explicitly set.
    cors_allowed_origins: str = (
        "http://localhost:3000,http://localhost:5173,"
        "http://127.0.0.1:3000,http://127.0.0.1:5173"
    )
    cors_origins: str | None = None

    # --- validators --------------------------------------------------------
    @field_validator("database_url", mode="before")
    @classmethod
    def _blank_database_url_is_none(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("rag_min_score", mode="before")
    @classmethod
    def _blank_rag_min_score_is_none(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return value

    @field_validator("dev_student_id", mode="before")
    @classmethod
    def _blank_dev_student_id_is_none(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def _blank_gemini_api_key_is_none(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator("auth_mode", mode="before")
    @classmethod
    def _normalize_auth_mode(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower() or "off"
        return value

    @field_validator("auth_secret", mode="before")
    @classmethod
    def _blank_auth_secret_is_none(cls, value: Any) -> Any:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _require_auth_secret_in_demo(self) -> "Settings":
        if self.auth_mode == "demo":
            if self.auth_secret is None or len(self.auth_secret.get_secret_value()) < 32:
                raise ValueError(
                    "AUTH_MODE=demo requires AUTH_SECRET of at least 32 characters "
                    "(set it in the local .env, never commit it)."
                )
        return self

    @model_validator(mode="after")
    def _refuse_demo_setup_in_production(self) -> "Settings":
        """Production must not lose data on restart or accept published passwords."""

        if not self.is_production:
            return self
        in_memory = [
            name.upper()
            for name in (
                "chat_session_store_backend",
                "student_record_store_backend",
                "review_case_store_backend",
            )
            if getattr(self, name) != "postgres"
        ]
        if in_memory:
            raise ValueError(
                f"APP_ENV=production needs {', '.join(in_memory)}=postgres: "
                "the memory store loses everything on restart."
            )
        if self.auth_mode == "demo":
            hashes = _password_hashes(self.demo_accounts_path)
            if not hashes:
                raise ValueError("DEMO_ACCOUNTS_PATH has no readable accounts.")
            if hashes & _password_hashes(_PUBLISHED_ACCOUNTS):
                raise ValueError(
                    "APP_ENV=production cannot use the demo accounts published in the "
                    "repository. Point DEMO_ACCOUNTS_PATH to your own accounts file."
                )
        return self

    @field_validator("llm_provider", mode="before")
    @classmethod
    def _normalize_llm_provider(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower() or "ollama"
        return value

    @model_validator(mode="after")
    def _require_gemini_key_when_selected(self) -> "Settings":
        if self.llm_provider == "gemini" and self.gemini_api_key is None:
            raise ValueError(
                "LLM_PROVIDER=gemini but GEMINI_API_KEY is empty. Put your key "
                "in the local .env (never commit it) or set LLM_PROVIDER=ollama."
            )
        return self

    @field_validator("api_v1_prefix")
    @classmethod
    def _validate_prefix(cls, value: str) -> str:
        value = value.strip()
        if not value.startswith("/") or (len(value) > 1 and value.endswith("/")):
            raise ValueError("API_V1_PREFIX must start with '/' and must not end with '/'")
        return value

    @field_validator("advisor_response_mode", mode="before")
    @classmethod
    def _normalize_response_mode(cls, value: Any) -> Any:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("advisor_composed_tools")
    @classmethod
    def _validate_composed_tools(cls, value: str) -> str:
        allowed = {
            "check_course_eligibility",
            "get_course_information",
            "degree_audit",
            "check_semester_basket",
        }
        names = [part.strip() for part in value.split(",") if part.strip()]
        unknown = sorted(set(names) - allowed)
        if unknown:
            raise ValueError(
                f"ADVISOR_COMPOSED_TOOLS may only name Planning tools {sorted(allowed)}; got {unknown}"
            )
        return ",".join(names)

    @field_validator("advisor_composed_languages")
    @classmethod
    def _validate_composed_languages(cls, value: str) -> str:
        allowed = {"ENGLISH", "ARABIC", "EGYPTIAN_ARABIC"}
        names = [part.strip().upper() for part in value.split(",") if part.strip()]
        unknown = sorted(set(names) - allowed)
        if unknown:
            raise ValueError(
                f"ADVISOR_COMPOSED_LANGUAGES may only name {sorted(allowed)}; got {unknown}"
            )
        return ",".join(names)

    @property
    def composed_tool_names(self) -> frozenset[str]:
        return frozenset(p for p in self.advisor_composed_tools.split(",") if p)

    @property
    def composed_language_names(self) -> frozenset[str]:
        return frozenset(p for p in self.advisor_composed_languages.split(",") if p)

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        level = value.strip().upper()
        if level not in _VALID_LOG_LEVELS:
            raise ValueError(f"LOG_LEVEL must be one of {sorted(_VALID_LOG_LEVELS)}")
        return level

    @model_validator(mode="after")
    def _validate_rag_ranges(self) -> "Settings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        if self.rag_top_k > self.rag_max_top_k:
            raise ValueError("RAG_TOP_K must be <= RAG_MAX_TOP_K")
        if self.rag_candidate_top_k > self.rag_max_top_k:
            raise ValueError("RAG_CANDIDATE_TOP_K must be <= RAG_MAX_TOP_K")
        return self

    @model_validator(mode="after")
    def _validate_academic_data_paths(self) -> "Settings":
        if (
            self.academic_data_path is not None
            and self.academic_data_foundation_path is not None
            and _resolve_academic_path(
                self.academic_data_path,
                base=_REPO_ROOT,
            )
            != _resolve_academic_path(
                self.academic_data_foundation_path,
                base=_LEGACY_ACADEMIC_PATH_BASE,
            )
        ):
            raise ValueError(
                "ACADEMIC_DATA_PATH and ACADEMIC_DATA_FOUNDATION_PATH conflict; "
                "configure only one academic Planning dataset root"
            )
        return self

    # --- derived values ----------------------------------------------------
    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def resolved_academic_data_path(self) -> Path:
        """Return the absolute Planning dataset root selected for this run.

        New relative paths are repository-root relative.  The legacy setting
        keeps its historical backend-working-directory convention so existing
        external foundation configurations remain usable during migration.
        """

        if self.academic_data_path is not None:
            return _resolve_academic_path(self.academic_data_path, base=_REPO_ROOT)
        if self.academic_data_foundation_path is not None:
            return _resolve_academic_path(
                self.academic_data_foundation_path,
                base=_LEGACY_ACADEMIC_PATH_BASE,
            )
        return _DEFAULT_ACADEMIC_DATA_PATH

    @property
    def uses_other_academic_data(self) -> bool:
        """True when only the old setting decides, and it leaves the repository data."""
        return (
            self.academic_data_path is None
            and self.academic_data_foundation_path is not None
            and self.resolved_academic_data_path != _DEFAULT_ACADEMIC_DATA_PATH.resolve()
        )

    @property
    def docs_enabled(self) -> bool:
        """OpenAPI docs are on everywhere except production."""
        return not self.is_production

    @property
    def cors_origin_list(self) -> list[str]:
        raw = (
            self.cors_origins
            if self.cors_origins is not None
            else self.cors_allowed_origins
        ).strip()
        if raw.startswith("["):
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(o).strip() for o in parsed if str(o).strip()]
            except json.JSONDecodeError:
                pass
        return [o.strip() for o in raw.split(",") if o.strip()]

    @property
    def sqlalchemy_url(self) -> URL:
        """SQLAlchemy URL (psycopg 3 driver) for the main PostgreSQL database."""
        if self.database_url:
            url = make_url(self.database_url)
            if url.drivername in {"postgres", "postgresql"}:
                url = url.set(drivername="postgresql+psycopg")
            return url
        password = self.postgres_password.get_secret_value() if self.postgres_password else None
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=password or None,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    @property
    def redacted_database_url(self) -> str:
        """Database URL that is safe to log (password masked)."""
        return self.sqlalchemy_url.render_as_string(hide_password=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
