#!/usr/bin/env python3
from __future__ import annotations
from collections import Counter, defaultdict
from pathlib import Path
import json, sys
from jsonschema import Draft202012Validator
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from datetime import date as _date
from lib.coverage import STATUSES as COVERAGE_STATUSES, NO_RULE_BASES, relation_kind_of_rule, coverage_id as make_coverage_id
from lib.common import ensure_repo_cwd, load_json, load_yaml, source_registry_from_config, p, sha256_file, save_json, print_json

ACTIVE_CONFLICT={'OPEN','IN_REVIEW','BLOCKED'}
CRITICAL=[('courses','course_id'),('prerequisites','prerequisite_rule_id'),('rule_coverage','coverage_id'),('academic_rules','rule_id'),('program_requirements','requirement_id'),('elective_pools','pool_id')]
SCHEMAS={'courses':'course.schema.json','prerequisites':'prerequisite.schema.json','rule_coverage':'rule_coverage.schema.json','academic_rules':'academic_rule.schema.json','program_requirements':'program_requirement.schema.json','elective_pools':'elective_pool.schema.json','uel_modules':'uel_module.schema.json','uel_asu_mapping':'uel_mapping.schema.json'}


def main():
    # --skip-source-files: verify the data contract without the (large, untracked) source
    # PDFs. Source existence/hash checks are skipped and the report says so explicitly.
    skip_sources='--skip-source-files' in sys.argv[1:]
    ensure_repo_cwd(); cfg=load_yaml('configs/validation.yaml')['validation']; expected=load_yaml('configs/expected_counts.yaml')['expected_counts']
    datasets={k:load_json(f'normalized/{k}.json') for k in SCHEMAS}
    courses=datasets['courses']; prereqs=datasets['prerequisites']; rules=datasets['academic_rules']; reqs=datasets['program_requirements']; pools=datasets['elective_pools']; mods=datasets['uel_modules']; maps=datasets['uel_asu_mapping']
    conflicts=load_json('reports/conflicts.json'); sources=source_registry_from_config(); srcid={x['source_id']:x for x in sources}
    errors=[]; warnings=[]; blockers=[]
    def add(bucket,code,msg,entity=None): bucket.append({'code':code,'message':msg,'entity':entity})
    def err(code,msg,e=None): add(errors,code,msg,e)
    def warn(code,msg,e=None): add(warnings,code,msg,e)
    def block(code,msg,e=None): add(blockers,code,msg,e)

    # JSON Schema validation.
    for name,fn in SCHEMAS.items():
        schema=load_json(f'schemas/{fn}'); validator=Draft202012Validator(schema)
        for i,rec in enumerate(datasets[name]):
            for e in validator.iter_errors(rec): err('SCHEMA_VALIDATION',f'{name}[{i}] {e.message}',rec.get(next(iter(schema.get('required',[])),'')))

    # Source registry schema + integrity and duplicates.
    source_validator=Draft202012Validator(load_json('schemas/source.schema.json'))
    conflict_validator=Draft202012Validator(load_json('schemas/conflict.schema.json'))
    for srec in sources:
        for e in source_validator.iter_errors(srec): err('SOURCE_SCHEMA_VALIDATION',e.message,srec.get('source_id'))
    for crec in conflicts:
        for e in conflict_validator.iter_errors(crec): err('CONFLICT_SCHEMA_VALIDATION',e.message,crec.get('conflict_id'))
    hashes=defaultdict(list)
    for s in sources:
        if skip_sources: continue
        path=p(s['relative_path'])
        if not path.exists(): err('MISSING_SOURCE_FILE',s['relative_path'],s['source_id']); continue
        actual=sha256_file(path); hashes[actual].append(s['source_id'])
        if actual!=s['sha256']: err('SOURCE_HASH_CHANGED',f"expected {s['sha256']} got {actual}",s['source_id'])
        if s.get('page_count') and path.suffix.lower()=='.pdf':
            # Page count is also checked during extraction; here ensure positive configured value.
            if int(s['page_count'])<1: err('INVALID_PAGE_COUNT',str(s['page_count']),s['source_id'])
        if s.get('duplicate_or_superseded_by') and s.get('rag_ingest_recommended'):
            warn('SUPERSEDED_SOURCE_RAG_ENABLED',s['duplicate_or_superseded_by'],s['source_id'])
    for h,ids in hashes.items():
        if len(ids)>1: warn('DUPLICATE_SOURCE_HASH',f'{ids}',h)

    # Counts catch accidental omissions.
    actual_counts={'sources':len(sources),'courses':len(courses),'courses_2018':sum(x['regulation']==2018 for x in courses),'courses_2023':sum(x['regulation']==2023 for x in courses),
                   'prerequisite_rules':len(prereqs),'rule_coverage':len(datasets['rule_coverage']),'academic_rules':len(rules),'program_requirements':len(reqs),'elective_pools':len(pools),'uel_modules':len(mods),'uel_mappings':len(maps),
                   'golden_cases':len(load_json('golden_tests/all_cases.json')),'synthetic_profiles':len(load_json('normalized/synthetic_student_profiles.json')),'conflicts':len(conflicts)}
    for k,v in expected.items():
        if actual_counts.get(k)!=v: err('EXPECTED_COUNT_MISMATCH',f'{k}: expected {v}, got {actual_counts.get(k)}',k)

    # Course validation.
    ids=[x['course_id'] for x in courses]
    for x,n in Counter(ids).items():
        if n>1: err('DUPLICATE_COURSE_ID',f'{n} records',x)
    codekeys=[(x['regulation'],x['program'],x['course_code']) for x in courses if x.get('course_code') not in ('',None,'-')]
    for x,n in Counter(codekeys).items():
        if n>1: err('DUPLICATE_COURSE_CODE',f'{n} records',str(x))
    course_ids=set(ids); course_by_id={x['course_id']:x for x in courses}
    for c in courses:
        if not c.get('course_name'): err('MISSING_COURSE_NAME','',c['course_id'])
        if c.get('credit_hours') is None: err('MISSING_CREDIT_HOURS','',c['course_id'])
        valid=cfg.get('valid_semesters_by_regulation',{}).get(c['regulation'],cfg.get('valid_semesters_by_regulation',{}).get(str(c['regulation']),[]))
        if c.get('semester') is not None and c['semester'] not in valid: err('INVALID_SEMESTER',str(c['semester']),c['course_id'])
        if c.get('source_id') not in srcid: err('MISSING_SOURCE_ID',str(c.get('source_id')),c['course_id'])

    # Prerequisite expression validation and cycle detection.
    edges=[]
    def walk(expr,owner):
        if not isinstance(expr,dict): err('INVALID_EXPRESSION','Expression must be object',owner); return
        t=expr.get('type')
        if t in ('AND','OR'):
            cond=expr.get('conditions');
            if not isinstance(cond,list) or not cond: err('INVALID_EXPRESSION',f'{t} must contain conditions',owner); return
            for x in cond: walk(x,owner)
        elif t=='COURSE_PASSED':
            cid=expr.get('course_id')
            if cid not in course_ids: err('UNKNOWN_PREREQUISITE',str(cid),owner)
            elif cid==owner: err('SELF_PREREQUISITE','',owner)
            else: edges.append((cid,owner))
        elif t in ('CONDITIONAL_COURSE_PASSED','CONCURRENT_COURSE'):
            cid=expr.get('course_id')
            if cid and cid not in course_ids: err('UNKNOWN_PREREQUISITE',str(cid),owner)
            if cid==owner: err('SELF_PREREQUISITE','',owner)
        elif t in ('MIN_EARNED_CREDITS','MIN_GRADE','ENTRY_REQUIREMENT','UNRESOLVED_CONDITION'):
            pass
        else: err('INVALID_EXPRESSION_TYPE',str(t),owner)
    for pr in prereqs:
        if pr['course_id'] not in course_ids: err('UNKNOWN_PREREQ_TARGET',pr['course_id'],pr['prerequisite_rule_id'])
        if pr.get('source_id') not in srcid: err('MISSING_SOURCE_ID',str(pr.get('source_id')),pr['prerequisite_rule_id'])
        walk(pr['expression'],pr['course_id'])
    edge_counts=Counter(edges)
    for e,n in edge_counts.items():
        if n>1: warn('DUPLICATE_PREREQUISITE_EDGE',f'{n} occurrences',str(e))
    graph=defaultdict(list)
    for a,b in set(edges): graph[a].append(b)
    state={}; stack=[]; cycles=set()
    def dfs(n):
        state[n]=1; stack.append(n)
        for nxt in graph.get(n,[]):
            if state.get(nxt)==0 or nxt not in state: dfs(nxt)
            elif state.get(nxt)==1:
                cyc=tuple(stack[stack.index(nxt):]+[nxt]); cycles.add(cyc)
        stack.pop(); state[n]=2
    for n in list(graph):
        if not state.get(n): dfs(n)
    for cyc in cycles: err('PREREQUISITE_CYCLE',' -> '.join(cyc),cyc[0])


    # Explicit rule-coverage contract. Absence of a row/array/text never proves "no rules".
    coverage=datasets['rule_coverage']; cov_by_key={}
    rows_by_key=defaultdict(list)
    for pr in prereqs: rows_by_key[(pr['course_id'],relation_kind_of_rule(pr))].append(pr)
    prereq_by_id={x['prerequisite_rule_id']:x for x in prereqs}
    for cid,n in Counter(x['coverage_id'] for x in coverage).items():
        if n>1: err('DUPLICATE_COVERAGE_ID',f'{n} records',cid)
    for cov in coverage:
        cid=cov['coverage_id']; key=(cov['course_id'],cov['relation_kind'])
        if key in cov_by_key: err('DUPLICATE_COVERAGE_KEY',f'{key}',cid)
        cov_by_key[key]=cov
        if cid!=make_coverage_id(cov['relation_kind'],cov['course_id']): err('COVERAGE_ID_MISMATCH',cid,cid)
        course=course_by_id.get(cov['course_id'])
        if course is None: err('COVERAGE_UNKNOWN_COURSE',cov['course_id'],cid); continue
        if course.get('record_type','COURSE')!='COURSE': err('COVERAGE_NON_COURSE_TARGET',course.get('record_type'),cid)
        if (course['regulation'],course['program'])!=(cov['regulation'],cov['program']): err('COVERAGE_SCOPE_MISMATCH','',cid)
        if cov.get('source_id') not in srcid: err('MISSING_SOURCE_ID',str(cov.get('source_id')),cid)
        rows=rows_by_key.get(key,[]); status=cov['coverage_status']
        if status not in COVERAGE_STATUSES: err('INVALID_COVERAGE_STATUS',str(status),cid); continue
        if set(cov['rule_ids'])-set(prereq_by_id): err('COVERAGE_UNKNOWN_RULE',str(sorted(set(cov['rule_ids'])-set(prereq_by_id))),cid)
        if status in ('COMPLETE_WITH_RULES','INCOMPLETE','UNSUPPORTED') and rows and sorted(cov['rule_ids'])!=sorted(r['prerequisite_rule_id'] for r in rows):
            err('COVERAGE_RULE_ID_MISMATCH','coverage rule_ids differ from the rule rows of this course and kind',cid)
        if status=='COMPLETE_WITH_RULES' and not rows: err('COVERAGE_COMPLETE_WITHOUT_ROWS','COMPLETE_WITH_RULES requires rule rows',cid)
        if status in ('COMPLETE_NO_RULES','UNKNOWN') and rows: err('COVERAGE_CONTRADICTS_ROWS',f'{status} but {len(rows)} rule row(s) exist',cid)
        if status=='COMPLETE_NO_RULES':
            if cov.get('coverage_basis') not in NO_RULE_BASES: err('COMPLETE_NO_RULES_WITHOUT_EVIDENCE',str(cov.get('coverage_basis')),cid)
            if not (cov.get('reviewed_by') and cov.get('reviewed_at')): err('COMPLETE_NO_RULES_WITHOUT_REVIEW','reviewer and date required',cid)
            if cov.get('source_page') in (None,''): err('COMPLETE_NO_RULES_WITHOUT_SOURCE_PAGE','',cid)
            if cov.get('conflict_ids'): err('COMPLETE_NO_RULES_WITH_CONFLICT',str(cov['conflict_ids']),cid)
        if status in ('UNKNOWN','INCOMPLETE','UNSUPPORTED') and cov.get('approval_status')=='APPROVED':
            err('INCOMPLETE_COVERAGE_APPROVED',status,cid)
        if cov.get('approval_status')=='APPROVED' and not (cov.get('approved_by') and cov.get('approved_at')): err('APPROVED_WITHOUT_APPROVER','',cid)
        for date_field in ('reviewed_at','approved_at'):
            value=cov.get(date_field)
            if value is not None:
                try: _date.fromisoformat(value)
                except (TypeError,ValueError): err('INVALID_DATE',f'{date_field}={value!r} is not a real YYYY-MM-DD date',cid)
        if cov.get('approval_status')=='APPROVED' and status=='COMPLETE_WITH_RULES':
            unapproved=[rid for rid in cov['rule_ids'] if prereq_by_id.get(rid,{}).get('approval_status')!='APPROVED']
            if unapproved: err('APPROVED_COVERAGE_WITH_UNAPPROVED_RULES',str(unapproved),cid)
        if status=='UNKNOWN': warn('COVERAGE_UNKNOWN',f"{cov['relation_kind']} coverage of {course['course_code']} is unreviewed",cid)
    for course in courses:
        if course.get('record_type','COURSE')!='COURSE': continue
        if (course['course_id'],'PREREQUISITE') not in cov_by_key:
            err('COVERAGE_MISSING_PREREQUISITE_RECORD','every course must carry explicit prerequisite coverage',course['course_id'])

    # Source page validation across provenance-bearing datasets.
    for name,idfield in [('courses','course_id'),('prerequisites','prerequisite_rule_id'),('rule_coverage','coverage_id'),('academic_rules','rule_id'),('program_requirements','requirement_id'),('uel_modules','uel_module_id'),('uel_asu_mapping','mapping_id')]:
        for r in datasets[name]:
            s=srcid.get(r.get('source_id')); pg=r.get('source_page')
            if s and pg not in (None,'') and s.get('page_count'):
                try:
                    if int(pg)<1 or int(pg)>int(s['page_count']): err('INVALID_SOURCE_PAGE',f"{pg} outside 1..{s['page_count']}",r[idfield])
                except ValueError: pass

    # Program/elective references and consistency.
    for r in reqs:
        for cid in r.get('required_courses',[]):
            if isinstance(cid,str) and cid.startswith('R') and cid not in course_ids: err('UNKNOWN_REQUIREMENT_COURSE',cid,r['requirement_id'])
    ext={k:set(v.get('external_course_codes',[])) for k,v in load_yaml('configs/programs.yaml')['programs'].items()}
    for pool in pools:
        for cid in pool.get('allowed_courses',[]):
            if cid not in course_ids: err('UNKNOWN_ELECTIVE_COURSE',cid,pool['pool_id'])
        for code in pool.get('allowed_course_codes',[]):
            if not any(c['regulation']==pool['regulation'] and c['program']==pool['program'] and c['course_code']==code for c in courses) and code not in ext.get(pool['program'],set()):
                warn('EXTERNAL_OR_UNKNOWN_ELECTIVE_CODE',code,pool['pool_id'])
    totals={(r['regulation'],r['program']):r.get('result',{}).get('required_credit_hours') for r in rules if r.get('rule_type')=='PROGRAM_TOTAL_CREDITS'}
    for req in reqs:
        if req['requirement_type']=='TOTAL_PROGRAM_CREDITS' and (req['regulation'],req['program']) in totals:
            if totals[(req['regulation'],req['program'])] != req.get('min_value'): err('PROGRAM_CREDIT_TOTAL_MISMATCH',f"rule={totals[(req['regulation'],req['program'])]} requirement={req.get('min_value')}",req['requirement_id'])

    # UEL validation.
    module_ids={m['uel_module_id'] for m in mods}; sums=defaultdict(float)
    external_codes={k:set(v.get('external_course_codes',[])) for k,v in load_yaml('configs/programs.yaml')['programs'].items()}
    for m in maps:
        if m['uel_module_id'] not in module_ids: err('UNKNOWN_UEL_MODULE',m['uel_module_id'],m['mapping_id'])
        if m['asu_course_id'] not in course_ids and m.get('asu_course_code') not in external_codes.get(m.get('asu_program'),set()):
            err('UNKNOWN_UEL_ASU_COURSE',m['asu_course_id'],m['mapping_id'])
        sums[m['uel_module_id']]+=float(m['weight_percent'])
    for mid in module_ids:
        if mid not in sums: err('UEL_MODULE_WITHOUT_MAPPING','',mid)
        elif abs(sums[mid]-100)>1e-9: err('UEL_WEIGHT_SUM',f'{sums[mid]} != 100',mid)

    # Conflicts and approval gates.
    active={c['conflict_id']:c for c in conflicts if c['status'] in ACTIVE_CONFLICT}
    entity_index={('COURSE',x['course_id']):x for x in courses}
    entity_index.update({('PREREQUISITE',x['prerequisite_rule_id']):x for x in prereqs})
    entity_index.update({('COVERAGE',x['coverage_id']):x for x in datasets['rule_coverage']})
    entity_index.update({('ACADEMIC_RULE',x['rule_id']):x for x in rules})
    entity_index.update({('PROGRAM_REQUIREMENT',x['requirement_id']):x for x in reqs})
    entity_index.update({('ELECTIVE_POOL',x['pool_id']):x for x in pools})
    for c in conflicts:
        if c['status']=='RESOLVED' and (not c.get('resolution') or not c.get('resolved_by') or not c.get('resolved_at')): err('INVALID_RESOLVED_CONFLICT','Missing resolution/reviewer/date',c['conflict_id'])
        rec=None
        if c['entity_type']=='COURSE': rec=next((x for x in courses if x['regulation']==c['regulation'] and x['course_code']==c['entity_id']),None)
        else: rec=entity_index.get((c['entity_type'],c['entity_id']))
        if rec and c['status'] in ACTIVE_CONFLICT and rec.get('approval_status')=='APPROVED': err('CONFLICTED_RECORD_APPROVED',c['conflict_id'],c['entity_id'])
    for name,idfield in CRITICAL:
        for r in datasets[name]:
            if r.get('approval_status')!='APPROVED': block('UNAPPROVED_CRITICAL_RECORD',r.get('approval_status'),r[idfield])
    for cid,c in active.items(): block('UNRESOLVED_CONFLICT',c['field'],cid)

    # Verified export contamination checks.
    if p('verified/courses.json').exists():
        for name,idfield in CRITICAL:
            vf=p(f'verified/{name}.json')
            if not vf.exists(): continue
            for r in json.loads(vf.read_text(encoding='utf-8')):
                if r.get('approval_status')!='APPROVED': err('UNAPPROVED_RECORD_IN_VERIFIED',r.get('approval_status'),r.get(idfield))
                if set(r.get('conflict_ids',[])) & set(active): err('ACTIVE_CONFLICT_IN_VERIFIED','',r.get(idfield))

    structural='PASS' if not errors else 'FAILED'; release='READY' if not errors and not blockers else 'BLOCKED'
    report={'status':release,'structural_status':structural,'release_status':release,'errors':len(errors),'warnings':len(warnings),'blockers':len(blockers),
            'source_file_verification':'SKIPPED' if skip_sources else 'PERFORMED',
            'details':{'errors':errors,'warnings':warnings,'blockers':blockers},'counts':actual_counts,
            'interpretation':'Structural PASS means the engineering/data package is internally consistent. Release READY additionally requires human academic approval and resolution of all blocking conflicts.'}
    save_json('reports/validation_report.json',report); print_json({k:report[k] for k in ['status','structural_status','release_status','errors','warnings','blockers','counts']})
    raise SystemExit(1 if errors else 0)

if __name__=='__main__': main()
