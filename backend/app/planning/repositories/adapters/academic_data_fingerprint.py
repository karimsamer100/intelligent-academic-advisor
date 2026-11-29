"""Deterministic fingerprints for the academic JSON dataset."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


class AcademicDatasetFingerprintError(ValueError):
    """Raised when the academic dataset cannot be fingerprinted safely."""


# Keep this list aligned with the JSON files consumed by ``academic_json_loader``.
# The manifest is deliberately excluded: it is release metadata and can contain
# timestamps or hashes produced by a separate pipeline, while these files are the
# academic content whose identity the fingerprint represents.
ACADEMIC_DATASET_FILES = tuple(
    sorted(
        (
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
    )
)

# Optional capability artifacts are part of the dataset identity when present, so
# adding explicit rule coverage changes the fingerprint, while datasets that never
# had the artifact keep their existing fingerprint unchanged.  A present but
# malformed optional file is an error, never silently skipped.
OPTIONAL_ACADEMIC_DATASET_FILES = ("rule_coverage.json",)

_FINGERPRINT_FORMAT = b"academic-dataset-fingerprint:v1\0"


def fingerprint_academic_dataset(source_root: Path) -> str:
    """Return a SHA-256 fingerprint of the loader's academic JSON content.

    JSON object keys and insignificant whitespace are canonicalized, while
    array order remains part of the content. File names are included in a
    deterministic sorted order, so identical datasets hash identically across
    machines and source roots without including absolute paths or timestamps.
    """

    root = Path(source_root)
    if not root.exists():
        raise AcademicDatasetFingerprintError(
            "academic dataset root does not exist"
        )
    if not root.is_dir():
        raise AcademicDatasetFingerprintError("academic dataset root is not a directory")

    digest = hashlib.sha256()
    digest.update(_FINGERPRINT_FORMAT)
    for filename in ACADEMIC_DATASET_FILES:
        canonical_content = _canonical_dataset_file(root / filename, filename)
        _update_framed(digest, filename.encode("utf-8"))
        _update_framed(digest, canonical_content)
    for filename in OPTIONAL_ACADEMIC_DATASET_FILES:
        if not (root / filename).exists():
            continue
        canonical_content = _canonical_dataset_file(root / filename, filename)
        _update_framed(digest, filename.encode("utf-8"))
        _update_framed(digest, canonical_content)
    return digest.hexdigest()


def _canonical_dataset_file(path: Path, filename: str) -> bytes:
    try:
        raw_content = path.read_bytes()
    except FileNotFoundError as exc:
        raise AcademicDatasetFingerprintError(
            f"missing academic dataset file: {filename}"
        ) from exc
    except OSError as exc:
        raise AcademicDatasetFingerprintError(
            f"could not read academic dataset file: {filename}"
        ) from exc

    try:
        parsed_content = json.loads(raw_content.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise AcademicDatasetFingerprintError(
            f"academic dataset file is not valid UTF-8: {filename}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise AcademicDatasetFingerprintError(
            f"invalid JSON in academic dataset file: {filename}"
        ) from exc

    if not isinstance(parsed_content, list):
        raise AcademicDatasetFingerprintError(
            f"academic dataset file must contain a JSON array: {filename}"
        )

    try:
        return json.dumps(
            parsed_content,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise AcademicDatasetFingerprintError(
            f"academic dataset file contains an unsupported JSON value: {filename}"
        ) from exc


def _update_framed(digest: Any, value: bytes) -> None:
    """Add a length-prefixed value to avoid framing ambiguities."""

    digest.update(len(value).to_bytes(8, byteorder="big"))
    digest.update(value)
