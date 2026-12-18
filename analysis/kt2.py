"""KT2: does Kubernetes v1.38 change the results? Re-run R1's job list on a v1.38 build and compare
with R1 run for run. Run on v1.38.0-rc.0.
    python3 -m analysis.kt2 KT2rc-2026-12-05"""
import os
import sys
from statistics import fmean

from analysis import r1
from analysis.paired import ROOT, runs_by_seed
from analysis.load import read_jobs
from analysis.compare import compare_two

R1 = 'R1-2026-12-05'
EXPECT = {'binary_sha256': 'b84638f3d8d6e760805b76eadc49f334b486908691942ab7e1a95beb2c338c5c',
          'k8s_commit': '3e91cbdaaa528b0e35c86c33896b6b5f70b8b572'}


def build_record(batch, runs_root=os.path.join(ROOT, 'runs')):
    out = {}
    for line in open(os.path.join(runs_root, batch, 'build.txt')):
        k, _, v = line.strip().partition(' ')
        out[k] = v
    return out


def compare(batch, ref=R1, expect=EXPECT, runs_root=os.path.join(ROOT, 'runs')):
    """compare_two(ref, batch) after checking that `batch` was run with the expected build and that
    both batches have identical output headers. Adds 'build_ok'."""
    rec = build_record(batch, runs_root)
    for k in ('inflate', 'churn'):
        ha = open(os.path.join(runs_root, ref, f'header_{k}.txt')).read()
        hb = open(os.path.join(runs_root, batch, f'header_{k}.txt')).read()
        if ha != hb:
            raise ValueError(f'header_{k}.txt differs between {ref} and {batch}')
    c = compare_two(ref, batch, runs_a=runs_root, runs_b=runs_root)
    c['build_ok'] = all(rec.get(k) == v for k, v in (expect or {}).items())
    return c


def cell_mean_changes(batch, ref=R1, runs_root=os.path.join(ROOT, 'runs')):
    """{label: new cell mean - ref cell mean} on the judged column (unalloc_pct; failed_work_pct for churn)."""
    out = {}
    for tag, label, flags in read_jobs(os.path.join(runs_root, ref)):
        if label in out:
            continue
        col = 'failed_work_pct' if '-mode churn' in flags else 'unalloc_pct'
        a = runs_by_seed(ref, label, col, runs_root=runs_root)
        b = runs_by_seed(batch, label, col, runs_root=runs_root)
        out[label] = fmean(x for x, _ in b.values()) - fmean(x for x, _ in a.values())
    return out


def verdict(cmp, n_expected=1490, contrasts_ref=None, contrasts_new=None):
    """Rule fixed in advance. 'identical': every one of n_expected runs valid in both and identical.
    Otherwise 'differs': then D1-D5 verdicts are recomputed on the new batch (r1.verdicts) and
    'verdicts hold' if every verdict equals R1's, else 'verdicts change'. Skipped runs make it 'incomplete'."""
    if not cmp.get('build_ok', False):
        return 'invalid build'   # not the expected rc.0 build (binary sha256, k8s commit)
    if cmp['skipped'] or cmp['identical'] + len(cmp['differs']) != n_expected:
        return 'incomplete'
    if cmp['identical'] == n_expected:
        return 'identical'
    if contrasts_ref is None:
        return 'differs'
    return 'differs, verdicts hold' if r1.verdicts(contrasts_ref) == r1.verdicts(contrasts_new) else 'differs, verdicts change'


if __name__ == '__main__':
    b = sys.argv[1]
    c = compare(b)
    v = verdict(c)
    if v == 'differs':
        v = verdict(c, contrasts_ref=r1.contrasts(R1), contrasts_new=r1.contrasts(b))
    print('identical', c['identical'], 'differs', len(c['differs']), 'skipped', len(c['skipped']))
    for tag, diffs, curve in c['differs'][:20]:
        print(' ', tag, curve, diffs[:4])
    if c['differs']:
        ch = cell_mean_changes(b)
        worst = max(ch.items(), key=lambda kv: abs(kv[1]))
        print(f'max |cell-mean change|: {abs(worst[1]):.4f} ({worst[0]}); cells changed: {sum(1 for x in ch.values() if x != 0)}')
    print('verdict:', v)
