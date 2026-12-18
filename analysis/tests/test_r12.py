import os
import unittest

from analysis.paired import summarize
from analysis.r12 import COMP_MARGIN, POLS, REPL, nonstarved_share, sign, verdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class R12Test(unittest.TestCase):
    def test_job_labels(self):
        lines = [l.rstrip('\n').split('\t') for l in open(os.path.join(ROOT, 'jobs', 'R12.txt')) if not l.startswith('#')]
        self.assertEqual({l[1] for l in lines}, set(POLS))
        self.assertEqual(len(lines), 10 * len(POLS))
        self.assertTrue(set(REPL) < set(POLS))

    def test_margin(self):
        small = summarize([1.5, 1.6, 1.4, 1.5, 1.55, 1.45, 1.5, 1.6, 1.4, 1.5])   # CI excludes 0, mean < 2
        self.assertEqual(sign(small, COMP_MARGIN), 'not resolved')
        self.assertEqual(sign(small), 'positive')                                     # 0.3 margin
        self.assertEqual(sign(summarize([5.0])), 'not resolved')                       # single seed

    def test_verdict_keys(self):
        pos = summarize([5.1, 5.4, 5.0, 5.6, 5.3, 5.2, 5.5, 4.9, 5.3, 5.4])
        flat = summarize([0.1, -0.1, 0.05, -0.05, 0.0, 0.1, -0.1, 0.0, 0.05, -0.05])
        neg = summarize([-3.1, -3.4, -3.0, -3.6, -3.3, -3.2, -3.5, -2.9, -3.3, -3.4])
        c = {'J2 blend2 starved-nonstarved cpuused': pos, 'J3 lexpack-lex': flat, 'J4 lexpackall-lexall': neg,
             'lex-default': pos}
        v = verdict(c)
        self.assertEqual((v['J2'], v['J3'], v['J4']), ('positive', 'not resolved', 'negative'))
        self.assertFalse(v['J3 tie-break matters'])
        self.assertTrue(v['J4 tie-break matters'])          # |-3.27| >= 5.27 / 2
        c['J4 lexpackall-lexall'] = summarize([-1.1, -1.4, -1.0, -1.6, -1.3, -1.2, -1.5, -0.9, -1.3, -1.4])
        self.assertFalse(verdict(c)['J4 tie-break matters'])

    def test_nonstarved_share(self):
        # C = 30 CPU-only of U = 100 allocated; starved part: 20 CPU-only of 25 allocated -> rest 10 of 75
        x, g, s = 100 * 20 / 30, 30.0, 80.0
        self.assertAlmostEqual(nonstarved_share(x, g, s), 100 * 10 / 75)
        self.assertIsNone(nonstarved_share(50.0, 30.0, 0.0))


if __name__ == '__main__':
    unittest.main()
