"""Contract tests for explicit prerequisite/corequisite rule coverage.

Unit tests exercise ``scripts/lib/coverage.py`` directly.  Integration tests run the
real pipeline scripts inside throw-away copies of the package, so the shipped data
and ``configs/approvals.yaml`` are never modified.
"""
from __future__ import annotations
from copy import deepcopy
from pathlib import Path
import hashlib, json, shutil, subprocess, sys, tempfile, unittest, yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from lib.coverage import (  # noqa: E402
    apply_coverage_review, build_rule_coverage, coverage_id, expression_types, summarize_coverage,
)

CFG = yaml.safe_load((ROOT / 'configs/coverage.yaml').read_text(encoding='utf-8'))['rule_coverage']
CSE121 = 'R23:CAIE:CSE121'
COPY_DIRS = ('scripts', 'configs', 'schemas', 'normalized', 'reports', 'golden_tests')


def j(rel):
    return json.loads((ROOT / rel).read_text(encoding='utf-8'))


def course(code, record_type='COURSE', reg=2023, prog='CAIE'):
    return {'course_id': f'R{str(reg)[-2:]}:{prog}:{code}', 'course_code': code, 'regulation': reg, 'program': prog,
            'record_type': record_type, 'source_id': 'SRC-X', 'source_file': 'X.pdf', 'source_page': 7,
            'prerequisites_text': None, 'co_requisites_text': None}


def rule(cid, rtype='PREREQUISITE', expr=None, **kw):
    return {'prerequisite_rule_id': f'PRE-{cid}', 'course_id': cid, 'rule_type': rtype,
            'expression': expr or {'type': 'COURSE_PASSED', 'course_id': 'R23:CAIE:A1'}, 'source_id': 'SRC-X',
            'source_file': 'X.pdf', 'source_page': 7, 'approval_status': 'SOURCE_VERIFIED', 'conflict_ids': [], **kw}


