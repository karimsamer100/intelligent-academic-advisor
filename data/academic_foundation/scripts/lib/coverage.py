"""Deterministic derivation of explicit prerequisite/corequisite rule coverage.

Coverage answers "how completely do we know the rules of this course?".  It never
infers that a course has no rules: ``COMPLETE_NO_RULES`` can only be produced by a
recorded human source review (see ``apply_coverage_review``), never by an absent
row, an empty array or a null text field.
"""
from __future__ import annotations
from collections import defaultdict
from datetime import date

STATUSES = ('COMPLETE_WITH_RULES', 'COMPLETE_NO_RULES', 'INCOMPLETE', 'UNKNOWN', 'UNSUPPORTED')
KINDS = ('PREREQUISITE', 'COREQUISITE')
NO_RULE_BASES = ('EXPLICIT_NONE_STATEMENT', 'ACADEMIC_REVIEW_CONFIRMED_NONE')
_CONFLICT_FIELD = {'PREREQUISITE': 'prerequisites', 'COREQUISITE': 'co_requisites'}
_ID_PREFIX = {'PREREQUISITE': 'PRE', 'COREQUISITE': 'COREQ'}
ACTIVE_CONFLICT_STATUSES = ('OPEN', 'IN_REVIEW', 'BLOCKED')


def parse_iso_date(value, label):
    """Return a real calendar date or raise SystemExit (YYYY-MM-DD only)."""
    if not isinstance(value, str):
        raise SystemExit(f'{label} must be a YYYY-MM-DD date string, got {value!r}')
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise SystemExit(f'{label} must be a real YYYY-MM-DD date, got {value!r}') from None


def active_conflict_ids(conflicts):
    return {c['conflict_id'] for c in conflicts if c.get('status') in ACTIVE_CONFLICT_STATUSES}


def coverage_id(kind, course_id):
    return f'COV-{_ID_PREFIX[kind]}-{course_id}'


def relation_kind_of_rule(rule):
    return 'COREQUISITE' if rule.get('rule_type') == 'COREQUISITE' else 'PREREQUISITE'


def expression_types(expr):
    """All expression node types in a (possibly nested) expression."""
    if not isinstance(expr, dict):
        return {'<INVALID>'}
    found = {expr.get('type')}
    for child in expr.get('conditions') or []:
        found |= expression_types(child)
    return found


def _classify_rows(rows, cfg, active):
    """Return (status, reasons) for a course/kind that has at least one rule row."""
    unsupported_rules = set(cfg.get('unsupported_rule_types', []))
    unsupported_exprs = set(cfg.get('unsupported_expression_types', []))
    incomplete_exprs = set(cfg.get('incomplete_expression_types', []))
    reasons = []
    status = 'COMPLETE_WITH_RULES'
    for row in rows:
        types = expression_types(row.get('expression'))
        if row.get('rule_type') in unsupported_rules or types & unsupported_exprs or '<INVALID>' in types:
            status = 'UNSUPPORTED'
            reasons.append(f"{row['prerequisite_rule_id']}: unsupported rule content ({row.get('rule_type')})")
    if status != 'UNSUPPORTED':
        for row in rows:
            types = expression_types(row.get('expression'))
            if types & incomplete_exprs:
                status = 'INCOMPLETE'
                reasons.append(f"{row['prerequisite_rule_id']}: unresolved condition in source expression")
            elif row.get('approval_status') == 'BLOCKED' or set(row.get('conflict_ids', [])) & active:
                status = 'INCOMPLETE'
                reasons.append(f"{row['prerequisite_rule_id']}: rule is blocked or conflicted")
        if len(rows) > 1 and status == 'COMPLETE_WITH_RULES':
            status = 'INCOMPLETE'
            reasons.append('more than one rule row for one course and relation kind')
    return status, reasons


