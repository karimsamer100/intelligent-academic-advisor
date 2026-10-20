import json
from pathlib import Path

import pytest

from app.planning.repositories.adapters.academic_data_fingerprint import (
    AcademicDatasetFingerprintError,
    fingerprint_academic_dataset,
)


DATASET_FILENAMES = (
    "academic_rules.json",
    "corequisites.json",
    "courses.json",
    "elective_pools.json",
    "prerequisites.json",
    "program_requirements.json",
    "source_registry.json",
    "uel_asu_mapping.json",
    "uel_modules.json",
)


def _write_dataset(
    root: Path,
    *,
    reverse_order: bool = False,
    reverse_object_keys: bool = False,
    course_title: str = "Introduction to Reproducibility",
) -> None:
    root.mkdir(parents=True)
    records = {
        filename: [{"id": filename, "title": course_title, "metadata": {"b": 2, "a": 1}}]
        for filename in DATASET_FILENAMES
    }
    filenames = reversed(DATASET_FILENAMES) if reverse_order else DATASET_FILENAMES
    for filename in filenames:
        payload = records[filename]
        if reverse_object_keys:
            payload = [
                {
                    "metadata": {"a": 1, "b": 2},
                    "title": course_title,
                    "id": filename,
                }
            ]
        root.joinpath(filename).write_text(
            json.dumps(payload, indent=2),
            encoding="utf-8",
        )


def test_fingerprint_is_stable_for_equivalent_content_in_different_roots(
    tmp_path: Path,
) -> None:
    first_root = tmp_path / "first" / "normalized"
    second_root = tmp_path / "second" / "normalized"
    _write_dataset(first_root)
    _write_dataset(second_root, reverse_order=True, reverse_object_keys=True)

    first = fingerprint_academic_dataset(first_root)
    second = fingerprint_academic_dataset(second_root)

    assert first == second
    assert len(first) == 64


def test_fingerprint_changes_when_relevant_content_changes(tmp_path: Path) -> None:
    original_root = tmp_path / "original"
    changed_root = tmp_path / "changed"
    _write_dataset(original_root)
    _write_dataset(changed_root, course_title="Changed course content")

    assert fingerprint_academic_dataset(original_root) != fingerprint_academic_dataset(
        changed_root
    )


def test_fingerprint_ignores_release_metadata_outside_academic_content(
    tmp_path: Path,
) -> None:
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    _write_dataset(first_root)
    _write_dataset(second_root)
    first_root.joinpath("dataset_manifest.json").write_text(
        '{"created_at": "2026-01-01", "source_path": "/one"}',
        encoding="utf-8",
    )
    second_root.joinpath("dataset_manifest.json").write_text(
        '{"created_at": "2030-12-31", "source_path": "/two"}',
        encoding="utf-8",
    )

    assert fingerprint_academic_dataset(first_root) == fingerprint_academic_dataset(
        second_root
    )


def test_fingerprint_reports_missing_dataset_file(tmp_path: Path) -> None:
    root = tmp_path / "missing"
    _write_dataset(root)
    root.joinpath("courses.json").unlink()

    with pytest.raises(
        AcademicDatasetFingerprintError,
        match=r"missing academic dataset file: courses\.json",
    ):
        fingerprint_academic_dataset(root)


def test_fingerprint_reports_invalid_json(tmp_path: Path) -> None:
    root = tmp_path / "invalid-json"
    _write_dataset(root)
    root.joinpath("courses.json").write_text("{not valid json", encoding="utf-8")

    with pytest.raises(
        AcademicDatasetFingerprintError,
        match=r"invalid JSON in academic dataset file: courses\.json",
    ):
        fingerprint_academic_dataset(root)


def test_fingerprint_requires_each_dataset_file_to_contain_an_array(
    tmp_path: Path,
) -> None:
    root = tmp_path / "invalid-shape"
    _write_dataset(root)
    root.joinpath("courses.json").write_text("{}", encoding="utf-8")

    with pytest.raises(
        AcademicDatasetFingerprintError,
        match=r"academic dataset file must contain a JSON array: courses\.json",
    ):
        fingerprint_academic_dataset(root)
