import csv
import os
import tempfile
import unittest

from analysis.paired import runs_by_seed
from analysis.robust import eight_gpu_share

COLS = ['name', 'cpu_milli', 'memory_mib', 'num_gpu', 'gpu_milli', 'gpu_spec', 'qos', 'pod_phase',
        'creation_time', 'deletion_time', 'scheduled_time']


class EightGpuShareTest(unittest.TestCase):
    def test_synthetic(self):
        # durations 10, 20, 30, 40 s; one 8-GPU task (40 s); one task without a valid duration gets the median
        rows = [('a', 1, 1, 1, 500, 0, 10), ('b', 1, 1, 0, 0, 0, 20), ('c', 1, 1, 2, 1000, 0, 30),
                ('d', 1, 1, 8, 1000, 0, 40), ('e', 1, 1, 1, 1000, 5, 5)]
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'openb_pod_list_x.csv'), 'w', newline='') as f:
                w = csv.writer(f)
                w.writerow(COLS)
                for n, c, m, g, gm, t0, t1 in rows:
                    w.writerow([n, c, m, g, gm, '', 'LS', 'Running', t0, t1, 0])
            r = eight_gpu_share(caps=(None, 0.5), pods='x', trace=d)
            # no cap: work = 0.5*10 + 0 + 2*30 + 8*40 + 1*30 (median of [10,20,30,40] = durs[2] = 30) = 415
            self.assertEqual(r['none']['share8 %'], round(100 * 320 / 415, 1))
            # q 0.5: cap = durs[int(0.5*3)] = durs[1] = 20 -> 0.5*10 + 2*20 + 8*20 + 20 = 225
            self.assertEqual(r['0.5']['share8 %'], round(100 * 160 / 225, 1))
            self.assertEqual(r['0.5']['8gpu tasks at cap'], 1)

    def test_matches_simulator_at_p99(self):
        # at the cap the paper uses (p99), the expected share must sit inside the per-run measured range
        r = eight_gpu_share(caps=(0.99,))['0.99']['share8 %']
        v = [x for x, _ in runs_by_seed('R6a-2026-12-05', 'mixed_shared_blend2_r0.9', 'offered_time_8gpu_pct').values()]
        self.assertTrue(min(v) <= r <= max(v), (r, min(v), max(v)))


if __name__ == '__main__':
    unittest.main()
