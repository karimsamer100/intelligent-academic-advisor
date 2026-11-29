#!/usr/bin/env python3
"""Compare backend/planner outputs against APPROVED golden cases.

Input JSON format:
[{"test_id":"GT18-001","result":{...}}, ...]
By default only APPROVED golden cases are executed. Use --include-unapproved for development diagnostics.
"""
from __future__ import annotations
from pathlib import Path
import argparse, json, sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ensure_repo_cwd, load_json, save_json, print_json

def canonical(v): return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'))
def main():
    ensure_repo_cwd(); ap=argparse.ArgumentParser(); ap.add_argument('outputs'); ap.add_argument('--include-unapproved',action='store_true'); a=ap.parse_args()
    cases=load_json('golden_tests/all_cases.json'); outputs=json.loads(Path(a.outputs).read_text(encoding='utf-8')); by={x['test_id']:x['result'] for x in outputs}
    selected=[x for x in cases if a.include_unapproved or x.get('approval_status')=='APPROVED']
    results=[]
    for c in selected:
        if c['test_id'] not in by: results.append({'test_id':c['test_id'],'status':'MISSING_OUTPUT'}); continue
        ok=canonical(by[c['test_id']])==canonical(c['expected_result'])
        results.append({'test_id':c['test_id'],'status':'PASS' if ok else 'FAIL','expected':c['expected_result'],'actual':by[c['test_id']]})
    report={'status':'PASS' if results and all(x['status']=='PASS' for x in results) else ('NO_APPROVED_CASES' if not results else 'FAILED'),
            'selected_cases':len(selected),'passed':sum(x['status']=='PASS' for x in results),'failed':sum(x['status']=='FAIL' for x in results),'missing':sum(x['status']=='MISSING_OUTPUT' for x in results),'details':results}
    save_json('reports/planner_golden_execution_report.json',report); print_json({k:v for k,v in report.items() if k!='details'})
    raise SystemExit(0 if report['status'] in ('PASS','NO_APPROVED_CASES') else 1)
if __name__=='__main__': main()
