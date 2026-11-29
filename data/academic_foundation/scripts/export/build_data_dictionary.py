#!/usr/bin/env python3
from __future__ import annotations
from pathlib import Path
import json, sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ensure_repo_cwd, load_json, save_json, write_csv, save_yaml, print_json

SCHEMAS={
 'courses':'course.schema.json','prerequisites':'prerequisite.schema.json','rule_coverage':'rule_coverage.schema.json','academic_rules':'academic_rule.schema.json',
 'program_requirements':'program_requirement.schema.json','elective_pools':'elective_pool.schema.json','sources':'source.schema.json',
 'golden_cases':'golden_case.schema.json','uel_modules':'uel_module.schema.json','uel_asu_mapping':'uel_mapping.schema.json'
}

def type_text(v):
    if isinstance(v,list): return '|'.join(v)
    if isinstance(v,str): return v
    return json.dumps(v,ensure_ascii=False) if v is not None else ''

def main():
    ensure_repo_cwd(); rows=[]; csv_contracts={}
    source_files={'courses':'normalized/courses.json','prerequisites':'normalized/prerequisites.json','rule_coverage':'normalized/rule_coverage.json','academic_rules':'normalized/academic_rules.json',
                  'program_requirements':'normalized/program_requirements.json','elective_pools':'normalized/elective_pools.json','sources':'normalized/source_registry.json',
                  'golden_cases':'golden_tests/all_cases.json','uel_modules':'normalized/uel_modules.json','uel_asu_mapping':'normalized/uel_asu_mapping.json'}
    for dataset,fn in SCHEMAS.items():
        s=load_json(f'schemas/{fn}'); req=set(s.get('required',[])); props=s.get('properties',{})
        for field,spec in props.items():
            rows.append({'dataset':dataset,'field':field,'required':field in req,'type':type_text(spec.get('type') or spec.get('$ref')),
                         'enum':json.dumps(spec.get('enum'),ensure_ascii=False) if spec.get('enum') else '',
                         'description':spec.get('description',''),'schema_file':f'schemas/{fn}'})
        arr=load_json(source_files[dataset])
        csv_contracts[dataset]={'columns':list(arr[0].keys()) if arr else list(props.keys()),'source_file':source_files[dataset]}
    write_csv('normalized/data_dictionary.csv',rows); save_json('normalized/data_dictionary.json',rows); save_yaml('schemas/csv_columns.yaml',csv_contracts)
    md=['# Data Dictionary','', 'Generated from the repository JSON Schemas. `required = true` means the field is required by the schema.','']
    current=None
    for r in rows:
        if r['dataset']!=current:
            current=r['dataset']; md += [f'## {current}','', '| Field | Required | Type | Enum / notes |','|---|---:|---|---|']
        note=r['enum'] or r['description'] or ''
        md.append(f"| `{r['field']}` | {'yes' if r['required'] else 'no'} | `{r['type']}` | {note.replace('|','\\|')} |")
    Path('docs/DATA_DICTIONARY.md').write_text('\n'.join(md)+'\n',encoding='utf-8')
    report={'status':'PASS','dictionary_rows':len(rows),'datasets':len(SCHEMAS),'csv_contracts':'schemas/csv_columns.yaml'}
    save_json('reports/data_dictionary_report.json',report); print_json(report)
if __name__=='__main__': main()
