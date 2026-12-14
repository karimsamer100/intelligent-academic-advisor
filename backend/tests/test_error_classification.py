"""An outage must never look like "student not found" or "unsupported program"."""

from __future__ import annotations

import pytest

from app.core.exceptions import AcademicDataUnavailableError, StudentDataUnavailableError
from app.planning.domain.course import Regulation
from app.planning.repositories.adapters.student_json_repository import StudentRepositoryDataError
from app.services.student_summary_service import StudentNotFoundError, StudentSummaryService
from app.sis_import.service import AcademicDataCatalog


class _Repo:
    def __init__(self, result=None, error: Exception | None = None) -> None:
        self.result, self.error = result, error

    def get_student_state(self, student_id: str):
        if self.error:
            raise self.error
        return self.result


def _summary(repo) -> StudentSummaryService:
    return StudentSummaryService(student_repository=repo, audit_tool=None)  # audit is not reached


def test_missing_student_is_404() -> None:
    with pytest.raises(StudentNotFoundError):
        _summary(_Repo(result=None)).summarize("S-1")


def test_store_failure_is_503_not_404() -> None:
    with pytest.raises(StudentDataUnavailableError) as info:
        _summary(_Repo(error=StudentRepositoryDataError())).summarize("S-1")
    assert info.value.status_code == 503 and info.value.code == "STUDENT_DATA_UNAVAILABLE"


def test_unexpected_bug_is_not_hidden_as_not_found() -> None:
    with pytest.raises(ZeroDivisionError):
        _summary(_Repo(error=ZeroDivisionError())).summarize("S-1")


class _Data:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def list_courses(self, *, regulation, program):
        if self.error:
            raise self.error
        return []


def test_catalog_unknown_program_is_unsupported() -> None:
    assert AcademicDataCatalog(_Data()).courses_for(Regulation.R23, "NOT-A-PROGRAM") == {}


def test_catalog_outage_is_503_not_unsupported() -> None:
    with pytest.raises(AcademicDataUnavailableError) as info:
        AcademicDataCatalog(_Data(error=OSError("disk"))).courses_for(Regulation.R23, "CAIE")
    assert info.value.status_code == 503


# ---------------------------------------------------------------- chat history retention
def test_postgres_history_uses_retention_not_the_30_minute_idle(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import timedelta

    import app.db.session as db_session
    from app.core.config import Settings
    from app.services.chat_service import ChatService

    monkeypatch.setattr(db_session, "get_session_factory", lambda: object())
    settings = Settings(_env_file=None, chat_session_store_backend="postgres", chat_history_retention_days=90)
    service = ChatService.from_settings(settings)
    assert service._store._ttl == timedelta(days=90)
    assert Settings(_env_file=None).chat_history_retention_days == 180  # default: about a semester
