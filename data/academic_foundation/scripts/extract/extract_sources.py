#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, re, zipfile, xml.etree.ElementTree as ET
from pathlib import Path
from pypdf import PdfReader
try:
    import fitz  # PyMuPDF; much faster for large PDFs
except Exception:
    fitz=None

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ROOT, ensure_repo_cwd, load_yaml, p, save_json, sha256_file, sha256_text, print_json

W_NS='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def docx_page_count(path: Path):
    try:
        with zipfile.ZipFile(path) as z:
            if 'docProps/app.xml' not in z.namelist(): return None
            root=ET.fromstring(z.read('docProps/app.xml'))
            for el in root.iter():
                if el.tag.endswith('Pages') and el.text:
                    return int(el.text)
    except Exception:
        return None
    return None


def extract_docx(path: Path):
    paragraphs=[]; tables=[]
    with zipfile.ZipFile(path) as z:
        xml=z.read('word/document.xml')
    root=ET.fromstring(xml)
    body=root.find(f'.//{W_NS}body')
    if body is None: return {'paragraphs':[], 'tables':[]}
    for child in body:
        if child.tag == f'{W_NS}p':
            txt=''.join(t.text or '' for t in child.iter(f'{W_NS}t')).strip()
            if txt: paragraphs.append(txt)
        elif child.tag == f'{W_NS}tbl':
            rows=[]
            for tr in child.findall(f'.//{W_NS}tr'):
                cells=[]
                for tc in tr.findall(f'./{W_NS}tc'):
                    txt=' '.join(''.join(t.text or '' for t in pp.iter(f'{W_NS}t')).strip()
                                 for pp in tc.findall(f'.//{W_NS}p')).strip()
                    cells.append(re.sub(r'\s+',' ',txt))
                if cells: rows.append(cells)
            if rows: tables.append(rows)
    return {'paragraphs':paragraphs, 'tables':tables}


def extract_pdf(path: Path):
    pages=[]
    if fitz is not None:
        doc=fitz.open(path)
        try:
            for i,page in enumerate(doc,1):
                text=(page.get_text("text") or '').replace('\x00','').strip()
                pages.append({'page_pdf':i,'text':text,'char_count':len(text),'text_sha256':sha256_text(text)})
        finally:
            doc.close()
        return pages
    reader=PdfReader(str(path))
    for i,page in enumerate(reader.pages,1):
        text=(page.extract_text() or '').replace('\x00','').strip()
        pages.append({'page_pdf':i,'text':text,'char_count':len(text),'text_sha256':sha256_text(text)})
    return pages


def main():
    ensure_repo_cwd()
    ap=argparse.ArgumentParser(description='Verify source hashes and extract reviewable raw text from every supplied PDF/DOCX.')
    ap.add_argument('--inventory-only', action='store_true', help='Only hash/page-count checks; skip text extraction.')
    ap.add_argument('--fail-on-change', action='store_true', help='Exit non-zero if a configured source is missing or changed.')
    ap.add_argument('--out', default='raw/extracted_text')
    args=ap.parse_args()

    cfg=load_yaml('configs/documents.yaml')
    source_root=p(cfg.get('source_root','raw/documents'))
    out=p(args.out); out.mkdir(parents=True,exist_ok=True)
    checks=[]; extracted=0; total_chars=0
    for src in cfg['sources']:
        rel=src.get('original_relative_path') or Path(src['relative_path']).relative_to('raw/documents')
        path=source_root / rel
        rec={'source_id':src['source_id'],'file_name':src['file_name'],'path':str(path.relative_to(ROOT)) if path.exists() else str(path),'expected_sha256':src['sha256']}
        if not path.exists():
            rec.update(status='MISSING',actual_sha256=None,page_count=None); checks.append(rec); continue
        actual=sha256_file(path)
        rec['actual_sha256']=actual
        rec['status']='UNCHANGED' if actual==src['sha256'] else 'CHANGED_REVIEW_REQUIRED'
        suffix=path.suffix.lower()
        if suffix=='.pdf':
            try:
                if fitz is not None:
                    doc=fitz.open(path); rec['page_count']=doc.page_count; doc.close()
                else:
                    rec['page_count']=len(PdfReader(str(path)).pages)
            except Exception as e: rec['page_count']=None; rec['extract_error']=str(e)
            if not args.inventory_only:
                pages=extract_pdf(path)
                payload={'source_id':src['source_id'],'file_name':src['file_name'],'sha256':actual,'format':'pdf','pages':pages}
                (out/f"{src['source_id']}.json").write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                extracted+=1; total_chars += sum(x['char_count'] for x in pages)
        elif suffix=='.docx':
            rec['page_count']=docx_page_count(path)
            if not args.inventory_only:
                d=extract_docx(path)
                plain='\n'.join(d['paragraphs'])
                payload={'source_id':src['source_id'],'file_name':src['file_name'],'sha256':actual,'format':'docx','page_count_metadata':rec['page_count'],**d,
                         'text_sha256':sha256_text(plain),'char_count':len(plain)}
                (out/f"{src['source_id']}.json").write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
                extracted+=1; total_chars += len(plain)
        else:
            rec['page_count']=None
        checks.append(rec)

    report={
        'status':'PASS' if all(x['status']=='UNCHANGED' for x in checks) else 'REVIEW_REQUIRED',
        'source_count':len(checks),
        'unchanged':sum(x['status']=='UNCHANGED' for x in checks),
        'changed':sum(x['status']=='CHANGED_REVIEW_REQUIRED' for x in checks),
        'missing':sum(x['status']=='MISSING' for x in checks),
        'extracted_files':extracted,
        'extracted_characters':total_chars,
        'details':checks,
        'note':'Text extraction is deterministic and reviewable. No OCR is performed; image-only pages may have empty text and should be manually reviewed when academically relevant.'
    }
    save_json('reports/source_change_report.json',report)
    print_json({k:report[k] for k in ['status','source_count','unchanged','changed','missing','extracted_files','extracted_characters']})
    if args.fail_on_change and report['status']!='PASS': raise SystemExit(2)

if __name__=='__main__': main()
