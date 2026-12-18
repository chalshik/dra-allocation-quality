"""Run-for-run comparison of two batches that ran the same job list (for example, two builds).
Every output column present in both headers is compared by name, except the timing columns; curves are
compared byte for byte."""
import csv
import os

from analysis.load import final_checks, read_jobs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TIMING = ('alloc_ms', 'wall_ms')


def read_row(path):
    with open(path, newline='') as f:
        rows = [r for r in csv.reader(f) if r]
    if len(rows) != 1:
        raise ValueError(f'{path}: expected one row, found {len(rows)}')
    return rows[0]


def compare_two(batch_a, batch_b, runs_a=os.path.join(ROOT, 'runs'), runs_b=os.path.join(ROOT, 'runs')):
    """Compare two R-layout batches run on the same job list (e.g. two builds): for each tag valid in
    both, every column present in both headers (by name) except TIMING, and curves byte-for-byte.
    Returns {'identical': n, 'differs': [(tag, [(col, a, b), ...], curve_status)], 'compared_columns': [...]}."""
    da, db = os.path.join(runs_a, batch_a), os.path.join(runs_b, batch_b)
    ha = {k: open(os.path.join(da, f'header_{k}.txt')).read().strip().split(',') for k in ('inflate', 'churn')}
    hb = {k: open(os.path.join(db, f'header_{k}.txt')).read().strip().split(',') for k in ('inflate', 'churn')}
    ca, cb = final_checks(da), final_checks(db)
    out = {'identical': 0, 'differs': [], 'skipped': []}
    cols_used = set()
    for tag, labels, flags in read_jobs(da):
        if ca.get(tag, {}).get('valid') != '1' or cb.get(tag, {}).get('valid') != '1':
            out['skipped'].append(tag)
            continue
        k = 'churn' if '-mode churn' in flags else 'inflate'
        nl = len(labels.split(',')) if labels else 0
        ra, rb = read_row(os.path.join(da, 'runs', tag + '.csv')), read_row(os.path.join(db, 'runs', tag + '.csv'))
        if len(ra) != nl + len(ha[k]) or len(rb) != nl + len(hb[k]):
            raise ValueError(f'{tag}: row length does not match its header')
        A = dict(zip(ha[k], ra[nl:]))
        B = dict(zip(hb[k], rb[nl:]))
        common = [c for c in ha[k] if c in B and c not in TIMING]
        cols_used.update(common)
        diffs = [(c, A[c], B[c]) for c in common if A[c] != B[c]]
        if ra[:nl] != rb[:nl]:
            diffs.append(('labels', ','.join(ra[:nl]), ','.join(rb[:nl])))
        pa, pb = os.path.join(da, 'curves', tag + '.csv'), os.path.join(db, 'curves', tag + '.csv')
        if os.path.exists(pa) or os.path.exists(pb):
            curve = 'same' if (os.path.exists(pa) and os.path.exists(pb)
                               and open(pa, 'rb').read() == open(pb, 'rb').read()) else 'differs'
        else:
            curve = 'none'
        if diffs or curve == 'differs':
            out['differs'].append((tag, diffs, curve))
        else:
            out['identical'] += 1
    out['compared_columns'] = sorted(cols_used)
    return out
