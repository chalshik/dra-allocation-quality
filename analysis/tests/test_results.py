"""Checks on the shipped results and on the report."""
import contextlib
import io
import unittest

from analysis import checks, fill_up, first_loss, report
from analysis.data import RESULTS, ROOT, curves, runs
from experiments.run import read_list, seed_range

SIMULATED = ['main_grid', 'score_mechanism', 'departures', 'all_nodes_scored', 'pod_requests', 'high_load',
             'device_models', 'cpu_only_share', 'duration_caps', 'cpu_only_placement', 'queue', 'first_loss', 'cpu_supply']


class ResultsTest(unittest.TestCase):
    def test_every_listed_run_is_there(self):
        for name in SIMULATED + ['real_scheduler', 'real_scheduler_checked']:
            settings, configs = read_list(name)
            expected = {(c, s) for c, _ in configs for s in seed_range(settings['seeds'])}
            self.assertEqual(expected, {(c, s) for c, by_seed in runs(name).items() for s in by_seed}, name)

    def test_simulator_and_allocator_agree(self):
        for name in SIMULATED:
            for config, by_seed in runs(name).items():
                for seed, row in by_seed.items():
                    self.assertEqual((row['pred_mismatch'], row['val_disagree']), ('0', '0'), (name, config, seed))

    def test_no_waiting_task_was_overlooked(self):
        for by_seed in runs('queue').values():
            for row in by_seed.values():
                self.assertIn(row['queue_invariant_viol'], ('0', ''))

    def test_repeated_cells_are_equal(self):
        self.assertTrue(all(checks.repeated().values()))

    def test_curves_end_at_the_final_loss(self):
        cell = 'main_grid:policies/shared/default'
        for seed, points in curves(cell).items():
            row = runs('main_grid')['policies/shared/default'][seed]
            self.assertEqual(points[-1]['arrived_pct'], 100)
            self.assertAlmostEqual(points[-1]['alloc_pct'], 100 - float(row['unalloc_pct']), delta=0.02)


class LossTest(unittest.TestCase):
    def test_onset_and_crossover(self):
        def points(losses):
            return {1: [{'arrived_pct': i, 'lost_multi_pct': x, 'lost_single_pct': 0, 'lost_share_pct': 0}
                        for i, x in enumerate(losses, 1)]}
        fake = {'a': points([0, 0.1, 0.2, 1, 1]), 'b': points([0, 0, 0, 0.9, 0.5])}
        original = fill_up.curves
        fill_up.curves = fake.get
        try:
            self.assertEqual(fill_up.onsets('a'), {1: 3})
            self.assertEqual(fill_up.onsets('a', multi_gpu=True), {1: 2})
            self.assertEqual(fill_up.crossover('a', 'b'), {1: 5})
            self.assertEqual(fill_up.crossover('b', 'a'), {1: None})
        finally:
            fill_up.curves = original

    def test_cause(self):
        self.assertEqual(first_loss.cause({'s_gpu': 1, 's_cpu_mem': 0}), 'CPU or memory')
        self.assertEqual(first_loss.cause({'s_gpu': 0, 's_cpu_mem': 0}), 'GPUs and CPU or memory')
        self.assertEqual(first_loss.cause({'s_gpu': 0, 's_cpu_mem': 2}), 'GPUs')


@unittest.skipUnless((ROOT / 'data/trace').exists(), 'needs the trace: python3 data/download_trace.py')
class ReportTest(unittest.TestCase):
    def test_report_equals_the_shipped_one(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            report.main()
        self.assertEqual(out.getvalue(), (RESULTS / 'expected_report.txt').read_text())


if __name__ == '__main__':
    unittest.main()
