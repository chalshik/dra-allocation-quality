import csv
import math
import os
import tempfile
import unittest

from analysis import r15
from analysis.r15 import (CELLS, MIXED, classify, consistency, curve_row, first_at, first_common, first_losses,
                          g3_arm, jobs_match, median_or_never, spread, v1)

CAP = 6212000
LOST = ['arrived_pct', 'arrived_before_milli', 'cap_milli', 'gpus', 'cpu', 'mem', 'n_static', 's_gpu', 's_gpu_cpu',
        's_gpu_mem', 's_cpu_mem', 'n_fit', 'a_gpu', 'a_disagree', 'a_fit', 's_gpu_claimless_cpu', 's_gpu_cpu_used']
FREE = ['arrived_pct', 'gpuidle_nodes8', 'empty_nodes8', 'gpuidle_nodes', 'gpuidle8_cpu_free_med',
        'gpuidle8_claimless_cpu', 'gpuidle8_cpu_used', 'gpuidle8_g3', 'gpuidle8_g2']


def lrow(before_pct, s_gpu=0, s_cpu_mem=5, n_fit=0, n_static=600, a_fit=0, a_dis=0, s_gpu_cpu=None, s_gpu_mem=None):
    before = int(before_pct * CAP / 100)
    s_gpu_cpu = s_gpu if s_gpu_cpu is None else s_gpu_cpu
    s_gpu_mem = s_gpu if s_gpu_mem is None else s_gpu_mem
    return dict(zip(LOST, [100 * (before + 8000) / CAP, before, CAP, 8, 64200, 263168, n_static, s_gpu, s_gpu_cpu, s_gpu_mem,
                           s_cpu_mem, n_fit, s_gpu, a_dis, a_fit, 0, 0]))


def write(path, fields, rows):
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        w.writerows(rows)


def fake(lost_by_seed, onset_by_seed=None, g3_zero_at=3):
    """A batch with the four cells x seeds 2-11; every cell gets the same lost rows per seed."""
    root = tempfile.mkdtemp()
    d = os.path.join(root, 'X')
    os.makedirs(os.path.join(d, 'curves'))
    jobs, checks = [], []
    for lab in CELLS:
        for seed in range(2, 12):
            tag = f'R1_{lab}_s{seed}'
            jobs.append(f'{tag}\t{lab}\t-seed {seed}\n')
            checks.append({'tag': tag, 'valid': '1'})
            rows = lost_by_seed.get(seed, [])
            write(os.path.join(d, 'curves', tag + '.lost.csv'), LOST, rows)
            write(os.path.join(d, 'curves', tag + '.free8.csv'), FREE,
                  [dict(zip(FREE, [p, max(0, 600 - 60 * p), 0, 0, 0, 0, 0, 0 if p >= g3_zero_at else 39, 0]))
                   for p in range(1, 101)])
            on = (onset_by_seed or {}).get(seed, curve_row(rows[0]) if rows else None)
            write(os.path.join(d, 'curves', tag + '.csv'),
                  ['arrived_pct', 'alloc_pct', 'lost_multi_pct', 'lost_single_pct', 'lost_share_pct'],
                  [{'arrived_pct': p, 'alloc_pct': p, 'lost_multi_pct': 0.13 if on and p >= on else 0,
                    'lost_single_pct': 0, 'lost_share_pct': 0} for p in range(1, 101)])
    with open(os.path.join(d, 'jobs.txt'), 'w') as f:
        f.writelines(jobs)
    write(os.path.join(d, 'checks.csv'), ['tag', 'valid'], checks)
    return root


