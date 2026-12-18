"""R14: does the allocator variant a default kube-scheduler v1.37.3 runs change any R6a result?
R6a's job list with `-features scheduler` (tools/make_jobs_r14.py), compared with R6a run for run.
Registered before the batch ran (docs/registrations.md, [REG] R14).
    python3 -m analysis.r14 R14-2026-12-13"""
import csv
import json
import os
import sys

from analysis.kt2 import build_record
from analysis.load import read_jobs
from analysis.paired import ROOT
from analysis.compare import compare_two

R6A = 'R6a-2026-12-05'
K8S_V1373 = 'f81a9c5f95912fd97b7c8aa4966301aeae84a253'
EXPECT = {'binary_sha256': 'e5b9e93ddc001f757c965bd56f2aa8ab81a5b1214cf685a4369e561ca5bdd20b', 'k8s_commit': K8S_V1373}  # [REG] R14
SUFFIX = ' -features scheduler'


def jobs_match(batch, ref=R6A, runs_root=os.path.join(ROOT, 'runs')):
    """True if batch's job list is ref's with SUFFIX appended to every run and nothing else changed."""
    a, b = read_jobs(os.path.join(runs_root, ref)), read_jobs(os.path.join(runs_root, batch))
    return len(a) == len(b) and all(ta == tb and la == lb and fb == fa + SUFFIX
                                    for (ta, la, fa), (tb, lb, fb) in zip(a, b))


def headers_cover(batch, ref=R6A, runs_root=os.path.join(ROOT, 'runs')):
    """True if every output column of ref is also an output column of batch (by name)."""
    for k in ('inflate', 'churn'):
        ha = open(os.path.join(runs_root, ref, f'header_{k}.txt')).read().strip().split(',')
        hb = set(open(os.path.join(runs_root, batch, f'header_{k}.txt')).read().strip().split(','))
        if not set(ha) <= hb:
            return False
    return True


def compare(batch, ref=R6A, expect=EXPECT, runs_root=os.path.join(ROOT, 'runs'), check_jobs=True):
    """compare_two(ref, batch) plus 'build_ok' (registered binary and k8s commit) and 'jobs_ok'."""
    rec = build_record(batch, runs_root)
    if not headers_cover(batch, ref, runs_root):
        raise ValueError(f'{batch} lacks output columns of {ref}')
    c = compare_two(ref, batch, runs_a=runs_root, runs_b=runs_root)
    c['build_ok'] = all(v is not None and rec.get(k) == v for k, v in expect.items())
    c['jobs_ok'] = jobs_match(batch, ref, runs_root) if check_jobs else True
    return c


def _attempt_disagrees(row, err):
    """Reason string if this attempt shows the allocator disagreeing with drasim's mirror or failing:
    pred_mismatch or val_disagree > 0, or a drasim 'error:' line or a Go 'panic:' on any stderr line."""
    pm, vd = int(row['pred_mismatch'] or 0), int(row['val_disagree'] or 0)
    if pm or vd:
        return f'pred_mismatch={pm} val_disagree={vd}'
    for line in err.splitlines():
        if 'error:' in line or line.lstrip().startswith('panic:'):
            return line.strip()[:120]
    return None


