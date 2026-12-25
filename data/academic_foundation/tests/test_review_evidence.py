"""Reviewer evidence package: parsers, derived facts and the "decides nothing" guarantees."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts' / 'export'))
sys.path.insert(0, str(ROOT / 'scripts'))
import build_review_evidence as evidence  # noqa: E402

STUDY_PLAN = (
    'Study Plan \nCode \nCourse Title \nWeight \nContact Hours \nPre-requisites \nCH \nECTS \nSWL \nLec \nTut \nLab \nTT \n'
    'Semester (1) \nPHM114 \nIntroduction to Discrete Mathematics \n2 \n3 \n75 \n2 \n1 \n0 \n3 \n'
    'CSE121 \nIntroduction to Logic Design \n2 \n5 \n125 \n2 \n1 \n0 \n2 \n \n'
    'CSE141 \nIntroduction to Computer Programming \n3 \n4 \n100 \n2 \n1 \n2 \n5 \n \n'
    '- \nASU Elective (1) \n2 \n3 \n75 \n2 \n0 \n0 \n2 \n \nTotal \n18 \n30 \n'
    'Semester (3) \nPHM213 \nDifferential Equations \n3 \n5 \n125 \n2 \n2 \n0 \n4 \nPHM112 \n'
    'CSE221 \nLogic Design and Computer Organization \n4 \n7 \n175 \n3 \n2 \n1 \n6 \nCSE141 AND CSE121 \n'
    'CSE241 \nObject-Oriented Computer Programming \n3 \n5 \n125 \n2 \n1 \n2 \n5 \nCSE141 \n'
    'CSE242 \nSoftware Engineering Basics \n3 \n5 \n125 \n2 \n1 \n2 \n5 \nCSE141 \nTotal \n'
)
SPEC_PAGE = (
    'Ain Shams University \nPage 549 of  828 \n \n \nCSE121 \nIntroduction to Logic Design \n2 CH \nPrerequisites \n  \n'
    'Number of weekly Contact Hours \nLecture \nTutorial \nLaboratory \n2 \n1 \n0 \nCourse Content \nDigital systems. \n'
    'CSE221 \nLogic Design and Computer Organization \n4 CH \nPrerequisites \nCSE121 AND CSE141  \n'
    'Number of weekly Contact Hours \nLecture \n3 \nCourse Content \nComputer organization. Co-requisites: lab \n'
)


class ParserTests(unittest.TestCase):
    def test_blank_cell_is_reported_as_blank_never_as_none(self):
        row = evidence.study_plan_row(STUDY_PLAN, 'CSE121')
        self.assertEqual(row['title'], 'Introduction to Logic Design')
        self.assertEqual(row['prerequisite_cell'], '')
        self.assertNotIn('none', row['raw'].lower())

    def test_row_followed_by_an_unnamed_elective_slot_has_a_blank_cell(self):
        self.assertEqual(evidence.study_plan_row(STUDY_PLAN, 'CSE141')['prerequisite_cell'], '')

    def test_prerequisite_cells_with_and_and_single_codes_are_read_per_row(self):
        self.assertEqual(evidence.study_plan_row(STUDY_PLAN, 'CSE221')['prerequisite_cell'], 'CSE141 AND CSE121')
        self.assertEqual(evidence.study_plan_row(STUDY_PLAN, 'CSE241')['prerequisite_cell'], 'CSE141')
        self.assertEqual(evidence.study_plan_row(STUDY_PLAN, 'CSE242')['prerequisite_cell'], 'CSE141')

    def test_a_preceding_row_prerequisite_is_not_attributed_to_the_next_course(self):
        self.assertEqual(evidence.study_plan_row(STUDY_PLAN, 'PHM213')['prerequisite_cell'], 'PHM112')
        self.assertIsNone(evidence.study_plan_row(STUDY_PLAN, 'CSE999'))

    def test_header_excerpt_starts_at_the_code_column(self):
        self.assertTrue(evidence.table_header_columns(STUDY_PLAN).startswith('Code | Course Title'))

    def test_spec_form_blank_and_valued_fields(self):
        blank = evidence.spec_form(SPEC_PAGE, 'CSE121')
        valued = evidence.spec_form(SPEC_PAGE, 'CSE221')
        self.assertEqual(blank['prerequisites_field'], '')
        self.assertEqual(blank['printed_page'], '549 of 828')
        self.assertFalse(blank['has_corequisite_field'])
        self.assertEqual(valued['prerequisites_field'], 'CSE121 AND CSE141')
        self.assertTrue(valued['has_corequisite_field'])  # the label is detected when present
        self.assertIsNone(evidence.spec_form(SPEC_PAGE, 'CSE999'))

    def test_blank_form_statistic_counts_labels_without_values(self):
        total, blank = evidence.blank_prerequisite_form_statistics({1: SPEC_PAGE})
        self.assertEqual((total, blank), (2, 1))


class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = evidence.collect(evidence.DEFAULT_COURSES)
        cls.text = evidence.render(cls.records)

    def test_states_come_from_the_datasets_and_nothing_is_approved(self):
        by_code = {r['code']: r for r in self.records}
        self.assertEqual(by_code['CSE121']['prerequisite_coverage']['coverage_status'], 'COMPLETE_NO_RULES')
        self.assertEqual(by_code['CSE141']['prerequisite_coverage']['coverage_status'], 'COMPLETE_NO_RULES')
        self.assertEqual(by_code['CSE221']['prerequisite_coverage']['coverage_status'], 'COMPLETE_WITH_RULES')
        for record in self.records:
            self.assertNotEqual(record['course']['approval_status'], 'APPROVED')
            self.assertNotEqual(record['prerequisite_coverage']['approval_status'], 'APPROVED')
            coverage = record['prerequisite_coverage']
            self.assertEqual(bool(coverage['reviewed_by']), coverage['coverage_status'] == 'COMPLETE_NO_RULES')
            self.assertEqual(record['conflicts'], [])

    def test_document_decides_nothing_and_applies_nothing(self):
        text = self.text
        self.assertIn('approves nothing and decides nothing', text)
        self.assertIn('Reviewer template (NOT applied)', text)
        self.assertNotIn('absence of a row is evidence', text.lower())
        template = text.split('```yaml')[1].split('```')[0]
        for line in template.splitlines():
            if 'reviewed_by' in line or 'approved_by' in line or 'reviewed_at' in line:
                self.assertIn('<', line, line)  # placeholders only; no invented names or dates
        self.assertNotIn('"2026', template)

    def test_template_orders_approvals_rule_rows_then_coverage_then_course(self):
        template = self.text.split('approvals:')[1]
        self.assertLess(template.index('entity_type: PREREQUISITE'), template.index('entity_type: COVERAGE'))
        self.assertLess(template.index('entity_type: COVERAGE'), template.index('entity_type: COURSE'))

    def test_generation_never_edits_the_approval_configuration(self):
        path = ROOT / 'configs' / 'approvals.yaml'
        before = path.read_bytes()
        evidence.render(evidence.collect(evidence.DEFAULT_COURSES))
        self.assertEqual(path.read_bytes(), before)

    def test_source_excerpts_match_the_extracted_text_when_available(self):
        if not (ROOT / 'raw' / 'extracted_text').is_dir():
            self.skipTest('raw/extracted_text is not tracked; excerpt checks need the local extraction')
        by_code = {r['code']: r for r in self.records}
        forms = {r['code']: r['evidence']['spec_forms'] for r in self.records}
        self.assertEqual(by_code['CSE121']['evidence']['study_plan']['prerequisite_cell'], '')
        self.assertEqual(by_code['CSE221']['evidence']['study_plan']['prerequisite_cell'], 'CSE141 AND CSE121')
        self.assertEqual([f['prerequisites_field'] for f in forms['CSE121']], [''])
        self.assertEqual([f['prerequisites_field'] for f in forms['CSE221']], ['CSE121 AND CSE141'])
        self.assertFalse(any(f['has_corequisite_field'] for f in forms['CSE121'] + forms['CSE141']))


if __name__ == '__main__':
    unittest.main()