def build_rule_coverage(courses, prereqs, conflicts, cfg):
    """Build one coverage record per (course, relation kind) from rule rows.

    Courses are ``record_type == 'COURSE'`` records only.  A kind with no rule row
    becomes ``UNKNOWN`` (when configured) and is never ``COMPLETE_NO_RULES``.
    Only *active* conflicts block coverage; resolved conflicts live in the conflict
    history and do not appear in ``conflict_ids``.
    """
    active = active_conflict_ids(conflicts)
    rows_by = defaultdict(list)
    for rule in prereqs:
        rows_by[(rule['course_id'], relation_kind_of_rule(rule))].append(rule)
    conflict_map = defaultdict(list)
    for c in conflicts:
        if c.get('entity_type') == 'COURSE' and c['conflict_id'] in active:
            conflict_map[(c['regulation'], c['entity_id'], c.get('field'))].append(c['conflict_id'])
    emit_unknown = cfg.get('emit_unknown_for_unreviewed', {})
    out = []
    for course in courses:
        if course.get('record_type', 'COURSE') != 'COURSE':
            continue
        for kind in KINDS:
            rows = sorted(rows_by.get((course['course_id'], kind), []), key=lambda r: r['prerequisite_rule_id'])
            course_conflicts = conflict_map.get((course['regulation'], course['course_code'], _CONFLICT_FIELD[kind]), [])
            if rows:
                status, reasons = _classify_rows(rows, cfg, active)
                conflict_ids = sorted({*course_conflicts, *(c for r in rows for c in r.get('conflict_ids', []) if c in active)})
                if conflict_ids and status == 'COMPLETE_WITH_RULES':
                    status = 'INCOMPLETE'
                    reasons.append('course-level conflict on this relation: ' + ', '.join(conflict_ids))
                blocked = any(r.get('approval_status') == 'BLOCKED' for r in rows) or bool(conflict_ids)
                first = rows[0]
                record = {
                    'coverage_basis': 'RELATION_ROWS', 'rule_ids': [r['prerequisite_rule_id'] for r in rows],
                    'evidence_note': '; '.join(reasons) or 'Derived from the extracted relation rows; no human review of completeness recorded.',
                    'source_id': first['source_id'], 'source_file': first.get('source_file'), 'source_page': first.get('source_page'),
                    'extraction_method': 'DERIVED_FROM_RELATION_ROWS',
                    'verification_status': 'NEEDS_VERIFICATION' if blocked else 'SOURCE_VERIFIED',
                    'approval_status': 'BLOCKED' if blocked else 'SOURCE_VERIFIED',
                }
            else:
                if not emit_unknown.get(kind, False):
                    continue
                status = 'UNKNOWN'
                conflict_ids = sorted(course_conflicts)
                record = {
                    'coverage_basis': 'NO_RECORD_FOUND', 'rule_ids': [],
                    'evidence_note': ('No relation row and no source text were extracted for this course and relation kind. '
                                      'Absence of a recorded rule is not evidence that no rule exists; academic review required.'),
                    'source_id': course.get('source_id'), 'source_file': course.get('source_file'), 'source_page': course.get('source_page'),
                    'extraction_method': 'NO_RELATION_ROW',
                    'verification_status': 'NEEDS_VERIFICATION', 'approval_status': 'PENDING_ACADEMIC_REVIEW',
                }
            out.append({
                'coverage_id': coverage_id(kind, course['course_id']), 'course_id': course['course_id'],
                'course_code': course['course_code'], 'regulation': course['regulation'], 'program': course['program'],
                'relation_kind': kind, 'coverage_status': status, **record,
                'reviewed_by': None, 'reviewed_at': None, 'approved_by': None, 'approved_at': None,
                'conflict_ids': conflict_ids, 'critical_for_planner': True, 'planner_usable': False, 'notes': None,
            })
    return sorted(out, key=lambda r: r['coverage_id'])


def apply_coverage_review(record, review, sources=None):
    """Apply one recorded human coverage review to a coverage record (in place).

    Fail closed: ``COMPLETE_NO_RULES`` needs a no-rule evidence basis, a reviewer, a
    date, a source page and a note, and is refused when rule rows exist or conflicts
    are linked.  A review never sets APPROVED; approval is a separate, later decision.
    """
    label = f"{review.get('course_id')}/{review.get('relation_kind')}"
    status = review.get('coverage_status')
    if status not in STATUSES:
        raise SystemExit(f'{label}: invalid coverage_status {status!r}')
    for key in ('reviewed_by', 'reviewed_at', 'evidence_note'):
        if not review.get(key):
            raise SystemExit(f'{label}: coverage review requires {key}')
    parse_iso_date(review['reviewed_at'], f'{label}: reviewed_at')
    if sources is not None:
        _check_review_source(label, review, record, sources)
    if status == 'COMPLETE_WITH_RULES':
        raise SystemExit(f'{label}: COMPLETE_WITH_RULES is derived from rule rows, not set by review')
    if status == 'COMPLETE_NO_RULES':
        if review.get('coverage_basis') not in NO_RULE_BASES:
            raise SystemExit(f'{label}: COMPLETE_NO_RULES requires coverage_basis in {NO_RULE_BASES}')
        if record['rule_ids']:
            raise SystemExit(f'{label}: COMPLETE_NO_RULES refused because rule rows exist')
        if review.get('source_page') in (None, ''):
            raise SystemExit(f'{label}: COMPLETE_NO_RULES requires a source_page')
        if record['conflict_ids']:
            raise SystemExit(f'{label}: COMPLETE_NO_RULES refused while conflicts are linked')
    record.update({
        'coverage_status': status,
        'coverage_basis': review.get('coverage_basis') or ('ACADEMIC_REVIEW_INCOMPLETE' if status != 'UNKNOWN' else record['coverage_basis']),
        'evidence_note': review['evidence_note'], 'reviewed_by': review['reviewed_by'], 'reviewed_at': review['reviewed_at'],
        'extraction_method': 'ACADEMIC_COVERAGE_REVIEW',
    })
    for key in ('source_id', 'source_file', 'source_page'):
        if review.get(key) not in (None, ''):
            record[key] = review[key]
    if status == 'COMPLETE_NO_RULES':
        record['verification_status'] = 'SOURCE_VERIFIED'
        if record['approval_status'] in ('PENDING_ACADEMIC_REVIEW', 'EXTRACTED'):
            record['approval_status'] = 'ACADEMICALLY_REVIEWED'
    return record


def _check_review_source(label, review, record, sources):
    """Review-entry check: a cited source must be registered and the page must exist."""
    source_id = review.get('source_id') or record.get('source_id')
    source = sources.get(source_id)
    if source is None:
        raise SystemExit(f'{label}: unknown source_id {source_id!r}')
    page = review.get('source_page', record.get('source_page'))
    if page in (None, ''):
        if review.get('coverage_status') == 'COMPLETE_NO_RULES':
            raise SystemExit(f'{label}: a source_page is required')
        return
    try:
        number = int(page)
    except (TypeError, ValueError):
        raise SystemExit(f'{label}: source_page {page!r} is not a page number') from None
    pages = source.get('page_count')
    if number < 1 or (pages and number > int(pages)):
        raise SystemExit(f'{label}: source_page {number} is outside 1..{pages} of {source_id}')


def summarize_coverage(records):
    """Counts per relation kind and status (every status present, zeros included)."""
    out = {kind: {status: 0 for status in STATUSES} for kind in KINDS}
    for r in records:
        out[r['relation_kind']][r['coverage_status']] += 1
    return out
