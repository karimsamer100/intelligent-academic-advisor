#!/usr/bin/env python3
"""Strict reproducibility check for the Academic Data Foundation.

The check never looks at the working tree.  It builds an isolated snapshot from exactly one
Git source and proves the Foundation can be regenerated from that snapshot alone, without the
source PDFs or any earlier generated output:

``--mode index``  snapshot = the Git index (what the next commit would contain; staged changes
                  only; untracked and ignored files are impossible).  Pre-commit gate.
``--mode head``   snapshot = committed ``HEAD`` (``git archive``).  Post-commit / CI gate.

Inside the snapshot it verifies, in order:

1. every required dependency is present (explicit list of what is missing, with a hint when the
   file exists in the working tree but not in the Git source);
2. no generated or source-document content leaked into the snapshot;
3. ``pipeline.py repro`` regenerates and validates the Foundation offline;
4. regenerated datasets equal the snapshot's tracked ``data/academic/normalized`` copies, and
   the coverage schema equals its tracked copy and validates every coverage record;
5. the dataset fingerprint, computed by the snapshot's own backend code (the module path is
   asserted to live inside the snapshot), equals the pin in ``evals/academic/golden_case_coverage.json``;
6. a second regeneration is byte-identical;
7. the Foundation tests pass inside the snapshot (unless ``--no-tests``).

Exit code 0 means reproducible; every failure is listed explicitly.
"""
from __future__ import annotations
from pathlib import Path
import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

FOUNDATION_REL = 'data/academic_foundation'
DEFAULT_REPO = Path(__file__).resolve().parents[4]

# Everything a clean clone needs.  Missing any of these is an explicit failure.
REQUIRED = (
    '.gitignore',
    *(f'{FOUNDATION_REL}/{p}' for p in (
        'pipeline.py', 'VERSION', 'requirements.txt', 'README.md', 'Makefile',
        'raw/extracted/structured_draft.json',
        'configs/documents.yaml', 'configs/coverage.yaml', 'configs/approvals.yaml', 'configs/validation.yaml',
        'configs/expected_counts.yaml', 'configs/programs.yaml', 'configs/regulations.yaml',
        'schemas/rule_coverage.schema.json', 'schemas/prerequisite.schema.json', 'schemas/dataset_manifest.schema.json',
        'schemas/database.sql', 'schemas/postgresql.sql',
        'scripts/lib/common.py', 'scripts/lib/coverage.py',
        'scripts/transform/build_normalized.py', 'scripts/transform/build_dependency_graph.py',
        'scripts/transform/apply_approvals.py',
        'scripts/validate/validate_data.py', 'scripts/validate/validate_golden_cases.py',
        'scripts/validate/validate_manifest.py', 'scripts/validate/check_reproducibility.py',
        'scripts/export/build_reports.py', 'scripts/export/build_review_evidence.py', 'scripts/export/build_data_dictionary.py',
        'scripts/export/export_verified.py', 'scripts/export/sync_backend.py',
        'tests/conftest.py', 'tests/test_review_evidence.py', 'tests/test_rule_coverage.py', 'tests/test_data_foundation.py',
        'docs/ACADEMIC_RULE_COVERAGE.md')),
    'data/academic/normalized/rule_coverage.json', 'data/academic/schemas/rule_coverage.schema.json',
    'evals/academic/golden_case_coverage.json',
    'backend/app/planning/repositories/adapters/academic_data_fingerprint.py',
    'backend/app/planning/repositories/adapters/rule_coverage_gate.py',
)
COMPARED = ('academic_rules', 'corequisites', 'courses', 'elective_pools', 'prerequisites', 'program_requirements',
            'rule_coverage', 'source_registry', 'uel_asu_mapping', 'uel_modules')
# Generated or source-document paths that must never appear in a snapshot.
FORBIDDEN_PREFIXES = tuple(f'{FOUNDATION_REL}/{p}' for p in
                           ('normalized/', 'verified/', 'reports/', 'golden_tests/', 'rag/', 'raw/documents/', 'raw/extracted_text/'))
