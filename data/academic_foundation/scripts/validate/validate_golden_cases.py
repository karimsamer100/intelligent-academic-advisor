#!/usr/bin/env python3
from __future__ import annotations
from pathlib import Path
from collections import Counter
import sys
from jsonschema import Draft202012Validator
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ensure_repo_cwd, load_json, source_registry_from_config, save_json, print_json

REQUIRED_CATEGORIES={
 'Eligibility':1,'Registration Load':1,'Graduation':1,'Graduation Project':1,'Field Training':1,
 'Electives':1,'Course Repeat':1,'Academic Standing':1,'Conflict / Unsupported':1
}

def main():
    ensure_repo_cwd(); cases=load_json('golden_tests/all_cases.json'); schema=load_json('schemas/golden_case.schema.json')
    v=Draft202012Validator(schema); src={x['source_id'] for x in source_registry_from_config()}
    errors=[]; warnings=[]
    ids=[x.get('test_id') for x in cases]
    for k,n in Counter(ids).items():
        if n>1: errors.append({'code':'DUPLICATE_TEST_ID','test_id':k})
    for c in cases:
        for e in v.iter_errors(c): errors.append({'code':'SCHEMA_VALIDATION','test_id':c.get('test_id'),'message':e.message})
        if c.get('source_id') not in src: errors.append({'code':'UNKNOWN_SOURCE','test_id':c.get('test_id'),'source_id':c.get('source_id')})
        if c.get('expected_human_review') and c.get('approval_status')=='APPROVED': warnings.append({'code':'HUMAN_REVIEW_CASE_APPROVED','test_id':c['test_id'],'message':'Allowed only if reviewer explicitly approved the expected escalation behavior.'})
    counts=Counter(x.get('category') for x in cases)
    for cat,minn in REQUIRED_CATEGORIES.items():
        if counts[cat]<minn: errors.append({'code':'MISSING_REQUIRED_CATEGORY','category':cat,'count':counts[cat]})
    report={'status':'PASS' if not errors else 'FAILED','case_count':len(cases),'approved_count':sum(x.get('approval_status')=='APPROVED' for x in cases),
            'blocked_or_review_cases':sum(bool(x.get('expected_human_review')) for x in cases),'category_counts':dict(counts),'errors':errors,'warnings':warnings}
    save_json('reports/golden_validation_report.json',report); print_json(report)
    raise SystemExit(1 if errors else 0)
if __name__=='__main__': main()
