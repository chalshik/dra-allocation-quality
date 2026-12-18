"""R10: dose-response of the backfire in the share of CPU-only tasks.
Fill-up, mixed cluster, shared devices, first fit. Doses are FGD's pod lists, which share the default list's 7,064 GPU
tasks and differ in CPU-only tasks: cpu050, cpu200, cpu250 (R10), cpu100 (R9), default (R6a E4mixed cells).
    python3 -m analysis.r10 R10-2026-12-07
Metric unalloc_pct; resolution 0.3 points (docs/methods.md). Comparisons across lists are unpaired (different draws)."""
import csv
import math
import os
import statistics
import sys
from collections import Counter
from statistics import fmean, stdev

from analysis.paired import ROOT, binary_sha, fmt, paired, runs_by_seed, t975

R6A, R9 = 'R6a-2026-12-05', 'R9-2026-12-06'
POLS = ('default', 'devcount', 'blend2', 'blendall2')
NEW = ('cpu050', 'cpu200', 'cpu250')
E4 = {'default': 'E4mixed_shared_default_ff_w1', 'devcount': 'E4mixed_shared_devcount_ff_w1',
      'blend2': 'E4mixed_shared_blend_ff_w2', 'blendall2': 'E4mixed_shared_blendall_ff_w2'}
RESV = {'default': 'E4gpuonly_shared_default_ff_w1', 'blend2': 'E4gpuonly_shared_blend_ff_w2'}


def sign(r):
    """Resolved if the CI excludes 0 and |mean| >= 0.3; otherwise not resolved."""
    if r['resolved']:
        return 'positive' if r['mean'] > 0 else 'negative'
    return 'not resolved'


def share(pod_list, trace_dir=os.path.join(ROOT, 'trace')):
    """Per cent of tasks in a pod list that request no GPU (num_gpu == 0)."""
    with open(os.path.join(trace_dir, f'openb_pod_list_{pod_list}.csv')) as f:
        rows = list(csv.DictReader(f))
    return round(100 * sum(1 for r in rows if float(r['num_gpu']) == 0) / len(rows), 1)


def cells(r10):
    """dose name -> (batch, {policy: label}), in the order of the dose series."""
    out = {'cpu050': (r10, {p: f'cpu050_{p}' for p in POLS}),
           'cpu100': (R9, {p: f'cpu100_{p}' for p in POLS}),
           'default': (R6A, E4)}
    for d in ('cpu200', 'cpu250'):
        out[d] = (r10, {p: f'{d}_{p}' for p in POLS})
    return out


def contrasts(r10, **kw):
    out = {}
    for d in NEW:
        for a, b in (('blend2', 'default'), ('blendall2', 'devcount'), ('blend2', 'blendall2'), ('default', 'devcount')):
            out[f'{d} {a}-{b}'] = paired(r10, f'{d}_{a}', f'{d}_{b}', **kw)
        out[f'{d} blend2-default idle_gpus'] = paired(r10, f'{d}_blend2', f'{d}_default', 'idle_gpus', **kw)
    return out


def dose(r10, **kw):
    """Dose series: blend2 - default (paired within each list) at each CPU-only share, ascending."""
    out = []
    for d, (b, lab) in cells(r10).items():
        out.append((d, share(d), paired(b, lab['blend2'], lab['default'], **kw)))
    return sorted(out, key=lambda x: x[1])


def trend(steps, span):
    """J2, fixed in advance. steps: unpaired Welch differences between neighbouring doses
    ('hi - lo' -> result); span: the 25 % dose minus the 5 % dose. 'falls at <pairs>' if any step is resolved
    negative; else 'increasing' if span is resolved positive; else 'not resolved / flat at <pairs not resolved>'."""
    falls = [k for k, r in steps.items() if r['resolved'] and r['mean'] < 0]
    if falls:
        return f'falls at {falls}'
    if span['resolved'] and span['mean'] > 0:
        return 'increasing'
    return f"not resolved / flat at {[k for k, r in steps.items() if not r['resolved']]}"


def welch(x, y):
    """Unpaired mean(x) - mean(y) with a Welch 95 % t-interval (reported, not judged)."""
    vx, vy = statistics.variance(x) / len(x), statistics.variance(y) / len(y)
    df = (vx + vy) ** 2 / (vx ** 2 / (len(x) - 1) + vy ** 2 / (len(y) - 1))
    m, h = fmean(x) - fmean(y), t975(int(math.floor(df))) * math.sqrt(vx + vy)
    return {'mean': m, 'lo': m - h, 'hi': m + h, 'n': min(len(x), len(y)), 'resolved': (m - h > 0 or m + h < 0) and abs(m) >= 0.3}


def _diffs(b, lab, **kw):
    """Paired blend2 - default differences of one dose (workload_fp checked per seed by `paired`)."""
    return paired(b, lab['blend2'], lab['default'], **kw)['diffs']


