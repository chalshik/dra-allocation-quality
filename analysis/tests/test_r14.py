import csv
import os
import shutil
import tempfile
import unittest

from analysis.paired import ROOT
from analysis.r14 import R6A, classify_runs, compare, jobs_match, verdict

R6A_BUILD = {'binary_sha256': '93dfa000750a95d20a1730f01bf059877472b438970395b5ca4e0a8e24835c89',
             'k8s_commit': 'f81a9c5f95912fd97b7c8aa4966301aeae84a253'}
FIELDS = ['tag', 'attempt', 'exit', 'err_bytes', 'rows', 'pred_mismatch', 'val_disagree',
          'binary_hash_ok', 'clean_tree', 'problem', 'valid']


def fake_batch(rows, errs=None):
    """A minimal batch dir with jobs.txt, checks.csv and .err files; returns (runs_root, name)."""
    root = tempfile.mkdtemp()
    d = os.path.join(root, 'X')
    os.makedirs(os.path.join(d, 'runs'))
    with open(os.path.join(d, 'jobs.txt'), 'w') as f:
        for t in dict.fromkeys(r['tag'] for r in rows):
            f.write(f"{t}\tcell_{t}\t-scenario mig\n")
    with open(os.path.join(d, 'checks.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({**{k: '' for k in FIELDS}, 'attempt': 1, 'problem': '', **r})
    for tag, text in (errs or {}).items():
        open(os.path.join(d, 'runs', tag + '.err'), 'w').write(text)
    return root, 'X'


class R14Test(unittest.TestCase):
    def test_r6a_against_itself_is_identical(self):
        c = compare(R6A, expect=R6A_BUILD, check_jobs=False)
        runs = classify_runs(R6A)
        self.assertEqual((c['identical'], len(c['differs']), len(c['skipped'])), (1490, 0, 0))
        self.assertEqual(len(runs['valid']), 1490)
        self.assertEqual(verdict(c, runs), 'identical')

    def test_unregistered_build_is_refused(self):
        c = compare(R6A, check_jobs=False)   # R6a ran binary 93dfa000..., not the registered R14 build
        self.assertEqual(verdict(c, classify_runs(R6A)), 'invalid build')

    def test_job_list_without_flag_is_refused(self):
        self.assertFalse(jobs_match(R6A))     # R6a's own list lacks -features scheduler
        c = compare(R6A, expect=R6A_BUILD)
        self.assertEqual(verdict(c, classify_runs(R6A)), 'invalid jobs')

    def test_classify_mismatch_error_and_crash(self):
        root, b = fake_batch([
            {'tag': 'a', 'exit': 0, 'pred_mismatch': 0, 'val_disagree': 0, 'valid': 1},
            {'tag': 'b', 'exit': 0, 'pred_mismatch': 3, 'val_disagree': 0, 'valid': 0},
            {'tag': 'c', 'exit': 1, 'pred_mismatch': 0, 'val_disagree': 0, 'valid': 0},
            {'tag': 'd', 'exit': -9, 'pred_mismatch': 0, 'val_disagree': 0, 'valid': 0},
        ], errs={'c': 'error: allocator rejected a node the mirror considers feasible: n1\n', 'd': ''})
        try:
            runs = classify_runs(b, runs_root=root)
            self.assertEqual(runs['valid'], ['a'])
            self.assertEqual([t for t, _ in runs['disagree']], ['b', 'c'])
            self.assertEqual([t for t, _ in runs['operational']], ['d'])
            ok = {'build_ok': True, 'jobs_ok': True, 'skipped': [], 'identical': 1, 'differs': []}
            self.assertEqual(verdict(ok, runs, n_expected=4), 'variant disagrees')
            runs['disagree'] = []
            self.assertEqual(verdict(ok, runs, n_expected=4), 'incomplete')
        finally:
            shutil.rmtree(root)

    def test_retry_panic_and_late_error_line(self):
        root, b = fake_batch([
            {'tag': 'r', 'attempt': 1, 'exit': 0, 'pred_mismatch': 2, 'val_disagree': 0, 'valid': 0},
            {'tag': 'r', 'attempt': 2, 'exit': 0, 'pred_mismatch': 0, 'val_disagree': 0, 'valid': 1},
            {'tag': 'p', 'exit': 2, 'pred_mismatch': '', 'val_disagree': '', 'valid': 0},
            {'tag': 'e', 'exit': 1, 'pred_mismatch': 0, 'val_disagree': 0, 'valid': 0},
        ], errs={'p': 'goroutine 1\npanic: runtime error: index out of range\n', 'e': 'note\nerror: allocator failed\n'})
        try:
            runs = classify_runs(b, runs_root=root)
            got = dict(runs['disagree'])
            self.assertEqual(sorted(got), ['e', 'p', 'r'])
            self.assertIn('nondeterministic', got['r'])
            self.assertEqual(runs['valid'], [])
        finally:
            shutil.rmtree(root)

    def test_rules(self):
        ok = {'build_ok': True, 'jobs_ok': True, 'skipped': []}
        allvalid = {'valid': ['t'] * 10, 'disagree': [], 'operational': []}
        self.assertEqual(verdict({**ok, 'identical': 10, 'differs': []}, allvalid, n_expected=10), 'identical')
        self.assertEqual(verdict({**ok, 'identical': 9, 'differs': [('t', [], 'same')]}, allvalid, n_expected=10),
                         'differs (unexpected)')


if __name__ == '__main__':
    unittest.main()
