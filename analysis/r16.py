"""R16 (Q22): does Kubernetes v1.37.4, whose allocator files changed (cherry pick #144189, "admin access no
longer marks devices as in use"), change any R6a result? R6a's job list (byte copy, jobs/R16.txt) run with
drasim built from the current source against v1.37.4 (go1.26.6 as pinned), compared with R6a run for run.
Same rule as R14 (classify_runs, verdict); only the build record and the job-list check differ.
Registered before the batch ran (docs/registrations.md, [REG] R16).
    python3 -m analysis.r16 R16-2026-12-17"""
import json
import os
import sys

from analysis import r14
from analysis.paired import ROOT

R6A = r14.R6A
K8S_V1374 = 'f1f5c455cad34a306c94bf844cc68f5feb1ee861'
EXPECT = {'binary_sha256': '8ecbcad6da872236019e05aab0bc1430485a6bf0ce8e15e1da206b4e8b8ef689',
          'k8s_commit': K8S_V1374,
          'go_version': 'drasim/drasim-v1.37.4: go1.26.6',               # as run_batch.py records it
          'drasim_src_tree': '9eb563d3e604ccde10eba09ad68b8a774131140e'}  # [REG] R16 and amendment 1
LABELS = {'variant disagrees': 'v1.37.4 disagrees'}


def jobs_match(batch, ref=R6A, runs_root=os.path.join(ROOT, 'runs')):
    """True if batch's job list is byte-identical to ref's."""
    a = open(os.path.join(runs_root, ref, 'jobs.txt'), 'rb').read()
    b = open(os.path.join(runs_root, batch, 'jobs.txt'), 'rb').read()
    return a == b


def compare(batch, ref=R6A, expect=EXPECT, runs_root=os.path.join(ROOT, 'runs')):
    """r14.compare (headers cover ref's, compare_two on every common non-timing column and curve, build_ok
    for the registered binary and k8s commit) with jobs_ok = byte-identical job list."""
    c = r14.compare(batch, ref=ref, expect=expect, runs_root=runs_root, check_jobs=False)
    c['jobs_ok'] = jobs_match(batch, ref, runs_root)
    return c


def verdict(cmp, runs, n_expected=1490):
    """R14's registered rule, with 'variant disagrees' read as 'v1.37.4 disagrees'."""
    v = r14.verdict(cmp, runs, n_expected)
    return LABELS.get(v, v)


if __name__ == '__main__':
    b = sys.argv[1]
    c = compare(b)
    runs = r14.classify_runs(b)
    v = verdict(c, runs)
    print('build_ok', c['build_ok'], 'jobs_ok', c['jobs_ok'])
    print('valid', len(runs['valid']), 'disagree', len(runs['disagree']), 'operational', len(runs['operational']))
    print('identical', c['identical'], 'differs', len(c['differs']), 'skipped', len(c['skipped']),
          'compared columns', len(c['compared_columns']))
    if runs['disagree']:
        print('disagreeing runs by cell:', r14.disagreements_by_cell(runs, b))
        for tag, why in runs['disagree'][:10]:
            print(' ', tag, why)
    for tag, why in runs['operational'][:10]:
        print('  operational', tag, why)
    for tag in c['differs'][:10]:
        print('  differs', tag)
    if json.load(open(os.path.join(ROOT, 'runs', b, 'batch.json'))).get('stopped_early'):
        print('batch stopped early: per-cell disagreement counts are lower bounds')
    print('verdict:', v)
