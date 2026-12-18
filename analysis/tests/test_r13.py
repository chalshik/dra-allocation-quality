import os
import unittest

from analysis.paired import summarize
from analysis.r13 import POLS, RHOS, j3_class, lab, ratio_class

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class R13Test(unittest.TestCase):
    def test_job_labels(self):
        lines = [l.rstrip('\n').split('\t') for l in open(os.path.join(ROOT, 'jobs', 'R13.txt')) if not l.startswith('#')]
        want = {lab(p, r) for p in POLS for r in RHOS} | {'mixed_shared_default_r0.9', 'mixed_shared_blend2_r0.9'}
        self.assertEqual({l[1] for l in lines}, want)
        self.assertEqual(len(lines), 10 * len(want))
        for l in lines:
            self.assertEqual('-queue' in l[2], l[1].startswith('q_'))

    def test_ratio_class(self):
        s = range(2, 12)
        self.assertEqual(ratio_class({k: 33.0 for k in s}, {k: 0.0 for k in s}), '>=10x')
        self.assertEqual(ratio_class({k: 0.5 for k in s}, {k: 0.0 for k in s}), 'between')   # under 1 h: not >= 10x
        self.assertEqual(ratio_class({k: 1.5 for k in s}, {k: 1.0 for k in s}), '<=2x')
        self.assertEqual(ratio_class({k: 0.0 for k in s}, {k: 0.0 for k in s}), '<=2x')
        d = {k: 1.0 for k in s}
        d[5] = 30.0
        self.assertEqual(ratio_class(d, {k: 1.0 for k in s}), 'between')

    def test_j3_class(self):
        self.assertEqual(j3_class(summarize([0.05, 0.04, 0.06, 0.05, 0.05, 0.04, 0.06, 0.05, 0.05, 0.05])), 'loss-model effect')
        self.assertEqual(j3_class(summarize([0.5, 0.4, 0.6, 0.5, 0.5, 0.4, 0.6, 0.5, 0.5, 0.5])), 'gap persists')
        self.assertEqual(j3_class(summarize([-0.5, -0.4, -0.6, -0.5, -0.5, -0.4, -0.6, -0.5, -0.5, -0.5])), 'reversed')
        self.assertEqual(j3_class(summarize([2.0, -1.5, 0.3, 1.0, -0.8, 0.5, 0.2, -0.1, 1.2, -0.4])), 'loss-model effect')


if __name__ == '__main__':
    unittest.main()
