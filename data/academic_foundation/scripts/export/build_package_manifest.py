#!/usr/bin/env python3
from __future__ import annotations
from pathlib import Path
from datetime import datetime, timezone
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ROOT, ensure_repo_cwd, sha256_file, save_json, version, print_json

def main():
    ensure_repo_cwd(); target=ROOT/'reports/package_manifest.json'; files=[]
    for path in sorted(ROOT.rglob('*')):
        if not path.is_file() or path==target or '__pycache__' in path.parts: continue
        files.append({'path':str(path.relative_to(ROOT)).replace('\\','/'),'size_bytes':path.stat().st_size,'sha256':sha256_file(path)})
    manifest={'package_name':'Academic Data Foundation — Local Intelligent Academic Advisor','dataset_version':version(),
              'generated_at':datetime.now(timezone.utc).isoformat(),'file_count':len(files),'total_size_bytes':sum(x['size_bytes'] for x in files),'files':files}
    save_json('reports/package_manifest.json',manifest); print_json({'file_count':manifest['file_count'],'total_size_bytes':manifest['total_size_bytes']})
if __name__=='__main__': main()
