from pathlib import Path
import json, unittest, yaml
ROOT=Path(__file__).resolve().parents[1]

def j(rel): return json.loads((ROOT/rel).read_text(encoding='utf-8'))

class DataFoundationTests(unittest.TestCase):
    def test_expected_counts(self):
        exp=yaml.safe_load((ROOT/'configs/expected_counts.yaml').read_text())['expected_counts']
        self.assertEqual(len(j('normalized/courses.json')),exp['courses'])
        self.assertEqual(len(j('normalized/prerequisites.json')),exp['prerequisite_rules'])
        self.assertEqual(len(j('normalized/academic_rules.json')),exp['academic_rules'])
        self.assertEqual(len(j('normalized/program_requirements.json')),exp['program_requirements'])
        self.assertEqual(len(j('normalized/elective_pools.json')),exp['elective_pools'])
        self.assertEqual(len(j('normalized/uel_modules.json')),exp['uel_modules'])
        self.assertEqual(len(j('normalized/uel_asu_mapping.json')),exp['uel_mappings'])
    def test_uel_weights(self):
        sums={}
        for x in j('normalized/uel_asu_mapping.json'):
            sums[x['uel_module_id']]=sums.get(x['uel_module_id'],0)+float(x['weight_percent'])
        self.assertTrue(sums)
        self.assertTrue(all(abs(v-100)<1e-9 for v in sums.values()))
    def test_no_approved_record_has_active_conflict(self):
        active={x['conflict_id'] for x in j('reports/conflicts.json') if x['status'] in ('OPEN','IN_REVIEW','BLOCKED')}
        for fn in ['courses','prerequisites','academic_rules','program_requirements','elective_pools']:
            for x in j(f'normalized/{fn}.json'):
                if x.get('approval_status')=='APPROVED':
                    self.assertFalse(set(x.get('conflict_ids',[])) & active)
    def test_source_count_and_files(self):
        d=yaml.safe_load((ROOT/'configs/documents.yaml').read_text())
        self.assertEqual(len(d['sources']),19)
        if not (ROOT/'raw'/'documents').is_dir():
            self.skipTest('source PDFs are not tracked and are absent in this checkout; registry count verified, file presence not checked')
        for s in d['sources']:
            self.assertTrue((ROOT/s['relative_path']).exists(),s['relative_path'])
    def test_structural_validation_passes(self):
        r=j('reports/validation_report.json')
        self.assertEqual(r['structural_status'],'PASS')
        self.assertEqual(r['errors'],0)

if __name__=='__main__': unittest.main()
