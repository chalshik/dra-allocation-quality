import csv
import os
import tempfile
import unittest

from analysis.paired import summarize
from analysis.r10 import NEW, cpu_only, gpu_tasks_match, replicates, share, sign, trend, verdict, welch


def r(m, lo, hi):
    return {'mean': m, 'lo': lo, 'hi': hi, 'n': 10, 'resolved': (lo > 0 or hi < 0) and abs(m) >= 0.3}


POS, NR = r(2, 1.5, 2.5), r(0.1, -0.2, 0.4)
X = [5.1, 5.4, 5.0, 5.6, 5.3, 5.2, 5.5, 4.9, 5.3, 5.4]
Y = [3.6, 3.9, 3.5, 3.8, 3.7, 3.4, 4.0, 3.6, 3.8, 3.7]


class R10Test(unittest.TestCase):
    def test_sign_through_summarize(self):
        # the 0.3 threshold is applied by analysis.paired.summarize, not by the test helper
        small = summarize([0.2, 0.21, 0.19, 0.2, 0.22, 0.18, 0.2, 0.21, 0.19, 0.2])
        self.assertTrue(small['lo'] > 0)
        self.assertEqual(sign(small), 'not resolved')
        self.assertEqual(sign(summarize([x - y for x, y in zip(X, Y)])), 'positive')
        self.assertEqual(sign(summarize([y - x for x, y in zip(X, Y)])), 'negative')

    def test_welch_exact(self):
        w = welch(X, Y)
        self.assertAlmostEqual(w['mean'], 1.57, places=6)
        self.assertAlmostEqual(w['lo'], 1.3785, places=3)   # df 17.4 floored to 17, t 2.110
        self.assertAlmostEqual(w['hi'], 1.7615, places=3)
        self.assertTrue(w['resolved'])
        self.assertFalse(welch(X, X)['resolved'])

    def test_trend(self):
        steps = {'b - a': POS, 'c - b': NR}
        self.assertEqual(trend(steps, POS), 'increasing')
        self.assertEqual(trend(steps, NR), "not resolved / flat at ['c - b']")
        steps['d - c'] = r(-1, -1.5, -0.5)
        self.assertEqual(trend(steps, POS), "falls at ['d - c']")
        # a resolved step below the margin is not a fall
        steps['d - c'] = r(-0.2, -0.25, -0.15)
        self.assertEqual(trend(steps, POS), 'increasing')

    def test_verdict(self):
        c = {f'{d} blend2-default': x for d, x in zip(NEW, (NR, POS, POS))}
        self.assertEqual(verdict(c, {'b - a': POS}, POS),
                         {'cpu050': 'not resolved', 'cpu200': 'positive', 'cpu250': 'positive', 'trend': 'increasing'})

    def _lists(self, d, other_gpu=False):
        rows = {'default': [('a', 4000, 0), ('b', 8000, 1), ('c', 2000, 0)],
                'cpu100': [('x', 6000, 0), ('y', 8000, 2 if other_gpu else 1)]}
        for pl, rr in rows.items():
            with open(os.path.join(d, f'openb_pod_list_{pl}.csv'), 'w', newline='') as f:
                w = csv.writer(f)
                w.writerow(['name', 'cpu_milli', 'num_gpu'])
                w.writerows(rr)

    def test_share_cpu_only_gpu_match(self):
        with tempfile.TemporaryDirectory() as d:
            self._lists(d)
            self.assertEqual(share('default', d), 66.7)
            self.assertEqual(cpu_only('default', d), (2, 6.0, 3.0))
            self.assertEqual(gpu_tasks_match(('cpu100',), d), [])
        with tempfile.TemporaryDirectory() as d:
            self._lists(d, other_gpu=True)
            self.assertEqual(gpu_tasks_match(('cpu100',), d), ['cpu100'])

    def _batch(self, root, name, vals, seeds=range(2, 12), sha='abc'):
        bd = os.path.join(root, name)
        os.makedirs(os.path.join(bd, 'runs'))
        with open(os.path.join(bd, 'build.txt'), 'w') as f:
            f.write(f'binary_sha256 {sha}\n')
        with open(os.path.join(bd, 'header_inflate.txt'), 'w') as f:
            f.write('seed,unalloc_pct,workload_fp,wall_ms\n')
        jobs, checks = [], ['tag,valid']
        for p in ('default', 'blend2'):
            for s in seeds:
                tag = f'{name}_{p}_s{s}'
                jobs.append(f'{tag}\tcpu100_{p}\t-seed {s}')
                checks.append(f'{tag},1')
                with open(os.path.join(bd, 'runs', tag + '.csv'), 'w') as f:
                    f.write(f'cpu100_{p},{s},{vals.get((p, s), "7.13")},fp{s},{s * 7}\n')
        with open(os.path.join(bd, 'jobs.txt'), 'w') as f:
            f.write('\n'.join(jobs) + '\n')
        with open(os.path.join(bd, 'checks.csv'), 'w') as f:
            f.write('\n'.join(checks) + '\n')

    def test_replicates(self):
        with tempfile.TemporaryDirectory() as root:
            self._batch(root, 'A', {})
            self._batch(root, 'B', {})
            self.assertEqual(replicates('A', 'B', runs_root=root), {})
            self._batch(root, 'C', {('blend2', 5): '9.99'})
            self.assertIn('unalloc_pct differs at seeds [5]', replicates('A', 'C', runs_root=root)['blend2'])
            self._batch(root, 'D', {}, seeds=range(2, 11))
            self.assertIn('seeds', replicates('A', 'D', runs_root=root)['default'])


if __name__ == '__main__':
    unittest.main()
