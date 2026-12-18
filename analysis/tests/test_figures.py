"""Figure data match recorded results (KT3, R1: the legacy-BalancedAllocation set, pinned here)."""
import unittest

from analysis.figures import dose, saturation


class FigureDataTest(unittest.TestCase):
    def test_dose_matches_results(self):
        d = dose(kt3='KT3-2026-12-05', r1='R1-2026-12-05')
        sh = {w: round(m, 2) for w, m, *_ in d['shared']}
        self.assertEqual(sh, {0.25: 1.16, 0.5: 2.38, 1: 4.98, 2: 5.7, 10: 5.69})
        self.assertEqual({w: round(m, 2) for w, m, *_ in d['mig']}, {1: 0.81, 2: 1.38, 10: 1.41})
        self.assertTrue(all(n == 10 for *_, n in d['shared'] + d['mig']))

    def test_saturation_has_ten_seeds_per_cell(self):
        d = saturation('R1-2026-12-05')
        self.assertEqual(len(d), 18)
        self.assertTrue(all(len(v) == 10 for v in d.values()))
