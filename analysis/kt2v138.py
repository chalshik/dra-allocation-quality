"""KT2 on Kubernetes v1.38.0 (owner [DECISION] 2026-12-05 v1.38 pin; [DECISION] 2026-12-13 Q18): does drasim
built against the v1.38.0 release, run with the allocator features a default v1.38 kube-scheduler passes
(-features scheduler), give R6a's result on every run? Job list jobs/KT2.txt is a byte copy of jobs/R14.txt
(R6a's list with ' -features scheduler' appended). Same rule as R14 (classify_runs, verdict); only the build
record and the job-list check differ. The reference is R6a (R14 is identical to R6a on every run).
Registered before the batch ran (docs/registrations.md, [REG] KT2).
    python3 -m analysis.kt2v138 KT2-2026-12-17"""
import json
import os
import subprocess
import sys

from analysis import r14
from analysis.kt2 import build_record
from analysis.paired import ROOT

R6A = r14.R6A
R14 = 'R14-2026-12-13'
K8S_V1380 = 'bc998a1c03da86cbfa27d4904077a94ac827033f'
EXPECT = {'binary_sha256': '1856d24f8155491861568cc59a727795e4babf397fe7ae311c38d547af4a792d',
          'k8s_commit': K8S_V1380,
          'go_version': 'drasim/drasim-v1.38.0: go1.27.4',               # as run_batch.py records it
          'drasim_src_tree': '9eb563d3e604ccde10eba09ad68b8a774131140e'}  # [REG] KT2
OVERLAY_TREE = '087d98fca6551b94485b94a1e9f7b099e6321fce'                # drasim/src-k8s138 at the build (= shipped tree)
LABELS = {'variant disagrees': 'v1.38.0 disagrees'}


def overlay_ok(batch=None, runs_root=os.path.join(ROOT, 'runs'), repo=ROOT, tree=OVERLAY_TREE):
    """True if this repository's drasim/src-k8s138 (at HEAD) is the registered overlay tree. The batch's
    recorded repo_commit is a commit of the working repository, which is not shipped; the shipped overlay
    has the same git tree hash as the one the binary was built from."""
    p = subprocess.run(['git', '-C', repo, 'rev-parse', 'HEAD:drasim/src-k8s138'], capture_output=True, text=True)
    return p.returncode == 0 and p.stdout.strip() == tree


def compare(batch, ref=R6A, expect=EXPECT, runs_root=os.path.join(ROOT, 'runs'), check_overlay=True):
    """r14.compare against ref (headers cover ref's; compare_two on every common non-timing column and
    curve; build_ok for the registered binary, k8s commit, Go and source tree; jobs_ok = ref's list plus
    ' -features scheduler'), with jobs_ok also requiring a byte-identical copy of R14's job list and
    build_ok also requiring the registered overlay tree."""
    c = r14.compare(batch, ref=ref, expect=expect, runs_root=runs_root, check_jobs=True)
    r14_jobs = open(os.path.join(runs_root, R14, 'jobs.txt'), 'rb').read()
    c['jobs_ok'] = c['jobs_ok'] and open(os.path.join(runs_root, batch, 'jobs.txt'), 'rb').read() == r14_jobs
    if check_overlay:
        c['build_ok'] = c['build_ok'] and overlay_ok(batch, runs_root)
    return c


def verdict(cmp, runs, n_expected=1490):
    """R14's registered rule, with 'variant disagrees' read as 'v1.38.0 disagrees'."""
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