def classify_runs(batch, runs_root=os.path.join(ROOT, 'runs')):
    """Per-run outcome from every checks row of the batch (amendments after review rounds 1 and 2).
    drasim follows the allocator's choice and counts every disagreement with its mirror's prediction
    (pred_mismatch) or feasibility check (val_disagree); an allocator that rejects a node the mirror
    finds feasible, or fails, makes drasim print 'error: ...' and exit 1 (drasim/src/bridge.go:307,
    main.go:605-608); a panic exits 2 with 'panic:'. Any attempt showing one of these makes the run
    'disagree' (with 'nondeterministic' noted if another attempt was valid). Otherwise a valid final
    attempt is 'valid' and anything else 'operational'. Attempt 1's stderr is <tag>.err.attempt1 when
    the run was retried (tools/run_batch.py:178-183).
    Returns {'valid': [tags], 'disagree': [(tag, reason)], 'operational': [(tag, reason)]}."""
    d = os.path.join(runs_root, batch)
    rows = {}
    with open(os.path.join(d, 'checks.csv'), newline='') as f:
        for r in csv.DictReader(f):
            rows.setdefault(r['tag'], []).append(r)
    out = {'valid': [], 'disagree': [], 'operational': []}
    for tag, _, _ in read_jobs(d):
        att = sorted(rows.get(tag, []), key=lambda r: int(r['attempt']))
        if not att:
            out['operational'].append((tag, 'not run'))
            continue
        reasons = []
        for r in att:
            suffix = '.attempt1' if (r['attempt'] == '1' and len(att) > 1) else ''
            ep = os.path.join(d, 'runs', tag + '.err' + suffix)
            why = _attempt_disagrees(r, open(ep).read() if os.path.exists(ep) else '')
            if why:
                reasons.append(f"attempt {r['attempt']}: {why}")
        if reasons:
            nondet = any(r['valid'] == '1' for r in att)
            out['disagree'].append((tag, '; '.join(reasons) + ('; nondeterministic' if nondet else '')))
        elif att[-1]['valid'] == '1':
            out['valid'].append(tag)
        else:
            r = att[-1]
            out['operational'].append((tag, f"exit={r['exit']} problem={r['problem']} err_bytes={r['err_bytes']}"))
    return out


def verdict(cmp, runs, n_expected=1490):
    """Registered rule (amendment after review round 1). 'invalid build' / 'invalid jobs' if the record
    does not match the registration. 'variant disagrees' if any run disagreed with the mirror or the
    allocator errored (classify_runs). 'incomplete' if any run failed for another reason or is missing.
    'identical' if all n_expected runs are valid and equal R6a on every common non-timing column and curve.
    A valid run that differs from R6a cannot occur by construction (a valid run follows the mirror, which
    the flag does not touch); if it does, 'differs (unexpected)'."""
    if not cmp.get('build_ok', False):
        return 'invalid build'
    if not cmp.get('jobs_ok', False):
        return 'invalid jobs'
    if runs['disagree']:
        return 'variant disagrees'
    if runs['operational'] or len(runs['valid']) != n_expected or cmp['skipped']:
        return 'incomplete'
    if cmp['differs']:
        return 'differs (unexpected)'
    return 'identical' if cmp['identical'] == n_expected else 'incomplete'


def disagreements_by_cell(runs, batch, runs_root=os.path.join(ROOT, 'runs')):
    """{label: number of disagreeing runs} for the report."""
    labels = {t: l for t, l, _ in read_jobs(os.path.join(runs_root, batch))}
    out = {}
    for tag, _ in runs['disagree']:
        out[labels[tag]] = out.get(labels[tag], 0) + 1
    return out


if __name__ == '__main__':
    b = sys.argv[1]
    c = compare(b)
    runs = classify_runs(b)
    v = verdict(c, runs)
    print('valid', len(runs['valid']), 'disagree', len(runs['disagree']), 'operational', len(runs['operational']))
    print('identical', c['identical'], 'differs', len(c['differs']), 'skipped', len(c['skipped']),
          'compared columns', len(c['compared_columns']))
    if runs['disagree']:
        print('disagreeing runs by cell:', disagreements_by_cell(runs, b))
        for tag, why in runs['disagree'][:10]:
            print(' ', tag, why)
    for tag, why in runs['operational'][:10]:
        print('  operational', tag, why)
    stopped = json.load(open(os.path.join(ROOT, 'runs', b, 'batch.json'))).get('stopped_early')
    if stopped:
        print('batch stopped early: per-cell disagreement counts are lower bounds')
    print('verdict:', v)
