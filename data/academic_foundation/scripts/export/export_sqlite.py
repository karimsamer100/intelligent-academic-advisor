#!/usr/bin/env python3
from pathlib import Path
import sqlite3, json, csv, argparse

def j(p): return json.loads(Path(p).read_text(encoding='utf-8'))
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--mode',choices=['verified','normalized'],default='verified'); ap.add_argument('--out',default='verified/runtime.sqlite'); a=ap.parse_args()
    db=Path(a.out); db.parent.mkdir(parents=True,exist_ok=True)
    if db.exists(): db.unlink()
    con=sqlite3.connect(db); con.executescript(Path('schemas/database.sql').read_text(encoding='utf-8'))
    with open('normalized/source_registry.csv',encoding='utf-8-sig') as f:
        for s in csv.DictReader(f):
            con.execute('INSERT INTO sources(source_id,file_name,document_type,effective_year,version,official_status,relative_path,page_count,sha256,used_for_structured_data,used_for_rag) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                        (s['source_id'],s['file_name'],s['document_type'],int(s['effective_year']) if s['effective_year'] else None,s['version'] or None,s['official_status'],s['relative_path'],int(s['page_count']) if s['page_count'] else None,s['sha256'],1 if s['used_for_structured_data']=='True' else 0,1 if s['used_for_rag']=='True' else 0))
    base='verified' if a.mode=='verified' else 'normalized'
    courses=j(f'{base}/courses.json')
    for x in courses:
        con.execute('INSERT INTO courses VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(x['course_id'],x['regulation'],x['program'],x['course_code'],x['course_name'],x['credit_hours'],x.get('semester'),x.get('course_type'),x.get('concentration_or_track'),x['source_id'],x.get('source_page'),x['approval_status']))
    prereqs=j(f'{base}/prerequisites.json')
    for x in prereqs:
        con.execute('INSERT INTO prerequisite_rules VALUES(?,?,?,?,?,?,?)',(x['prerequisite_rule_id'],x['course_id'],x['rule_type'],json.dumps(x['expression']),x['source_id'],x.get('source_page'),x['approval_status']))
    for x in j(f'{base}/rule_coverage.json'):
        con.execute('INSERT INTO rule_coverage VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(x['coverage_id'],x['course_id'],x['relation_kind'],x['coverage_status'],x['coverage_basis'],json.dumps(x['rule_ids']),x.get('evidence_note'),x.get('source_id'),x.get('source_page'),x.get('reviewed_by'),x.get('reviewed_at'),x['approval_status']))
    rules=j(f'{base}/academic_rules.json')
    for x in rules:
        con.execute('INSERT INTO academic_rules VALUES(?,?,?,?,?,?,?,?,?)',(x['rule_id'],x['regulation'],x['program'],x['rule_type'],json.dumps(x['conditions']),json.dumps(x['result']),x['source_id'],x.get('source_page'),x['approval_status']))
    reqs=j(f'{base}/program_requirements.json')
    for x in reqs:
        con.execute('INSERT INTO program_requirements VALUES(?,?,?,?,?,?,?,?,?)',(x['requirement_id'],x['regulation'],x['program'],x['requirement_type'],x['requirement_group'],json.dumps(x),x['source_id'],x.get('source_page'),x['approval_status']))
    pools=j(f'{base}/elective_pools.json')
    for x in pools:
        con.execute('INSERT INTO elective_pools VALUES(?,?,?,?,?,?,?)',(x['pool_id'],x['regulation'],x['program'],x['pool_name'],json.dumps(x),x['source_id'],x['approval_status']))
    uel_modules=j('normalized/uel_modules.json')
    uel_mappings=j('normalized/uel_asu_mapping.json')
    if a.mode=='verified':
        uel_modules=[x for x in uel_modules if x.get('approval_status')=='APPROVED']
        uel_mappings=[x for x in uel_mappings if x.get('approval_status')=='APPROVED']
    for x in uel_modules:
        con.execute('INSERT INTO uel_modules VALUES(?,?,?,?,?,?,?,?,?)',(x['uel_module_id'],x['regulation'],x['module_code'],x['module_name'],x['credits'],x['level'],json.dumps(x),x['source_id'],x['approval_status']))
    for x in uel_mappings:
        con.execute('INSERT INTO uel_asu_mapping VALUES(?,?,?,?,?,?,?,?)',(x['mapping_id'],x['regulation'],x['uel_module_id'],x['asu_course_id'],x['mapping_type'],x['weight_percent'],x['source_id'],x['approval_status']))
    for x in j('reports/conflicts.json'):
        con.execute('INSERT INTO conflicts VALUES(?,?,?,?,?,?,?,?)',(x['conflict_id'],x['regulation'],x['entity_type'],x['entity_id'],x['field'],x['severity'],x['status'],json.dumps(x)))
    con.commit(); con.close(); print(db)
if __name__=='__main__': main()
