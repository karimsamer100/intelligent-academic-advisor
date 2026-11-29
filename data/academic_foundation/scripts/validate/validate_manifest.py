#!/usr/bin/env python3
from pathlib import Path
import sys
from jsonschema import Draft202012Validator
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ensure_repo_cwd, load_json, save_json, print_json

def main():
    ensure_repo_cwd(); schema=load_json('schemas/dataset_manifest.schema.json'); manifest=load_json('verified/dataset_manifest.json')
    errs=[e.message for e in Draft202012Validator(schema).iter_errors(manifest)]
    report={'status':'PASS' if not errs else 'FAILED','errors':errs}
    save_json('reports/manifest_validation_report.json',report); print_json(report)
    raise SystemExit(1 if errs else 0)
if __name__=='__main__': main()
