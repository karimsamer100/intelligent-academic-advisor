#!/usr/bin/env python3
"""Build a reviewer-ready evidence package for a small set of courses.

Facts come from the generated Foundation datasets (``normalized/``, ``reports/conflicts.json``)
and, when the untracked source-text snapshots exist (``raw/extracted_text``), verbatim excerpts of
the official bylaw pages.  The script never approves anything, never decides what a blank source
field means, and never edits ``configs/approvals.yaml``: it lists what a named human reviewer must
confirm and gives a template that is NOT applied.

    python scripts/export/build_review_evidence.py            # writes docs/planning/...
    python scripts/export/build_review_evidence.py --courses CSE121 CSE221 --stdout
"""
from __future__ import annotations
from pathlib import Path
import argparse
import json
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib.common import ROOT, load_json  # noqa: E402

REPO = ROOT.parent.parent
DEFAULT_OUTPUT = REPO / 'docs' / 'planning' / 'ACADEMIC_REVIEW_EVIDENCE_R23_CAIE.md'
DEFAULT_COURSES = ('CSE121', 'CSE141', 'CSE221')
CODE_LINE = re.compile(r'^(-|[A-Z]{2,4}[A-Za-z]?\d{2,3}[A-Za-z]?\*{0,2})$')
COURSE_REF = re.compile(r'[A-Z]{2,4}[A-Za-z]?\d{2,3}[A-Za-z]?')
NUMBER = re.compile(r'^\d+(\.\d+)?$')


def clean_lines(text):
    return [line.strip() for line in text.split('\n')]


def is_row_start(lines, index):
    """A table row starts with a code line followed by a descriptive title line."""
    if index + 1 >= len(lines) or not CODE_LINE.match(lines[index]):
        return False
    title = lines[index + 1]
    if title.startswith(('Total', 'Semester')):  # table boundary: the code belongs to the previous row's cell
        return False
    return bool(title) and not CODE_LINE.match(title) and not NUMBER.match(title) and not re.fullmatch(r'(AND|OR|and|or)', title) \
        and not re.fullmatch(r'[A-Z0-9 ,/()*-]+(AND|OR)[A-Z0-9 ,/()*-]*', title)


def study_plan_row(page_text, code):
    """Return the study-plan table row of ``code``: title, numeric columns, prerequisite cell, raw excerpt.

    Layout of the extracted table: ``code, title, seven numbers, prerequisite cell`` and the next
    row starts with its own code and title.  An empty ``prerequisite_cell`` means the cell is blank
    in the extraction; it is NOT an explicit statement that no prerequisite exists.
    """
    lines = clean_lines(page_text)
    for i, line in enumerate(lines):
        if line.rstrip('*') == code and is_row_start(lines, i):
            title = lines[i + 1]
            j = i + 2
            numbers = []
            while j < len(lines) and (NUMBER.match(lines[j]) or lines[j] == ''):
                if lines[j]:
                    numbers.append(lines[j])
                j += 1
            cell = []
            while j < len(lines) and not is_row_start(lines, j) and not lines[j].startswith('Total') and not lines[j].startswith('Semester'):
                if lines[j]:
                    cell.append(lines[j])
                j += 1
            raw = ' | '.join(item for item in lines[i:j] if item)
            return {'title': title, 'numbers': numbers, 'prerequisite_cell': ' '.join(cell), 'raw': raw}
    return None


def table_header_columns(page_text):
    """Column header words of the study-plan table, to show whether a corequisite column exists."""
    lines = [line for line in clean_lines(page_text) if line]
    for i, line in enumerate(lines):
        if re.search(r'pre-?requisite', line, re.IGNORECASE):
            window = lines[max(0, i - 8): i + 1]
            starts = [k for k, item in enumerate(window) if item == 'Code']
            return ' | '.join(window[starts[-1]:] if starts else window)
    return None


def spec_form(page_text, code):
    """Return the course-specification form fields for ``code`` on one page, or None."""
    pattern = re.compile(rf'\n{code}\s*\n\s*([^\n]+?)\s*\n\s*(\d+) CH\s*\n\s*Prerequisites\s*\n(.*?)Number of weekly Contact Hours', re.S)
    match = pattern.search(page_text)
    if not match:
        return None
    printed = re.search(r'Page\s+(\d+)\s+of\s+(\d+)', page_text)  # page-level marker; first one on the PDF page
    tail = page_text[match.end():match.end() + 3000]
    next_form = re.search(r'\n[A-Z]{2,4}[A-Za-z]?\d{2,3}[A-Za-z]?\s*\n[^\n]+\n\d+ CH\s*\nPrerequisites', tail)
    body = page_text[match.start(): match.end() + (next_form.start() if next_form else 3000)]
    return {
        'title': match.group(1).strip(), 'credit_hours': int(match.group(2)),
        'prerequisites_field': ' '.join(match.group(3).split()),
        'has_corequisite_field': bool(re.search(r'co-?\s?requisite', body, re.IGNORECASE)),
        'printed_page': f'{printed.group(1)} of {printed.group(2)}' if printed else None,
    }


