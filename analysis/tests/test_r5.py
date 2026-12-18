import unittest

from analysis.r5 import check_pairing, d6_rule, verdict


class R5RulesTest(unittest.TestCase):
    def test_d6(self):
        base = {'sim_min': 7.0, 'sim_max': 7.4}
        self.assertEqual(d6_rule(dict(base, real=[7.1, 7.45, 6.95], real_mean=7.17)), 'supports')
        self.assertEqual(d6_rule(dict(base, real=[7.1, 7.6, 7.2], real_mean=7.3)), 'partial')
        self.assertEqual(d6_rule(dict(base, real=[7.9, 7.8, 7.75], real_mean=7.82)), 'refutes')
        self.assertEqual(d6_rule(dict(base, real=[7.1, 7.2], real_mean=7.15)), 'insufficient n')

    def test_verdict(self):
        self.assertEqual(verdict({'n': 8, 'resolved': True, 'mean': 5.0}), 'backfire reproduced')
        self.assertEqual(verdict({'n': 8, 'resolved': False, 'mean': 0.1}), 'not reproduced')
        self.assertEqual(verdict({'n': 7, 'resolved': True, 'mean': 5.0}), 'insufficient n')

    def test_pairing(self):
        check_pairing({2: {'tasks': '8000', 'arrived_milli': '6212000'}}, {2: {'tasks': '8000', 'arrived_milli': '6212000'}})
        with self.assertRaises(ValueError):
            check_pairing({2: {'tasks': '8001', 'arrived_milli': '6212000'}}, {2: {'tasks': '8000', 'arrived_milli': '6212000'}})

    def test_sim_side_has_ten_seeds(self):
        from analysis.r5 import SIM, sim_rows
        for lab in SIM:
            self.assertEqual(len(sim_rows(lab, ['tasks', 'arrived_milli', 'unalloc_pct'])), 10, lab)


class D6PairedTest(unittest.TestCase):
    def test_rules(self):
        from analysis.r5 import d6_paired
        self.assertEqual(d6_paired({'n': 8, 'lo': -0.2, 'hi': 0.25, 'mean': 0.02, 'resolved': False}), 'equivalent')
        self.assertEqual(d6_paired({'n': 8, 'lo': 0.4, 'hi': 0.9, 'mean': 0.65, 'resolved': True}), 'differs')
        self.assertEqual(d6_paired({'n': 3, 'lo': -0.8, 'hi': 0.9, 'mean': 0.05, 'resolved': False}), 'not resolved')
        self.assertEqual(d6_paired({'n': 2, 'lo': 0, 'hi': 0, 'mean': 0, 'resolved': False}), 'insufficient n')
