import unittest


class CompareTwoTest(unittest.TestCase):
    def _batch(self, root, name, hdr, row, curve):
        import os
        d = os.path.join(root, name)
        os.makedirs(os.path.join(d, 'runs')); os.makedirs(os.path.join(d, 'curves'))
        open(os.path.join(d, 'jobs.txt'), 'w').write('t\tE1\t-seed 1\n')
        open(os.path.join(d, 'checks.csv'), 'w').write('tag,attempt,valid\nt,1,1\n')
        open(os.path.join(d, 'header_inflate.txt'), 'w').write(hdr + '\n')
        open(os.path.join(d, 'header_churn.txt'), 'w').write('x,' + hdr + '\n')
        open(os.path.join(d, 'runs', 't.csv'), 'w').write(row + '\n')
        open(os.path.join(d, 'curves', 't.csv'), 'w').write(curve)

    def test_same_columns_by_name_and_new_columns_ignored(self):
        import tempfile
        from analysis.compare import compare_two
        r = tempfile.mkdtemp()
        self._batch(r, 'A', 'seed,unalloc_pct,wall_ms', 'E1,1,7.5,100', 'c\n')
        self._batch(r, 'B', 'seed,unalloc_pct,wall_ms,wdiv', 'E1,1,7.5,200,1', 'c\n')
        out = compare_two('A', 'B', r, r)
        self.assertEqual((out['identical'], out['differs']), (1, []))
        self.assertEqual(out['compared_columns'], ['seed', 'unalloc_pct'])

    def test_value_and_curve_differences_reported(self):
        import tempfile
        from analysis.compare import compare_two
        r = tempfile.mkdtemp()
        self._batch(r, 'A', 'seed,unalloc_pct', 'E1,1,7.5', 'c\n')
        self._batch(r, 'B', 'seed,unalloc_pct', 'E1,1,7.6', 'd\n')
        out = compare_two('A', 'B', r, r)
        self.assertEqual(out['differs'], [('t', [('unalloc_pct', '7.5', '7.6')], 'differs')])


if __name__ == '__main__':
    unittest.main()