class CoverageDerivationTests(unittest.TestCase):
    def build(self, courses, rules=(), conflicts=(), cfg=CFG):
        return {r['coverage_id']: r for r in build_rule_coverage(courses, list(rules), list(conflicts), cfg)}

    def test_missing_prerequisite_row_is_unknown_never_no_rules(self):
        cov = self.build([course('A1')])
        rec = cov[coverage_id('PREREQUISITE', 'R23:CAIE:A1')]
        self.assertEqual(rec['coverage_status'], 'UNKNOWN')
        self.assertEqual(rec['coverage_basis'], 'NO_RECORD_FOUND')
        self.assertEqual(rec['rule_ids'], [])
        self.assertIsNone(rec['reviewed_by'])
        self.assertNotEqual(rec['approval_status'], 'APPROVED')

    def test_null_text_fields_do_not_establish_no_rules(self):
        c = course('A1'); self.assertIsNone(c['prerequisites_text'])
        self.assertNotIn('COMPLETE_NO_RULES', {r['coverage_status'] for r in build_rule_coverage([c], [], [], CFG)})

    def test_rule_row_yields_complete_with_rules_and_preserves_provenance(self):
        c = course('B1'); rec = self.build([c], [rule(c['course_id'])])[coverage_id('PREREQUISITE', c['course_id'])]
        self.assertEqual(rec['coverage_status'], 'COMPLETE_WITH_RULES')
        self.assertEqual(rec['rule_ids'], [f"PRE-{c['course_id']}"])
        self.assertEqual((rec['source_id'], rec['source_file'], rec['source_page']), ('SRC-X', 'X.pdf', 7))
        self.assertEqual(rec['approval_status'], 'SOURCE_VERIFIED')
        self.assertIsNone(rec['approved_by'])

    def test_unresolved_condition_is_incomplete(self):
        c = course('B1'); expr = {'type': 'AND', 'conditions': [{'type': 'COURSE_PASSED', 'course_id': 'x'}, {'type': 'UNRESOLVED_CONDITION'}]}
        rec = self.build([c], [rule(c['course_id'], expr=expr, approval_status='BLOCKED')])[coverage_id('PREREQUISITE', c['course_id'])]
        self.assertEqual(rec['coverage_status'], 'INCOMPLETE')
        self.assertEqual(rec['approval_status'], 'BLOCKED')
        self.assertEqual(rec['verification_status'], 'NEEDS_VERIFICATION')

    def test_unsupported_expression_stays_visible_as_unsupported(self):
        c = course('B1')
        for expr in ({'type': 'ENTRY_REQUIREMENT', 'code': 'E'}, {'type': 'AND', 'conditions': [{'type': 'CONDITIONAL_COURSE_PASSED'}]}):
            rec = self.build([c], [rule(c['course_id'], expr=expr)])[coverage_id('PREREQUISITE', c['course_id'])]
            self.assertEqual(rec['coverage_status'], 'UNSUPPORTED')
            self.assertEqual(rec['rule_ids'], [f"PRE-{c['course_id']}"])

    def test_conflicting_sources_are_carried_and_block(self):
        c = course('B1'); conflict = {'entity_type': 'COURSE', 'regulation': 2023, 'entity_id': 'B1', 'field': 'prerequisites', 'conflict_id': 'CF-T', 'status': 'OPEN'}
        rec = self.build([c], [rule(c['course_id'])], [conflict])[coverage_id('PREREQUISITE', c['course_id'])]
        self.assertEqual(rec['coverage_status'], 'INCOMPLETE')
        self.assertEqual(rec['conflict_ids'], ['CF-T'])
        self.assertEqual(rec['approval_status'], 'BLOCKED')

    def test_nested_expressions_are_inspected_not_flattened(self):
        expr = {'type': 'OR', 'conditions': [{'type': 'AND', 'conditions': [{'type': 'UNRESOLVED_CONDITION'}]}]}
        self.assertEqual(expression_types(expr), {'OR', 'AND', 'UNRESOLVED_CONDITION'})

    def test_corequisite_is_independent_and_off_by_default(self):
        c = course('B1'); cov = self.build([c], [rule(c['course_id'])])
        self.assertNotIn(coverage_id('COREQUISITE', c['course_id']), cov)
        strict = deepcopy(CFG); strict['emit_unknown_for_unreviewed']['COREQUISITE'] = True
        cov = self.build([c], [rule(c['course_id'])], cfg=strict)
        self.assertEqual(cov[coverage_id('COREQUISITE', c['course_id'])]['coverage_status'], 'UNKNOWN')
        self.assertEqual(cov[coverage_id('PREREQUISITE', c['course_id'])]['coverage_status'], 'COMPLETE_WITH_RULES')

    def test_corequisite_rows_are_unsupported_not_dropped(self):
        c = course('B1'); r = rule(c['course_id'], rtype='COREQUISITE', expr={'type': 'CONCURRENT_COURSE', 'course_id': 'x'})
        cov = self.build([c], [r])
        self.assertEqual(cov[coverage_id('COREQUISITE', c['course_id'])]['coverage_status'], 'UNSUPPORTED')
        self.assertEqual(cov[coverage_id('PREREQUISITE', c['course_id'])]['coverage_status'], 'UNKNOWN')

    def test_elective_slots_get_no_coverage(self):
        self.assertEqual(build_rule_coverage([course('S1', record_type='ELECTIVE_SLOT')], [], [], CFG), [])

    def test_output_is_deterministic_and_sorted(self):
        courses = [course('B1'), course('A1')]
        first = build_rule_coverage(courses, [], [], CFG); second = build_rule_coverage(list(reversed(courses)), [], [], CFG)
        self.assertEqual(first, second)
        self.assertEqual([r['coverage_id'] for r in first], sorted(r['coverage_id'] for r in first))


