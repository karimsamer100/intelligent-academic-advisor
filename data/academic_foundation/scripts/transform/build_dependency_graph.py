#!/usr/bin/env python3
from __future__ import annotations
from collections import defaultdict, deque
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ensure_repo_cwd, load_json, save_json, write_csv, print_json

def extract_course_ids(expr):
    if not isinstance(expr,dict): return []
    if expr.get('type')=='COURSE_PASSED' and expr.get('course_id'): return [expr['course_id']]
    out=[]
    for x in expr.get('conditions',[]): out.extend(extract_course_ids(x))
    return out

def main():
    ensure_repo_cwd(); courses=load_json('normalized/courses.json'); prereqs=load_json('normalized/prerequisites.json')
    by={x['course_id']:x for x in courses}; edges=[]; graph=defaultdict(list)
    for pr in prereqs:
        if pr['rule_type']!='PREREQUISITE': continue
        for pre in extract_course_ids(pr['expression']):
            e={'regulation':pr['regulation'],'program':pr['program'],'prerequisite_course_id':pre,'prerequisite_course_code':by.get(pre,{}).get('course_code'),
               'unlocked_course_id':pr['course_id'],'unlocked_course_code':by.get(pr['course_id'],{}).get('course_code'),'prerequisite_rule_id':pr['prerequisite_rule_id'],
               'approval_status':pr['approval_status'],'planner_usable':pr.get('planner_usable',False)}
            edges.append(e); graph[pre].append(pr['course_id'])
    summary=[]
    for cid,c in by.items():
        direct=sorted(set(graph.get(cid,[])))
        seen=set(); q=deque(direct)
        while q:
            x=q.popleft()
            if x in seen: continue
            seen.add(x); q.extend(graph.get(x,[]))
        summary.append({'course_id':cid,'regulation':c['regulation'],'program':c['program'],'course_code':c['course_code'],'course_name':c['course_name'],
                        'direct_unlock_count':len(direct),'direct_unlock_course_ids':direct,'transitive_unlock_count':len(seen),'transitive_unlock_course_ids':sorted(seen)})
    save_json('normalized/dependency_edges.json',edges); write_csv('normalized/dependency_edges.csv',edges)
    save_json('normalized/dependency_summary.json',summary); write_csv('normalized/dependency_summary.csv',summary)
    save_json('normalized/corequisites.json',[x for x in prereqs if x['rule_type']=='COREQUISITE'])
    report={'status':'PASS','dependency_edges':len(edges),'courses_with_direct_unlocks':sum(bool(x['direct_unlock_count']) for x in summary),'corequisite_rules':sum(x['rule_type']=='COREQUISITE' for x in prereqs),
            'note':'No corequisite rule is fabricated. An empty corequisites file means no unambiguous corequisite rule is currently normalized from the supplied source set.'}
    save_json('reports/dependency_build_report.json',report); print_json(report)
if __name__=='__main__': main()
