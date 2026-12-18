import shutil
import unittest

from analysis.kt2v138 import EXPECT, R6A, R14, compare, overlay_ok, verdict
from analysis.r14 import classify_runs
from analysis.tests.test_r14 import R6A_BUILD, fake_batch


class KT2v138Test(unittest.TestCase):
    def test_r14_against_r6a_is_identical_when_build_is_waived(self):
        # R14 ran R6a's list plus the flag on v1.37.3; with its own build record it passes everything else.
        c = compare(R14, expect={'binary_sha256': 'e5b9e93ddc001f757c965bd56f2aa8ab81a5b1214cf685a4369e561ca5bdd20b'},
                    check_overlay=False)
        self.assertTrue(c['jobs_ok'])
        self.assertTrue(c['build_ok'])
        self.assertEqual(verdict(c, classify_runs(R14)), 'identical')

    def test_registered_build_is_v1380(self):
        self.assertEqual(EXPECT['k8s_commit'], 'bc998a1c03da86cbfa27d4904077a94ac827033f')
        self.assertEqual(set(EXPECT), {'binary_sha256', 'k8s_commit', 'go_version', 'drasim_src_tree'})
        c = compare(R14)                      # R14 ran e5b9e93d... on v1.37.3: not the KT2 build
        self.assertEqual(verdict(c, classify_runs(R14)), 'invalid build')

    def test_r6a_job_list_is_refused(self):
        c = compare(R6A, expect=R6A_BUILD, check_overlay=False)   # no ' -features scheduler'
        self.assertFalse(c['jobs_ok'])
        self.assertEqual(verdict(c, classify_runs(R6A)), 'invalid jobs')

    def test_overlay_tree_check(self):
        # The shipped drasim/src-k8s138 is the tree the KT2 binary was built from.
        self.assertTrue(overlay_ok())
        self.assertFalse(overlay_ok(tree='0' * 40))

    def test_disagreement_label(self):
        root, b = fake_batch([{'tag': 'a', 'exit': 0, 'pred_mismatch': 1, 'val_disagree': 0, 'valid': 0}])
        try:
            ok = {'build_ok': True, 'jobs_ok': True, 'skipped': [], 'identical': 0, 'differs': []}
            self.assertEqual(verdict(ok, classify_runs(b, runs_root=root), n_expected=1), 'v1.38.0 disagrees')
        finally:
            shutil.rmtree(root)


if __name__ == '__main__':
    unittest.main()
