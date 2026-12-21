#!/usr/bin/env python3
from __future__ import annotations
from collections import defaultdict
from pathlib import Path
import json, sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ensure_repo_cwd, load_json, load_yaml, source_by_file, source_registry_from_config, save_json, write_csv, stable_json_hash, print_json
from lib.coverage import build_rule_coverage, summarize_coverage


def clean_none(v):
    return None if v in ('', None) else v


def status_from_verification(v, has_conflict=False):
    s=str(v or '').upper()
    if has_conflict or 'NEEDS VERIFICATION' in s or 'INCOMPLETE' in s or 'BLOCKED' in s:
        return 'BLOCKED'
    return 'SOURCE_VERIFIED'


def build_courses(draft, conflicts, src_file):
    conflict_map=defaultdict(list)
    for c in conflicts:
        if c['entity_type']=='COURSE': conflict_map[(c['regulation'],c['entity_id'])].append(c['conflict_id'])
    out=[]
    for c in draft['courses']:
        cfids=conflict_map.get((c['regulation'],c['course_code']),[])
        source=src_file.get(c['source_file'])
        st=status_from_verification(c.get('data_status') or c.get('source_verification_status'), bool(cfids))
        out.append({
            'course_id':c['course_id'],'regulation':c['regulation'],'program':c['program'],'record_type':c.get('record_type','COURSE'),
            'course_code':c['course_code'],'course_name':c['course_name'],'credit_hours':c.get('credit_hours'),'ects':c.get('ects'),'swl':c.get('swl'),
            'lecture_hours':c.get('lecture_hours'),'tutorial_hours':c.get('tutorial_hours'),'lab_hours':c.get('lab_hours'),'total_contact_hours':c.get('total_contact_hours'),
            'semester':c.get('semester'),'course_type':c.get('course_type'),'concentration_or_track':c.get('concentration'),
            'prerequisites_text':clean_none(c.get('prerequisites_text')),'co_requisites_text':clean_none(c.get('co_requisites_text')),
            'source_id':source['source_id'] if source else None,'source_file':c.get('source_file'),'source_page':c.get('source_page_pdf'),
            'source_page_printed':clean_none(c.get('source_page_printed')),'section_if_known':None,
            'extraction_method':'CURATED_SOURCE_TABLE_EXTRACTION','verification_status':'SOURCE_VERIFIED' if st!='BLOCKED' else 'NEEDS_VERIFICATION',
            'approval_status':st,'approved_by':None,'approved_at':None,'conflict_ids':cfids,
            'development_candidate':bool(c.get('planner_ready',True)),'planner_usable':False,
            'notes':clean_none(c.get('notes')) or clean_none(c.get('source_verification_status'))
        })
    return out


