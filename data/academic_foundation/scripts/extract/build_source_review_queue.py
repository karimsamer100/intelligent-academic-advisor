#!/usr/bin/env python3
from __future__ import annotations
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ensure_repo_cwd, load_json, source_registry_from_config, save_json, print_json

def main():
    ensure_repo_cwd(); draft=load_json('raw/extracted/structured_draft.json'); snap=draft.get('source_snapshot',{}); sources=source_registry_from_config()
    changed=[s for s in sources if snap.get(s['source_id'])!=s['sha256']]
    affected=[]
    sections=['courses','prerequisite_relations','academic_rules','program_requirements','elective_pool_rows','uel_modules','uel_asu_mapping','golden_cases']
    for s in changed:
        for sec in sections:
            for i,r in enumerate(draft.get(sec,[])):
                if r.get('source_file')==s['file_name']:
                    affected.append({'source_id':s['source_id'],'source_file':s['file_name'],'section':sec,'record_index':i,'entity_hint':r.get('course_id') or r.get('course_code') or r.get('rule_id') or r.get('requirement_id') or r.get('uel_module_code') or r.get('test_id')})
    report={'status':'PASS' if not changed else 'REVIEW_REQUIRED','changed_source_count':len(changed),'changed_sources':[{'source_id':s['source_id'],'file_name':s['file_name']} for s in changed],
            'affected_curated_records':affected,'instruction':'If a source changes, re-extract it, compare the affected records, update structured_draft only after source review, then update the source_snapshot hash. Do not auto-accept academic semantic changes.'}
    save_json('reports/source_review_queue.json',report); print_json({'status':report['status'],'changed_source_count':len(changed),'affected_curated_records':len(affected)})
    raise SystemExit(2 if changed else 0)
if __name__=='__main__': main()
