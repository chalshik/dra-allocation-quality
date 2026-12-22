import math
import unittest

from analysis import stats
from analysis.stats import Interval, interval, paired, t975, welch


class StatsTest(unittest.TestCase):
    def test_interval(self):
        i = interval([1, 2, 3, 4])
        half = 3.182 * math.sqrt(5 / 3) / 2
        self.assertAlmostEqual(i.mean, 2.5)
        self.assertAlmostEqual(i.lo, 2.5 - half)
        self.assertAlmostEqual(i.hi, 2.5 + half)

    def test_t_between_table_entries_uses_the_wider_interval(self):
        self.assertEqual(t975(9), 2.262)
        self.assertEqual(t975(35), t975(30))

    def test_resolved_needs_size_and_an_interval_without_zero(self):
        self.assertTrue(Interval(0.3, 0.1, 0.5, 10).resolved)
        self.assertTrue(Interval(-0.5, -0.7, -0.3, 10).resolved)
        self.assertFalse(Interval(0.29, 0.2, 0.4, 10).resolved)
        self.assertFalse(Interval(0.5, -0.1, 1.1, 10).resolved)

    def test_equivalent_needs_the_whole_interval_inside_the_margin(self):
        self.assertTrue(Interval(0.0, -0.3, 0.3, 8).equivalent)
        self.assertFalse(Interval(0.1, -0.1, 0.31, 8).equivalent)

    def test_welch(self):
        i = welch([1, 2, 3], [1, 2, 3])
        self.assertAlmostEqual(i.mean, 0)
        self.assertAlmostEqual(i.hi, 2.776 * math.sqrt(2 / 3))

    def test_pairing_refuses_different_tasks(self):
        cells = {'a': {1: {'workload_fp': 'x', 'v': '1'}}, 'b': {1: {'workload_fp': 'y', 'v': '1'}}}
        original = stats.rows
        stats.rows = cells.get
        try:
            with self.assertRaises(ValueError):
                paired('a', 'b', 'v')
        finally:
            stats.rows = original


if __name__ == '__main__':
    unittest.main()
