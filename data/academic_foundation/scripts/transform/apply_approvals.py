#!/usr/bin/env python3
from __future__ import annotations
from pathlib import Path
from datetime import date
import json, sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ensure_repo_cwd, load_json, load_yaml, save_json, p, print_json
from lib.common import source_by_id
from lib.coverage import apply_coverage_review, build_rule_coverage, parse_iso_date

DATASETS={
 'COURSE':('normalized/courses.json','course_id'),
 'PREREQUISITE':('normalized/prerequisites.json','prerequisite_rule_id'),
 'COVERAGE':('normalized/rule_coverage.json','coverage_id'),
 'ACADEMIC_RULE':('normalized/academic_rules.json','rule_id'),
 'PROGRAM_REQUIREMENT':('normalized/program_requirements.json','requirement_id'),
 'ELECTIVE_POOL':('normalized/elective_pools.json','pool_id'),
 'UEL_MODULE':('normalized/uel_modules.json','uel_module_id'),
 'UEL_MAPPING':('normalized/uel_asu_mapping.json','mapping_id'),
 'GOLDEN_CASE':('golden_tests/all_cases.json','test_id'),
}
ALLOWED={'EXTRACTED','SOURCE_VERIFIED','ACADEMICALLY_REVIEWED','APPROVED','BLOCKED','SUPERSEDED','PENDING_ACADEMIC_REVIEW'}


def parse_date(v,label):
    try: date.fromisoformat(v)
    except Exception: raise SystemExit(f'{label} must be YYYY-MM-DD: {v}')


def save_history(entry):
    hp=p('reports/conflict_resolution_history.jsonl'); hp.parent.mkdir(parents=True,exist_ok=True)
    with hp.open('a',encoding='utf-8') as f: f.write(json.dumps(entry,ensure_ascii=False)+'\n')


def load_sets():
    sets={}
    for et,(path,key) in DATASETS.items():
        arr=load_json(path); sets[et]=(arr,key,{x[key]:x for x in arr})
    return sets


def save_sets(sets):
    for et,(arr,key,index) in sets.items():
        save_json(DATASETS[et][0],arr)
    # Re-split golden tests after approvals.
    gold=sets['GOLDEN_CASE'][0]
    cats={
      'eligibility':lambda x:x.get('category')=='Eligibility',
      'prerequisites':lambda x:x.get('category') in ('Eligibility','Prerequisites'),
      'credit_rules':lambda x:x.get('category') in ('Registration Load','Credit Rules','Add/Drop','Withdrawal','Attendance','Assessment','Course Repeat','Academic Standing','Dismissal','Honours'),
      'graduation':lambda x:x.get('category') in ('Graduation','Graduation Project','Field Training'),
      'electives':lambda x:x.get('category')=='Electives',
      'special_cases':lambda x:x.get('category') in ('Academic Standing','Dismissal','Course Repeat','Honours'),
      'conflicts_and_unsupported':lambda x:bool(x.get('expected_human_review')) or 'Conflict' in str(x.get('category','')),
    }
    for fn,pred in cats.items(): save_json(f'golden_tests/{fn}.json',[x for x in gold if pred(x)])


