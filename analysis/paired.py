"""Paired comparisons over common seeds (docs/methods.md).

A difference is RESOLVED when its 95 % t-interval excludes 0 and |mean| >= RESOLUTION
(0.3 points, fixed before the first paired batch). Pairs must share workload_fp;
a pair that does not is an error, never silently dropped.
"""
import csv
import math
import os
import re
import statistics

from analysis.load import final_checks, read_jobs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESOLUTION = 0.3
# two-sided 95 % Student t quantiles t_{0.975, df}
T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
        11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
        25: 2.060, 30: 2.042, 40: 2.021, 60: 2.000, 120: 1.980}


def t975(df):
    if df in T975:
        return T975[df]
    keys = sorted(T975)
    for lo, hi in zip(keys, keys[1:]):
        if lo < df < hi:  # conservative: use the smaller df
            return T975[lo]
    return 1.960


def runs_by_seed(batch, label, column='unalloc_pct', runs_root=os.path.join(ROOT, 'runs'), cast=float):
    """{seed: (value, workload_fp)} for the valid runs whose job label equals `label`. `cast` converts the value (str for raw)."""
    bd = os.path.join(runs_root, batch)
    hdrs = {}
    ok = final_checks(bd)
    out = {}
    for tag, labels, flags in read_jobs(bd):
        if labels != label or ok[tag]['valid'] != '1':
            continue
        kind = 'churn' if '-mode churn' in flags else 'inflate'
        if kind not in hdrs:
            hdrs[kind] = open(os.path.join(bd, f'header_{kind}.txt')).read().strip().split(',')
        hdr = hdrs[kind]
        with open(os.path.join(bd, 'runs', tag + '.csv'), newline='') as f:
            row = next(csv.reader(f))[1:]  # one label column
        if len(row) != len(hdr):
            raise ValueError(f'{tag}: row has {len(row)} columns, header {len(hdr)}')
        d = dict(zip(hdr, row))
        seed = int(d['seed'])
        if seed in out:
            raise ValueError(f'{batch}/{label}: seed {seed} twice')
        out[seed] = (cast(d[column]), d['workload_fp'])
    return out


def summarize(diffs):
    n = len(diffs)
    m = statistics.fmean(diffs)
    if n < 2:
        return {'n': n, 'mean': m, 'lo': float('nan'), 'hi': float('nan'), 'resolved': False, 'diffs': diffs}
    half = t975(n - 1) * statistics.stdev(diffs) / math.sqrt(n)
    lo, hi = m - half, m + half
    return {'n': n, 'mean': m, 'lo': lo, 'hi': hi, 'diffs': diffs,
            'resolved': (lo > 0 or hi < 0) and abs(m) >= RESOLUTION}


def _by_seed(batch, label_a, label_b, column, **kw):
    a, b = runs_by_seed(batch, label_a, column, **kw), runs_by_seed(batch, label_b, column, **kw)
    seeds = sorted(set(a) & set(b))
    for s in seeds:
        if a[s][1] != b[s][1]:
            raise ValueError(f'seed {s}: workload_fp differs between {label_a} and {label_b}')
    dropped = sorted(set(a) ^ set(b))
    return {s: a[s][0] - b[s][0] for s in seeds}, dropped


def paired(batch, label_a, label_b, column='unalloc_pct', **kw):
    """a - b over common seeds. 'dropped' lists seeds present on one side only (reported, never hidden)."""
    d, dropped = _by_seed(batch, label_a, label_b, column, **kw)
    r = summarize([d[s] for s in sorted(d)])
    r.update(seeds=sorted(d), dropped=dropped)
    return r


def diff_of_diffs(batch, a1, b1, a2, b2, column='unalloc_pct', **kw):
    """(a1 - b1) - (a2 - b2) per seed, keyed by seed; both settings must have the same seed set."""
    d1, x1 = _by_seed(batch, a1, b1, column, **kw)
    d2, x2 = _by_seed(batch, a2, b2, column, **kw)
    if set(d1) != set(d2):
        raise ValueError(f'seed sets differ: {sorted(set(d1) ^ set(d2))}')
    r = summarize([d1[s] - d2[s] for s in sorted(d1)])
    r.update(seeds=sorted(d1), dropped=sorted(set(x1) | set(x2)))
    return r


def fmt(r, digits=2):
    flag = 'resolved' if r['resolved'] else 'not resolved'
    return f"{r['mean']:+.{digits}f} [{r['lo']:+.{digits}f}, {r['hi']:+.{digits}f}] (n={r['n']}, {flag})"


def paired_x(batch_a, label_a, batch_b, label_b, column='unalloc_pct', **kw):
    """a - b with a and b from two batches. Both batches must record the same binary sha256 (build.txt).
    Pairs by seed; workload_fp must match per seed, as in `paired`. workload_fp hashes the task draws only,
    so it does not prove the two configurations match beyond the workload."""
    root = kw.get('runs_root', os.path.join(ROOT, 'runs'))
    if binary_sha(batch_a, root) != binary_sha(batch_b, root):
        raise ValueError(f'binary differs between {batch_a} and {batch_b}')
    a, b = runs_by_seed(batch_a, label_a, column, **kw), runs_by_seed(batch_b, label_b, column, **kw)
    seeds = sorted(set(a) & set(b))
    for s in seeds:
        if a[s][1] != b[s][1]:
            raise ValueError(f'seed {s}: workload_fp differs between {batch_a}:{label_a} and {batch_b}:{label_b}')
    r = summarize([a[s][0] - b[s][0] for s in seeds])
    r.update(seeds=seeds, dropped=sorted(set(a) ^ set(b)))
    return r


def binary_sha(batch, runs_root=os.path.join(ROOT, 'runs')):
    for line in open(os.path.join(runs_root, batch, 'build.txt')):
        k, _, v = line.strip().partition(' ')
        if k == 'binary_sha256':
            return v.strip()
    raise ValueError(f'{batch}: no binary_sha256 in build.txt')
