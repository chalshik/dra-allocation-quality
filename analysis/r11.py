"""R11: churn under other duration caps.
Mixed cluster, shared devices, seeds 2-11; metric failed_work_pct (lost GPU-time as a share of offered GPU-time).
    python3 -m analysis.r11 R11-2026-12-07"""
import sys
from statistics import fmean

from analysis.paired import fmt, paired, runs_by_seed, summarize
from analysis.r9 import classes

CAPS = ('0.95', '0.999', 'none')
JUDGED = ('0.95', '0.999')   # 'none' is reported only: tasks longer than the run never depart (not stationary)
RHOS = ('0.75', '0.9')
POLS = ('default', 'devcount', 'blend2', 'blendall2')
COL = 'failed_work_pct'
PAIRS = (('blend2', 'default'), ('blend2', 'blendall2'), ('blendall2', 'devcount'), ('default', 'devcount'))


def lab(p, rho, cap):
    return f'mixed_shared_{p}_r{rho}_c{cap}'


def sign(r):
    if r['resolved']:
        return 'positive' if r['mean'] > 0 else 'negative'
    return 'not resolved'


def contrasts(batch, **kw):
    return {f'c{c} r{r} {a}-{b}': paired(batch, lab(a, r, c), lab(b, r, c), column=COL, **kw)
            for c in CAPS for r in RHOS for a, b in PAIRS}


def split(batch, **kw):
    """Reported: each contrast split into 8-GPU GPU-time (wide) and the rest, as analysis.r9.classes."""
    out = {}
    for c in CAPS:
        for r in RHOS:
            for a, b in PAIRS[:2]:
                x, y = classes(batch, lab(a, r, c), **kw), classes(batch, lab(b, r, c), **kw)
                seeds = sorted(set(x) & set(y))
                if set(x) != set(y) or any(x[s][2] != y[s][2] for s in seeds):
                    raise ValueError(f'{lab(a, r, c)} vs {lab(b, r, c)}: seeds or workload_fp differ')
                for i, part in ((0, 'wide'), (1, 'rest')):
                    out[f'c{c} r{r} {a}-{b} {part}'] = summarize([x[s][i] - y[s][i] for s in seeds])
    return out


REPORTED = ('failed_work_pct', 'rej_time_8gpu_pct', 'offered_time_8gpu_pct', 'util_avg_pct', 'failed')


def reported(batch, **kw):
    """Reported, not judged: per-cell means."""
    return {(c, r, p): {col: round(fmean(v for v, _ in runs_by_seed(batch, lab(p, r, c), col, **kw).values()), 2)
                        for col in REPORTED}
            for c in CAPS for r in RHOS for p in POLS}


def rej8_range(batch, p='default', **kw):
    """(min, max) over seeds of the 8-GPU rejection share, per cap and rho."""
    out = {}
    for c in CAPS:
        for r in RHOS:
            v = [x for x, _ in runs_by_seed(batch, lab(p, r, c), 'rej_time_8gpu_pct', **kw).values()]
            out[(c, r)] = (min(v), max(v))
    return out


def verdict(c, rng):
    """Verdicts at caps 0.95 and 0.999 only. J1: sign of blend2 - default.
    J2: sign of blend2 - blendall2. J3: the default rejects at least 99.8 % of 8-GPU GPU-time in every seed (the
    paper's "99.8-100 %"); `rng` = rej8_range(batch)."""
    keys = [(cap, r) for cap in JUDGED for r in RHOS]
    return {
        'J1 blend2-default': {f'c{cap} r{r}': sign(c[f'c{cap} r{r} blend2-default']) for cap, r in keys},
        'J2 blend2-blendall2': {f'c{cap} r{r}': sign(c[f'c{cap} r{r} blend2-blendall2']) for cap, r in keys},
        'J3 default rej8 min >= 99.8': {f'c{cap} r{r}': rng[(cap, r)][0] >= 99.8 for cap, r in keys},
    }


def replicates(r11, r8='R8-2026-12-05', **kw):
    """Cap 0.99 at rho 0.9 must equal R8 per seed, for default and blend(2), in the columns the readings use
    and the workload fingerprint; all ten seeds required."""
    bad = {}
    for p in ('default', 'blend2'):
        for col in REPORTED + ('idle_gpus', 'placed'):
            a = runs_by_seed(r11, f'mixed_shared_{p}_r0.9_c0.99', col, cast=str, **kw)
            b = runs_by_seed(r8, f'mixed_shared_{p}_r0.9', col, cast=str, **kw)
            if set(a) != set(range(2, 12)) or set(a) != set(b) or any(a[s] != b[s] for s in a):
                bad.setdefault(p, []).append(col)
    return bad


if __name__ == '__main__':
    b = sys.argv[1]
    bad = replicates(b)
    if bad:
        raise SystemExit(f'REPLICATION differs from R8: {bad}; stop and diagnose before any reading')
    c, rep, rng = contrasts(b), reported(b), rej8_range(b)
    for k, r in c.items():
        print(f'{k:32s} {fmt(r)}')
    for k, r in split(b).items():
        print(f'split {k:32s} {fmt(r)}')
    for k, v in rep.items():
        print('reported', k, v)
    for k, v in rej8_range(b, 'blend2').items():
        print('reported blend2 rej8 min,max', k, v)
    for k, v in rng.items():
        print('reported default rej8 min,max', k, v)
    print('VERDICT', verdict(c, rng))


def horizon(cap, rho, arrivals=800000, warm=0.5, gpus=6212):
    """Measured window in hours, as drasim sets it (FILE(drasim/src/main.go:279-305)): lambda = rho * capacity /
    E[gpu-milli * duration]; window = measured arrivals / lambda. Also the cap itself and the share of 8-GPU GPU-time
    carried by tasks longer than the window (they cannot depart inside it). Read from trace/ only."""
    from analysis.robust import _tasks
    ts = _tasks()
    durs = sorted(t['dur'] for t in ts if t['dur'] is not None)
    med = durs[len(durs) // 2]
    c = float('inf') if cap == 'none' else durs[int(float(cap) * (len(durs) - 1))]
    d = [min(t['dur'] if t['dur'] is not None else med, c) for t in ts]
    work = sum(t['num_gpu'] * t['milli'] * x for t, x in zip(ts, d)) / len(ts)
    lam = rho * gpus * 1000 / work
    win = (1 - warm) * arrivals / lam
    w8 = [(t['num_gpu'] * t['milli'] * x, x) for t, x in zip(ts, d) if t['num_gpu'] == 8]
    long8 = sum(w for w, x in w8 if x > win) / sum(w for w, _ in w8)
    wa = [(t['num_gpu'] * t['milli'] * x, x) for t, x in zip(ts, d)]
    longa = sum(w for w, x in wa if x > win) / sum(w for w, _ in wa)
    return {'window h': round(win / 3600, 1), 'cap h': None if cap == 'none' else round(c / 3600, 1),
            '8gpu time in tasks longer than window %': round(100 * long8, 1),
            'all gpu time in tasks longer than window %': round(100 * longa, 1)}
