"""R7: does the memory request of pods without a GPU request carry the backfire, as the CPU request does?
Mixed shared cluster,
default vs blend(2), seeds 2-11.
    python3 -m analysis.r7 R7-2026-12-05"""
import sys

from analysis.paired import diff_of_diffs, fmt, paired, runs_by_seed

SCALES = ('cps0.25', 'mps0.25', 'cps0.25_mps0.25')


def contrasts(batch, **kw):
    out = {'base blend2-default': paired(batch, 'blend2', 'default', **kw)}
    for s in SCALES:
        out[f'level {s} blend2-default'] = paired(batch, f'blend2_{s}', f'default_{s}', **kw)
        out[f'dd({s})'] = diff_of_diffs(batch, f'blend2_{s}', f'default_{s}', 'blend2', 'default', **kw)
        # per leg: which policy moved when the requests were scaled
        out[f'leg default {s}'] = paired(batch, f'default_{s}', 'default', **kw)
        out[f'leg blend2 {s}'] = paired(batch, f'blend2_{s}', 'blend2', **kw)
    # memory given CPU: what scaling memory adds once CPU is already scaled
    out['dd(mps | cps)'] = diff_of_diffs(batch, 'blend2_cps0.25_mps0.25', 'default_cps0.25_mps0.25',
                                         'blend2_cps0.25', 'default_cps0.25', **kw)
    return out


def shrink(r):
    """Resolved shrink of the penalty (dd negative and resolved) -> its size, else 0."""
    return -r['mean'] if r['resolved'] and r['mean'] < 0 else 0.0


def channel(dd, leg_blend, base):
    """'none' (no resolved shrink), 'minor' (< 1 point), 'partial' (< half the base), 'major'; with the
    leg that moved: 'via blend' if blend2's own level fell (resolved), else 'via default'."""
    m = shrink(dd)
    if m == 0:
        return 'none'
    size = 'minor' if m < 1.0 else ('partial' if m < base / 2 else 'major')
    via = 'via blend' if leg_blend['resolved'] and leg_blend['mean'] < 0 else 'via default'
    return f'{size} {via}'


def remainder(r):
    if r['resolved'] and r['mean'] > 0:
        return 'residual'
    if r['resolved'] and r['mean'] < 0:
        return 'reversed'
    return f"no resolved residual (upper CI {r['hi']:+.2f})"


def verdict(c):
    """Judged (rule fixed in advance)."""
    base = c['base blend2-default']['mean']
    return {'memory channel': channel(c['dd(mps0.25)'], c['leg blend2 mps0.25'], base),
            'memory given cpu': channel(c['dd(mps | cps)'], {'resolved': False, 'mean': 0}, base).replace(' via default', ''),
            'cpu+memory': remainder(c['level cps0.25_mps0.25 blend2-default'])}


def replicates(r7, r6k, **kw):
    """Base and CPU-scaled cells must equal R6k's per seed (deterministic; same flags and seeds)."""
    bad = []
    for lab in ('default', 'blend2', 'default_cps0.25', 'blend2_cps0.25'):
        a, b = runs_by_seed(r7, lab, cast=str, **kw), runs_by_seed(r6k, lab, cast=str, **kw)
        if set(a) != set(b) or any(a[s] != b[s] for s in a):
            bad.append(lab)
    return bad


if __name__ == '__main__':
    c = contrasts(sys.argv[1])
    for k, r in c.items():
        print(f'{k:36s} {fmt(r)}')
    print('VERDICT', verdict(c))
    print('replication vs R6k (labels that differ):', replicates(sys.argv[1], 'R6k-2026-12-05'))