def build_prereqs(draft, courses, conflicts, src_file):
    course_by_id={c['course_id']:c for c in courses}
    cconf=defaultdict(list)
    for c in conflicts:
        if c['entity_type']=='COURSE' and c['field'] in ('prerequisites','co_requisites'):
            cconf[(c['regulation'],c['entity_id'])].append(c['conflict_id'])
    groups=defaultdict(list)
    for r in draft['prerequisite_relations']:
        groups[(r['course_id'],r['relation_type'])].append(r)
    out=[]
    for (course_id,rtype), rels in sorted(groups.items()):
        course=course_by_id.get(course_id)
        if not course: continue
        conditions=[]
        for r in rels:
            if rtype=='PREREQUISITE':
                if r.get('prerequisite_course_id') and r.get('allow_concurrent'):
                    # "X or concurrent": passed before, or taken in the same term.
                    conditions.append({'type':'OR','conditions':[
                        {'type':'COURSE_PASSED','course_id':r['prerequisite_course_id'],'course_code':r.get('prerequisite_code')},
                        {'type':'CONCURRENT_COURSE','course_id':r['prerequisite_course_id'],'course_code':r.get('prerequisite_code')}]})
                elif r.get('prerequisite_course_id'):
                    conditions.append({'type':'COURSE_PASSED','course_id':r['prerequisite_course_id'],'course_code':r.get('prerequisite_code')})
                else:
                    conditions.append({'type':'UNRESOLVED_CONDITION','reason':f"Unresolved prerequisite reference: {r.get('prerequisite_code')}"})
            elif rtype=='CONDITIONAL_PREREQUISITE':
                conditions.append({'type':'CONDITIONAL_COURSE_PASSED','course_id':clean_none(r.get('prerequisite_course_id')),
                                   'course_code':clean_none(r.get('prerequisite_code')),'external_reference':not bool(r.get('prerequisite_course_id')),
                                   'condition_note':clean_none(r.get('condition_note'))})
            elif rtype=='ENTRY_REQUIREMENT':
                conditions.append({'type':'ENTRY_REQUIREMENT','code':clean_none(r.get('prerequisite_code'))})
            elif rtype=='COREQUISITE':
                conditions.append({'type':'CONCURRENT_COURSE','course_id':clean_none(r.get('prerequisite_course_id')),'course_code':clean_none(r.get('prerequisite_code'))})
        cfids=cconf.get((course['regulation'],course['course_code']),[])
        # A source expression that ends in a dangling AND/OR is truncated: keep it fail-closed.
        if str(course.get('prerequisites_text') or '').rstrip().upper().endswith((' AND',' OR')):
            if not any(x.get('type')=='UNRESOLVED_CONDITION' for x in conditions):
                conditions.append({'type':'UNRESOLVED_CONDITION','reason':'Supplied official source ends the prerequisite expression after AND; second prerequisite is missing.'})
        root_type='OR' if any(str(r.get('logic','')).upper() in ('ANY','OR') for r in rels) else 'AND'
        expression=conditions[0] if len(conditions)==1 else {'type':root_type,'conditions':conditions}
        source=src_file.get(rels[0]['source_file'])
        blocked=bool(cfids) or any(x.get('type')=='UNRESOLVED_CONDITION' for x in conditions)
        notes='; '.join(sorted({str(r.get('notes')) for r in rels if r.get('notes')})) or None
        out.append({
            'prerequisite_rule_id':f"PRE-{course_id}" if rtype!='COREQUISITE' else f"COREQ-{course_id}",
            'course_id':course_id,'regulation':course['regulation'],'program':course['program'],'rule_type':rtype,
            'expression':expression,'source_text':course.get('prerequisites_text') if rtype!='COREQUISITE' else course.get('co_requisites_text'),
            'source_id':source['source_id'] if source else None,'source_file':rels[0]['source_file'],'source_page':rels[0].get('source_page_pdf'),
            'section_if_known':None,'extraction_method':'CURATED_RELATION_EXTRACTION','verification_status':'NEEDS_VERIFICATION' if blocked else 'SOURCE_VERIFIED',
            'approval_status':'BLOCKED' if blocked else 'SOURCE_VERIFIED','approved_by':None,'approved_at':None,'conflict_ids':cfids,
            'critical_for_planner':True,'development_candidate':all(bool(r.get('integration_ready',r.get('planner_ready',True))) for r in rels),
            'planner_usable':False,'notes':notes
        })
    return out


def build_rules(draft, conflicts, src_file):
    conflict_map=defaultdict(list)
    for c in conflicts:
        if c['entity_type']=='ACADEMIC_RULE': conflict_map[c['entity_id']].append(c['conflict_id'])
    out=[]
    for r in draft['academic_rules']:
        source=src_file.get(r['source_file']); cfids=conflict_map.get(r['rule_id'],[])
        blocked=bool(cfids) or 'NEEDS VERIFICATION' in str(r.get('verification_status','')).upper()
        out.append({
            'rule_id':r['rule_id'],'regulation':r['regulation'],
            'program':('CESS' if str(r.get('program_scope'))=='CESS' else 'CAIE' if str(r.get('program_scope'))=='CAIE' else
                       'INTERDISCIPLINARY_MAJORS' if 'Inter-disciplinary' in str(r.get('program_scope')) else
                       'SPECIALIZED_PROGRAMS' if 'Specialized' in str(r.get('program_scope')) else 'ALL_FOE'),
            'rule_type':r['rule_type'],'conditions':r.get('conditions',{}),'result':r.get('result',{}),
            'source_text':{'condition':r.get('condition'),'threshold_or_value':r.get('threshold_or_value'),'unit':r.get('unit'),'effect':r.get('effect')},
            'source_id':source['source_id'] if source else None,'source_file':r['source_file'],'source_page':r.get('source_page_pdf'),'section_if_known':None,
            'extraction_method':'CURATED_RULE_STRUCTURING','verification_status':'NEEDS_VERIFICATION' if blocked else 'SOURCE_VERIFIED',
            'approval_status':'BLOCKED' if blocked else 'SOURCE_VERIFIED','approved_by':None,'approved_at':None,
            'critical_for_planner':bool(r.get('critical_for_planner',True)),'planner_usable':False,'conflict_ids':cfids,'notes':clean_none(r.get('notes'))
        })
    return out


