import unittest

from analysis.r8 import RHOS, verdict


def r(m, lo, hi):
    return {'mean': m, 'lo': lo, 'hi': hi, 'n': 10, 'resolved': (lo > 0 or hi < 0) and abs(m) >= 0.3}


NEG, POS, NR = r(-5, -6, -4), r(2, 1.5, 2.5), r(0.1, -0.2, 0.4)


def c(bd, bb=None):
    bb = bb or [POS] * len(RHOS)
    out = {}
    for rho, x, y in zip(RHOS, bd, bb):
        out[f'r{rho} blend2-default'] = x
        out[f'r{rho} blend2-blendall2'] = y
    return out


class R8Test(unittest.TestCase):
    def test_backfire(self):
        self.assertEqual(verdict(c([NEG] * 7))['churn backfire'], 'none up to 2.0')
        self.assertEqual(verdict(c([NEG, NEG, NEG, NEG, NR, POS, POS]))['churn backfire'], 'from rho 1.5')
        self.assertEqual(verdict(c([NEG] + [POS] * 6))['churn backfire'], 'from rho 0.95')
        # rho 0.9 is the anchor and never counts
        self.assertEqual(verdict(c([POS] + [NEG] * 6))['churn backfire'], 'none up to 2.0')
        # positive early, negative later
        self.assertEqual(verdict(c([NEG, POS, NEG, NEG, NEG, NEG, NEG]))['churn backfire'], "non-monotone ['0.95']")
        self.assertEqual(verdict(c([NEG, NEG, POS, NR, POS, POS, POS]))['churn backfire'], "non-monotone ['1.0', '1.25', '1.5', '2.0']")

    def test_scope(self):
        self.assertEqual(verdict(c([NEG] * 7))['scope contrast'], 'holds at every rho')
        self.assertEqual(verdict(c([NEG] * 7, [POS, POS, NR, POS, POS, POS, POS]))['scope contrast'], "fails at ['1.0']")