FINGERPRINT_PROBE = (
    'import json, sys\n'
    'sys.path.insert(0, sys.argv[1])\n'
    'from app.planning.repositories.adapters import academic_data_fingerprint as m\n'
    'print(json.dumps({"fingerprint": m.fingerprint_academic_dataset(__import__("pathlib").Path(sys.argv[2])),'
    ' "module": m.__file__}))\n'
)


def git(repo, *args, binary=False):
    proc = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=not binary)
    if proc.returncode:
        err = proc.stderr if not binary else proc.stderr.decode('utf-8', 'replace')
        raise RuntimeError(f"git {' '.join(args)} failed: {err.strip()}")
    return proc.stdout


def materialize(repo, mode, dest):
    """Populate ``dest`` from the Git index or from HEAD only.  Raises if Git cannot do it."""
    dest.mkdir(parents=True, exist_ok=True)
    if mode == 'index':
        git(repo, 'checkout-index', '-a', '-f', f'--prefix={dest.as_posix()}/')
    elif mode == 'head':
        data = git(repo, 'archive', '--format=tar', 'HEAD', binary=True)
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            tar.extractall(dest, filter='data')
    else:
        raise ValueError(f'unknown mode {mode!r}')


def working_tree_has(repo, rel):
    return (Path(repo) / rel).exists()


def canonical(path):
    return json.dumps(json.loads(path.read_text(encoding='utf-8')), sort_keys=True, ensure_ascii=False)


def clean_env():
    env = {k: v for k, v in os.environ.items() if k not in ('PYTHONPATH', 'PYTHONHOME')}
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    return env


def run(cmd, cwd, env=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=env or clean_env())


def sha(root, name):
    return hashlib.sha256((root / 'normalized' / f'{name}.json').read_bytes()).hexdigest()