def build_requirements(draft, conflicts, src_file):
    conflict_map=defaultdict(list)
    for c in conflicts:
        if c['entity_type']=='PROGRAM_REQUIREMENT': conflict_map[c['entity_id']].append(c['conflict_id'])
    out=[]
    for r in draft['program_requirements']:
        source=src_file.get(r['source_file'])
        cfids=[]
        # The CAIE technical elective credit conflict affects the total-credit requirements.
        if r['regulation']==2023 and r.get('requirement_type') in ('TECHNICAL_ELECTIVE_CREDITS','TECHNICAL_ELECTIVE_CREDITS_IMPLIED'):
            cfids=conflict_map.get('CAIE_TECHNICAL_ELECTIVES',[])
        blocked=bool(cfids) or 'NEEDS VERIFICATION' in str(r.get('verification_status','')).upper()
        out.append({
            'requirement_id':r['requirement_id'],'regulation':r['regulation'],'program':r['program'],'requirement_type':r['requirement_type'],
            'requirement_group':r['requirement_group'],'required_courses':r.get('required_courses',[]),'required_credit_hours':r.get('required_credit_hours'),
            'min_value':r.get('min_value',r.get('minimum_value')),'max_value':r.get('max_value',r.get('maximum_value')),'unit':r.get('unit'),
            'min_courses':r.get('min_courses'),'max_courses':r.get('max_courses'),'elective_pool_id':r.get('elective_pool_id'),
            'conditions':r.get('conditions',{}),'selection_rule_text':r.get('selection_rule_text') or r.get('logic_or_selection_rule'),
            'source_id':source['source_id'] if source else None,'source_file':r['source_file'],'source_page':r.get('source_page_pdf'),'section_if_known':None,
            'extraction_method':'CURATED_REQUIREMENT_STRUCTURING','verification_status':'NEEDS_VERIFICATION' if blocked else 'SOURCE_VERIFIED',
            'approval_status':'BLOCKED' if blocked else 'SOURCE_VERIFIED','approved_by':None,'approved_at':None,'planner_usable':False,
            'conflict_ids':cfids,'notes':clean_none(r.get('notes'))
        })
    return out


def build_pools(draft, conflicts, src_file):
    out=[]
    caie_conf=[c['conflict_id'] for c in conflicts if c['entity_type']=='PROGRAM_REQUIREMENT' and c['entity_id']=='CAIE_TECHNICAL_ELECTIVES']
    for seed in draft['elective_pool_definitions']:
        x=json.loads(json.dumps(seed))
        source=src_file.get(x.get('source_file'))
        x['source_id']=source['source_id'] if source else x.get('source_id')
        x['approved_by']=None; x['approved_at']=None; x['planner_usable']=False
        if x['regulation']==2023:
            x['conflict_ids']=caie_conf if (x['pool_type'] in ('PROGRAM_TECHNICAL_ELECTIVES','CONCENTRATION')) else []
            if x['conflict_ids']:
                x['approval_status']='BLOCKED'; x['verification_status']='NEEDS_VERIFICATION'
            else:
                x['approval_status']='SOURCE_VERIFIED'
        else:
            x['conflict_ids']=[]; x['approval_status']='SOURCE_VERIFIED'
        out.append(x)
    return out


def build_uel(draft, src_file):
    by_mod=defaultdict(list)
    for m in draft['uel_asu_mapping']:
        by_mod[(m['regulation'],m['uel_module_code'])].append(m)
    modules=[]
    for m in draft['uel_modules']:
        source=src_file.get(m['source_file']); parts=by_mod[(m['regulation'],m['uel_module_code'])]
        modules.append({
            'uel_module_id':f"R{str(m['regulation'])[-2:]}:UEL:{m['uel_module_code']}",'regulation':m['regulation'],'asu_program':m['asu_program'],
            'module_code':m['uel_module_code'],'collaborative_module_code':m.get('collaborative_module_code'),'module_name':m['module_name'],
            'credits':m['uel_credits'],'ects':m.get('ects_credits'),'level':m['uel_level'],'semester_or_term':clean_none(m.get('semester_or_term')),
            'module_status':m.get('module_status'),'assessment_components':[{'component_type':'ASU_COURSE_COMPONENT','asu_course_code':x['asu_course_code'],
                'asu_course_name':x.get('asu_course_name'),'weight_percent':x['component_weight_percent']} for x in parts],
            'source_id':source['source_id'] if source else None,'source_file':m['source_file'],'source_page':m.get('source_page_pdf'),
            'verification_status':'SOURCE_VERIFIED','approval_status':'SOURCE_VERIFIED','approved_by':None,'approved_at':None,'notes':clean_none(m.get('notes'))
        })
    mappings=[]
    for m in draft['uel_asu_mapping']:
        source=src_file.get(m['source_file'])
        mappings.append({
            'mapping_id':f"R{str(m['regulation'])[-2:]}:{m['uel_module_code']}:{m['asu_course_code']}",'regulation':m['regulation'],
            'uel_module_id':f"R{str(m['regulation'])[-2:]}:UEL:{m['uel_module_code']}",'uel_module_code':m['uel_module_code'],'asu_program':m['asu_program'],
            'asu_course_id':f"R{str(m['regulation'])[-2:]}:{m['asu_program']}:{m['asu_course_code']}",'asu_course_code':m['asu_course_code'],
            'mapping_type':'WEIGHTED_COMPONENT','weight_percent':m['component_weight_percent'],'source_id':source['source_id'] if source else None,
            'source_file':m['source_file'],'source_page':m.get('source_page_pdf'),'verification_status':'SOURCE_VERIFIED','approval_status':'SOURCE_VERIFIED',
            'approved_by':None,'approved_at':None,'notes':clean_none(m.get('notes'))
        })
    return modules,mappings


