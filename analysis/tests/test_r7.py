import unittest

from analysis.r7 import channel, remainder, verdict


def r(m, lo, hi):
    return {'mean': m, 'lo': lo, 'hi': hi, 'n': 10, 'resolved': (lo > 0 or hi < 0) and abs(m) >= 0.3}


Z = r(0, -0.1, 0.1)


class R7Test(unittest.TestCase):
    def test_channel(self):
        self.assertEqual(channel(r(-0.2, -0.4, 0.0), Z, 5.3), 'none')
        self.assertEqual(channel(r(-0.5, -0.7, -0.35), r(-0.5, -0.7, -0.35), 5.3), 'minor via blend')
        self.assertEqual(channel(r(-1.5, -1.8, -1.2), Z, 5.3), 'partial via default')
        self.assertEqual(channel(r(-3.0, -3.3, -2.7), r(-3.0, -3.3, -2.7), 5.3), 'major via blend')

    def test_remainder(self):
        self.assertEqual(remainder(r(0.8, 0.5, 1.1)), 'residual')
        self.assertEqual(remainder(r(-0.6, -0.8, -0.4)), 'reversed')
        self.assertEqual(remainder(r(0.29, -0.1, 0.7)), 'no resolved residual (upper CI +0.70)')

    def test_verdict_keys(self):
        c = {'base blend2-default': r(5.3, 4.9, 5.6), 'dd(mps0.25)': Z, 'leg blend2 mps0.25': Z,
             'dd(mps | cps)': r(-1.2, -1.5, -0.9), 'level cps0.25_mps0.25 blend2-default': r(0.1, -0.1, 0.3)}
        v = verdict(c)
        self.assertEqual(v['memory channel'], 'none')
        self.assertEqual(v['memory given cpu'], 'partial')
        self.assertTrue(v['cpu+memory'].startswith('no resolved residual'))
