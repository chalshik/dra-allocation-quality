import shutil
import unittest

from analysis.r14 import classify_runs
from analysis.r16 import EXPECT, R6A, compare, jobs_match, verdict
from analysis.tests.test_r14 import R6A_BUILD, fake_batch


class R16Test(unittest.TestCase):
    def test_r6a_against_itself_is_identical(self):
        c = compare(R6A, expect=R6A_BUILD)
        self.assertTrue(c['jobs_ok'])
        self.assertEqual(verdict(c, classify_runs(R6A)), 'identical')

    def test_registered_build_is_v1374(self):
        self.assertEqual(EXPECT['k8s_commit'], 'f1f5c455cad34a306c94bf844cc68f5feb1ee861')
        self.assertEqual(set(EXPECT), {'binary_sha256', 'k8s_commit', 'go_version', 'drasim_src_tree'})
        c = compare(R6A)                      # R6a ran 93dfa000... on v1.37.3: not the R16 build
        self.assertEqual(verdict(c, classify_runs(R6A)), 'invalid build')

    def test_other_job_list_is_refused(self):
        self.assertFalse(jobs_match('R14-2026-12-13'))   # R6a's list plus -features scheduler
        self.assertTrue(jobs_match(R6A))

    def test_disagreement_label(self):
        root, b = fake_batch([{'tag': 'a', 'exit': 0, 'pred_mismatch': 1, 'val_disagree': 0, 'valid': 0}])
        try:
            ok = {'build_ok': True, 'jobs_ok': True, 'skipped': [], 'identical': 0, 'differs': []}
            self.assertEqual(verdict(ok, classify_runs(b, runs_root=root), n_expected=1), 'v1.37.4 disagrees')
        finally:
            shutil.rmtree(root)


if __name__ == '__main__':
    unittest.main()
