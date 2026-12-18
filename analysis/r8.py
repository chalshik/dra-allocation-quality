"""R8: does the backfire against the default appear under churn at higher offered load?
Mixed shared, seeds 2-11, metric failed_work_pct
(lost GPU-time as a share of offered GPU-time).
    python3 -m analysis.r8 R8-2026-12-05"""
import sys

from analysis.paired import fmt, paired, runs_by_seed

RHOS = ('0.9', '0.95', '1.0', '1.1', '1.25', '1.5', '2.0')
REPORTED = ('util_avg_pct', 'rej_time_8gpu_pct', 'failed')
COL = 'failed_work_pct'


def lab(p, rho):
    return f'mixed_shared_{p}_r{rho}'


def contrasts(batch, **kw):
    out = {}
    for rho in RHOS:
        for a, b in (('blend2', 'default'), ('blend2', 'blendall2'), ('blendall2', 'devcount'), ('default', 'devcount')):
            out[f'r{rho} {a}-{b}'] = paired(batch, lab(a, rho), lab(b, rho), column=COL, **kw)
    return out


def reported(batch, **kw):
    """Reported, not judged: per-cell mean of utilization, 8-GPU rejection share and failed task count
    (failed counts every class, CPU-only pods included)."""
    from statistics import fmean
    out = {}
    for rho in RHOS:
        for p in ('default', 'devcount', 'blend2', 'blendall2'):
            out[(rho, p)] = {c: round(fmean(v for v, _ in runs_by_seed(batch, lab(p, rho), c, **kw).values()), 2)
                             for c in REPORTED}
    return out


def sign(r):
    if r['resolved']:
        return 'positive' if r['mean'] > 0 else 'negative'
    return 'not resolved'


def verdict(c):
    """Judged (fixed in advance). churn backfire: 'from rho X' if blend2 - default
    is resolved positive at X and at every larger rho (X the smallest such, rho 0.9 excluded); 'none up to
    2.0' if it is resolved positive at no rho above 0.9; else 'non-monotone [rho list where positive]'.
    scope contrast: 'holds at every rho' if blend2 - blendall2 is resolved positive at all rho, else the list
    of rho where it is not."""
    hi = RHOS[1:]
    pos = [r for r in hi if sign(c[f'r{r} blend2-default']) == 'positive']
    tail = [r for i, r in enumerate(hi) if all(x in pos for x in hi[i:])]
    if not pos:
        bf = 'none up to 2.0'
    elif tail and set(pos) == set(tail):
        bf = f'from rho {tail[0]}'
    else:
        bf = f'non-monotone {pos}'
    fail = [r for r in RHOS if sign(c[f'r{r} blend2-blendall2']) != 'positive']
    return {'churn backfire': bf, 'scope contrast': 'holds at every rho' if not fail else f'fails at {fail}'}


def replicates(r8, r6a='R6a-2026-12-05', r6c='R6c-2026-12-05', **kw):
    """rho 0.9 cells must equal R6a (blend2, blendall2) and R6c (default, devcount) per seed."""
    bad = []
    for p, src in (('blend2', r6a), ('blendall2', r6a), ('default', r6c), ('devcount', r6c)):
        a = runs_by_seed(r8, lab(p, '0.9'), COL, cast=str, **kw)
        b = runs_by_seed(src, lab(p, '0.9'), COL, cast=str, **kw)
        if set(a) != set(b) or any(a[s] != b[s] for s in a):
            bad.append(p)
    return bad


if __name__ == '__main__':
    c = contrasts(sys.argv[1])
    for k, r in c.items():
        print(f'{k:28s} {fmt(r)}')
    print('VERDICT', verdict(c))
    for k, v in reported(sys.argv[1]).items():
        print('reported', k, v)
    print('replication at rho 0.9 (labels that differ):', replicates(sys.argv[1]))
