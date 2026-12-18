"""R9: robustness follow-ups. Four analyses of existing batches (B1-B4) and
one new fill-up batch (R9a whole devices, R9b MIG in the preferred order, R9c FGD's cpu100 pod list).
    python3 -m analysis.r9
Metric for fill-up: unalloc_pct; for churn: failed_work_pct. Resolution 0.3 points (docs/methods.md)."""
import sys
from statistics import fmean, stdev

from analysis.paired import binary_sha, diff_of_diffs, fmt, paired, runs_by_seed, summarize
from analysis.r5 import check_pairing, d6_paired, real_rows, sim_rows

R5, R6A, R6C, R8 = 'R5-2026-12-05', 'R6a-2026-12-05', 'R6c-2026-12-05', 'R8-2026-12-05'
POLS = ('default', 'devcount', 'blend2', 'blendall2')
SETTINGS = ('whole', 'migpref', 'cpu100')
B2_RHOS = ('0.75', '0.9', '0.95', '1.0', '1.1', '1.25', '1.5', '2.0')


def sign(r):
    """Resolved if the CI excludes 0 and |mean| >= 0.3; otherwise not resolved."""
    if r['resolved']:
        return 'positive' if r['mean'] > 0 else 'negative'
    return 'not resolved'


# ---------- B1: MIG device order and node choice, R6a (mixed, fill-up, 10 seeds) ----------
def _mig(p, d):
    return f'E1_mig_default_{p}_{d}_p0'


def b1(batch=R6A, **kw):
    return {
        'B1 mig pref default-devcount': paired(batch, _mig('default', 'pref'), _mig('devcount', 'pref'), **kw),
        'B1 mig ff default-devcount': paired(batch, _mig('default', 'ff'), _mig('devcount', 'ff'), **kw),
        'B1 overlap (ff gap - pref gap)': diff_of_diffs(batch, _mig('default', 'ff'), _mig('devcount', 'ff'),
                                                        _mig('default', 'pref'), _mig('devcount', 'pref'), **kw),
        'B1 both fixes default.ff-devcount.pref': paired(batch, _mig('default', 'ff'), _mig('devcount', 'pref'), **kw),
    }


def b1_verdict(c, lo=1.7, hi=2.1):
    """Fixed in advance: the preferred-order gap was derived as 1.92 from cell means; a mean outside
    [1.7, 2.1] means that derivation was wrong."""
    m = c['B1 mig pref default-devcount']['mean']
    return 'derivation confirmed' if lo <= m <= hi else 'derivation wrong'


# ---------- B2: churn loss by size class (wide = 8-GPU; rest = everything else) ----------
def _churn_batch(rho, pol):
    if rho == '0.75':
        return R6C if pol in ('default', 'devcount') else R6A
    return R8


def classes(batch, label, **kw):
    """{seed: (wide, rest, fp)} in points of offered GPU-time: wide = offered_8 * rej_8 / 100, rest = failed - wide."""
    cols = {c: runs_by_seed(batch, label, c, **kw) for c in ('failed_work_pct', 'offered_time_8gpu_pct', 'rej_time_8gpu_pct')}
    out = {}
    for s, (f, fp) in cols['failed_work_pct'].items():
        wide = cols['offered_time_8gpu_pct'][s][0] * cols['rej_time_8gpu_pct'][s][0] / 100
        out[s] = (wide, f - wide, fp)
    return out


def _batches(rho, a, b):
    ba, bb = _churn_batch(rho, a), _churn_batch(rho, b)
    if ba != bb and binary_sha(ba) != binary_sha(bb):
        raise ValueError(f'binary differs between {ba} and {bb}')
    return ba, bb


def _pair_dicts(x, y, rho, a, b, i):
    seeds = sorted(set(x) & set(y))
    for s in seeds:
        if x[s][-1] != y[s][-1]:
            raise ValueError(f'rho {rho} seed {s}: workload_fp differs ({a} vs {b})')
    r = summarize([x[s][i] - y[s][i] for s in seeds])
    r.update(seeds=seeds, dropped=sorted(set(x) ^ set(y)))
    return r


def _pair_cls(rho, a, b, part, **kw):
    ba, bb = _batches(rho, a, b)
    x, y = classes(ba, f'mixed_shared_{a}_r{rho}', **kw), classes(bb, f'mixed_shared_{b}_r{rho}', **kw)
    return _pair_dicts(x, y, rho, a, b, 0 if part == 'wide' else 1)


