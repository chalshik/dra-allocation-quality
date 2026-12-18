import unittest

from analysis.r1 import mx
from analysis.r5b import choice_verdict, d6_verdict, gap


def g(lo, hi, n=8):
    m = (lo + hi) / 2
    return {'n': n, 'lo': lo, 'hi': hi, 'mean': m, 'resolved': (lo > 0 or hi < 0) and abs(m) >= 0.3}


def per(mis=0, runs=8, unc=0):
    return {f'mixed_{p}_p100': {'runs': runs, 'mismatch': mis, 'runs_uncovered': unc} for p in ('default', 'blend2', 'blendall2')}


class R5bTest(unittest.TestCase):
    def test_choice(self):
        self.assertEqual(choice_verdict(per(), []), 'exact')
        self.assertEqual(choice_verdict(per(mis=1), []), 'inexact')
        self.assertEqual(choice_verdict(per(), ['t']), 'cache incomplete')
        self.assertEqual(choice_verdict(per(runs=7), []), 'insufficient n')
        self.assertEqual(choice_verdict(per(unc=1), []), 'check incomplete')

    def test_uncovered_counts_stuck_counter(self):
        import os, tempfile
        from analysis.r5b import diagnostics
        with tempfile.TemporaryDirectory() as root:
            bd = os.path.join(root, 'B'); os.makedirs(os.path.join(bd, 'runs'))
            hdr = 'placed,score_checked,score_mismatch,batch_hint_used,cache_pools,slice_pools,nodes,cache_devices,slice_devices'
            open(os.path.join(bd, 'header_real.txt'), 'w').write(hdr + '\n')
            open(os.path.join(bd, 'jobs.txt'), 'w').write('t1\tmixed_default_p100\tDRA_POLICY=default\nt2\tmixed_default_p100\tDRA_POLICY=default\n')
            open(os.path.join(bd, 'runs', 't1.csv'), 'w').write('mixed_default_p100,10,10,0,0,1,1,1,4,4\n')
            open(os.path.join(bd, 'runs', 't2.csv'), 'w').write('mixed_default_p100,10,0,0,0,1,1,1,4,4\n')
            open(os.path.join(bd, 'checks.csv'), 'w').write('tag,attempt,valid\nt1,1,1\nt2,1,1\n')
            per_, bad = diagnostics('B', runs_root=root)
        self.assertEqual(per_['mixed_default_p100']['runs_uncovered'], 1)

    def test_d6(self):
        self.assertEqual(d6_verdict({'a': g(-.2, .2), 'b': g(-.1, .25)}), 'supports')
        self.assertEqual(d6_verdict({'a': g(-.2, .2), 'b': g(-.51, -.13)}), 'refutes')
        self.assertEqual(d6_verdict({'a': g(-.2, .2), 'b': g(-.05, .41)}), 'not resolved')
        self.assertEqual(d6_verdict({'a': g(-.2, .2, n=7), 'b': g(-.2, .2)}), 'insufficient n')

    def test_gap_reproduces_r5_against_r1(self):
        r = gap('R5-2026-12-05', 'mixed_blend2', 'R1-2026-12-05', mx('shared', 'blend', 2))
        self.assertEqual(r['n'], 8)
        self.assertAlmostEqual(r['mean'], -0.32, delta=0.005)
