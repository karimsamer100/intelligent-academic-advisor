"""Seed fake SIS imports for the demo students (idempotent).

    python -m app.cli.seed_demo_students --dry-run   # default: validate only
    python -m app.cli.seed_demo_students --apply     # write to the record store

One synthetic SIS paste per demo student account lives in
``data/students/demo_sis/<account_id>.txt``; an account without a file (the
fourth demo student) stays empty so the first sign-in flow can be tried.
``--apply`` needs ``STUDENT_RECORD_STORE_BACKEND=postgres`` (migration 0004):
a memory store would vanish with this process.  Output never contains pasted
text; only fake account ids and counts.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

from app.core.config import Settings, get_settings
from app.sis_import.service import CourseCatalog, SisImportService
from app.sis_import.store import ImportedRecordStore


def _student_accounts(accounts_path: Path) -> list[tuple[str, str]]:
    raw = json.loads(accounts_path.read_text(encoding="utf-8"))
    return [(item["account_id"], item["student_id"]) for item in raw.get("students", [])]


def seed(
    *,
    accounts_path: Path,
    sis_dir: Path,
    catalog: CourseCatalog,
    store: ImportedRecordStore,
    apply: bool,
    out: Callable[[str], None] = print,
) -> int:
    service = SisImportService(catalog=catalog, store=store)
    failures = 0
    for account_id, student_id in _student_accounts(accounts_path):
        source = sis_dir / f"{account_id}.txt"
        if not source.is_file():
            out(f"{account_id}: no demo paste, stays empty")
            continue
        try:
            text = source.read_text(encoding="utf-8")
            validated = service.validate(text, expected_university_id=account_id)
        except Exception as exc:  # noqa: BLE001 - report the class only, never the text
            out(f"{account_id}: FAILED ({type(exc).__name__})")
            failures += 1
            continue
        summary = (
            f"{len(validated.accepted)} courses, {validated.issues_count} issues, "
            f"{validated.history_coverage}"
        )
        if not apply:
            out(f"{account_id}: would import ({summary})")
            continue
        changed = service.confirm(
            student_id, text, expected_university_id=account_id, accept_missing_courses=True
        )
        out(f"{account_id}: {'imported' if changed else 'unchanged'} ({summary})")
    return 1 if failures else 0


def main(argv: list[str] | None = None, *, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="validate only (default)")
    mode.add_argument("--apply", action="store_true", help="write imports to the store")
    args = parser.parse_args(argv)

    settings = settings or get_settings()
    if args.apply and settings.student_record_store_backend != "postgres":
        print(
            "--apply needs STUDENT_RECORD_STORE_BACKEND=postgres "
            "(a memory store is lost when this process ends).",
            file=sys.stderr,
        )
        return 2

    from app.orchestration.composition import build_advisor_static_dependencies
    from app.sis_import.service import AcademicDataCatalog

    deps = build_advisor_static_dependencies(settings)
    store = deps.imported_record_store
    assert store is not None
    return seed(
        accounts_path=settings.demo_accounts_path,
        sis_dir=settings.demo_accounts_path.parent / "demo_sis",
        catalog=AcademicDataCatalog(deps.academic_data),
        store=store,
        apply=args.apply,
    )


if __name__ == "__main__":
    raise SystemExit(main())
