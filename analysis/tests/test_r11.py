import os
import unittest

from analysis.paired import summarize
from analysis.r11 import CAPS, POLS, RHOS, lab, sign, verdict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class R11Test(unittest.TestCase):
    def test_job_labels_cover_every_cell(self):
        labels = {l.split('\t')[1] for l in open(os.path.join(ROOT, 'jobs', 'R11.txt')) if not l.startswith('#')}
        want = {lab(p, r, c) for c in CAPS for r in RHOS for p in POLS} | {lab(p, '0.9', '0.99') for p in ('default', 'blend2')}
        self.assertEqual(labels, want)
        caps = {l.split('-durcap ')[1].split()[0] for l in open(os.path.join(ROOT, 'jobs', 'R11.txt')) if '_cnone_' in l}
        self.assertEqual(caps, {'0'})   # 'none' means drasim's no-cap value

    def test_sign_uses_margin(self):
        self.assertEqual(sign(summarize([0.2, 0.21, 0.19, 0.2, 0.22, 0.18, 0.2, 0.21, 0.19, 0.2])), 'not resolved')
        self.assertEqual(sign(summarize([-5.1, -5.4, -5.0, -5.6, -5.3, -5.2, -5.5, -4.9, -5.3, -5.4])), 'negative')

    def test_verdict(self):
        neg = summarize([-5.1, -5.4, -5.0, -5.6, -5.3, -5.2, -5.5, -4.9, -5.3, -5.4])
        pos = summarize([5.1, 5.4, 5.0, 5.6, 5.3, 5.2, 5.5, 4.9, 5.3, 5.4])
        c, rng = {}, {}
        for cap in CAPS:
            for r in RHOS:
                c[f'c{cap} r{r} blend2-default'] = neg
                c[f'c{cap} r{r} blend2-blendall2'] = pos
                rng[(cap, r)] = (100.0, 100.0) if cap == '0.95' else (99.5, 100.0)
        v = verdict(c, rng)
        self.assertEqual(set(v['J1 blend2-default'].values()), {'negative'})
        self.assertEqual(set(v['J2 blend2-blendall2'].values()), {'positive'})
        self.assertNotIn('cnone r0.9', v['J1 blend2-default'])   # uncapped is reported only
        self.assertTrue(v['J3 default rej8 min >= 99.8']['c0.95 r0.75'])
        self.assertFalse(v['J3 default rej8 min >= 99.8']['c0.999 r0.9'])


if __name__ == '__main__':
    unittest.main()
