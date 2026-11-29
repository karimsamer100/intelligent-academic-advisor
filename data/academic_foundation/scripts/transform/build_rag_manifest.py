#!/usr/bin/env python3
from __future__ import annotations
from pathlib import Path
import json, sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ensure_repo_cwd, load_yaml, source_registry_from_config, p, save_json, sha256_text, print_json


def chunks(text,max_chars,overlap,min_chars):
    text='\n'.join(x.strip() for x in text.splitlines() if x.strip())
    if len(text)<min_chars: return []
    out=[]; start=0
    while start < len(text):
        end=min(len(text),start+max_chars)
        if end < len(text):
            cut=max(text.rfind('\n',start,end), text.rfind('. ',start,end))
            if cut > start+max_chars//2: end=cut+1
        part=text[start:end].strip()
        if len(part)>=min_chars: out.append(part)
        if end>=len(text): break
        start=max(start+1,end-overlap)
    return out


def main():
    ensure_repo_cwd(); cfg=load_yaml('configs/rag.yaml'); c=cfg['chunking']
    manifest=[]; text_lines=[]
    for src in source_registry_from_config():
        if not src.get('rag_ingest_recommended'): continue
        ex=p(f"raw/extracted_text/{src['source_id']}.json")
        if not ex.exists(): raise SystemExit(f'Missing extracted text for RAG source {src["source_id"]}. Run pipeline extract first.')
        d=json.loads(ex.read_text(encoding='utf-8'))
        units=[]
        if d['format']=='pdf':
            units=[(x['page_pdf'],x['text']) for x in d['pages']]
        else:
            # DOCX has no reliable page mapping; page_pdf remains null.
            joined='\n'.join(d.get('paragraphs',[])); units=[(None,joined)]
        for page,text in units:
            for i,part in enumerate(chunks(text,c['max_chars'],c['overlap_chars'],c['min_chars']),1):
                cid=f"{src['source_id']}:P{page if page is not None else 'NA'}:C{i:04d}"
                rec={'chunk_id':cid,'source_id':src['source_id'],'source_file':src['file_name'],'source_sha256':src['sha256'],
                     'page_pdf':page,'chunk_index_on_page':i,'char_count':len(part),'text_sha256':sha256_text(part),
                     'regulations':src.get('regulations',[]),'programs':src.get('programs',[]),'document_type':src.get('document_type'),
                     'effective_year':src.get('effective_year'),'version':src.get('version'),'verification_state':'SOURCE_SNAPSHOT_VERIFIED',
                     'ingest_status':'READY','text_included':False,'notes':None}
                manifest.append(rec)
                text_lines.append(json.dumps({**rec,'text':part,'text_included':True},ensure_ascii=False))
    save_json('rag/source_registry.json',[x for x in source_registry_from_config() if x.get('rag_ingest_recommended')])
    save_json('rag/chunk_manifest.json',manifest)
    p('rag/chunks.jsonl').write_text('\n'.join(text_lines)+'\n',encoding='utf-8')
    report={'status':'PASS','rag_sources':len({x['source_id'] for x in manifest}),'chunk_count':len(manifest),'chunk_text_file':'rag/chunks.jsonl'}
    save_json('reports/rag_build_report.json',report); print_json(report)
if __name__=='__main__': main()
