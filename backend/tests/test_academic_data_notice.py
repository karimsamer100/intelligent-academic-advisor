"""An old academic dataset must not be used without anyone noticing."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from app.core.config import Settings
from app.main import log_academic_data


def notice(caplog: pytest.LogCaptureFixture, **values: object) -> list[logging.LogRecord]:
    settings = Settings(_env_file=None, **values)  # type: ignore[arg-type]
    with caplog.at_level(logging.INFO, logger="app.main"):
        log_academic_data(settings)
    return caplog.records


def test_start_says_which_dataset_is_used(caplog, monkeypatch) -> None:
    monkeypatch.delenv("ACADEMIC_DATA_FOUNDATION_PATH", raising=False)
    monkeypatch.delenv("ACADEMIC_DATA_PATH", raising=False)
    (record,) = notice(caplog)
    assert record.levelno == logging.INFO
    assert Path(record.academic_data).parts[-2:] == ("data", "academic")


def test_the_old_setting_pointing_at_other_data_is_a_warning(caplog, monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("ACADEMIC_DATA_PATH", raising=False)
    records = notice(caplog, academic_data_foundation_path=tmp_path)
    warning = next(r for r in records if r.levelno == logging.WARNING)
    assert "ACADEMIC_DATA_FOUNDATION_PATH" in warning.getMessage()
