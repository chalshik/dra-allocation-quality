import unittest

from analysis.kt2 import compare, verdict


class KT2Test(unittest.TestCase):
    def test_r1_against_itself_is_identical(self):
        c = compare('R1-2026-12-05', expect={'binary_sha256': '085e79a5831b25c610af94ee98155a52d8d834dd0eb25927789d656cdb91bf4f'})
        self.assertEqual((c['identical'], len(c['differs']), len(c['skipped'])), (1490, 0, 0))
        self.assertEqual(verdict(c), 'identical')

    def test_wrong_build_is_refused(self):
        c = compare('R1-2026-12-05')  # R1 was run with the 1.37 binary, not the expected rc.0 build
        self.assertFalse(c['build_ok'])
        self.assertEqual(verdict(c), 'invalid build')

    def test_cell_mean_changes_zero_on_itself(self):
        from analysis.kt2 import cell_mean_changes
        ch = cell_mean_changes('R1-2026-12-05')
        self.assertEqual(len(ch), 149)
        self.assertTrue(all(v == 0 for v in ch.values()))

    def test_rules(self):
        self.assertEqual(verdict({'identical': 1489, 'differs': [], 'skipped': ['x'], 'build_ok': True}), 'incomplete')
        self.assertEqual(verdict({'identical': 1489, 'differs': [('t', [], 'same')], 'skipped': [], 'build_ok': True}), 'differs')
        self.assertEqual(verdict({'identical': 10, 'differs': [], 'skipped': [], 'build_ok': True}), 'incomplete')
