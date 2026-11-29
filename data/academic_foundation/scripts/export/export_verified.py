#!/usr/bin/env python3
from __future__ import annotations
from pathlib import Path
from datetime import date
import hashlib, sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.coverage import summarize_coverage
from lib.common import ensure_repo_cwd, load_json, source_registry_from_config, save_json, write_csv, version, stable_json_hash, print_json

DATASETS=['courses','prerequisites','rule_coverage','academic_rules','program_requirements','elective_pools','uel_modules','uel_asu_mapping']

def main():
    ensure_repo_cwd(); conflicts=load_json('reports/conflicts.json'); active={c['conflict_id'] for c in conflicts if c['status'] in ('OPEN','IN_REVIEW','BLOCKED')}
    exported={}; source_ids=set(); exclusions={}; blocked_total=0
    for name in DATASETS:
        arr=load_json(f'normalized/{name}.json')
        safe=[]; reasons={}
        for x in arr:
            if x.get('approval_status')!='APPROVED':
                key=f"NOT_APPROVED:{x.get('approval_status')}"; reasons[key]=reasons.get(key,0)+1
                blocked_total+=x.get('approval_status')=='BLOCKED'; continue
            if set(x.get('conflict_ids',[])) & active:
                reasons['ACTIVE_CONFLICT']=reasons.get('ACTIVE_CONFLICT',0)+1; continue
            safe.append(x); source_ids.add(x.get('source_id'))
        exported[name]=safe; exclusions[name]={'total':len(arr),'exported':len(safe),'excluded':len(arr)-len(safe),'reasons':dict(sorted(reasons.items()))}
        save_json(f'verified/{name}.json',safe); write_csv(f'verified/{name}.csv',safe)
    all_sources=source_registry_from_config(); verified_sources=[x for x in all_sources if x['source_id'] in source_ids]
    save_json('verified/source_registry.json',verified_sources); write_csv('verified/source_registry.csv',verified_sources)
    coreq=[x for x in exported['prerequisites'] if x.get('rule_type')=='COREQUISITE']
    save_json('verified/corequisites.json',coreq); write_csv('verified/corequisites.csv',coreq)
    normalized_coverage=load_json('normalized/rule_coverage.json'); normalized_courses=[c for c in load_json('normalized/courses.json') if c.get('record_type','COURSE')=='COURSE']
    cov_counts=summarize_coverage(normalized_coverage); recorded={k:sum(v.values()) for k,v in cov_counts.items()}
    for kind,counts in cov_counts.items(): counts['NOT_RECORDED']=len(normalized_courses)-recorded[kind]
    save_json('reports/verified_export_exclusions.json',{'policy':'Only APPROVED records without an active conflict are exported.','datasets':exclusions})
    source_hash=hashlib.sha256(''.join(sorted(x['sha256'] for x in all_sources)).encode()).hexdigest()
    structural=load_json('reports/validation_report.json') if Path('reports/validation_report.json').exists() else {'structural_status':'UNKNOWN'}
    manifest={
      'dataset_version':version(),'created_at':date.today().isoformat(),'regulations':[2018,2023],'programs':['CESS','CAIE'],
      'source_count':len(all_sources),'course_count':len(load_json('normalized/courses.json')),'approved_course_count':len(exported['courses']),
      'approved_prerequisite_rule_count':len(exported['prerequisites']),'approved_academic_rule_count':len(exported['academic_rules']),
      'approved_program_requirement_count':len(exported['program_requirements']),'approved_elective_pool_count':len(exported['elective_pools']),
      'approved_uel_module_count':len(exported['uel_modules']),'approved_uel_mapping_count':len(exported['uel_asu_mapping']),
      'total_course_record_count':len(normalized_courses),'approved_rule_coverage_count':len(exported['rule_coverage']),
      'prerequisite_coverage':cov_counts['PREREQUISITE'],'corequisite_coverage':cov_counts['COREQUISITE'],
      'blocked_record_count':blocked_total,'excluded_record_counts':{k:v['excluded'] for k,v in exclusions.items()},
      'open_conflicts':len(active),'validation_status':structural.get('structural_status','UNKNOWN'),
      'release_status':'READY' if structural.get('structural_status')=='PASS' and not active and all(exported[x] for x in ['courses','prerequisites','academic_rules','program_requirements','elective_pools']) else 'BLOCKED',
      'release_eligible': bool(structural.get('structural_status')=='PASS' and not active and all(exported[x] for x in ['courses','prerequisites','academic_rules','program_requirements','elective_pools'])),
      'source_hash':source_hash,'dataset_hashes':{k:stable_json_hash(v) for k,v in exported.items()},
      'policy':'Only records with approval_status=APPROVED and no active conflict are exported. A BLOCKED release is expected until human academic review is completed.'
    }
    save_json('verified/dataset_manifest.json',manifest); print_json(manifest)
if __name__=='__main__': main()