def adjacent(r10, **kw):
    """Reported: unpaired difference of the paired backfire between neighbouring doses."""
    c = cells(r10)
    order = [d for d, _, _ in dose(r10, **kw)]
    return {f'{hi} - {lo}': welch(_diffs(*c[hi], **kw), _diffs(*c[lo], **kw)) for lo, hi in zip(order, order[1:])}


def span(r10, **kw):
    """J2 input: the highest-share dose minus the lowest (unpaired Welch)."""
    c = cells(r10)
    order = [d for d, _, _ in dose(r10, **kw)]
    return welch(_diffs(*c[order[-1]], **kw), _diffs(*c[order[0]], **kw))


def cpu_only(pod_list, trace_dir=os.path.join(ROOT, 'trace')):
    """Reported: CPU-only tasks of a pod list: count, total CPU (cores), mean CPU per task (cores)."""
    with open(os.path.join(trace_dir, f'openb_pod_list_{pod_list}.csv')) as f:
        cpu = [float(r['cpu_milli']) / 1000 for r in csv.DictReader(f) if float(r['num_gpu']) == 0]
    return (len(cpu), round(sum(cpu), 1), round(fmean(cpu), 2))


def gpu_tasks_match(lists=('cpu050', 'cpu100', 'cpu200', 'cpu250'), trace_dir=os.path.join(ROOT, 'trace')):
    """Precondition: every list carries the default list's GPU tasks, as a multiset of all columns but `name`.
    Returns the lists that differ (empty when all match)."""
    def gpu(pl):
        with open(os.path.join(trace_dir, f'openb_pod_list_{pl}.csv')) as f:
            return Counter(tuple(v for k, v in r.items() if k != 'name')
                           for r in csv.DictReader(f) if float(r['num_gpu']) > 0)
    ref = gpu('default')
    return [pl for pl in lists if gpu(pl) != ref]


def reported(r10, **kw):
    """Reported: levels per cell, and the reserved cluster (no CPU-only pods on GPU nodes) as a 0 % reference."""
    out = {}
    for d, (b, lab) in cells(r10).items():
        for p in POLS:
            v = [x for x, _ in runs_by_seed(b, lab[p], **kw).values()]
            out[f'level {d} {p}'] = (round(fmean(v), 2), round(stdev(v), 2), round(min(v), 2), round(max(v), 2), len(v))
    out['reserved (0 % on GPU nodes) blend2-default'] = paired(R6A, RESV['blend2'], RESV['default'], **kw)
    return out


def verdict(c, steps, sp):
    """J1: the sign of blend2 - default at each new dose; J2 the trend over the five doses."""
    v = {d: sign(c[f'{d} blend2-default']) for d in NEW}
    v['trend'] = trend(steps, sp)
    return v


TIMING = ('alloc_ms', 'wall_ms')


def replicates(r10, r9=R9, seeds=range(2, 12), **kw):
    """R10's cpu100 default and blend2 runs must equal R9's run for run: every output column except the timing
    columns, as strings, for each of the expected seeds. Empty dict when all equal."""
    root = kw.get('runs_root', os.path.join(ROOT, 'runs'))
    if binary_sha(r10, root) != binary_sha(r9, root):
        raise ValueError(f'binary differs between {r10} and {r9}')
    cols = [c for c in open(os.path.join(root, r10, 'header_inflate.txt')).read().strip().split(',') if c not in TIMING]
    bad = {}
    for p in ('default', 'blend2'):
        for col in cols:
            x = runs_by_seed(r10, f'cpu100_{p}', col, cast=str, **kw)
            y = runs_by_seed(r9, f'cpu100_{p}', col, cast=str, **kw)
            if set(x) != set(seeds) or set(y) != set(seeds):
                bad[p] = f'seeds R10 {sorted(x)} R9 {sorted(y)}, expected {list(seeds)}'
                break
            diff = [s for s in sorted(x) if x[s] != y[s]]
            if diff:
                bad[p] = f'{col} differs at seeds {diff}'
                break
    return bad


if __name__ == '__main__':
    b = sys.argv[1]
    rep, gm = replicates(b), gpu_tasks_match()
    if rep or gm:
        sys.exit(f'STOP: replication vs R9 {rep}; GPU tasks differ in {gm}')
    print('replication vs R9 exact; GPU tasks identical across lists')
    c = contrasts(b)
    for k, r in c.items():
        print(f'{k:40s} {fmt(r)}')
    s = dose(b)
    for d, sh, r in s:
        print(f'dose {d:8s} {sh:5.1f} %  {fmt(r)}')
    for k, r in adjacent(b).items():
        print(f'adjacent {k:20s} {fmt(r)}')
    for k, r in reported(b).items():
        print(f'{k:44s} {fmt(r) if isinstance(r, dict) else r}')
    adj, sp = adjacent(b), span(b)
    print(f"span {s[-1][0]} - {s[0][0]}: {fmt(sp)}")
    for d in ('cpu050', 'cpu100', 'default', 'cpu200', 'cpu250'):
        print(f'cpu-only {d}: count, total cores, cores per task', cpu_only(d))
    print('R10 VERDICT', verdict(c, adj, sp))
