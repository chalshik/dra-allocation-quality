"""analysis/r1.py: verdict guards."""
import math
import unittest

from analysis import r1


class VerdictGuardTest(unittest.TestCase):
    def _r(self, mean, n=10, lo=None, hi=None, resolved=True):
        return {'n': n, 'mean': mean, 'lo': mean - 0.1 if lo is None else lo,
                'hi': mean + 0.1 if hi is None else hi, 'resolved': resolved}

    def test_insufficient_n_is_not_support(self):
        class C(dict):
            def __missing__(s, k):
                return {'n': 10, 'mean': 1.0, 'lo': 0.9, 'hi': 1.1, 'resolved': True}
        c = C((k, self._r(0.0, resolved=False)) for k in (
            'D1 shared default bf-ff', 'D1 mig default ff-pref', 'D1 mig default pref-bf'))
        c['D1 mig default ff-pref'] = self._r(2.0)
        c['D1 shared default bf-ff'] = self._r(0.0, n=5, resolved=False)
        for k in ('D2 onset x', 'D2 churn x', 'D3 x', 'D4 mixed shared blend w2-default', 'D4 reserved shared blend w2-default',
                  'D4 reserved mig blend w2-default', 'D4 mixed shared blendall w2-blend w2', 'D4 mixed mig blendall w2-blend w2',
                  'D4mech idle_gpus', 'D4mech cpu_only', 'D4mech mem_only', 'D4mech both', 'D5 gpuspec33 devcount-default'):
            c[k] = self._r(1.0)
        self.assertEqual(r1.verdicts(c)['D1'], 'insufficient n')

    def test_empty_contrast_reports_n0(self):
        r = r1._safe(r1.summarize, [])
        self.assertEqual(r['n'], 0)
        self.assertTrue(math.isnan(r['mean']))


class CIOnlyTest(unittest.TestCase):
    def test_small_but_clear_difference_resolves_only_without_floor(self):
        c = {'D2 churn x': {'n': 10, 'mean': 0.2, 'lo': 0.1, 'hi': 0.3, 'resolved': False},
             'D1 y': {'n': 10, 'mean': 0.2, 'lo': 0.1, 'hi': 0.3, 'resolved': False}}
        o = r1.ci_only(c)
        self.assertTrue(o['D2 churn x']['resolved'])
        self.assertFalse(o['D1 y']['resolved'])  # unallocated-points contrasts keep the 0.3 rule
        self.assertFalse(c['D2 churn x']['resolved'])  # input untouched
