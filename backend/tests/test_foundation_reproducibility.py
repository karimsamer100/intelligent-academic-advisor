"""Strict reproducibility contract for the Academic Data Foundation.

``check_reproducibility.py`` builds its snapshot only from the Git index (``--mode index``,
pre-commit) or from committed HEAD (``--mode head``, CI) and never from the working tree.

* ``test_real_repository_state_reproduces`` exercises the real repository.  CI runs the default
  ``head`` mode, so a change that is only staged or only in the working tree cannot pass.
  While preparing a commit locally set ``FOUNDATION_REPRO_MODE=index``.
* The remaining tests use a synthetic Git repository to prove the checker itself: untracked,
  ignored and missing dependencies fail explicitly, working-tree/index edits never influence
  ``head`` mode, and the backend code that computes the fingerprint comes from the snapshot.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
FOUNDATION_REL = "data/academic_foundation"
CHECK = REPOSITORY_ROOT / FOUNDATION_REL / "scripts" / "validate" / "check_reproducibility.py"
FINGERPRINT_MODULE = "backend/app/planning/repositories/adapters/academic_data_fingerprint.py"
REQUIRED_FILE = f"{FOUNDATION_REL}/scripts/lib/coverage.py"
REQUIRED_CONFIG = f"{FOUNDATION_REL}/configs/coverage.yaml"
REQUIRED_SCHEMA = "data/academic/schemas/rule_coverage.schema.json"

pytestmark = pytest.mark.skipif(
    not CHECK.is_file() or not (REPOSITORY_ROOT / ".git").exists(),
    reason="not a Git checkout containing the Foundation (for example the backend image)",
)


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=repro-test",
            "-c",
            "user.email=repro-test@example.invalid",
            "-c",
            "core.autocrlf=false",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout


def _check(repo: Path, mode: str, *extra: str) -> tuple[int, dict]:
    completed = subprocess.run(
        [sys.executable, str(CHECK), "--mode", mode, "--repo", str(repo), "--no-tests", *extra],
        capture_output=True,
        text=True,
        timeout=900,
    )
    report = json.loads(completed.stdout[completed.stdout.index("{") :])
    return completed.returncode, report


def _source_files() -> list[str]:
    """Working-tree sources used only to author the synthetic fixture repository."""

    listed = subprocess.run(
        ["git", "-C", str(REPOSITORY_ROOT), "ls-files", "-c", "-o", "--exclude-standard", "--", FOUNDATION_REL],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    files = [f for f in listed if (REPOSITORY_ROOT / f).is_file()]
    for root in ("backend/app", "data/academic"):
        for path in sorted((REPOSITORY_ROOT / root).rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                files.append(path.relative_to(REPOSITORY_ROOT).as_posix())
    files += [".gitignore", "evals/academic/golden_case_coverage.json"]
    return sorted(set(files))


@pytest.fixture(scope="module")
def base_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    repo = tmp_path_factory.mktemp("synthetic-repo")
    for rel in _source_files():
        destination = repo / rel
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPOSITORY_ROOT / rel, destination)
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "synthetic fixture")
    tracked = _git(repo, "ls-files", FOUNDATION_REL).split()
    assert REQUIRED_FILE in tracked and REQUIRED_CONFIG in tracked
    return repo


@pytest.fixture
def repo(base_repo: Path, tmp_path: Path) -> Path:
    copy = tmp_path / "repo"
    shutil.copytree(base_repo, copy)
    return copy


def _failures(report: dict) -> str:
    return "\n".join(report["failures"])


# --------------------------------------------------------------------------
# The real repository
# --------------------------------------------------------------------------


def test_real_repository_state_reproduces() -> None:
    mode = os.environ.get("FOUNDATION_REPRO_MODE", "head")
    assert mode in {"index", "head"}

    code, report = _check(REPOSITORY_ROOT, mode)

    assert code == 0, report["failures"]
    assert report["status"] == "PASS"
    assert report["mode"] == mode
    assert report["foundation_files"] >= 55
    # Fingerprint code came from the isolated snapshot, never from the working tree.
    module = Path(report["isolated_backend_module"]).resolve()
    assert not module.is_relative_to(REPOSITORY_ROOT.resolve())
    assert report["fingerprint"] == report["pinned_fingerprint"]
    assert report["byte_identical_regeneration"] is True


# --------------------------------------------------------------------------
# The checker itself (synthetic repository)
# --------------------------------------------------------------------------


def test_index_mode_passes_and_ignores_generated_and_ignored_working_tree_files(
    repo: Path,
) -> None:
    # Poison the working tree with ignored/generated/untracked content.
    for rel, content in (
        (f"{FOUNDATION_REL}/normalized/courses.json", '[{"poison": true}]'),
        (f"{FOUNDATION_REL}/reports/validation_report.json", "{}"),
        (f"{FOUNDATION_REL}/raw/documents/fake.pdf", "%PDF"),
        (f"{FOUNDATION_REL}/scripts/untracked_helper.py", "raise SystemExit('must not run')"),
    ):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(content, encoding="utf-8")
    tracked = len(_git(repo, "ls-files", FOUNDATION_REL).split())

    code, report = _check(repo, "index")

    assert code == 0, report["failures"]
    assert report["mode"] == "index"
    assert report["snapshot_source"] == "Git index only"
    assert report["foundation_files"] == tracked  # nothing from the working tree leaked in
    assert report["byte_identical_regeneration"] is True
    assert report["fingerprint"] == report["pinned_fingerprint"]
    assert not Path(report["isolated_backend_module"]).resolve().is_relative_to(repo.resolve())


def test_head_mode_passes_and_ignores_uncommitted_index_and_working_tree_edits(
    repo: Path,
) -> None:
    _git(repo, "rm", "-q", "--cached", REQUIRED_FILE)
    (repo / REQUIRED_FILE).unlink()
    (repo / REQUIRED_CONFIG).write_text("rule_coverage: {broken", encoding="utf-8")

    head_code, head_report = _check(repo, "head", "--no-determinism")
    index_code, index_report = _check(repo, "index", "--no-determinism")

    assert head_code == 0, head_report["failures"]
    assert head_report["snapshot_source"].startswith("committed HEAD")
    assert index_code == 1
    assert REQUIRED_FILE in _failures(index_report)


def test_untracked_required_file_cannot_make_the_check_pass(repo: Path) -> None:
    _git(repo, "rm", "-q", "--cached", REQUIRED_FILE)  # file stays on disk, untracked
    assert (repo / REQUIRED_FILE).is_file()

    code, report = _check(repo, "index")

    assert code == 1
    assert f"required file missing from the index snapshot: {REQUIRED_FILE}" in _failures(report)
    assert "present in the working tree but NOT in the Git index" in _failures(report)


def test_ignored_required_file_cannot_make_the_check_pass(repo: Path) -> None:
    with (repo / ".gitignore").open("a", encoding="utf-8") as handle:
        handle.write(f"\n{REQUIRED_CONFIG}\n")
    _git(repo, "rm", "-q", "--cached", REQUIRED_CONFIG)
    _git(repo, "add", ".gitignore")
    assert REQUIRED_CONFIG in _git(repo, "ls-files", "-o", "-i", "--exclude-standard")

    code, report = _check(repo, "index")

    assert code == 1
    assert REQUIRED_CONFIG in _failures(report)


def test_missing_tracked_dependency_fails_explicitly_for_both_modes(repo: Path) -> None:
    _git(repo, "rm", "-q", REQUIRED_SCHEMA)  # removed from index and working tree
    index_code, index_report = _check(repo, "index")
    _git(repo, "commit", "-q", "-m", "drop schema")
    head_code, head_report = _check(repo, "head")

    for code, report, mode in (
        (index_code, index_report, "index"),
        (head_code, head_report, "head"),
    ):
        assert code == 1
        assert f"required file missing from the {mode} snapshot: {REQUIRED_SCHEMA}" in _failures(report)


def test_snapshot_backend_code_is_used_not_the_working_tree(repo: Path) -> None:
    module = repo / FINGERPRINT_MODULE
    original = module.read_text(encoding="utf-8")
    tampered = original.replace("academic-dataset-fingerprint:v1", "academic-dataset-fingerprint:v2")
    assert tampered != original
    module.write_text(tampered, encoding="utf-8")
    _git(repo, "add", FINGERPRINT_MODULE)  # tampered version is staged ...
    module.write_text(original, encoding="utf-8")  # ... the working tree stays pristine

    code, report = _check(repo, "index", "--no-determinism")

    assert code == 1
    assert "!= pinned" in _failures(report)
    assert Path(report["isolated_backend_module"]).name == "academic_data_fingerprint.py"
    assert not Path(report["isolated_backend_module"]).resolve().is_relative_to(repo.resolve())
    # HEAD still has the genuine implementation, so head mode is unaffected by the staged edit.
    head_code, head_report = _check(repo, "head", "--no-determinism")
    assert head_code == 0, head_report["failures"]


def test_tracked_generated_content_is_rejected(repo: Path) -> None:
    generated = repo / FOUNDATION_REL / "normalized" / "courses.json"
    generated.parent.mkdir(parents=True, exist_ok=True)
    generated.write_text("[]", encoding="utf-8")
    _git(repo, "add", "-f", str(generated.relative_to(repo)))

    code, report = _check(repo, "index")

    assert code == 1
    assert "generated or source-document files are tracked" in _failures(report)
