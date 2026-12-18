import csv
import os
import shutil
import tempfile
import unittest

from analysis.paired import ROOT, paired, paired_x
from analysis.r2 import contrasts, unpaired_levels, verdict

R1 = 'R1-2026-12-05'
R1DIR = os.path.join(ROOT, 'runs', R1)
# R2 label -> R1 label with the same workload (proxy data for the fixture)
PROXY = {'mixed_shared_default_r0.9': 'mixed_shared_blendall2_r0.9', 'mixed_shared_default_r0.75': 'mixed_shared_blendall2_r0.75',
         'mixed_shared_devcount_r0.9': 'mixed_shared_blend2_r0.9', 'mixed_shared_devcount_r0.75': 'mixed_shared_blend2_r0.75',
         'mixed_mig_blend2_ff_r0.9': 'mixed_mig_devcount_ff_r0.9',
         'allnodes_shared_default_r0.9': 'mixed_shared_blendall2_r0.9', 'allnodes_shared_blend2_r0.9': 'mixed_shared_blend2_r0.9'}


def make_fixture(root, allnodes_value='true'):
    os.symlink(R1DIR, os.path.join(root, R1))
    bd = os.path.join(root, 'R2fix')
    os.makedirs(os.path.join(bd, 'runs'))
    for f in ('header_churn.txt', 'build.txt'):
        shutil.copy(os.path.join(R1DIR, f), bd)
    hdr = open(os.path.join(bd, 'header_churn.txt')).read().strip().split(',')
    jobs, checks = [], []
    for lab, src in PROXY.items():
        for s in range(2, 12):
            tag = f'F_{lab}_s{s}'
            row = next(csv.reader(open(os.path.join(R1DIR, 'runs', f'R1_{src}_s{s}.csv'))))
            if lab.startswith('allnodes'):
                row[1 + hdr.index('allnodes')] = allnodes_value
            with open(os.path.join(bd, 'runs', tag + '.csv'), 'w', newline='') as f:
                csv.writer(f).writerow(row)
            jobs.append(f'{tag}\t{lab}\t-mode churn -seed {s}')
            checks.append([tag, 1, 0, 0, 1, 0, 0, 1, 1, '', 1])
    open(os.path.join(bd, 'jobs.txt'), 'w').write('\n'.join(jobs) + '\n')
    with open(os.path.join(bd, 'checks.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow('tag,attempt,exit,err_bytes,rows,pred_mismatch,val_disagree,binary_hash_ok,clean_tree,problem,valid'.split(','))
        w.writerows(checks)


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_contrasts_run_and_match_r1(self):
        make_fixture(self.root)
        c = contrasts('R2fix', runs_root=self.root)
        ref = paired(R1, 'mixed_shared_blend2_r0.9', 'mixed_shared_blendall2_r0.9', 'failed_work_pct')
        got = c['C mixed shared r0.9 blend2-default']
        self.assertEqual((got['n'], round(got['mean'], 9)), (10, round(ref['mean'], 9)))
        self.assertIn('rep mixed shared r0.9 blend2-default [rej_time_8gpu_pct]', c)
        self.assertIn(verdict(c), ('holds under churn', 'net loss lower under blend', 'unresolved'))
        self.assertEqual(set(unpaired_levels('R2fix', runs_root=self.root)), {'0.9', '0.75'})

    def test_missing_allnodes_flag_is_caught(self):
        make_fixture(self.root, allnodes_value='false')
        with self.assertRaisesRegex(ValueError, 'allnodes'):
            contrasts('R2fix', runs_root=self.root)


class PairedXTest(unittest.TestCase):
    def test_same_batch_equals_paired(self):
        a, b = 'mixed_shared_blend2_r0.9', 'mixed_shared_blendall2_r0.9'
        x, p = paired_x(R1, a, R1, b, 'failed_work_pct'), paired(R1, a, b, 'failed_work_pct')
        self.assertEqual((x['n'], round(x['mean'], 9)), (p['n'], round(p['mean'], 9)))

    def test_fp_mismatch_raises(self):  # mixed and reserved draw different workloads
        with self.assertRaisesRegex(ValueError, 'workload_fp'):
            paired_x(R1, 'mixed_shared_blend2_r0.9', R1, 'resv_shared_default_r0.9', 'failed_work_pct')

    def test_binary_mismatch_raises(self):
        with self.assertRaisesRegex(ValueError, 'binary'):
            paired_x(R1, 'mixed_shared_blend2_r0.9', 'KT3-2026-12-05', 'default', 'unalloc_pct')


class VerdictTest(unittest.TestCase):
    def r(self, m, res, n=10):
        return {'mean': m, 'resolved': res, 'n': n}

    def test_rules(self):
        k1, k2 = 'C mixed shared r0.9 blend2-default', 'C mixed shared r0.75 blend2-default'
        self.assertEqual(verdict({k1: self.r(1, True), k2: self.r(2, True)}), 'holds under churn')
        self.assertEqual(verdict({k1: self.r(-1, True), k2: self.r(-2, True)}), 'net loss lower under blend')
        self.assertEqual(verdict({k1: self.r(-1, True), k2: self.r(0.1, False)}), 'unresolved')
        self.assertEqual(verdict({k1: self.r(1, True, 5), k2: self.r(2, True)}), 'insufficient n')

    def test_verdict_needs_two_keys(self):
        with self.assertRaises(ValueError):
            verdict({})

    def test_stranding_rule(self):
        from analysis.r2 import stranding_persists
        def c(v1, f1, v2, f2):
            d = {}
            for rho, a, b in (('0.9', v1, f1), ('0.75', v2, f2)):
                d[f'rep mixed shared r{rho} blend2-default [rej_time_1gpu_pct]'] = self.r(a, a >= 0.3)
                d[f'rep mixed shared r{rho} blend2-default [rej_time_frac_pct]'] = self.r(b, b >= 0.3)
            return d
        self.assertTrue(stranding_persists(c(1, 0, 0, 1)))
        self.assertFalse(stranding_persists(c(1, 0, 0, 0)))
        self.assertFalse(stranding_persists(c(-1, -1, -1, -1)))
