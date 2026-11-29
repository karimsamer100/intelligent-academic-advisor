from __future__ import annotations
from pathlib import Path
import csv, hashlib, json, os, yaml

ROOT = Path(__file__).resolve().parents[2]


def p(rel: str | Path) -> Path:
    return ROOT / rel


def load_json(rel: str | Path):
    return json.loads(p(rel).read_text(encoding='utf-8'))


def save_json(rel: str | Path, obj):
    path = p(rel); path.parent.mkdir(parents=True, exist_ok=True)
    # Always LF so regenerated files are byte-identical on every platform.
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')


def load_yaml(rel: str | Path):
    return yaml.safe_load(p(rel).read_text(encoding='utf-8'))


def save_yaml(rel: str | Path, obj):
    path = p(rel); path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(obj, allow_unicode=True, sort_keys=False), encoding='utf-8')


def read_csv(rel: str | Path):
    with p(rel).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write_csv(rel: str | Path, records, fieldnames=None):
    path=p(rel); path.parent.mkdir(parents=True, exist_ok=True)
    records=list(records)
    if fieldnames is None:
        fieldnames=list(records[0].keys()) if records else []
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        w=csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
        w.writeheader()
        for rec in records:
            row={}
            for k in fieldnames:
                v=rec.get(k)
                if isinstance(v,(dict,list)):
                    row[k]=json.dumps(v, ensure_ascii=False, separators=(',',':'))
                elif v is None:
                    row[k]=''
                else:
                    row[k]=v
            w.writerow(row)


def sha256_file(path: Path) -> str:
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def stable_json_hash(obj) -> str:
    return sha256_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',',':')))


def version() -> str:
    return p('VERSION').read_text(encoding='utf-8').strip()


def source_registry_from_config():
    cfg=load_yaml('configs/documents.yaml')
    return cfg.get('sources', [])


def source_by_id():
    return {x['source_id']:x for x in source_registry_from_config()}


def source_by_file():
    return {x['file_name']:x for x in source_registry_from_config()}


def norm_status(v):
    s=str(v or '').strip().upper().replace(' ','_').replace('-','_')
    aliases={
        'PENDING_HUMAN_VALIDATION':'PENDING_ACADEMIC_REVIEW',
        'NEEDS_VERIFICATION':'BLOCKED',
        'SOURCE_CROSS_CHECKED':'SOURCE_VERIFIED',
        'VERIFIED_FROM_OFFICIAL_BYLAW_STUDY_PLAN':'SOURCE_VERIFIED',
    }
    return aliases.get(s,s or 'EXTRACTED')


def ensure_repo_cwd():
    os.chdir(ROOT)


def print_json(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))
