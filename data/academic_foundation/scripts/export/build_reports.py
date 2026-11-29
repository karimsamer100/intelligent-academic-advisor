#!/usr/bin/env python3
from __future__ import annotations
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ensure_repo_cwd, load_json, source_registry_from_config, write_csv, save_json, print_json

ENTITIES=[('COURSE','normalized/courses.json','course_id'),('PREREQUISITE','normalized/prerequisites.json','prerequisite_rule_id'),('COVERAGE','normalized/rule_coverage.json','coverage_id'),('ACADEMIC_RULE','normalized/academic_rules.json','rule_id'),('PROGRAM_REQUIREMENT','normalized/program_requirements.json','requirement_id'),('ELECTIVE_POOL','normalized/elective_pools.json','pool_id'),('UEL_MODULE','normalized/uel_modules.json','uel_module_id'),('UEL_MAPPING','normalized/uel_asu_mapping.json','mapping_id'),('GOLDEN_CASE','golden_tests/all_cases.json','test_id')]

def main():
    ensure_repo_cwd(); conflicts=load_json('reports/conflicts.json'); active=[x for x in conflicts if x['status'] in ('OPEN','IN_REVIEW','BLOCKED')]
    approval=[]; unresolved=[]
    for et,path,idf in ENTITIES:
        for r in load_json(path):
            approval.append({'entity_type':et,'entity_id':r[idf],'regulation':r.get('regulation'),'program':r.get('program') or r.get('asu_program'),
                             'approval_status':r.get('approval_status'),'critical_for_planner':r.get('critical_for_planner', et in ('COURSE','PREREQUISITE','COVERAGE','ACADEMIC_RULE','PROGRAM_REQUIREMENT','ELECTIVE_POOL')),
                             'source_id':r.get('source_id'),'approved_by':r.get('approved_by'),'approved_at':r.get('approved_at'),'conflict_ids':r.get('conflict_ids',[]),'notes':r.get('notes')})
            if r.get('approval_status')=='BLOCKED':
                unresolved.append({'item_type':'BLOCKED_ENTITY','entity_type':et,'entity_id':r[idf],'regulation':r.get('regulation'),'issue':'Record is blocked from runtime use','status':'BLOCKED','source_1':r.get('source_file'),'source_2':'','required_action':'Resolve the linked academic ambiguity/conflict, update data, then obtain human academic approval.'})
    for c in active:
        unresolved.append({'item_type':'CONFLICT','entity_type':c['entity_type'],'entity_id':c['entity_id'],'regulation':c['regulation'],'issue':f"{c['field']}: {c.get('value_1')} <> {c.get('value_2')}",
                           'status':c['status'],'source_1':f"{c.get('source_1_file')} p.{c.get('source_1_page')}",'source_2':f"{c.get('source_2_file')} p.{c.get('source_2_page')}",
                           'required_action':c.get('notes') or 'Academic reviewer must resolve; do not guess.'})
    # Rule-coverage review queue: every coverage record that is not a complete statement.
    names={c['course_id']:c['course_name'] for c in load_json('normalized/courses.json')}
    queue=[{'coverage_id':c['coverage_id'],'course_id':c['course_id'],'course_code':c.get('course_code'),'course_name':names.get(c['course_id']),
            'regulation':c['regulation'],'program':c['program'],'relation_kind':c['relation_kind'],'coverage_status':c['coverage_status'],
            'reason':c.get('evidence_note'),'source_id':c.get('source_id'),'source_file':c.get('source_file'),'source_page':c.get('source_page'),
            'conflict_ids':c.get('conflict_ids',[]),
            'required_action':'Review the cited source page. Record a coverage_reviews entry in configs/approvals.yaml (explicit "none" statement, or the missing rule). Do not infer from absence.'}
           for c in load_json('normalized/rule_coverage.json') if c['coverage_status'] in ('UNKNOWN','INCOMPLETE','UNSUPPORTED')]
    queue.sort(key=lambda r:r['coverage_id'])
    save_json('reports/rule_coverage_review_queue.json',queue); write_csv('reports/rule_coverage_review_queue.csv',queue)
    write_csv('reports/approval_report.csv',approval)
    write_csv('reports/unresolved_items.csv',unresolved)
    authority=[]
    for s in source_registry_from_config():
        authority.append({'source_id':s['source_id'],'file_name':s['file_name'],'authority_level':s.get('authority_level'),'authority_precedence':s.get('authority_precedence'),
                          'official_status':s.get('official_status'),'project_role':s.get('project_role'),'project_priority':s.get('project_priority'),
                          'duplicate_or_superseded_by':s.get('duplicate_or_superseded_by'),'used_for_structured_data':s.get('used_for_structured_data'),'used_for_rag':s.get('used_for_rag'),
                          'notes':s.get('notes')})
    write_csv('reports/source_authority_report.csv',authority)
    review=[{'review_item_id':c['conflict_id'],'regulation':c['regulation'],'entity_type':c['entity_type'],'entity_id':c['entity_id'],'field':c['field'],'severity':c['severity'],
             'question':f"Which value is authoritative for {c['entity_id']} / {c['field']}?",'option_1':c.get('value_1'),'source_1':f"{c.get('source_1_file')} p.{c.get('source_1_page')}",
             'option_2':c.get('value_2'),'source_2':f"{c.get('source_2_file')} p.{c.get('source_2_page')}",'decision':'','reviewer':'','review_date':'','notes':''} for c in active]
    write_csv('reports/academic_review_decisions_template.csv',review)
    summary={'active_conflicts':len(active),'blocked_entities':sum(x['approval_status']=='BLOCKED' for x in approval),'approval_records':len(approval),'academically_approved':sum(x['approval_status']=='APPROVED' for x in approval),
             'coverage_review_items':len(queue),'sources_pending_precedence_confirmation':sum(s.get('authority_precedence')=='PENDING_ACADEMIC_CONFIRMATION' for s in source_registry_from_config())}
    save_json('reports/review_summary.json',summary); print_json(summary)
if __name__=='__main__': main()
