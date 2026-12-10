import unittest
from hashlib import sha256

from workbench import compare_local


LEFT = '<main>\n<p>Copper crane clearance: 42 cm.</p>\n<p>Survey scope: copper crane.</p>\n</main>'
RIGHT = '<main>\n<p>Copper crane clearance: 47 cm.</p>\n<p>Survey scope: copper crane.</p>\n<p hidden>Copper crane clearance: 99 cm.</p>\n</main>'


class LocalComparisonTests(unittest.TestCase):
    def compare(self, right=RIGHT, query='copper crane'):
        return compare_local(('Day shift', LEFT), ('Night shift', right), 'p', query)

    def test_conflicting_reports_keep_exact_local_citations(self):
        out = self.compare()
        self.assertEqual((out['shared_wording'], out['left_only_wording'], out['right_only_wording']), (1, 1, 1))
        self.assertIn('not a contradiction', out['status'])
        for side, raw, value in zip(out['sources'], (LEFT, RIGHT), (42, 47)):
            self.assertEqual(side['source']['sha256'], sha256(raw.encode()).hexdigest())
            self.assertEqual(len(side['shown']), 2)
            self.assertIn('2', side['shown'][0]['location'])
            self.assertEqual(side['shown'][0]['text'], f'Copper crane clearance: {value} cm.')
        self.assertEqual(out['external_requests'], 0)

    def test_relabeling_and_insufficient_evidence(self):
        self.assertIn('not independent', self.compare(LEFT)['status'])
        self.assertIn('Insufficient', self.compare(query='42')['status'])
        self.assertIn('does not verify', self.compare(RIGHT.replace('47', '42'))['status'])

    def test_caps_do_not_truncate_counts(self):
        left = '<p>Copper one.</p>' * 31 + '<p>Copper two.</p>'
        out = compare_local(('A', left), ('B', '<p>Copper two.</p>'), 'p', 'Copper')
        self.assertEqual((out['shared_wording'], out['left_only_wording']), (1, 1))
        self.assertEqual(out['sources'][0]['matching_rows'], 32)
        self.assertEqual(len(out['sources'][0]['shown']), 30)