def _pair_col(rho, a, b, col, **kw):
    ba, bb = _batches(rho, a, b)
    x = runs_by_seed(ba, f'mixed_shared_{a}_r{rho}', col, **kw)
    y = runs_by_seed(bb, f'mixed_shared_{b}_r{rho}', col, **kw)
    return _pair_dicts(x, y, rho, a, b, 0)


def b2(**kw):
    out = {}
    for rho in B2_RHOS:
        for a, b in (('blend2', 'default'), ('blend2', 'blendall2')):
            for part in ('rest', 'wide'):
                out[f'B2 r{rho} {a}-{b} {part}'] = _pair_cls(rho, a, b, part, **kw)
        # substitution test: does blend(2) carry more GPU work in total?
        out[f'B2 r{rho} blend2-default util'] = _pair_col(rho, 'blend2', 'default', 'util_avg_pct', **kw)
    return out


CLASS_RATES = ('rej_time_8gpu_pct', 'rej_time_4gpu_pct', 'rej_time_2gpu_pct', 'rej_time_1gpu_pct', 'rej_time_frac_pct')


def b2_class_rates(**kw):
    """Reported, not judged: blend2 - default in each class's rejected share of its own GPU-time.
    The 4- and 2-GPU classes hold few tasks in the trace (15 and 16), so their rates are noisy."""
    return {f'B2 r{rho} blend2-default {c}': _pair_col(rho, 'blend2', 'default', c, **kw)
            for rho in B2_RHOS for c in CLASS_RATES}


def b2_reported(**kw):
    """Reported, not judged: s8 per rho (mixed) and the reserved cluster's class split (D's question)."""
    out = {}
    for rho in B2_RHOS:
        v = [x for x, _ in runs_by_seed(_churn_batch(rho, 'default'), f'mixed_shared_default_r{rho}',
                                        'offered_time_8gpu_pct', **kw).values()]
        out[f's8 mixed r{rho}'] = (round(fmean(v), 2), round(min(v), 2), round(max(v), 2), len(v))
    for rho in ('0.75', '0.9'):
        for pol in ('default', 'devcount'):
            c = classes(R6A, f'resv_shared_{pol}_r{rho}', **kw)
            out[f'resv r{rho} {pol} wide,rest'] = (round(fmean(w for w, _, _ in c.values()), 2),
                                                   round(fmean(r for _, r, _ in c.values()), 2), len(c))
    return out


def b2_verdict(c):
    """Fixed in advance. At each rho, if blend(2) loses resolved more non-8-GPU GPU-time
    than the default (rest resolved positive): 'masked backfire' when blend2 - default on util_avg_pct is NOT resolved
    positive (blend carries no more GPU work in total), else 'substitution' (it trades small tasks for wide ones).
    Only a masked backfire at rho <= 1.0 bears on the fill-up sentence."""
    masked, subst = [], []
    for r in B2_RHOS:
        if sign(c[f'B2 r{r} blend2-default rest']) != 'positive':
            continue
        (subst if sign(c[f'B2 r{r} blend2-default util']) == 'positive' else masked).append(r)
    low = [r for r in masked if float(r) <= 1.0]
    return {'masked backfire at': masked, 'substitution at': subst, 'masked at rho <= 1.0': 'yes' if low else 'no'}


# ---------- B3: real - simulated on the backfire contrast itself (R5 vs R6a, 8 seeds) ----------
def b3(real=R5, sim=R6A, **kw):
    out = {}
    for cl in ('mixed', 'resv'):
        d = {}
        for p in ('blend2', 'default'):
            ra = real_rows(real, f'{cl}_{p}', **kw)
            sa = sim_rows(f'{cl}_{p}', ['tasks', 'arrived_milli', 'unalloc_pct'], sim, **kw)
            check_pairing(ra, sa)
            d[p] = {s: float(ra[s]['unalloc_pct']) - float(sa[s]['unalloc_pct']) for s in ra}
        seeds = sorted(set(d['blend2']) & set(d['default']))
        r = summarize([d['blend2'][s] - d['default'][s] for s in seeds])
        r.update(seeds=seeds)
        out[f'B3 {cl} (real-sim) blend2-default'] = r
    return out


