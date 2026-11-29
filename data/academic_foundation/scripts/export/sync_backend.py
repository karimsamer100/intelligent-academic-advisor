#!/usr/bin/env python3
"""Copy the regenerated normalized datasets into the tracked backend tree.

``data/academic/`` is what the backend loads and what the dataset fingerprint pins.  This
copy is the only supported way to update it, so it never drifts from the pipeline output.
Only the JSON datasets the adapter consumes (and the schemas that already live there) are
copied, byte for byte.
"""
from __future__ import annotations
from pathlib import Path
import json
import shutil
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ROOT, ensure_repo_cwd, print_json

DATASETS = ('academic_rules', 'corequisites', 'courses', 'elective_pools', 'prerequisites', 'program_requirements',
            'rule_coverage', 'source_registry', 'uel_asu_mapping', 'uel_modules')
SCHEMAS = ('rule_coverage.schema.json',)


def _publish(src, dest, label):
    """Copy only when the JSON content differs (line endings alone never count as a change)."""
    new = json.loads(src.read_text(encoding='utf-8'))  # refuse to publish unreadable data
    if dest.is_file() and json.loads(dest.read_text(encoding='utf-8')) == new:
        return []
    shutil.copyfile(src, dest)
    return [label]


def main():
    ensure_repo_cwd()
    target = ROOT.parent / 'academic'
    if not (target / 'normalized').is_dir():
        raise SystemExit(f'tracked backend tree not found: {target}')
    copied = []
    for name in DATASETS:
        src = ROOT / 'normalized' / f'{name}.json'
        if not src.is_file():
            raise SystemExit(f'missing generated dataset {src}; run `python pipeline.py repro` first')
        copied += _publish(src, target / 'normalized' / f'{name}.json', f'normalized/{name}.json')
    (target / 'schemas').mkdir(exist_ok=True)
    existing = {p.name for p in (target / 'schemas').glob('*.schema.json')}
    for name in sorted(existing | set(SCHEMAS)):
        src = ROOT / 'schemas' / name
        if src.is_file():
            copied += _publish(src, target / 'schemas' / name, f'schemas/{name}')
    print_json({'status': 'PASS', 'updated': copied, 'unchanged_files_skipped': True})


if __name__ == '__main__':
    main()
