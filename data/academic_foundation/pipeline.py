#!/usr/bin/env python3
from __future__ import annotations
from pathlib import Path
import argparse, subprocess, sys
ROOT=Path(__file__).resolve().parent

def run(*parts):
    cmd=[sys.executable,*parts]
    print('+',' '.join(str(x) for x in cmd), flush=True)
    subprocess.check_call(cmd,cwd=ROOT)

def main():
    ap=argparse.ArgumentParser(description='Academic Data Foundation reproducible pipeline')
    ap.add_argument('command',choices=['check-sources','extract','transform','rag','approve','validate','reports','export','sqlite','all','release','repro','sync-backend','check-repro'],
                    help='repro: regenerate and validate everything that does not need the source PDFs (clean-clone safe). '
                         'sync-backend: copy the regenerated normalized datasets into the tracked data/academic/ tree. '
                         'check-repro: strict clean-snapshot proof (Git index or HEAD only, never the working tree).')
    ap.add_argument('--mode',choices=['index','head'],default='index',help='check-repro only: snapshot from the Git index (pre-commit) or committed HEAD')
    a=ap.parse_args()
    if a.command in ('check-sources',): run('scripts/extract/extract_sources.py','--inventory-only','--fail-on-change')
    if a.command in ('extract','all','release'):
        run('scripts/extract/extract_sources.py','--fail-on-change'); run('scripts/extract/build_source_review_queue.py')
    if a.command in ('transform','all','release','repro'):
        run('scripts/transform/build_normalized.py'); run('scripts/transform/build_dependency_graph.py')
    if a.command in ('rag','all','release'): run('scripts/transform/build_rag_manifest.py')
    if a.command in ('approve','release','repro'): run('scripts/transform/apply_approvals.py')
    if a.command in ('validate','all','release'):
        run('scripts/validate/validate_data.py'); run('scripts/validate/validate_golden_cases.py')
    if a.command=='repro':
        # Same contract validation without the (large, untracked) source PDFs.
        run('scripts/validate/validate_data.py','--skip-source-files'); run('scripts/validate/validate_golden_cases.py')
    if a.command in ('reports','all','release','repro'):
        run('scripts/export/build_reports.py'); run('scripts/export/build_data_dictionary.py')
    if a.command in ('export','all','release','repro'):
        run('scripts/export/export_verified.py'); run('scripts/validate/validate_manifest.py')
    if a.command in ('sqlite','all','release'):
        run('scripts/export/export_sqlite.py','--mode','normalized','--out','reports/development_dataset.sqlite')
        run('scripts/export/export_sqlite.py','--mode','verified','--out','verified/runtime.sqlite')
    if a.command in ('all','release'):
        run('scripts/validate/run_tests.py'); run('scripts/export/build_package_manifest.py')
    if a.command=='sync-backend': run('scripts/export/sync_backend.py')
    if a.command=='check-repro': run('scripts/validate/check_reproducibility.py','--mode',a.mode)
if __name__=='__main__': main()