class CoverageReviewTests(unittest.TestCase):
    def unknown(self):
        c = course('A1'); return build_rule_coverage([c], [], [], CFG)[0]

    def review(self, **kw):
        base = {'course_id': 'R23:CAIE:A1', 'relation_kind': 'PREREQUISITE', 'coverage_status': 'COMPLETE_NO_RULES',
                'coverage_basis': 'EXPLICIT_NONE_STATEMENT', 'source_id': 'SRC-X', 'source_page': 7,
                'evidence_note': 'Source says none.', 'reviewed_by': 'Reviewer', 'reviewed_at': '2026-01-01'}
        base.update(kw); return base

    def test_complete_review_records_evidence_without_approving(self):
        rec = apply_coverage_review(self.unknown(), self.review())
        self.assertEqual(rec['coverage_status'], 'COMPLETE_NO_RULES')
        self.assertEqual(rec['approval_status'], 'ACADEMICALLY_REVIEWED')
        self.assertIsNone(rec['approved_by']); self.assertFalse(rec['planner_usable'])
        self.assertEqual((rec['reviewed_by'], rec['reviewed_at']), ('Reviewer', '2026-01-01'))

    def test_review_refuses_incomplete_evidence(self):
        for bad in ({'reviewed_by': None}, {'reviewed_at': ''}, {'evidence_note': ''}, {'coverage_basis': 'NO_RECORD_FOUND'},
                    {'coverage_basis': None}, {'source_page': None}, {'coverage_status': 'MAYBE'}, {'coverage_status': 'COMPLETE_WITH_RULES'}):
            with self.assertRaises(SystemExit, msg=str(bad)):
                apply_coverage_review(self.unknown(), self.review(**bad))

    def test_review_refused_when_rule_rows_or_conflicts_exist(self):
        c = course('A1'); rec = build_rule_coverage([c], [rule(c['course_id'])], [], CFG)[0]
        with self.assertRaises(SystemExit):
            apply_coverage_review(rec, self.review())
        rec = self.unknown(); rec['conflict_ids'] = ['CF-1']
        with self.assertRaises(SystemExit):
            apply_coverage_review(rec, self.review())

    def test_summary_counts_every_status(self):
        counts = summarize_coverage(build_rule_coverage([course('A1')], [], [], CFG))
        self.assertEqual(counts['PREREQUISITE']['UNKNOWN'], 1)
        self.assertEqual(set(counts['COREQUISITE']), {'COMPLETE_WITH_RULES', 'COMPLETE_NO_RULES', 'INCOMPLETE', 'UNKNOWN', 'UNSUPPORTED'})


class ReviewEntryValidationTests(unittest.TestCase):
    SOURCES = {'SRC-X': {'source_id': 'SRC-X', 'page_count': 10}}

    def unknown(self, conflicts=()):
        return build_rule_coverage([course('A1')], [], list(conflicts), CFG)[0]

    def review(self, **kw):
        base = {'course_id': 'R23:CAIE:A1', 'relation_kind': 'PREREQUISITE', 'coverage_status': 'COMPLETE_NO_RULES',
                'coverage_basis': 'EXPLICIT_NONE_STATEMENT', 'source_id': 'SRC-X', 'source_page': 7,
                'evidence_note': 'n', 'reviewed_by': 'R', 'reviewed_at': '2026-01-01'}
        base.update(kw); return base

    def test_reviewed_at_must_be_a_real_date(self):
        for bad in ('banana', '2026-13-45', '2026-02-30', '01/01/2026', 20260101):
            with self.assertRaises(SystemExit, msg=str(bad)):
                apply_coverage_review(self.unknown(), self.review(reviewed_at=bad), self.SOURCES)
        apply_coverage_review(self.unknown(), self.review(reviewed_at='2026-02-28'), self.SOURCES)

    def test_source_id_and_page_are_checked_at_review_entry(self):
        for bad in ({'source_id': 'SRC-NOPE'}, {'source_page': 0}, {'source_page': 11}, {'source_page': 'x'}, {'source_page': None}):
            with self.assertRaises(SystemExit, msg=str(bad)):
                apply_coverage_review(self.unknown(), self.review(**bad), self.SOURCES)
        apply_coverage_review(self.unknown(), self.review(source_page=10), self.SOURCES)

    def test_only_active_conflicts_block_a_review(self):
        def conflict(status):
            return {'entity_type': 'COURSE', 'regulation': 2023, 'entity_id': 'A1', 'field': 'prerequisites', 'conflict_id': 'CF-1', 'status': status}
        for status in ('OPEN', 'IN_REVIEW', 'BLOCKED'):
            rec = self.unknown([conflict(status)])
            self.assertEqual(rec['conflict_ids'], ['CF-1'])
            with self.assertRaises(SystemExit, msg=status):
                apply_coverage_review(rec, self.review(), self.SOURCES)
        resolved = self.unknown([conflict('RESOLVED')])
        self.assertEqual(resolved['conflict_ids'], [])
        self.assertEqual(apply_coverage_review(resolved, self.review(), self.SOURCES)['coverage_status'], 'COMPLETE_NO_RULES')

    def test_resolved_row_conflicts_do_not_make_rows_incomplete(self):
        c = course('B1'); r = rule(c['course_id'], conflict_ids=['CF-1'])
        resolved = {'entity_type': 'COURSE', 'regulation': 2023, 'entity_id': 'B1', 'field': 'prerequisites', 'conflict_id': 'CF-1', 'status': 'RESOLVED'}
        rec = build_rule_coverage([c], [r], [resolved], CFG)[0]
        self.assertEqual((rec['coverage_status'], rec['conflict_ids']), ('COMPLETE_WITH_RULES', []))
        active = dict(resolved, status='OPEN')
        self.assertEqual(build_rule_coverage([c], [r], [active], CFG)[0]['coverage_status'], 'INCOMPLETE')