def main():
    ensure_repo_cwd(); cfg=load_yaml('configs/approvals.yaml') or {}; sets=load_sets()
    conflicts=load_json('reports/conflicts.json'); cindex={x['conflict_id']:x for x in conflicts}
    resolved=0; patched=0; approved=0

    for dec in cfg.get('conflict_resolutions',[]):
        cid=dec.get('conflict_id'); c=cindex.get(cid)
        if not c: raise SystemExit(f'Unknown conflict_id {cid}')
        for k in ('resolution','resolved_by','resolved_at'):
            if not dec.get(k): raise SystemExit(f'{cid}: missing {k}')
        parse_date(dec['resolved_at'],f'{cid}.resolved_at')
        old_status=c['status']; c['status']=dec.get('status','RESOLVED')
        if c['status']!='RESOLVED': raise SystemExit(f'{cid}: conflict resolution status must be RESOLVED')
        c['resolution']=dec['resolution']; c['resolved_by']=dec['resolved_by']; c['resolved_at']=dec['resolved_at']
        if 'final_value' in dec: c['final_value']=dec['final_value']
        if dec.get('authoritative_source_id'): c['authoritative_source_id']=dec['authoritative_source_id']
        for upd in dec.get('updates',[]):
            et=upd.get('entity_type'); eid=upd.get('entity_id'); patch=upd.get('patch',{})
            if et not in sets or eid not in sets[et][2]: raise SystemExit(f'{cid}: unknown update target {et} {eid}')
            rec=sets[et][2][eid]
            for k,v in patch.items(): rec[k]=v
            if rec.get('approval_status')=='BLOCKED': rec['approval_status']='SOURCE_VERIFIED'
            if rec.get('verification_status')=='NEEDS_VERIFICATION': rec['verification_status']='SOURCE_VERIFIED'
            patched+=1
        save_history({'conflict_id':cid,'previous_status':old_status,**dec})
        resolved+=1

    # Coverage is a pure function of rule rows + conflict state, so rebuild it after
    # conflict resolutions (only ACTIVE conflicts block); reviews/approvals from the
    # YAML are then re-applied on top, keeping regeneration deterministic.
    from lib.coverage import coverage_id
    rebuilt=build_rule_coverage(sets['COURSE'][0],sets['PREREQUISITE'][0],conflicts,load_yaml('configs/coverage.yaml')['rule_coverage'])
    sets['COVERAGE']=(rebuilt,'coverage_id',{x['coverage_id']:x for x in rebuilt})
    sources=source_by_id()
    # Recorded human coverage reviews (the only way to reach COMPLETE_NO_RULES).
    reviewed=0
    for rev in cfg.get('coverage_reviews',[]) or []:
        cov_id=coverage_id(rev.get('relation_kind'),rev.get('course_id')) if rev.get('relation_kind') in ('PREREQUISITE','COREQUISITE') else None
        rec=sets['COVERAGE'][2].get(cov_id)
        if rec is None: raise SystemExit(f"coverage review targets unknown coverage record {rev.get('course_id')}/{rev.get('relation_kind')}")
        apply_coverage_review(rec,rev,sources); reviewed+=1

    # Determine which conflict IDs remain active after resolution.
    active={c['conflict_id'] for c in conflicts if c['status'] in ('OPEN','IN_REVIEW','BLOCKED')}
    # A resolved conflict no longer blocks its records: keep it visible as
    # resolved_conflict_ids, and leave only active ones in conflict_ids (consumers
    # treat any conflict_ids entry as an active conflict and fail closed).
    for et,(arr,key,index) in sets.items():
        for rec in arr:
            ids=rec.get('conflict_ids')
            if not ids: continue
            done=[x for x in ids if x not in active]
            if done:
                rec['conflict_ids']=[x for x in ids if x in active]
                rec['resolved_conflict_ids']=sorted(set(rec.get('resolved_conflict_ids',[]))|set(done))
    for dec in cfg.get('approvals',[]):
        et=dec.get('entity_type'); eid=dec.get('entity_id'); status=dec.get('status','APPROVED')
        if et not in sets: raise SystemExit(f'Unsupported entity_type {et}')
        rec=sets[et][2].get(eid)
        if rec is None: raise SystemExit(f'Unknown {et} {eid}')
        if status not in ('ACADEMICALLY_REVIEWED','APPROVED','SUPERSEDED'): raise SystemExit(f'Invalid human status {status} for {et} {eid}')
        if not dec.get('approved_by') or not dec.get('approved_at'): raise SystemExit(f'{et} {eid}: approved_by and approved_at required')
        parse_date(dec['approved_at'],f'{et} {eid}.approved_at')
        if dec['approved_at'] is not None: parse_iso_date(dec['approved_at'],f'{et} {eid}.approved_at')
        if et=='COVERAGE' and status in ('ACADEMICALLY_REVIEWED','APPROVED'):
            if rec.get('coverage_status') not in ('COMPLETE_WITH_RULES','COMPLETE_NO_RULES'):
                raise SystemExit(f"{et} {eid}: a {rec.get('coverage_status')} coverage record cannot be approved; complete the coverage review first")
            if rec.get('coverage_status')=='COMPLETE_NO_RULES' and not (rec.get('reviewed_by') and rec.get('reviewed_at')):
                raise SystemExit(f'{et} {eid}: COMPLETE_NO_RULES needs a recorded coverage review before approval')
            if status=='APPROVED':
                rule_index=sets['PREREQUISITE'][2]
                unapproved=[rid for rid in rec.get('rule_ids',[]) if rule_index.get(rid,{}).get('approval_status')!='APPROVED']
                if unapproved:
                    raise SystemExit(f'{et} {eid}: cannot approve coverage while its rule rows are not APPROVED: {unapproved}')
        unresolved=set(rec.get('conflict_ids',[])) & active
        if unresolved and status in ('ACADEMICALLY_REVIEWED','APPROVED'):
            raise SystemExit(f'{et} {eid}: unresolved conflicts prevent approval: {sorted(unresolved)}')
        if rec.get('approval_status')=='BLOCKED' and not rec.get('conflict_ids'):
            raise SystemExit(f'{et} {eid}: record remains BLOCKED for a non-conflict reason; fix data first')
        rec['approval_status']=status; rec['approved_by']=dec['approved_by']; rec['approved_at']=dec['approved_at']
        rec['planner_usable']=status=='APPROVED' if 'planner_usable' in rec else rec.get('planner_usable')
        if dec.get('note'): rec['approval_note']=dec['note']
        approved+=1

    save_json('reports/conflicts.json',conflicts)
    from lib.common import write_csv
    write_csv('reports/conflicts.csv',conflicts)
    save_sets(sets)
    report={'status':'PASS','conflicts_resolved':resolved,'records_patched':patched,'human_status_updates':approved,'coverage_reviews_applied':reviewed,
            'remaining_active_conflicts':sum(c['status'] in ('OPEN','IN_REVIEW','BLOCKED') for c in conflicts)}
    save_json('reports/apply_approvals_report.json',report); print_json(report)

if __name__=='__main__': main()
