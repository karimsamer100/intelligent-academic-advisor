from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings

_ENV_KEYS = [
    "APP_ENV", "APP_NAME", "APP_HOST", "APP_PORT", "API_V1_PREFIX",
    "DATABASE_URL", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD",
    "POSTGRES_HOST", "POSTGRES_PORT", "RAG_TOP_K", "DOCUMENTS_PATH",
    "ACADEMIC_DATA_PATH", "ACADEMIC_DATA_FOUNDATION_PATH", "EMBEDDING_MODEL",
    "EMBEDDING_DEVICE",
    "EMBEDDING_DIMENSION", "EMBEDDING_BATCH_SIZE", "EMBEDDING_CACHE_DIR",
    "CHUNK_SIZE", "CHUNK_OVERLAP", "CHUNK_MIN_CHARS", "RAG_MAX_TOP_K",
    "RAG_MIN_SCORE", "PIPELINE_VERSION", "PRESERVE_RAW_EXTRACTION",
    "RAW_EXTRACT_DIR", "STUDENT_DATA_PATH",
    "LOG_LEVEL", "CORS_ORIGINS", "LLM_BASE_URL", "LLM_MODEL", "LLM_TIMEOUT_SECONDS",
    "LLM_NUM_CTX", "ADVISOR_TURN_TIMEOUT_SECONDS",
    "ADVISOR_TOOL_SELECTION_MAX_TOKENS", "ADVISOR_REPAIR_MAX_TOKENS",
    "ADVISOR_FINAL_MAX_TOKENS", "ADVISOR_TOOL_SELECTION_THINKING",
    "ADVISOR_REPAIR_THINKING", "ADVISOR_FINAL_THINKING",
    "ADVISOR_CONTEXT_BUDGET_MODE", "ADVISOR_CONTEXT_RESERVED_OUTPUT_TOKENS",
    "ADVISOR_CONTEXT_MAX_EVIDENCE_CHARS",
    "LLM_PROVIDER", "GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_BASE_URL",
    "GEMINI_TIMEOUT_SECONDS", "GEMINI_TEMPERATURE", "GEMINI_MAX_RETRIES",
    "GEMINI_MAX_CALLS_PER_TURN",
    "ADVISOR_RESPONSE_MODE", "ADVISOR_COMPOSED_TOOLS", "ADVISOR_COMPOSED_LANGUAGES",
    "CHAT_SESSION_STORE_BACKEND", "CORS_ALLOWED_ORIGINS",
]  # fmt: skip


def test_llm_provider_defaults_to_ollama_without_gemini_key():
    settings = make_settings()
    assert settings.llm_provider == "ollama"
    assert settings.gemini_api_key is None
    assert settings.gemini_model == "gemini-2.5-flash"
    assert settings.gemini_temperature == 0.0


