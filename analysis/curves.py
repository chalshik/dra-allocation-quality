"""Inflation-curve metrics on R-batches (runs/<batch>/curves/<tag>.csv).

Onset (docs/methods.md): the arrived load at which cumulative lost demand
(lost_multi + lost_single + lost_share, points of capacity) first exceeds ONSET_POINTS = 0.1.

    python3 -m analysis.curves R6a-2026-12-05 'E4mixed_shared_blendall_ff_w2_s*'
"""
import csv
import fnmatch
import os
import sys
from statistics import fmean

from analysis.load import final_checks, read_jobs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLASSES = ('lost_multi_pct', 'lost_single_pct', 'lost_share_pct')
ONSET_POINTS = 0.1  # docs/methods.md, onset


def tags(batch, pattern, runs_root=os.path.join(ROOT, 'runs')):
    """Valid run tags of the batch matching a shell pattern."""
    bd = os.path.join(runs_root, batch)
    ok = final_checks(bd)
    return [t for t, _, _ in read_jobs(bd) if fnmatch.fnmatchcase(t, pattern) and ok[t]['valid'] == '1']


def curve(batch, tag, runs_root=os.path.join(ROOT, 'runs')):
    with open(os.path.join(runs_root, batch, 'curves', tag + '.csv'), newline='') as f:
        return [{k: float(v) for k, v in r.items()} for r in csv.DictReader(f)]


def onset(batch, pattern):
    """(mean, min, max, n) of the onset over matching runs."""
    on = []
    for t in tags(batch, pattern):
        c = curve(batch, t)
        on.append(next((p['arrived_pct'] for p in c if sum(p[k] for k in CLASSES) > ONSET_POINTS), float('nan')))
    return fmean(on), min(on), max(on), len(on)


def onset_of(batch, tag, runs_root=os.path.join(ROOT, 'runs')):
    """Onset (arrived %) of one run; nan if lost demand never exceeds ONSET_POINTS."""
    c = curve(batch, tag, runs_root)
    return next((p['arrived_pct'] for p in c if sum(p[k] for k in CLASSES) > ONSET_POINTS), float('nan'))


def onsets_by_seed(batch, label, runs_root=os.path.join(ROOT, 'runs')):
    """{seed: onset} for the valid runs whose job label equals `label` (seed from the -seed flag)."""
    bd = os.path.join(runs_root, batch)
    ok = final_checks(bd)
    out = {}
    for tag, labels, flags in read_jobs(bd):
        if labels != label or ok[tag]['valid'] != '1':
            continue
        f = flags.split()
        out[int(f[f.index('-seed') + 1])] = onset_of(batch, tag, runs_root)
    return out


def onset_multi(batch, pattern):
    """(mean, min, max, n) of the first arrived load at which any multi-GPU demand is lost (lost_multi_pct > 0)."""
    on = []
    for t in tags(batch, pattern):
        on.append(next((p['arrived_pct'] for p in curve(batch, t) if p['lost_multi_pct'] > 0), float('nan')))
    return fmean(on), min(on), max(on), len(on)


def lost_at(batch, pattern, at):
    """Mean lost demand (points) by class at arrived_pct == at, over matching runs."""
    rows = []
    for t in tags(batch, pattern):
        r = [p for p in curve(batch, t) if p['arrived_pct'] == at]
        if len(r) != 1:
            raise ValueError(f'{t}: no curve point at {at}')
        rows.append(r[0])
    return {k: fmean(r[k] for r in rows) for k in CLASSES} | {'n': len(rows)}


if __name__ == '__main__':
    b, pat = sys.argv[1], sys.argv[2]
    print('onset', onset(b, pat))
    for at in (50, 80, 90, 100):
        print(at, lost_at(b, pat, at))