def load_source_pages(source_id):
    path = ROOT / 'raw' / 'extracted_text' / f'{source_id}.json'
    if not path.is_file():
        return None
    return {page['page_pdf']: page['text'] for page in json.loads(path.read_text(encoding='utf-8'))['pages']}


def find_spec_forms(pages, code):
    found = []
    for number, text in sorted(pages.items()):
        form = spec_form(text, code)
        if form:
            found.append({'page_pdf': number, **form})
    return found


def blank_prerequisite_form_statistics(pages):
    """How many course-specification forms in a source have a blank ``Prerequisites`` field (pattern count)."""
    total = blank = 0
    for text in pages.values():
        for match in re.finditer(r'\n(\d+) CH\s*\n\s*Prerequisites\s*\n(.{0,40})', text, re.S):
            total += 1
            if match.group(2).strip().startswith('Number of weekly'):
                blank += 1
    return total, blank


def collect(courses, regulation=2023, program='CAIE'):
    course_rows = {c['course_code']: c for c in load_json('normalized/courses.json')
                   if c['regulation'] == regulation and c['program'] == program and c['record_type'] == 'COURSE'}
    rules = {r['course_id']: r for r in load_json('normalized/prerequisites.json') if r['rule_type'] != 'COREQUISITE'}
    coverage = {(r['course_id'], r['relation_kind']): r for r in load_json('normalized/rule_coverage.json')}
    conflicts = load_json('reports/conflicts.json')
    registry = {s['source_id']: s for s in load_json('normalized/source_registry.json')}
    pages_cache = {}
    records = []
    for code in courses:
        course = course_rows[code]
        cid = course['course_id']
        source = registry[course['source_id']]
        pages = pages_cache.setdefault(course['source_id'], load_source_pages(course['source_id']))
        rule = rules.get(cid)
        related = sorted({c['conflict_id'] for c in conflicts if c['regulation'] == regulation and c['entity_id'] == code})
        evidence = {'study_plan': None, 'spec_forms': [], 'header': None}
        if pages:
            page = pages.get(course['source_page'])
            if page:
                evidence['study_plan'] = study_plan_row(page, code)
                evidence['header'] = table_header_columns(page)
            evidence['spec_forms'] = find_spec_forms(pages, code)
        records.append({
            'code': code, 'course': course, 'source_file': source['file_name'], 'rule': rule,
            'prerequisite_coverage': coverage.get((cid, 'PREREQUISITE')), 'corequisite_coverage': coverage.get((cid, 'COREQUISITE')),
            'conflicts': [c for c in conflicts if c['conflict_id'] in related],
            'evidence': evidence, 'extracted_text_available': pages is not None,
        })
    return records


def source_observation(records):
    """One source-wide observation, computed (not concluded) for the reviewer; None without extracted text."""
    for record in records:
        pages = load_source_pages(record['course']['source_id'])
        if pages:
            total, blank = blank_prerequisite_form_statistics(pages)
            return {'source': record['source_file'], 'total': total, 'blank': blank}
    return None


def expression_text(expr):
    if not isinstance(expr, dict):
        return 'n/a'
    if expr.get('type') in ('AND', 'OR'):
        return '(' + f" {expr['type']} ".join(expression_text(c) for c in expr.get('conditions', [])) + ')'
    return expr.get('course_code') or expr.get('code') or expr.get('type', '?')