class R15Test(unittest.TestCase):
    def test_classify(self):
        self.assertEqual(classify(lrow(3, s_gpu=0)), 'device')
        self.assertEqual(classify(lrow(3, s_gpu=0, s_cpu_mem=0)), 'both')
        self.assertEqual(classify(lrow(3, s_gpu=4)), 'resources')

    def test_curve_row_crossing_and_exact(self):
        # a task arriving at 4.95 % that ends at 5.08 % is in curve row 5 (row 5 is written after it)
        self.assertEqual(curve_row({'arrived_before_milli': int(0.0495 * CAP), 'cap_milli': CAP}), 5)
        self.assertEqual(curve_row({'arrived_before_milli': int(0.0501 * CAP), 'cap_milli': CAP}), 6)
        # arrived before exactly 5 %: row 5 was already written, so the loss is in row 6
        self.assertEqual(curve_row({'arrived_before_milli': CAP * 5 // 100, 'cap_milli': CAP}), 6)

    def test_v1_thresholds(self):
        mk = lambda d, b, r: {s: {'class': c} for s, c in zip(range(2, 12), ['device'] * d + ['both'] * b + ['resources'] * r)}
        self.assertEqual(v1(mk(6, 2, 2))['label'], 'device-side')
        self.assertEqual(v1(mk(6, 1, 3))['label'], 'split')
        self.assertEqual(v1(mk(1, 1, 8))['label'], 'resource-side')
        self.assertEqual(v1({s: None for s in range(2, 12)})['n'], 0)

    def test_first_losses_consistency_and_arms(self):
        lost = {s: [lrow(s + 0.5, s_gpu=0 if s < 10 else 3, n_static=39 if s == 2 else 600), lrow(50)] for s in range(2, 12)}
        root = fake(lost)
        fl = first_losses('X', MIXED, root)
        self.assertEqual(v1(fl)['device'], 8)
        self.assertEqual(g3_arm(fl), {'rare_first': 1, 'n': 10})
        self.assertEqual(first_common('X', MIXED, root)[2], 51)   # seed 2's first loss is rare; next one at 50 %
        c = consistency('X', root)
        self.assertEqual((c['rows'], c['a_fit_pos'], c['a_disagree_pos'], c['n_fit_pos'], c['onset_mismatch']), (80, 0, 0, 0, []))

    def test_consistency_can_fail(self):
        root = fake({2: [lrow(3.5, a_fit=1)], 3: [lrow(4.5, a_dis=2)], 5: [lrow(6.5, n_static=0)]}, onset_by_seed={4: 7})
        c = consistency('X', root)
        self.assertEqual((c['a_fit_pos'], c['a_disagree_pos'], c['n_static_zero']), (4, 4, 4))  # one per cell
        self.assertEqual(len(c['onset_mismatch']), 4)  # seed 4: curve loses at 7 %, lost log has no row

    def test_median_or_never_and_spread(self):
        nan = float('nan')
        self.assertEqual(median_or_never([1, 2, 3, nan]), (2.5, 1))
        self.assertEqual(median_or_never([1, nan, nan, nan]), ('never', 3))
        sp = spread('X', MIXED, fake({}, g3_zero_at=4))
        self.assertEqual(sp['g3_zero'], (4.0, 0, 10))
        self.assertEqual(sp['idle8_le_few'], (10.0, 0, 10))   # 600 - 60 p <= 10 from p = 10
        self.assertEqual(sp['idle8_zero'], (10.0, 0, 10))

    def test_first_at(self):
        rows = [{'arrived_pct': p, 'x': 20 - p} for p in range(1, 20)]
        self.assertEqual(first_at(rows, 'x', 10), 10)
        self.assertTrue(math.isnan(first_at(rows, 'x', -1)))

    def test_r6a_job_list_is_not_r15(self):
        self.assertFalse(jobs_match(r15.R6A))


class R15Round2Test(unittest.TestCase):
    def test_later_rules(self):
        from analysis.r15 import later
        nan = float('nan')
        self.assertTrue(later(5, 3))
        self.assertFalse(later(3, 3))      # tie is not later
        self.assertTrue(later(nan, 3))     # never is later than any number
        self.assertFalse(later(3, nan))
        self.assertFalse(later(nan, nan))  # never vs never is not later

    def test_labels(self):
        from analysis.r15 import identity_label, v2_label
        ok = {'a_fit_pos': 0, 'a_disagree_pos': 0, 'n_fit_pos': 0, 'n_static_zero': 0, 'onset_mismatch': []}
        self.assertEqual(v2_label(ok), 'consistent')
        self.assertEqual(v2_label(ok | {'onset_mismatch': [('t', 5, 6)]}), 'harness')
        self.assertEqual(v2_label(ok | {'n_static_zero': 1}), 'infeasible-task')
        self.assertEqual(identity_label({'identical': 40, 'differs': 0, 'skipped': 0}), 'identical')
        self.assertEqual(identity_label({'identical': 39, 'differs': 0, 'skipped': 1}), 'incomplete or differs')

    def test_random_later_and_g3_first(self):
        from analysis.r15 import RANDOM, g3_first, random_later
        root = fake({}, g3_zero_at=3)
        self.assertEqual(random_later('X', root), {'random_later': 0, 'n': 10, 'label': 'device-blind in general'})  # ties
        self.assertEqual(g3_first('X', MIXED, root), {'g3_first': 10, 'n': 10})   # G3 empty at 3 %, <=10 idle at 10 %
        self.assertEqual(g3_first('X', RANDOM, fake({}, g3_zero_at=10)), {'g3_first': 0, 'n': 10})  # same row: not before

    def test_v1_common_skips_rare(self):
        from analysis.r15 import first_common_losses
        root = fake({2: [lrow(1.5, n_static=39), lrow(9.5, s_gpu=3)]})
        fc = first_common_losses('X', MIXED, root)
        self.assertEqual((fc[2]['class'], fc[3]), ('resources', None))


class ShortResourceTest(unittest.TestCase):
    def test_counts(self):
        from analysis.r15 import short_resource
        root = fake({2: [lrow(1.5, n_static=39, s_gpu=2, s_gpu_cpu=0, s_gpu_mem=1), lrow(9.5, s_gpu=3, s_gpu_cpu=0, s_gpu_mem=0)],
                     3: [lrow(4.5, s_gpu=0)]})
        out = short_resource('X', root)
        self.assertEqual(out['rare'], {'n': 1, 'cpu_short_all': 1, 'mem_short_all': 0})
        self.assertEqual(out['common'], {'n': 1, 'cpu_short_all': 1, 'mem_short_all': 1})
