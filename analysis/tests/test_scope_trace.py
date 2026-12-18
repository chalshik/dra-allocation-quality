"""trace_stats and loadscope: trace counts quoted in the paper; crossover rule; legacy R1 values
checked with an independent loader."""
import unittest

from analysis.loadscope import crossover, scope
from analysis.trace_stats import counts


class TraceStatsTest(unittest.TestCase):
    def test_counts(self):
        c = counts()
        self.assertEqual((c['gpu_nodes'], c['gpus'], c['cpu_only_nodes']), (1213, 6212, 310))
        self.assertEqual((c['tasks'], c['tasks_no_gpu'], c['tasks_fractional_gpu'], c['tasks_multi_gpu']), (8152, 1088, 3078, 75))
        self.assertEqual(c['tasks_no_gpu_median_cores'], 12.5)


class LoadScopeTest(unittest.TestCase):
    def test_crossover(self):
        self.assertEqual(crossover({1: 1.0, 2: -1.0, 3: 0.31, 4: 2.0}), 3)
        self.assertIsNone(crossover({1: 1.0, 2: 0.3}))
        self.assertEqual(crossover({1: 0.5}), 1)

    def test_legacy_r1(self):
        r = scope('R1-2026-12-05', 'E4mixed_shared_blend_ff_w2', 'E4mixed_shared_default_ff_w1')
        self.assertAlmostEqual(r['at'][85]['mean'], -2.10, delta=0.005)
        self.assertAlmostEqual(r['at'][100]['mean'], 5.70, delta=0.005)
        self.assertEqual((min(r['crossover'].values()), max(r['crossover'].values())), (90.0, 93.0))