def render(records, regulation=2023, program='CAIE'):
    out = []
    w = out.append
    w(f'# Academic Review Evidence Package: Regulation {regulation} / {program} (smallest useful subset)')
    w('')
    w('Generated by `data/academic_foundation/scripts/export/build_review_evidence.py` from the Foundation datasets and, '
      'where available, the extracted official-source text. **This document approves nothing and decides nothing.** It '
      'lists what the sources show and what a named human reviewer must confirm. Excerpts are verbatim extraction '
      'output (`|` marks line breaks in the extracted text).')
    w('')
    w('## Why this subset')
    w('')
    w('* **CSE121** (and optionally **CSE141**): no prerequisite rule exists in the dataset, so Planning cannot answer '
      'definitively (B10-001, B10-002). Needs a reviewed *no prerequisites* statement.')
    w('* **CSE221**: a complete `AND` rule (CSE141 AND CSE121) that, once reviewed and approved, makes both definitive '
      'outcomes demonstrable (see the proposed cases in `EVALUATION_CASE_MATRIX.md`).')
    w('* CSE241/CSE242 and others are excluded: they carry open conflicts that must be resolved first.')
    w('')
    observation = source_observation(records)
    if observation:
        w('## Source observation (counted, not interpreted)')
        w('')
        w(f"In the extracted text of {observation['source']}, {observation['blank']} of {observation['total']} course-specification "
          'forms have a `Prerequisites` label with no value (pattern count over all programs and regulations in the file; not '
          'verified form by form). Whether a blank field is the bylaw convention for "no prerequisite" is exactly the question '
          'the reviewer must settle; this package does not assume it.')
        w('')
    w('## Summary')
    w('')
    w('| Course | Source (file, PDF page) | Prerequisite coverage | Corequisite coverage | Course approval | Open conflicts | Review needed |')
    w('|---|---|---|---|---|---|---|')
    for r in records:
        c = r['course']
        pre = r['prerequisite_coverage']['coverage_status'] if r['prerequisite_coverage'] else 'NOT_RECORDED'
        co = r['corequisite_coverage']['coverage_status'] if r['corequisite_coverage'] else 'NOT_RECORDED'
        w(f"| {r['code']} | {r['source_file']} p.{c['source_page']} | {pre} | {co} | {c['approval_status']} | "
          f"{', '.join(x['conflict_id'] for x in r['conflicts']) or 'none'} | see section for {r['code']} |")
    w('')
    for r in records:
        c = r['course']
        pre, co, rule, ev = r['prerequisite_coverage'], r['corequisite_coverage'], r['rule'], r['evidence']
        w(f"## {r['code']}: {c['course_name']}")
        w('')
        w(f"* Identity: `{c['course_id']}`, {c['credit_hours']} credit hours, semester {c['semester']}, course record "
          f"`approval_status={c['approval_status']}`, `verification_status={c['verification_status']}`, `planner_usable={c['planner_usable']}`.")
        w(f"* Course source: {r['source_file']}, PDF page {c['source_page']} (`{c['source_id']}`).")
        w(f"* Open conflicts linked to this course: {', '.join(x['conflict_id'] + ' (' + x['field'] + ')' for x in r['conflicts']) or 'none'}.")
        w('')
        w('### Prerequisites')
        w('')
        if rule:
            w(f"* Rule row `{rule['prerequisite_rule_id']}`: `{expression_text(rule['expression'])}`; "
              f"`verification_status={rule['verification_status']}`, `approval_status={rule['approval_status']}`, "
              f"source page {rule['source_page']}; source text: `{rule.get('source_text')}`.")
        else:
            w('* **No prerequisite rule row exists.** Absence of a row is not evidence that no prerequisite exists.')
        w(f"* Coverage record `{pre['coverage_id']}`: `{pre['coverage_status']}` (basis `{pre['coverage_basis']}`), "
          f"verification `{pre['verification_status']}`, approval `{pre['approval_status']}`.")
        if not r['extracted_text_available']:
            w('* *Source-text excerpts are unavailable in this environment (`raw/extracted_text` is not tracked); regenerate '
              'where the extraction exists.*')
        else:
            row = ev['study_plan']
            if row:
                w(f"* Study-plan table (PDF p.{c['source_page']}): prerequisite cell = "
                  f"{('`' + row['prerequisite_cell'] + '`') if row['prerequisite_cell'] else '**blank in the extraction**'}.")
                w(f"  * Excerpt: `{row['raw']}`")
            else:
                w(f"* Study-plan row for {r['code']} could not be located on PDF p.{c['source_page']}; check the page manually.")
            for form in ev['spec_forms']:
                value = form['prerequisites_field']
                w(f"* Course-specification form (PDF p.{form['page_pdf']}, printed page {form['printed_page'] or 'unknown'}): "
                  f"\"{form['title']}\", {form['credit_hours']} CH, `Prerequisites` field = "
                  f"{('`' + value + '`') if value else '**present but blank**'}.")
            if not ev['spec_forms']:
                w('* No course-specification form was found for this course in the extracted text.')
        w('')
        w('### Corequisites')
        w('')
        w(f"* Coverage: {('`' + co['coverage_status'] + '` (' + co['coverage_id'] + ')') if co else '**NOT_RECORDED** (no corequisite coverage record; the pipeline does not emit corequisite UNKNOWN by default)'}.")
        if r['extracted_text_available']:
            forms = ev['spec_forms']
            w(f"* The study-plan table header shows these columns near the prerequisite column: `{ev['header']}`. "
              f"{'It has **no corequisite column**.' if ev['header'] and not re.search(r'co-?\\s?requisite', ev['header'], re.IGNORECASE) else 'Check the header manually.'}")
            if forms:
                w(f"* The course-specification form{'s' if len(forms) > 1 else ''} above "
                  f"{'contain' if len(forms) > 1 else 'contains'} "
                  f"{'no corequisite field' if not any(f['has_corequisite_field'] for f in forms) else 'a corequisite field'}.")
        w('* The sources therefore **do not record corequisites for this course at all**. Whether that means "none" is an '
          'institutional decision for the reviewer, not something the data can establish.')
        w('')
        w('### Exact human review required')
        w('')
        steps = []
        if not rule:
            steps.append('Open the cited pages and decide whether the blank prerequisite cell/field means *no prerequisites*. '
                         'If yes, record a prerequisite `coverage_reviews` entry (`COMPLETE_NO_RULES`, basis '
                         '`ACADEMIC_REVIEW_CONFIRMED_NONE` or `EXPLICIT_NONE_STATEMENT`, source page, your name, a real date). '
                         'If the meaning is unclear, leave the coverage `UNKNOWN`.')
        else:
            steps.append(f"Confirm that `{expression_text(rule['expression'])}` equals the prerequisite shown on the cited pages "
                         '(operand order may differ between pages), then approve the rule row.')
            steps.append('Approve the prerequisite coverage record (allowed only after its rule rows are `APPROVED`).')
        steps.append('Decide the corequisite question (see above); record a corequisite review or leave it `NOT_RECORDED`/`UNKNOWN`. '
                     'Authoritative answers require an approved corequisite statement.')
        steps.append(f"Approve the course record `{c['course_id']}`" + (' after the open conflict is resolved.' if r['conflicts'] else '.'))
        for index, step in enumerate(steps, 1):
            w(f'{index}. {step}')
        w('')
    w('## Reviewer template (NOT applied)')
    w('')
    w('Copy only the decisions you have actually made into `data/academic_foundation/configs/approvals.yaml`; replace every '
      '`<...>`. Reviews never set `APPROVED`; approvals are separate and are refused for incomplete coverage or unapproved rule rows.')
    w('')
    w('```yaml')
    w('coverage_reviews:')
    for r in records:
        if not r['rule']:
            page = r['course']['source_page']
            w(f"  - course_id: {r['course']['course_id']}")
            w('    relation_kind: PREREQUISITE')
            w('    coverage_status: COMPLETE_NO_RULES        # only if you confirm it')
            w('    coverage_basis: ACADEMIC_REVIEW_CONFIRMED_NONE')
            w(f"    source_id: {r['course']['source_id']}")
            w(f'    source_page: {page}')
            w('    evidence_note: "<what the page shows and why it means none>"')
            w('    reviewed_by: "<named reviewer>"')
            w('    reviewed_at: "<YYYY-MM-DD>"')
    w('approvals:                 # order matters: rule rows, then coverage, then the course')
    for r in records:
        if r['rule']:
            w(f"  - {{entity_type: PREREQUISITE, entity_id: {r['rule']['prerequisite_rule_id']}, status: APPROVED, approved_by: \"<name>\", approved_at: \"<YYYY-MM-DD>\"}}")
    for r in records:
        w(f"  - {{entity_type: COVERAGE, entity_id: {r['prerequisite_coverage']['coverage_id']}, status: APPROVED, approved_by: \"<name>\", approved_at: \"<YYYY-MM-DD>\"}}")
    for r in records:
        w(f"  - {{entity_type: COURSE, entity_id: {r['course']['course_id']}, status: APPROVED, approved_by: \"<name>\", approved_at: \"<YYYY-MM-DD>\"}}")
    w('```')
    w('')
    w('After editing: `python pipeline.py repro`, `python pipeline.py sync-backend`, update the fingerprint pin, '
      '`python pipeline.py check-repro --mode index`. Until then: UNKNOWN stays UNKNOWN and Planning keeps requiring human review.')
    w('')
    return '\n'.join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--courses', nargs='+', default=list(DEFAULT_COURSES))
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--stdout', action='store_true')
    args = parser.parse_args(argv)
    text = render(collect(args.courses))
    if args.stdout:
        sys.stdout.write(text)
    else:
        args.output.write_text(text, encoding='utf-8', newline='\n')
        print(f'wrote {args.output}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
