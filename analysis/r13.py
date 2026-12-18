"""R13: the queueing replay. Churn as R8 (mixed cluster, shared devices,
p99 duration cap, 800k arrivals, half warm-up) with -queue: a task that fits no node waits in arrival order and is
retried on the node each departure frees (FILE(drasim/src/main.go), R13 comments). Seeds 2-11, rho 0.75 and 0.9.
    python3 -m analysis.r13 R13-2026-12-07

A cell whose 8-GPU median is censored is reported as ">= X h (censored; window Y h)", never as a wait or a factor.
Pending time (docs/definitions.md): bind time - arrival time of a measured arrival; a task still waiting at the last
arrival gets last arrival - arrival time (censored, a lower bound). Columns, in hours: wait_med_8gpu_h (median over
measured 8-GPU tasks, censored included), wait_mean_<class>_h, wait_gpu_h (GPU-time-weighted mean over GPU tasks);
counts n_8gpu, censored_8gpu, starts_8gpu_window (8-GPU starts inside the window, warm-up arrivals included);
queued_work_pct (offered GPU-time still waiting at the end)."""
import os
import sys
from statistics import fmean

from analysis.paired import ROOT, fmt, paired, runs_by_seed

R8 = 'R8-2026-12-05'
RHOS = ('0.75', '0.9')
POLS = ('default', 'devcount', 'blend2', 'blendall2')
TIMING = ('alloc_ms', 'wall_ms')
COLS = ('wait_gpu_h', 'wait_mean_8gpu_h', 'wait_med_8gpu_h', 'wait_mean_4gpu_h', 'wait_mean_2gpu_h',
        'wait_mean_1gpu_h', 'wait_mean_frac_h', 'wait_mean_cpu_h', 'n_8gpu', 'censored_8gpu', 'censored_all',
        'queued_work_pct', 'queue_len_end', 'queue_8gpu_end', 'starts_8gpu_window', 'util_avg_pct', 'failed')
SEEDS = set(range(2, 12))


def lab(p, rho):
    return f'q_{p}_r{rho}'


def col(batch, p, rho, c, **kw):
    """{seed: value} for one queue cell; all ten seeds required."""
    v = runs_by_seed(batch, lab(p, rho), c, **kw)
    if set(v) != SEEDS:
        raise ValueError(f'{lab(p, rho)} {c}: seeds {sorted(v)}')
    return {s: x for s, (x, _) in v.items()}


def invariant(batch, **kw):
    """Every queue run must report queue_invariant_viol == 0 and failed == 0 (nothing is rejected)."""
    bad = []
    for p in POLS:
        for r in RHOS:
            for c in ('queue_invariant_viol', 'failed'):
                bad += [(lab(p, r), c, s) for s, x in col(batch, p, r, c, **kw).items() if x != 0]
    return bad


def read_row(path):
    import csv
    with open(path, newline='') as f:
        rows = [r for r in csv.reader(f) if r]
    if len(rows) != 1:
        raise ValueError(f'{path}: expected one row, found {len(rows)}')
    return rows[0]


def replicates(r13, r8=R8, runs_root=os.path.join(ROOT, 'runs')):
    """The loss-model cells (default, blend2 at rho 0.9) must equal R8 per seed in every column R8 wrote (timings
    excepted), all ten seeds. Returns a list of problems (empty = replicated)."""
    from analysis.load import final_checks, read_jobs
    rows = {}
    for b in (r13, r8):
        bd = os.path.join(runs_root, b)
        h = open(os.path.join(bd, 'header_churn.txt')).read().strip().split(',')
        ok = final_checks(bd)
        for tag, lb, flags in read_jobs(bd):
            if lb not in ('mixed_shared_default_r0.9', 'mixed_shared_blend2_r0.9'):
                continue
            f = flags.split()
            r = read_row(os.path.join(bd, 'runs', tag + '.csv'))
            nl = len(lb.split(','))
            if len(r) != nl + len(h):
                raise ValueError(f'{b}/{tag}: row length does not match its header')
            rows[(b, lb, int(f[f.index('-seed') + 1]))] = (ok[tag]['valid'] == '1', dict(zip(h, r[nl:])))
    bad = []
    for lb in ('mixed_shared_default_r0.9', 'mixed_shared_blend2_r0.9'):
        for s in sorted(SEEDS):
            a, o = rows.get((r13, lb, s)), rows.get((r8, lb, s))
            if a is None or o is None or not a[0] or not o[0]:
                bad.append((lb, s, 'missing or invalid'))
                continue
            d = [c for c in o[1] if c not in TIMING and o[1][c] != a[1].get(c)]
            if d:
                bad.append((lb, s, d))
    return bad


def ratio_class(num, den):
    """Per-seed classification for the plan's rule: '>=10x' if every seed has num >= max(10 den, 1 h);
    '<=2x' if every seed has num <= 2 den; else 'between'."""
    if all(num[s] >= max(10 * den[s], 1.0) for s in num):
        return '>=10x'
    if all(num[s] <= 2 * den[s] for s in num):
        return '<=2x'
    return 'between'