class ShippedDataTests(unittest.TestCase):
    def test_cse121_is_reviewed_with_provenance_and_no_special_casing(self):
        rec = next(r for r in j('normalized/rule_coverage.json') if r['coverage_id'] == f'COV-PRE-{CSE121}')
        self.assertEqual(rec['coverage_status'], 'COMPLETE_NO_RULES')
        self.assertEqual((rec['source_id'], rec['source_page']), ('SRC-BYLAW_2023_PDF', 557))
        self.assertNotIn(CSE121, (ROOT / 'scripts/lib/coverage.py').read_text(encoding='utf-8'))

    def test_every_rowless_course_is_reviewed_and_nothing_is_approved(self):
        rows = {p['course_id'] for p in j('normalized/prerequisites.json')}
        cov = j('normalized/rule_coverage.json')
        rowless = {c['course_id'] for c in j('normalized/courses.json') if c['record_type'] == 'COURSE' and c['course_id'] not in rows}
        self.assertEqual({r['course_id'] for r in cov if r['coverage_status'] == 'COMPLETE_NO_RULES'}, rowless)
        self.assertEqual(len(rowless), 59)
        r23 = {c for c in rowless if c.startswith('R23:CAIE:')}
        self.assertEqual(len(r23), 35)
        for r in cov:
            self.assertNotEqual(r['approval_status'], 'APPROVED')
            self.assertEqual(bool(r['reviewed_by'] and r['reviewed_at']), r['course_id'] in rowless)

    def test_every_coverage_record_matches_the_schema(self):
        from jsonschema import Draft202012Validator
        validator = Draft202012Validator(j('schemas/rule_coverage.schema.json'))
        self.assertEqual([e.message for r in j('normalized/rule_coverage.json') for e in validator.iter_errors(r)], [])

    def test_schema_rejects_unevidenced_no_rules(self):
        from jsonschema import Draft202012Validator
        validator = Draft202012Validator(j('schemas/rule_coverage.schema.json'))
        rec = next(r for r in j('normalized/rule_coverage.json') if r['coverage_status'] == 'COMPLETE_NO_RULES')
        self.assertFalse(list(validator.iter_errors(rec)))
        rec.update(coverage_basis='NO_RECORD_FOUND', reviewed_by=None, reviewed_at=None)
        self.assertTrue(list(validator.iter_errors(rec)))

    def test_tracked_backend_copy_is_identical_to_the_pipeline_output(self):
        tracked = ROOT.parent / 'academic' / 'normalized' / 'rule_coverage.json'
        if tracked.exists():
            self.assertEqual(json.loads(tracked.read_text(encoding='utf-8')), j('normalized/rule_coverage.json'))