def check_snapshot(root, repo, mode, *, run_tests=True, determinism=True):
    """Run every check inside ``root``.  Returns (failures, info)."""
    failures, info = [], {}
    foundation = root / FOUNDATION_REL
    missing = [rel for rel in REQUIRED if not (root / rel).is_file()]
    for rel in missing:
        hint = ' (present in the working tree but NOT in the Git %s: stage/commit it)' % ('index' if mode == 'index' else 'HEAD commit') if working_tree_has(repo, rel) else ''
        failures.append(f'required file missing from the {mode} snapshot: {rel}{hint}')
    leaked = sorted(str(p.relative_to(root)).replace('\\', '/') for p in foundation.rglob('*')
                    if p.is_file() and any(str(p.relative_to(root)).replace('\\', '/').startswith(f) for f in FORBIDDEN_PREFIXES))
    if leaked:
        failures.append(f'generated or source-document files are tracked in the snapshot: {leaked[:5]}')
    big = [str(p.relative_to(root)) for p in foundation.rglob('*') if p.is_file() and p.stat().st_size > 5_000_000]
    if big:
        failures.append(f'unexpectedly large tracked Foundation files: {big}')
    if failures:  # fail fast: nothing below can be trusted without the full dependency set
        return failures, info

    first = run([sys.executable, 'pipeline.py', 'repro'], foundation)
    if first.returncode:
        return [f'pipeline.py repro failed inside the {mode} snapshot:\n{first.stdout[-1200:]}\n{first.stderr[-1200:]}'], info
    for name in COMPARED:
        generated, tracked = foundation / 'normalized' / f'{name}.json', root / 'data/academic/normalized' / f'{name}.json'
        if not generated.is_file() or not tracked.is_file():
            failures.append(f'missing dataset {name}.json (generated={generated.is_file()}, tracked={tracked.is_file()})')
            continue
        if canonical(generated) != canonical(tracked):
            failures.append(f'tracked data/academic/normalized/{name}.json differs from the regenerated dataset; run `python pipeline.py sync-backend`')
    schema_pair = (foundation / 'schemas/rule_coverage.schema.json', root / 'data/academic/schemas/rule_coverage.schema.json')
    if canonical(schema_pair[0]) != canonical(schema_pair[1]):
        failures.append('tracked data/academic/schemas/rule_coverage.schema.json differs from the Foundation schema')
    from jsonschema import Draft202012Validator  # mandatory: never skipped
    validator = Draft202012Validator(json.loads(schema_pair[0].read_text(encoding='utf-8')))
    bad = [e.message for r in json.loads((foundation / 'normalized/rule_coverage.json').read_text(encoding='utf-8')) for e in validator.iter_errors(r)]
    if bad:
        failures.append(f'coverage schema violations: {bad[:3]}')

    probe = run([sys.executable, '-I', '-c', FINGERPRINT_PROBE, str(root / 'backend'), str(foundation / 'normalized')], root)
    if probe.returncode:
        failures.append(f'snapshot backend could not compute the fingerprint:\n{probe.stderr[-800:]}')
    else:
        result = json.loads(probe.stdout)
        info['isolated_backend_module'] = result['module']
        try:
            inside = Path(result['module']).resolve().is_relative_to(root.resolve())
        except OSError:
            inside = False
        if not inside:
            failures.append(f"fingerprint code was imported from outside the snapshot: {result['module']}")
        pinned = json.loads((root / 'evals/academic/golden_case_coverage.json').read_text(encoding='utf-8'))['dataset']['fingerprint']
        info['fingerprint'] = result['fingerprint']
        info['pinned_fingerprint'] = pinned
        if result['fingerprint'] != pinned:
            failures.append(f"dataset fingerprint {result['fingerprint']} != pinned {pinned}")

    if determinism:
        before = {n: sha(foundation, n) for n in COMPARED}
        again = run([sys.executable, 'pipeline.py', 'repro'], foundation)
        identical = not again.returncode and before == {n: sha(foundation, n) for n in COMPARED}
        info['byte_identical_regeneration'] = identical
        if not identical:
            failures.append('regeneration is not byte-identical')
    if run_tests:
        tests = run([sys.executable, '-m', 'pytest', 'tests', '-q', '-p', 'no:cacheprovider'], foundation)
        info['foundation_tests'] = tests.stdout.strip().splitlines()[-1] if tests.stdout.strip() else ''
        if tests.returncode:
            failures.append(f'Foundation tests failed inside the snapshot:\n{tests.stdout[-1500:]}')
    return failures, info


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--mode', choices=('index', 'head'), required=True,
                    help='index: Git index only (pre-commit). head: committed HEAD only (post-commit/CI).')
    ap.add_argument('--repo', type=Path, default=DEFAULT_REPO, help='repository to check (default: this repository)')
    ap.add_argument('--no-tests', action='store_true', help='skip the Foundation tests inside the snapshot')
    ap.add_argument('--no-determinism', action='store_true', help='skip the second regeneration')
    ap.add_argument('--keep', action='store_true', help='keep the isolated snapshot for inspection')
    args = ap.parse_args(argv)

    repo = args.repo.resolve()
    tmp = Path(tempfile.mkdtemp(prefix=f'foundation-{args.mode}-snapshot-'))
    failures, info = [], {}
    try:
        try:
            materialize(repo, args.mode, tmp)
        except (RuntimeError, OSError, ValueError, tarfile.TarError) as exc:
            failures.append(f'cannot build the {args.mode} snapshot from Git: {exc}')
        else:
            info['snapshot_files'] = sum(1 for p in tmp.rglob('*') if p.is_file())
            info['foundation_files'] = sum(1 for p in (tmp / FOUNDATION_REL).rglob('*') if p.is_file()) if (tmp / FOUNDATION_REL).is_dir() else 0
            failures, more = check_snapshot(tmp, repo, args.mode, run_tests=not args.no_tests, determinism=not args.no_determinism)
            info.update(more)
    finally:
        if args.keep:
            info['snapshot_kept_at'] = str(tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)
    report = {'status': 'PASS' if not failures else 'FAIL', 'mode': args.mode,
              'snapshot_source': 'Git index only' if args.mode == 'index' else 'committed HEAD (git archive)',
              'repository': str(repo), **info, 'failures': failures}
    print(json.dumps(report, indent=2))
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