J3_FLOOR_H = 0.25   # hours; fixed after a seed-1 pilot (seed 1 is not in the batch)


def j3_class(r):
    """'gap persists' if the paired CI of blend2 - blend+avoid(2) in wait_gpu_h excludes 0 and the mean is
    >= J3_FLOOR_H; 'reversed' if it excludes 0 with mean <= -J3_FLOOR_H; else 'loss-model effect'."""
    if r['n'] >= 2 and (r['lo'] > 0 or r['hi'] < 0) and abs(r['mean']) >= J3_FLOOR_H:
        return 'gap persists' if r['mean'] > 0 else 'reversed'
    return 'loss-model effect'


def verdict(batch, **kw):
    """J1: default vs devcount, 8-GPU median wait (with a 1 h floor). J1b ('starved'):
    the default starts at most 10 % as many 8-GPU tasks inside the measured window as arrive in it, every seed
    (starts_8gpu_window <= 0.1 n_8gpu; False if n_8gpu is 0). J2: blend2's 8-GPU median <= the default's / 10 with
    the default's >= 1 h, and at most 5 % of blend2's measured 8-GPU tasks censored, every seed. J3: j3_class of the
    paired blend2 - blend+avoid(2) difference in wait_gpu_h (GPU-time-weighted mean over all GPU classes)."""
    v = {}
    for r in RHOS:
        md = {p: col(batch, p, r, 'wait_med_8gpu_h', **kw) for p in ('default', 'devcount', 'blend2')}
        v[f'J1 r{r} default vs devcount'] = ratio_class(md['default'], md['devcount'])
        n8, st8 = col(batch, 'default', r, 'n_8gpu', **kw), col(batch, 'default', r, 'starts_8gpu_window', **kw)
        v[f'J1b r{r} default starved'] = all(n8[s] > 0 and st8[s] <= 0.1 * n8[s] for s in n8)
        bn, bc = col(batch, 'blend2', r, 'n_8gpu', **kw), col(batch, 'blend2', r, 'censored_8gpu', **kw)
        v[f'J2 r{r} blend2 avoids'] = all(md['default'][s] >= 1.0 and md['blend2'][s] <= md['default'][s] / 10
                                          and bn[s] > 0 and bc[s] <= 0.05 * bn[s] for s in md['default'])
        v[f'J3 r{r} blend2-blendall2 wait_gpu_h'] = j3_class(paired(batch, lab('blend2', r), lab('blendall2', r), 'wait_gpu_h', **kw))
    return v


def levels(batch, **kw):
    """Reported: per-cell means over seeds of every queue column, plus min/max of the 8-GPU median wait and the
    default's censored share (min over seeds)."""
    out = {}
    for r in RHOS:
        for p in POLS:
            row = {c: round(fmean(col(batch, p, r, c, **kw).values()), 4) for c in COLS}
            m = col(batch, p, r, 'wait_med_8gpu_h', **kw)
            row['wait_med_8gpu_h min,max'] = (round(min(m.values()), 4), round(max(m.values()), 4))
            n8, c8 = col(batch, p, r, 'n_8gpu', **kw), col(batch, p, r, 'censored_8gpu', **kw)
            st8 = col(batch, p, r, 'starts_8gpu_window', **kw)
            sh = [c8[s] / n8[s] for s in n8 if n8[s] > 0]
            row['censored_8gpu share min,max %'] = (round(100 * min(sh), 1), round(100 * max(sh), 1)) if sh else None
            sr = [st8[s] / n8[s] for s in n8 if n8[s] > 0]
            row['8gpu starts / arrivals in window min,max %'] = (round(100 * min(sr), 1), round(100 * max(sr), 1)) if sr else None
            row['median censored in seeds'] = sum(1 for s in n8 if c8[s] > n8[s] / 2)
            out[(r, p)] = row
    return out


def contrasts(batch, **kw):
    """Reported: paired differences in hours (wait_gpu_h, wait_mean_8gpu_h) and in queued_work_pct and util_avg_pct.
    The printed 'resolved' uses PROTOCOL's 0.3 margin, which is in points, not hours: read the CI, not that flag."""
    out = {}
    for r in RHOS:
        for a, b in (('blend2', 'default'), ('blend2', 'blendall2'), ('default', 'devcount'), ('blendall2', 'devcount')):
            for c in ('wait_gpu_h', 'wait_mean_8gpu_h', 'queued_work_pct', 'util_avg_pct'):
                out[f'r{r} {a}-{b} {c}'] = paired(batch, lab(a, r), lab(b, r), c, **kw)
    return out


if __name__ == '__main__':
    b = sys.argv[1]
    bad = replicates(b)
    if bad:
        raise SystemExit(f'REPLICATION differs from R8: {bad}; stop and diagnose before any reading')
    inv = invariant(b)
    if inv:
        raise SystemExit(f'QUEUE INVARIANT or rejection in queue runs: {inv}; stop and diagnose')
    for k, r in contrasts(b).items():
        print(f'{k:44s} {fmt(r, 3)}')
    for k, row in levels(b).items():
        print('level', k, row)
    print('VERDICT', verdict(b))