class PipelineIntegrationTests(unittest.TestCase):
    """Run the real scripts against isolated copies of the package."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix='coverage-pkg-'))
        cls.base = cls.tmp / 'base'
        cls.base.mkdir()
        for d in COPY_DIRS: shutil.copytree(ROOT / d, cls.base / d, ignore=shutil.ignore_patterns('__pycache__', '*.sqlite'))
        (cls.base / 'raw').mkdir()
        shutil.copytree(ROOT / 'raw' / 'extracted', cls.base / 'raw' / 'extracted')
        shutil.copy(ROOT / 'VERSION', cls.base / 'VERSION')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def pkg(self, name):
        dest = self.tmp / name
        shutil.copytree(self.base, dest, ignore=shutil.ignore_patterns('documents', 'extracted_text'))
        (dest / 'raw' / 'documents').symlink_to(self.base / 'raw' / 'documents', target_is_directory=True) if False else None
        return dest

    def run_script(self, pkg, script, check=True, *args):
        proc = subprocess.run([sys.executable, str(pkg / script), *args], cwd=pkg, capture_output=True, text=True)
        if check and proc.returncode:
            self.fail(f'{script} failed:\n{proc.stdout[-1500:]}\n{proc.stderr[-1500:]}')
        return proc

    def set_approvals(self, pkg, **sections):
        path = pkg / 'configs/approvals.yaml'
        cfg = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
        cfg.update(sections); path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding='utf-8')

    def jj(self, pkg, rel):
        return json.loads((pkg / rel).read_text(encoding='utf-8'))

    def test_regeneration_is_deterministic_and_does_not_change_other_datasets(self):
        pkg = self.pkg('determinism')
        before = {n: (pkg / f'normalized/{n}.json').read_bytes() for n in ('courses', 'prerequisites', 'academic_rules', 'rule_coverage')}
        for _ in range(2):
            self.run_script(pkg, 'scripts/transform/build_normalized.py'); self.run_script(pkg, 'scripts/transform/apply_approvals.py')
        after = {n: (pkg / f'normalized/{n}.json').read_bytes() for n in before}
        self.assertEqual({k: hashlib.sha256(v).hexdigest() for k, v in before.items()}, {k: hashlib.sha256(v).hexdigest() for k, v in after.items()})
        self.assertEqual(self.jj(pkg, 'normalized/rule_coverage.json'), j('normalized/rule_coverage.json'))

    def test_review_is_the_only_path_to_no_rules_and_never_approves(self):
        pkg = self.pkg('review')
        review = {'course_id': CSE121, 'relation_kind': 'PREREQUISITE', 'coverage_status': 'COMPLETE_NO_RULES',
                  'coverage_basis': 'ACADEMIC_REVIEW_CONFIRMED_NONE', 'source_id': 'SRC-BYLAW_2023_PDF', 'source_page': 161,
                  'evidence_note': 'Synthetic test review.', 'reviewed_by': 'Test Reviewer', 'reviewed_at': '2026-01-01'}
        self.set_approvals(pkg, coverage_reviews=[review])
        self.run_script(pkg, 'scripts/transform/build_normalized.py'); self.run_script(pkg, 'scripts/transform/apply_approvals.py')
        cov = self.jj(pkg, 'normalized/rule_coverage.json')
        rec = next(r for r in cov if r['course_id'] == CSE121 and r['relation_kind'] == 'PREREQUISITE')
        self.assertEqual(rec['coverage_status'], 'COMPLETE_NO_RULES')
        self.assertEqual(rec['approval_status'], 'ACADEMICALLY_REVIEWED')
        self.assertEqual([r['coverage_id'] for r in cov if r['coverage_status'] == 'COMPLETE_NO_RULES'], [f'COV-PRE-{CSE121}'])
        self.assertEqual(sum(r['approval_status'] == 'APPROVED' for r in cov), 0)
        # Idempotent: reapplying changes nothing.
        self.run_script(pkg, 'scripts/transform/apply_approvals.py')
        self.assertEqual(self.jj(pkg, 'normalized/rule_coverage.json'), cov)

    def test_review_of_a_course_with_rule_rows_is_refused(self):
        pkg = self.pkg('refused')
        self.set_approvals(pkg, coverage_reviews=[{'course_id': 'R23:CAIE:CSE142', 'relation_kind': 'PREREQUISITE', 'coverage_status': 'COMPLETE_NO_RULES',
                           'coverage_basis': 'EXPLICIT_NONE_STATEMENT', 'source_id': 'SRC-BYLAW_2023_PDF', 'source_page': 161,
                           'evidence_note': 'x', 'reviewed_by': 'R', 'reviewed_at': '2026-01-01'}])
        proc = self.run_script(pkg, 'scripts/transform/apply_approvals.py', check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('rule rows exist', proc.stderr + proc.stdout)

    def test_incomplete_coverage_cannot_be_approved(self):
        pkg = self.pkg('approve-unknown')
        self.set_approvals(pkg, coverage_reviews=[], approvals=[{'entity_type': 'COVERAGE', 'entity_id': f'COV-PRE-{CSE121}', 'status': 'APPROVED',
                                                                 'approved_by': 'A', 'approved_at': '2026-01-02'}])
        self.run_script(pkg, 'scripts/transform/build_normalized.py')  # back to UNKNOWN: nobody reviewed it
        proc = self.run_script(pkg, 'scripts/transform/apply_approvals.py', check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('cannot be approved', proc.stderr + proc.stdout)

    def test_verified_export_contains_only_approved_coverage_and_manifest_matches(self):
        pkg = self.pkg('export')
        review = {'course_id': CSE121, 'relation_kind': 'PREREQUISITE', 'coverage_status': 'COMPLETE_NO_RULES',
                  'coverage_basis': 'EXPLICIT_NONE_STATEMENT', 'source_id': 'SRC-BYLAW_2023_PDF', 'source_page': 161,
                  'evidence_note': 'Synthetic test review.', 'reviewed_by': 'Test Reviewer', 'reviewed_at': '2026-01-01'}
        approval = {'entity_type': 'COVERAGE', 'entity_id': f'COV-PRE-{CSE121}', 'status': 'APPROVED', 'approved_by': 'Test Approver', 'approved_at': '2026-01-02'}
        self.set_approvals(pkg, coverage_reviews=[review], approvals=[approval])
        self.run_script(pkg, 'scripts/transform/build_normalized.py'); self.run_script(pkg, 'scripts/transform/apply_approvals.py')
        self.run_script(pkg, 'scripts/export/export_verified.py')
        verified = self.jj(pkg, 'verified/rule_coverage.json'); manifest = self.jj(pkg, 'verified/dataset_manifest.json')
        normalized = self.jj(pkg, 'normalized/rule_coverage.json')
        self.assertEqual([r['coverage_id'] for r in verified], [f'COV-PRE-{CSE121}'])
        exported = verified[0]
        self.assertEqual((exported['coverage_status'], exported['approved_by'], exported['reviewed_by']), ('COMPLETE_NO_RULES', 'Test Approver', 'Test Reviewer'))
        self.assertEqual(exported['source_page'], 161)
        # Unapproved and blocked coverage never reaches the authoritative export.
        self.assertTrue(all(r['approval_status'] == 'APPROVED' for r in verified))
        self.assertEqual(self.jj(pkg, 'verified/courses.json'), [])
        self.assertEqual(manifest['approved_rule_coverage_count'], 1)
        self.assertEqual(manifest['excluded_record_counts']['rule_coverage'], len(normalized) - 1)
        self.assertEqual(manifest['prerequisite_coverage'], {**summarize_coverage(normalized)['PREREQUISITE'], 'NOT_RECORDED': 0})
        self.assertEqual(manifest['prerequisite_coverage']['COMPLETE_NO_RULES'], 1)
        self.assertEqual(manifest['corequisite_coverage']['NOT_RECORDED'], manifest['total_course_record_count'])
        self.assertEqual(manifest['total_course_record_count'], 188)
        self.assertEqual(manifest['release_status'], 'BLOCKED'); self.assertFalse(manifest['release_eligible'])
        exclusions = self.jj(pkg, 'reports/verified_export_exclusions.json')['datasets']['rule_coverage']
        self.assertEqual(exclusions['exported'] + exclusions['excluded'], exclusions['total'])
        self.assertIn('NOT_APPROVED:SOURCE_VERIFIED', exclusions['reasons'])
        # Deterministic content hashes.
        self.run_script(pkg, 'scripts/export/export_verified.py')
        self.assertEqual(self.jj(pkg, 'verified/dataset_manifest.json')['dataset_hashes'], manifest['dataset_hashes'])

    def test_validation_rejects_unevidenced_no_rules_and_contradictory_rows(self):
        pkg = self.pkg('validate')
        self.run_script(pkg, 'scripts/validate/validate_data.py', True, '--skip-source-files')  # clean copy passes
        cov = self.jj(pkg, 'normalized/rule_coverage.json')
        by_id = {r['coverage_id']: r for r in cov}
        by_id[f'COV-PRE-{CSE121}']['coverage_status'] = 'COMPLETE_NO_RULES'          # no evidence/review
        by_id['COV-PRE-R23:CAIE:CSE142']['coverage_status'] = 'UNKNOWN'              # contradicts its rule row
        by_id['COV-PRE-R23:CAIE:CSE241']['coverage_status'] = 'COMPLETE_NO_RULES'
        (pkg / 'normalized/rule_coverage.json').write_text(json.dumps(cov), encoding='utf-8')
        proc = self.run_script(pkg, 'scripts/validate/validate_data.py', False, '--skip-source-files')
        self.assertEqual(proc.returncode, 1)
        codes = {e['code'] for e in self.jj(pkg, 'reports/validation_report.json')['details']['errors']}
        self.assertIn('COMPLETE_NO_RULES_WITHOUT_EVIDENCE', codes)
        self.assertIn('COMPLETE_NO_RULES_WITHOUT_REVIEW', codes)
        self.assertIn('COVERAGE_CONTRADICTS_ROWS', codes)

    def test_approval_dates_must_be_real_dates(self):
        pkg = self.pkg('bad-approval-date')
        self.set_approvals(pkg, approvals=[{'entity_type': 'COVERAGE', 'entity_id': 'COV-PRE-R23:CAIE:CSE142', 'status': 'ACADEMICALLY_REVIEWED',
                                            'approved_by': 'A', 'approved_at': '2026-02-30'}])
        proc = self.run_script(pkg, 'scripts/transform/apply_approvals.py', check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('YYYY-MM-DD', proc.stderr + proc.stdout)

    def test_review_entry_rejects_bad_date_unknown_source_and_page(self):
        base = {'course_id': CSE121, 'relation_kind': 'PREREQUISITE', 'coverage_status': 'COMPLETE_NO_RULES',
                'coverage_basis': 'EXPLICIT_NONE_STATEMENT', 'source_id': 'SRC-BYLAW_2023_PDF', 'source_page': 161,
                'evidence_note': 'n', 'reviewed_by': 'R', 'reviewed_at': '2026-01-01'}
        for name, bad in (('date', {'reviewed_at': 'banana'}), ('source', {'source_id': 'SRC-NOPE'}), ('page', {'source_page': 99999})):
            pkg = self.pkg(f'bad-review-{name}')
            self.set_approvals(pkg, coverage_reviews=[{**base, **bad}])
            proc = self.run_script(pkg, 'scripts/transform/apply_approvals.py', check=False)
            self.assertNotEqual(proc.returncode, 0, name)

    def test_complete_with_rules_coverage_cannot_be_approved_while_rows_are_unapproved(self):
        pkg = self.pkg('approve-with-rules')
        self.set_approvals(pkg, approvals=[{'entity_type': 'COVERAGE', 'entity_id': 'COV-PRE-R23:CAIE:CSE142', 'status': 'APPROVED',
                                            'approved_by': 'A', 'approved_at': '2026-01-02'}])
        proc = self.run_script(pkg, 'scripts/transform/apply_approvals.py', check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('rule rows are not APPROVED', proc.stderr + proc.stdout)

    def test_validation_flags_bad_dates_and_approved_coverage_with_unapproved_rows(self):
        pkg = self.pkg('validate-forged')
        cov = self.jj(pkg, 'normalized/rule_coverage.json')
        by_id = {r['coverage_id']: r for r in cov}
        by_id['COV-PRE-R23:CAIE:CSE142'].update(approval_status='APPROVED', approved_by='A', approved_at='not-a-date')
        (pkg / 'normalized/rule_coverage.json').write_text(json.dumps(cov), encoding='utf-8')
        self.assertEqual(self.run_script(pkg, 'scripts/validate/validate_data.py', False, '--skip-source-files').returncode, 1)
        codes = {e['code'] for e in self.jj(pkg, 'reports/validation_report.json')['details']['errors']}
        self.assertIn('INVALID_DATE', codes)
        self.assertIn('APPROVED_COVERAGE_WITH_UNAPPROVED_RULES', codes)

    def test_validation_requires_prerequisite_coverage_for_every_course(self):
        pkg = self.pkg('validate-missing')
        cov = [r for r in self.jj(pkg, 'normalized/rule_coverage.json') if r['coverage_id'] != f'COV-PRE-{CSE121}']
        (pkg / 'normalized/rule_coverage.json').write_text(json.dumps(cov), encoding='utf-8')
        proc = self.run_script(pkg, 'scripts/validate/validate_data.py', False, '--skip-source-files')
        self.assertEqual(proc.returncode, 1)
        codes = {e['code'] for e in self.jj(pkg, 'reports/validation_report.json')['details']['errors']}
        self.assertIn('COVERAGE_MISSING_PREREQUISITE_RECORD', codes)


if __name__ == '__main__':
    unittest.main()
