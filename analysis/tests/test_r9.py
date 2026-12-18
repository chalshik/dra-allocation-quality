import unittest

from analysis.r9 import B2_RHOS, SETTINGS, b1_verdict, b2_verdict, sign, verdict


def r(m, lo, hi):
    return {'mean': m, 'lo': lo, 'hi': hi, 'n': 10, 'resolved': (lo > 0 or hi < 0) and abs(m) >= 0.3}


POS, NEG, NR, SMALL = r(2, 1.5, 2.5), r(-2, -2.5, -1.5), r(0.1, -0.2, 0.4), r(0.2, 0.1, 0.3)


class R9Test(unittest.TestCase):
    def test_sign(self):
        self.assertEqual(sign(POS), 'positive')
        self.assertEqual(sign(NEG), 'negative')
        self.assertEqual(sign(NR), 'not resolved')
        # excludes zero but below 0.3: not resolved under the 0.3-point rule
        self.assertEqual(sign(SMALL), 'not resolved')

    def test_b1(self):
        self.assertEqual(b1_verdict({'B1 mig pref default-devcount': r(1.92, 1.8, 2.0)}), 'derivation confirmed')
        self.assertEqual(b1_verdict({'B1 mig pref default-devcount': r(1.5, 1.3, 1.7)}), 'derivation wrong')
        self.assertEqual(b1_verdict({'B1 mig pref default-devcount': r(2.2, 2.0, 2.4)}), 'derivation wrong')

    def test_b2(self):
        c = {f'B2 r{x} blend2-default rest': NR for x in B2_RHOS}
        c.update({f'B2 r{x} blend2-default util': NR for x in B2_RHOS})
        self.assertEqual(b2_verdict(c), {'masked backfire at': [], 'substitution at': [], 'masked at rho <= 1.0': 'no'})
        # more rest lost and more GPU work carried in total: substitution, not a backfire
        c['B2 r1.25 blend2-default rest'] = POS
        c['B2 r1.25 blend2-default util'] = POS
        self.assertEqual(b2_verdict(c), {'masked backfire at': [], 'substitution at': ['1.25'], 'masked at rho <= 1.0': 'no'})
        # more rest lost and no more GPU work: masked backfire
        c['B2 r0.9 blend2-default rest'] = POS
        self.assertEqual(b2_verdict(c)['masked backfire at'], ['0.9'])
        self.assertEqual(b2_verdict(c)['masked at rho <= 1.0'], 'yes')
        # a masked backfire only above 1.0 does not trigger the fill-up decision
        c['B2 r0.9 blend2-default rest'] = NR
        c['B2 r1.5 blend2-default rest'] = POS
        self.assertEqual(b2_verdict(c)['masked at rho <= 1.0'], 'no')
        # a resolved *smaller* loss of the rest is neither
        c = {f'B2 r{x} blend2-default rest': NEG for x in B2_RHOS}
        c.update({f'B2 r{x} blend2-default util': NR for x in B2_RHOS})
        self.assertEqual(b2_verdict(c)['masked backfire at'], [])

    def test_verdict(self):
        c = {f'{s} blend2-default': x for s, x in zip(SETTINGS, (NEG, POS, SMALL))}
        self.assertEqual(verdict(c), {'whole': 'negative', 'migpref': 'positive', 'cpu100': 'not resolved'})


if __name__ == '__main__':
    unittest.main()