def b3_verdict(c):
    """Fixed in advance: D6's rule applied to the contrast ('equivalent' if the CI lies inside +-0.3)."""
    return {k: d6_paired(r) for k, r in c.items()}


# ---------- B4: R8 rejected task counts, every class (reported) ----------
def b4(batch=R8, **kw):
    from analysis.r8 import RHOS, lab
    out = {}
    for rho in RHOS:
        for p in POLS:
            f = runs_by_seed(batch, lab(p, rho), 'failed', **kw)
            t = runs_by_seed(batch, lab(p, rho), 'tasks', **kw)
            v = [f[s][0] for s in sorted(f)]
            share = [100 * f[s][0] / t[s][0] for s in sorted(f)]
            sd = round(stdev(v), 1) if len(v) > 1 else float('nan')
            out[f'B4 r{rho} {p} failed'] = (round(fmean(v), 1), sd, min(v), max(v), len(v))
            out[f'B4 r{rho} {p} failed % of arrivals'] = round(fmean(share), 3)
    return out


# ---------- R9a/b/c: the new batch ----------
def contrasts(batch, **kw):
    out = {}
    for s in SETTINGS:
        for a, b in (('blend2', 'default'), ('blend2', 'blendall2'), ('blendall2', 'devcount'),
                     ('default', 'devcount'), ('blend2', 'devcount')):
            out[f'{s} {a}-{b}'] = paired(batch, f'{s}_{a}', f'{s}_{b}', **kw)
        # reported, not judged: idle GPUs at full load, a device count that does not depend on
        # which tasks fail (in whole mode fractional tasks take a whole GPU, so unalloc_pct counts requests)
        out[f'{s} blend2-default idle_gpus'] = paired(batch, f'{s}_blend2', f'{s}_default', 'idle_gpus', **kw)
    return out


def levels(batch, **kw):
    out = {}
    for s in SETTINGS:
        for p in POLS:
            v = [x for x, _ in runs_by_seed(batch, f'{s}_{p}', **kw).values()]
            out[f'{s} {p}'] = (round(fmean(v), 2), round(stdev(v), 2), round(min(v), 2), round(max(v), 2), len(v))
    return out


def verdict(c):
    """Fixed in advance: the sign of blend2 - default in each setting (resolution rule)."""
    return {s: sign(c[f'{s} blend2-default']) for s in SETTINGS}


REPL = {'whole_default': 'E1_whole_default_default_ff_p0', 'whole_devcount': 'E1_whole_default_devcount_ff_p0',
        'migpref_default': 'E1_mig_default_default_pref_p0', 'migpref_devcount': 'E1_mig_default_devcount_pref_p0'}


def replicates(r9, r6a=R6A, **kw):
    """R9's whole and migpref default/devcount cells must equal R6a's E1 cells per seed (deterministic).
    Returns {label: 'seed set differs [..]' | 'value differs at seeds [..]'}; empty when all equal."""
    root = kw.get('runs_root')
    if binary_sha(r9, *([root] if root else [])) != binary_sha(r6a, *([root] if root else [])):
        raise ValueError(f'binary differs between {r9} and {r6a}')
    bad = {}
    for a, b in REPL.items():
        x, y = runs_by_seed(r9, a, cast=str, **kw), runs_by_seed(r6a, b, cast=str, **kw)
        if set(x) != set(y):
            bad[a] = f'seed set differs {sorted(set(x) ^ set(y))}'
        elif any(x[s] != y[s] for s in x):
            bad[a] = f'value differs at seeds {[s for s in sorted(x) if x[s] != y[s]]}'
    return bad


def _show(d):
    for k, r in d.items():
        print(f'{k:44s} {fmt(r) if isinstance(r, dict) else r}')


if __name__ == '__main__':
    c1 = b1(); _show(c1); print('B1 VERDICT', b1_verdict(c1))
    c2 = b2(); _show(c2); print('B2 VERDICT', b2_verdict(c2)); _show(b2_reported()); _show(b2_class_rates())
    c3 = b3(); _show(c3); print('B3 VERDICT', b3_verdict(c3))
    _show(b4())
    if len(sys.argv) > 1:
        c = contrasts(sys.argv[1]); _show(c); _show(levels(sys.argv[1]))
        print('R9 VERDICT', verdict(c))
        print('replication vs R6a (labels that differ):', replicates(sys.argv[1]))