def build_profiles(draft):
    def parse(v):
        if isinstance(v,list): return v
        if not v: return []
        try: return json.loads(v)
        except Exception: return []
    out=[]
    for s in draft.get('student_profiles_synthetic',[]):
        out.append({'student_profile_id':s['student_profile_id'],'synthetic':True,'regulation':s['regulation'],'program':s['program'],'scenario_type':s['scenario_type'],
                    'academic_snapshot':{'earned_credit_hours':s.get('earned_credit_hours'),'gpa':s.get('gpa'),'training_weeks_completed':s.get('training_weeks_completed')},
                    'completed_courses':parse(s.get('completed_courses_json')),'current_courses':parse(s.get('current_courses_json')),
                    'failed_courses':parse(s.get('failed_courses_json')),'repeated_courses':parse(s.get('repeated_courses_json')),
                    'target_goal':s.get('target_goal'),'notes':clean_none(s.get('notes')),'source_note':s.get('source_note')})
    return out


def main():
    ensure_repo_cwd()
    draft=load_json('raw/extracted/structured_draft.json')
    src_file=source_by_file(); registry=source_registry_from_config()
    required=['courses','prerequisite_relations','academic_rules','program_requirements','elective_pool_definitions','uel_modules','uel_asu_mapping','conflict_records']
    missing=[x for x in required if x not in draft]
    if missing: raise SystemExit(f'Missing structured draft sections: {missing}')
    conflicts=draft['conflict_records']
    courses=build_courses(draft,conflicts,src_file)
    prereqs=build_prereqs(draft,courses,conflicts,src_file)
    rules=build_rules(draft,conflicts,src_file)
    reqs=build_requirements(draft,conflicts,src_file)
    pools=build_pools(draft,conflicts,src_file)
    modules,mappings=build_uel(draft,src_file)
    profiles=build_profiles(draft)
    coverage=build_rule_coverage(courses,prereqs,conflicts,load_yaml('configs/coverage.yaml')['rule_coverage'])
    datasets={'courses':courses,'prerequisites':prereqs,'rule_coverage':coverage,'academic_rules':rules,'program_requirements':reqs,'elective_pools':pools,'uel_modules':modules,'uel_asu_mapping':mappings}
    for name,arr in datasets.items():
        save_json(f'normalized/{name}.json',arr)
        write_csv(f'normalized/{name}.csv',arr)
    write_csv('normalized/source_registry.csv',registry)
    save_json('normalized/source_registry.json',registry)
    write_csv('raw/source_inventory.csv',registry)
    save_json('reports/conflicts.json',conflicts); write_csv('reports/conflicts.csv',conflicts)
    save_json('normalized/synthetic_student_profiles.json',profiles)
    # Canonical golden cases are curated data, copied deterministically and re-split by category.
    gold=draft.get('golden_cases_canonical',[]); save_json('golden_tests/all_cases.json',gold)
    categories={
        'eligibility':lambda x:x.get('category')=='Eligibility',
        'prerequisites':lambda x:x.get('category') in ('Eligibility','Prerequisites'),
        'credit_rules':lambda x:x.get('category') in ('Registration Load','Credit Rules','Add/Drop','Withdrawal','Attendance','Assessment','Course Repeat','Academic Standing','Dismissal','Honours'),
        'graduation':lambda x:x.get('category') in ('Graduation','Graduation Project','Field Training'),
        'electives':lambda x:x.get('category')=='Electives',
        'special_cases':lambda x:x.get('category') in ('Academic Standing','Dismissal','Course Repeat','Honours'),
        'conflicts_and_unsupported':lambda x:bool(x.get('expected_human_review')) or 'Conflict' in str(x.get('category','')),
    }
    for fn,pred in categories.items(): save_json(f'golden_tests/{fn}.json',[x for x in gold if pred(x)])
    report={'status':'PASS','dataset_version':draft.get('dataset_version'),'counts':{k:len(v) for k,v in datasets.items()},
            'coverage_counts':summarize_coverage(coverage),'conflicts':len(conflicts),'golden_cases':len(gold),'synthetic_profiles':len(profiles),
            'normalized_hashes':{k:stable_json_hash(v) for k,v in datasets.items()},
            'message':'Normalized outputs rebuilt entirely from raw/extracted/structured_draft.json plus source/config metadata. Excel is not required.'}
    save_json('reports/transform_report.json',report); print_json(report)

if __name__=='__main__': main()
