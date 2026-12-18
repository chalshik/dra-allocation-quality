import math
import unittest

from analysis.paired import RESOLUTION, summarize, t975


class PairedTest(unittest.TestCase):
    def test_t_quantiles(self):
        self.assertEqual(t975(9), 2.262)
        self.assertEqual(t975(35), 2.042)  # between 30 and 40: conservative (df 30)
        self.assertEqual(t975(10_000), 1.960)

    def test_ci_and_resolution(self):
        r = summarize([5.0, 5.2, 4.8, 5.1, 4.9, 5.0, 5.3, 4.7, 5.0, 5.0])  # n=10, sd ~0.17
        self.assertAlmostEqual(r['mean'], 5.0)
        self.assertTrue(r['lo'] > 4.8 and r['hi'] < 5.2)
        self.assertTrue(r['resolved'])

    def test_small_but_significant_is_not_resolved(self):
        r = summarize([0.1, 0.12, 0.09, 0.11, 0.1, 0.1, 0.11, 0.09, 0.1, 0.1])
        self.assertTrue(r['lo'] > 0)
        self.assertLess(abs(r['mean']), RESOLUTION)
        self.assertFalse(r['resolved'])

    def test_large_but_noisy_is_not_resolved(self):
        r = summarize([3.0, -2.0, 2.5, -1.5, 1.0])
        self.assertTrue(r['lo'] < 0 < r['hi'])
        self.assertFalse(r['resolved'])

    def test_single_seed(self):
        r = summarize([1.0])
        self.assertTrue(math.isnan(r['lo']))
        self.assertFalse(r['resolved'])


class FixtureTest(unittest.TestCase):
    """runs_by_seed / paired / diff_of_diffs on a small batch folder in the R layout."""
    HDR = 'mode,seed,unalloc_pct,workload_fp'

    def setUp(self):
        import os, tempfile
        self.root = tempfile.mkdtemp()
        d = os.path.join(self.root, 'B')
        os.makedirs(os.path.join(d, 'runs'))
        open(os.path.join(d, 'header_inflate.txt'), 'w').write(self.HDR + '\n')
        rows = {  # label: {seed: (value, fp, valid)}
            'a1': {1: (10, 'f1', 1), 2: (12, 'f2', 1), 3: (11, 'f3', 1)},
            'b1': {1: (5, 'f1', 1), 2: (6, 'f2', 1), 3: (7, 'f3', 1)},
            'a2': {1: (8, 'f1', 1), 2: (9, 'f2', 1), 3: (9, 'f3', 0)},  # seed 3 invalid
            'b2': {1: (7, 'f1', 1), 2: (7, 'f2', 1), 3: (7, 'f3', 1)},
            'bad': {1: (5, 'XX', 1)}}
        jobs, checks = [], ['tag,attempt,valid']
        for lab, ss in rows.items():
            for s, (v, fp, ok) in ss.items():
                tag = f'{lab}_s{s}'
                jobs.append(f'{tag}\t{lab}\t-seed {s}')
                checks.append(f'{tag},1,{ok}')
                open(os.path.join(d, 'runs', tag + '.csv'), 'w').write(f'{lab},inflate,{s},{v},{fp}\n')
        open(os.path.join(d, 'jobs.txt'), 'w').write('\n'.join(jobs) + '\n')
        open(os.path.join(d, 'checks.csv'), 'w').write('\n'.join(checks) + '\n')

    def test_paired_by_seed(self):
        from analysis.paired import paired
        r = paired('B', 'a1', 'b1', runs_root=self.root)
        self.assertEqual((r['seeds'], r['diffs'], r['dropped']), ([1, 2, 3], [5.0, 6.0, 4.0], []))

    def test_invalid_run_is_dropped_and_reported(self):
        from analysis.paired import paired
        r = paired('B', 'a2', 'b2', runs_root=self.root)
        self.assertEqual((r['seeds'], r['dropped']), ([1, 2], [3]))

    def test_diff_of_diffs_refuses_unequal_seed_sets(self):
        from analysis.paired import diff_of_diffs
        with self.assertRaises(ValueError):
            diff_of_diffs('B', 'a1', 'b1', 'a2', 'b2', runs_root=self.root)

    def test_workload_mismatch_is_an_error(self):
        from analysis.paired import paired
        with self.assertRaises(ValueError):
            paired('B', 'a1', 'bad', runs_root=self.root)


class ChurnHeaderTest(unittest.TestCase):
    def test_churn_rows_use_churn_header(self):
        import os, tempfile
        from analysis.paired import runs_by_seed
        root = tempfile.mkdtemp(); d = os.path.join(root, 'B'); os.makedirs(os.path.join(d, 'runs'))
        open(os.path.join(d, 'header_inflate.txt'), 'w').write('mode,seed,unalloc_pct,workload_fp\n')
        open(os.path.join(d, 'header_churn.txt'), 'w').write('util_avg_pct,failed_work_pct,horizon_h,mode,seed,unalloc_pct,workload_fp\n')
        open(os.path.join(d, 'jobs.txt'), 'w').write('c_s1\tc\t-mode churn -seed 1\n')
        open(os.path.join(d, 'checks.csv'), 'w').write('tag,attempt,valid\nc_s1,1,1\n')
        open(os.path.join(d, 'runs', 'c_s1.csv'), 'w').write('c,80.0,23.5,100.0,churn,1,9.9,fp\n')
        self.assertEqual(runs_by_seed('B', 'c', 'failed_work_pct', runs_root=root), {1: (23.5, 'fp')})