def test_llm_provider_is_read_from_env(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "Gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "env-test-key")
    settings = make_settings()
    assert settings.llm_provider == "gemini"
    assert settings.gemini_api_key.get_secret_value() == "env-test-key"


def test_gemini_provider_with_blank_key_fails_clearly(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with pytest.raises(ValidationError, match="GEMINI_API_KEY is empty"):
        make_settings()


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    """Isolate from the developer's shell / container environment."""
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def make_settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


# Production refuses the memory stores, which lose everything on restart.
PERSISTENT_STORES = {
    "chat_session_store_backend": "postgres",
    "student_record_store_backend": "postgres",
    "review_case_store_backend": "postgres",
}


def test_defaults_are_sensible():
    settings = make_settings()
    assert settings.app_env == "development"
    assert settings.api_v1_prefix == "/api/v1"
    assert settings.rag_top_k == 5
    assert settings.academic_data_path is None
    assert settings.academic_data_foundation_path is None
    assert settings.resolved_academic_data_path == (
        Path(__file__).resolve().parents[2] / "data" / "academic"
    )
    assert settings.embedding_model == "BAAI/bge-m3"
    assert settings.embedding_device == "cpu"
    assert settings.embedding_dimension == 1024
    assert settings.embedding_batch_size == 16
    assert settings.embedding_cache_dir is None
    assert settings.chunk_size == 1400
    assert settings.chunk_overlap == 180
    assert settings.chunk_min_chars == 80
    assert settings.rag_max_top_k == 20
    assert settings.rag_min_score is None
    assert settings.pipeline_version == "rag-v0.1.0"
    assert settings.preserve_raw_extraction is True
    assert settings.raw_extract_dir == Path("../data/rag_debug/extracted")
    assert settings.student_data_path == Path("../data/students/students.json")
    assert settings.llm_base_url == "http://localhost:11434"
    assert settings.llm_model == "qwen3.5:9b-q4_K_M"
    assert settings.llm_timeout_seconds == pytest.approx(60.0)
    assert settings.llm_num_ctx == 8192
    assert settings.advisor_turn_timeout_seconds == 50.0  # under the 60 s web client
    assert settings.advisor_tool_selection_max_tokens is None
    assert settings.advisor_repair_max_tokens is None
    assert settings.advisor_final_max_tokens is None
    assert settings.advisor_tool_selection_thinking.value == "model-default"
    assert settings.advisor_repair_thinking.value == "model-default"
    assert settings.advisor_final_thinking.value == "model-default"
    assert settings.advisor_context_budget_mode.value == "off"
    assert settings.advisor_context_reserved_output_tokens is None
    assert settings.advisor_context_max_evidence_chars is None
    assert settings.log_level == "INFO"
    assert settings.docs_enabled is True


def test_values_are_loaded_from_environment(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("APP_NAME", "Advisor Test")
    monkeypatch.setenv("APP_PORT", "9001")
    monkeypatch.setenv("RAG_TOP_K", "8")
    monkeypatch.setenv("DOCUMENTS_PATH", "/tmp/docs")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("LLM_BASE_URL", "http://ollama.test")
    monkeypatch.setenv("LLM_MODEL", "qwen-test")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "12.5")
    monkeypatch.setenv("LLM_NUM_CTX", "16384")
    monkeypatch.setenv("ADVISOR_TURN_TIMEOUT_SECONDS", "4.5")
    monkeypatch.setenv("ADVISOR_TOOL_SELECTION_MAX_TOKENS", "128")
    monkeypatch.setenv("ADVISOR_REPAIR_MAX_TOKENS", "256")
    monkeypatch.setenv("ADVISOR_FINAL_MAX_TOKENS", "512")
    monkeypatch.setenv("ADVISOR_TOOL_SELECTION_THINKING", "disabled")
    monkeypatch.setenv("ADVISOR_REPAIR_THINKING", "enabled")
    monkeypatch.setenv("ADVISOR_FINAL_THINKING", "model-default")
    monkeypatch.setenv("ADVISOR_CONTEXT_BUDGET_MODE", "diagnostic")
    monkeypatch.setenv("ADVISOR_CONTEXT_RESERVED_OUTPUT_TOKENS", "256")
    monkeypatch.setenv("ADVISOR_CONTEXT_MAX_EVIDENCE_CHARS", "1200")

    settings = make_settings()
    assert settings.app_env == "staging"
    assert settings.app_name == "Advisor Test"
    assert settings.app_port == 9001
    assert settings.rag_top_k == 8
    assert settings.documents_path == Path("/tmp/docs")
    assert settings.log_level == "DEBUG"
    assert settings.llm_base_url == "http://ollama.test"
    assert settings.llm_model == "qwen-test"
    assert settings.llm_timeout_seconds == pytest.approx(12.5)
    assert settings.llm_num_ctx == 16384
    assert settings.advisor_turn_timeout_seconds == pytest.approx(4.5)
    assert settings.advisor_tool_selection_max_tokens == 128
    assert settings.advisor_repair_max_tokens == 256
    assert settings.advisor_final_max_tokens == 512
    assert settings.advisor_tool_selection_thinking.value == "disabled"
    assert settings.advisor_repair_thinking.value == "enabled"
    assert settings.advisor_context_budget_mode.value == "diagnostic"
    assert settings.advisor_context_reserved_output_tokens == 256
    assert settings.advisor_context_max_evidence_chars == 1200


def test_llm_num_ctx_environment_override(monkeypatch):
    monkeypatch.setenv("LLM_NUM_CTX", "16384")

    assert make_settings().llm_num_ctx == 16384


def test_rag_values_are_loaded_from_environment(monkeypatch):
    monkeypatch.setenv("ACADEMIC_DATA_FOUNDATION_PATH", "../data/academic")
    monkeypatch.setenv("EMBEDDING_MODEL", "test/model")
    monkeypatch.setenv("EMBEDDING_DEVICE", "cpu")
    monkeypatch.setenv("EMBEDDING_DIMENSION", "384")
    monkeypatch.setenv("EMBEDDING_BATCH_SIZE", "4")
    monkeypatch.setenv("EMBEDDING_CACHE_DIR", "../data/model-cache")
    monkeypatch.setenv("CHUNK_SIZE", "900")
    monkeypatch.setenv("CHUNK_OVERLAP", "100")
    monkeypatch.setenv("CHUNK_MIN_CHARS", "40")
    monkeypatch.setenv("RAG_TOP_K", "7")
    monkeypatch.setenv("RAG_MAX_TOP_K", "12")
    monkeypatch.setenv("RAG_MIN_SCORE", "0.3")
    monkeypatch.setenv("PIPELINE_VERSION", "rag-test")
    monkeypatch.setenv("PRESERVE_RAW_EXTRACTION", "false")
    monkeypatch.setenv("RAW_EXTRACT_DIR", "../data/rag-debug")
    monkeypatch.setenv("STUDENT_DATA_PATH", "../data/students/test.json")

    settings = make_settings()

    assert settings.academic_data_foundation_path == Path("../data/academic")
    assert settings.embedding_model == "test/model"
    assert settings.embedding_dimension == 384
    assert settings.embedding_batch_size == 4
    assert settings.embedding_cache_dir == Path("../data/model-cache")
    assert (settings.chunk_size, settings.chunk_overlap, settings.chunk_min_chars) == (900, 100, 40)
    assert (settings.rag_top_k, settings.rag_max_top_k) == (7, 12)
    assert settings.rag_min_score == pytest.approx(0.3)
    assert settings.pipeline_version == "rag-test"
    assert settings.preserve_raw_extraction is False
    assert settings.raw_extract_dir == Path("../data/rag-debug")
    assert settings.student_data_path == Path("../data/students/test.json")


def test_new_academic_data_path_resolves_from_repository_root(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ACADEMIC_DATA_PATH", "./data/academic")

    settings = make_settings()

    assert settings.academic_data_path == Path("data/academic")
    assert settings.resolved_academic_data_path == (
        Path(__file__).resolve().parents[2] / "data" / "academic"
    )


def test_legacy_academic_data_path_remains_supported(monkeypatch):
    monkeypatch.setenv("ACADEMIC_DATA_FOUNDATION_PATH", "../data/academic_foundation")

    settings = make_settings()

    assert settings.resolved_academic_data_path == (
        Path(__file__).resolve().parents[2]
        / "data"
        / "academic_foundation"
    )


def test_conflicting_academic_data_paths_are_rejected(tmp_path):
    with pytest.raises(
        ValidationError,
        match="ACADEMIC_DATA_PATH and ACADEMIC_DATA_FOUNDATION_PATH conflict",
    ):
        make_settings(
            academic_data_path=tmp_path / "tracked",
            academic_data_foundation_path=tmp_path / "external",
        )


def test_identical_academic_data_paths_are_accepted_for_legacy_env_compatibility(
    tmp_path,
):
    academic_root = tmp_path / "academic"

    settings = make_settings(
        academic_data_path=academic_root,
        academic_data_foundation_path=academic_root,
    )

    assert settings.resolved_academic_data_path == academic_root.resolve()


def test_blank_rag_min_score_becomes_none():
    assert make_settings(rag_min_score="").rag_min_score is None
    assert make_settings(rag_min_score="   ").rag_min_score is None


def test_database_url_is_built_from_postgres_parts_with_escaping(monkeypatch):
    monkeypatch.setenv("POSTGRES_DB", "advisor_db")
    monkeypatch.setenv("POSTGRES_USER", "advisor_user")
    monkeypatch.setenv("POSTGRES_PASSWORD", "p@ss/w:rd")
    monkeypatch.setenv("POSTGRES_HOST", "db.internal")
    monkeypatch.setenv("POSTGRES_PORT", "5433")

    url = make_settings().sqlalchemy_url
    assert url.drivername == "postgresql+psycopg"
    assert (url.username, url.password) == ("advisor_user", "p@ss/w:rd")
    assert (url.host, url.port, url.database) == ("db.internal", 5433, "advisor_db")


def test_explicit_database_url_wins(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:pw@example.test:5432/other")
    monkeypatch.setenv("POSTGRES_HOST", "ignored")

    url = make_settings().sqlalchemy_url
    assert url.host == "example.test"
    assert url.database == "other"


def test_blank_database_url_falls_back_to_postgres_parts(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("POSTGRES_HOST", "postgres")

    settings = make_settings()
    assert settings.database_url is None
    assert settings.sqlalchemy_url.host == "postgres"


@pytest.mark.parametrize("scheme", ["postgres", "postgresql"])
def test_plain_postgres_schemes_are_normalised_to_psycopg(monkeypatch, scheme):
    monkeypatch.setenv("DATABASE_URL", f"{scheme}://u:pw@localhost/db")
    assert make_settings().sqlalchemy_url.drivername == "postgresql+psycopg"


def test_redacted_database_url_hides_the_password(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:supersecret@localhost/db")
    redacted = make_settings().redacted_database_url
    assert "supersecret" not in redacted
    assert "***" in redacted


def test_password_is_not_exposed_by_repr(monkeypatch):
    monkeypatch.setenv("POSTGRES_PASSWORD", "supersecret")
    assert "supersecret" not in repr(make_settings())


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("http://a.test,http://b.test", ["http://a.test", "http://b.test"]),
        (" http://a.test , ,http://b.test ", ["http://a.test", "http://b.test"]),
        ('["http://a.test", "http://b.test"]', ["http://a.test", "http://b.test"]),
        ("", []),
    ],
)
def test_cors_origins_parsing(raw, expected):
    assert make_settings(cors_origins=raw).cors_origin_list == expected


@pytest.mark.parametrize(
    "bad",
    [
        {"rag_top_k": 0},
        {"rag_max_top_k": 0},
        {"embedding_dimension": 0},
        {"embedding_batch_size": 0},
        {"chunk_size": 0},
        {"chunk_overlap": -1},
        {"chunk_min_chars": 0},
        {"log_level": "LOUD"},
        {"api_v1_prefix": "api/v1"},
        {"api_v1_prefix": "/api/v1/"},
        {"app_port": 0},
        {"llm_timeout_seconds": 0},
        {"llm_num_ctx": 0},
        {"llm_num_ctx": -1},
        {"advisor_turn_timeout_seconds": 0},
        {"advisor_turn_timeout_seconds": -1},
        {"advisor_tool_selection_max_tokens": 0},
        {"advisor_repair_max_tokens": -1},
        {"advisor_final_max_tokens": 0},
        {"advisor_tool_selection_thinking": "unsupported"},
    ],
)
def test_invalid_values_are_rejected(bad):
    with pytest.raises(ValidationError):
        make_settings(**bad)


@pytest.mark.parametrize(
    "bad",
    [
        {"chunk_size": 1400, "chunk_overlap": 1400},
        {"rag_top_k": 21, "rag_max_top_k": 20},
    ],
)
def test_rag_ranges_are_rejected(bad):
    with pytest.raises(ValidationError):
        make_settings(**bad)


def test_docs_are_disabled_in_production():
    assert make_settings(app_env="production", **PERSISTENT_STORES).docs_enabled is False


def test_sign_in_limit_defaults():
    settings = make_settings()
    assert settings.sign_in_max_failures == 5
    assert settings.sign_in_window_seconds == 900
