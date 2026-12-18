#!/usr/bin/env python3
"""Tests for tools/run_batch.py. Run: python3 -m unittest tools/test_run_batch.py
Uses a fake drasim in a throwaway git repo; never touches the real runs/."""
import csv, json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import run_batch  # noqa: E402

FAKE = r'''#!/usr/bin/env python3
import sys
a = sys.argv[1:]
churn = '-mode' in a and a[a.index('-mode') + 1] == 'churn'
hdr = ('util,' if churn else '') + 'mode,seed,unalloc_pct,pred_mismatch,val_checks,val_disagree'
if '-header' in a:
    print(hdr); sys.exit(0)
seed = a[a.index('-seed') + 1]
pm = '1' if '-fakepm' in a else '0'
if '-fakeerr' in a:
    sys.stderr.write('boom\n')
if '-curve' in a:
    open(a[a.index('-curve') + 1], 'w').write('x\n')
if '-q21' in a:
    open(a[a.index('-q21') + 1] + '.lost.csv', 'w').write('y\n')
print(('9.9,' if churn else '') + ('churn' if churn else 'inflate') + f',{seed},7.5,{pm},0,0')
'''


class RunBatchTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        g = lambda *x: subprocess.run(['git', '-C', self.d, *x], check=True, capture_output=True)
        g('init', '-q')
        g('config', 'user.email', 't@example.invalid'); g('config', 'user.name', 't')
        self.bin = os.path.join(self.d, 'fake_drasim')
        open(self.bin, 'w').write(FAKE); os.chmod(self.bin, 0o755)
        self.g = g

    def jobs(self, lines, commit=True):
        p = os.path.join(self.d, 'jobs.txt')
        open(p, 'w').write('# test\n' + ''.join(l + '\n' for l in lines))
        if commit:
            self.g('add', '-A'); self.g('commit', '-q', '-m', 'jobs')
        return p

    def run_batch(self, jobs, *extra):
        return run_batch.main(['B1', jobs, '--binary', self.bin, '--repo', self.d, '--go', '/nonexistent',
                               '--k8s', '/nonexistent', '--no-manifest', '-P', '2', *extra])

    def checks(self):
        with open(os.path.join(self.d, 'runs', 'B1', 'checks.csv')) as f:
            return list(csv.DictReader(f))

    def test_three_valid_jobs(self):
        j = self.jobs(['a\tE1\t-seed 1 -curve {curve}', 'b\tE1\t-seed 2',
                       'c\tmixed\t-mode churn -seed 3'])
        self.assertEqual(self.run_batch(j), 0)
        rows = self.checks()
        self.assertEqual([r['tag'] for r in rows], ['a', 'b', 'c'])
        self.assertTrue(all(r['valid'] == '1' for r in rows))
        out = os.path.join(self.d, 'runs', 'B1')
        self.assertEqual(open(os.path.join(out, 'runs', 'a.csv')).read(), 'E1,inflate,1,7.5,0,0,0\n')
        self.assertEqual(open(os.path.join(out, 'runs', 'c.csv')).read(), 'mixed,9.9,churn,3,7.5,0,0,0\n')
        self.assertTrue(os.path.exists(os.path.join(out, 'curves', 'a.csv')))
        self.assertIn('clean_tree true', open(os.path.join(out, 'build.txt')).read())
        self.assertEqual(open(os.path.join(out, 'jobs.txt')).read(), open(j).read())
        self.assertEqual(json.load(open(os.path.join(out, 'batch.json')))['valid'], 3)

    def test_aux_prefix(self):
        j = self.jobs(['a.1\tE1\t-seed 1 -curve {curve} -q21 {aux}', 'a\tE1\t-seed 2 -q21 {aux}'])
        self.assertEqual(self.run_batch(j), 0)
        cd = os.path.join(self.d, 'runs', 'B1', 'curves')
        self.assertEqual(sorted(os.listdir(cd)), ['a.1.csv', 'a.1.lost.csv', 'a.lost.csv'])

    def test_aux_files_renamed_on_retry(self):
        j = self.jobs(['a.x\tE1\t-seed 2 -curve {curve} -q21 {aux}', 'a\tE1\t-seed 1 -fakeerr -curve {curve} -q21 {aux}'])
        self.run_batch(j)
        cd = os.path.join(self.d, 'runs', 'B1', 'curves')
        self.assertIn('a.lost.csv.attempt1', os.listdir(cd))
        self.assertIn('a.csv.attempt1', os.listdir(cd))
        self.assertNotIn('a.x.lost.csv.attempt1', os.listdir(cd))  # another tag's file is never renamed
        self.assertNotIn('a.x.csv.attempt1', os.listdir(cd))  # nor another tag's curve

    def test_pred_mismatch_marks_invalid_and_stops(self):
        j = self.jobs(['a\tE1\t-seed 1 -fakepm'])
        self.assertEqual(self.run_batch(j), 1)
        rows = self.checks()
        self.assertEqual([(r['attempt'], r['valid'], r['pred_mismatch']) for r in rows],
                         [('1', '0', '1'), ('2', '0', '1')])
        self.assertTrue(os.path.exists(os.path.join(self.d, 'runs', 'B1', 'runs', 'a.csv.attempt1')))
        self.assertTrue(json.load(open(os.path.join(self.d, 'runs', 'B1', 'batch.json')))['stopped_early'])

    def test_stderr_marks_invalid(self):
        j = self.jobs(['a\tE1\t-seed 1 -fakeerr'])
        self.assertEqual(self.run_batch(j), 1)
        self.assertEqual(self.checks()[0]['err_bytes'], '5')
        self.assertEqual(self.checks()[0]['valid'], '0')

    def test_refuses_dirty_tree(self):
        j = self.jobs(['a\tE1\t-seed 1'], commit=False)
        with self.assertRaises(SystemExit) as e:
            self.run_batch(j)
        self.assertIn('dirty', str(e.exception))
        self.assertFalse(os.path.exists(os.path.join(self.d, 'runs', 'B1')))

    def test_dirty_override_marks_every_run_invalid(self):
        j = self.jobs(['a\tE1\t-seed 1'], commit=False)
        self.assertEqual(self.run_batch(j, '--allow-dirty'), 1)
        self.assertEqual(self.checks()[0]['clean_tree'], '0')
        self.assertEqual(self.checks()[1]['valid'], '0')

    def test_refuses_existing_batch(self):
        j = self.jobs(['a\tE1\t-seed 1'])
        self.assertEqual(self.run_batch(j), 0)
        with self.assertRaises(SystemExit) as e:
            self.run_batch(j)
        self.assertIn('immutable', str(e.exception))

    def test_refuses_wrong_binary_hash(self):
        j = self.jobs(['a\tE1\t-seed 1'])
        with self.assertRaises(SystemExit) as e:
            self.run_batch(j, '--expect-sha256', '0' * 64)
        self.assertIn('expected', str(e.exception))

    def test_stop_lists_jobs_not_run(self):
        j = self.jobs(['a\tE1\t-seed 1 -fakepm'] + [f'b{i}\tE1\t-seed {i}' for i in range(20)])
        self.assertEqual(run_batch.main(['B1', j, '--binary', self.bin, '--repo', self.d, '--go', '/x', '--k8s', '/x',
                                         '--no-manifest', '-P', '1']), 1)
        s = json.load(open(os.path.join(self.d, 'runs', 'B1', 'batch.json')))
        self.assertEqual(s['invalid_first_attempt'], ['a'])
        self.assertEqual(len(s['not_run']), 20)

    def test_bad_job_line(self):
        j = self.jobs(['a E1 -seed 1'])
        with self.assertRaises(SystemExit):
            self.run_batch(j)


if __name__ == '__main__':
    unittest.main()
