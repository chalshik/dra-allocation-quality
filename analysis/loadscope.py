"""Load scope of an inflation contrast (exploratory).

For two cells of one batch, paired by seed, the difference in cumulative lost demand (points of capacity,
lost_multi + lost_single + lost_share) at each arrived load. Reports the paired mean and 95 % CI at
chosen loads, and each seed's crossover: the first arrived load from which a - b stays above +0.3 points
(RESOLUTION) to the end of the run.
    python3 -m analysis.loadscope R6a-2026-12-05 E4mixed_shared_blend_ff_w2 E4mixed_shared_default_ff_w1
"""
import os
import re
import sys

from analysis.curves import CLASSES, curve, tags
from analysis.paired import RESOLUTION, summarize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = os.path.join(ROOT, 'runs')


def lost_by_seed(batch, key, runs_root=RUNS):
    """{seed: {arrived_pct: cumulative lost points}} for the valid runs of cell `key` (tags <prefix>_<key>_s<seed>)."""
    out = {}
    for t in tags(batch, f'*_{key}_s*', runs_root=runs_root):
        m = re.fullmatch(r'.*_' + re.escape(key) + r'_s(\d+)', t)
        if not m:
            continue
        out[int(m.group(1))] = {p['arrived_pct']: sum(p[k] for k in CLASSES) for p in curve(batch, t, runs_root=runs_root)}
    return out


def crossover(diff):
    """First load from which diff stays > RESOLUTION through the last load; None if never."""
    loads = sorted(diff)
    for i, x in enumerate(loads):
        if all(diff[y] > RESOLUTION for y in loads[i:]):
            return x
    return None


def scope(batch, a, b, at=(50, 70, 80, 85, 90, 95, 100), runs_root=RUNS):
    la, lb = lost_by_seed(batch, a, runs_root), lost_by_seed(batch, b, runs_root)
    seeds = sorted(set(la) & set(lb))
    if not seeds or set(la) != set(lb):
        raise ValueError(f'seed sets differ or empty: {sorted(set(la) ^ set(lb))}')
    diffs = {s: {x: la[s][x] - lb[s][x] for x in la[s] if x in lb[s]} for s in seeds}
    out = {'seeds': seeds, 'crossover': {s: crossover(diffs[s]) for s in seeds}, 'at': {}}
    for x in at:
        if all(x in diffs[s] for s in seeds):
            out['at'][x] = summarize([diffs[s][x] for s in seeds])
    return out


if __name__ == '__main__':
    r = scope(*sys.argv[1:4])
    print('crossover by seed:', r['crossover'])
    for x, s in r['at'].items():
        print(f"{x:>5}: {s['mean']:+.2f} [{s['lo']:+.2f}, {s['hi']:+.2f}] n={s['n']}")
