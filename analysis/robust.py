"""Robustness numbers: tasks turned away, device-blind baselines, idle nodes, the 8-GPU share under other duration
caps, and contrasts under the older BalancedAllocation formula. All exploratory: none of these comparisons was listed before its batch ran. Read-only over runs/ and trace/.
    python3 -m analysis.robust            -> prints NAME = value lines (also folded into analysis.paper_v2)
"""
import csv
import os
from statistics import fmean

from analysis.load import final_checks, read_jobs
from analysis.paired import paired, runs_by_seed
from analysis.r1 import RUNS, mx
from analysis.trace_stats import TRACE


def _t(r):
    return (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])


def allocator_placements(batch):
    """Placements that went through the upstream allocator, over valid runs: alloc_calls - val_checks
    (each GPU placement makes one allocator call on the chosen node, FILE(drasim/src/main.go:76); validation makes
    one call per node, FILE(drasim/src/main.go:123)). CPU-only pods make none. Unlike `placed`, this includes
    churn warm-up (FILE(drasim/src/main.go:340), `placed` counts after warm-up only). Split by device policy (ff vs other)."""
    bd = os.path.join(RUNS, batch)
    hdr = {k: open(os.path.join(bd, f'header_{k}.txt')).read().strip().split(',') for k in ('inflate', 'churn')}
    ok = final_checks(bd)
    out = {'runs': 0, 'placed': 0, 'allocator': 0, 'allocator_reordered': 0, 'pred_mismatch': 0}
    for tag, _lab, flags in read_jobs(bd):
        if ok[tag]['valid'] != '1':
            continue
        h = hdr['churn' if '-mode churn' in flags else 'inflate']
        row = dict(zip(h, next(csv.reader(open(os.path.join(bd, 'runs', tag + '.csv'))))[1:]))
        a = int(row['alloc_calls']) - int(row['val_checks'])
        out['runs'] += 1
        out['placed'] += int(row['placed'])
        out['allocator'] += a
        if row['dev'] != 'ff':
            out['allocator_reordered'] += a
        out['pred_mismatch'] += int(row['pred_mismatch'])
    return out


def failed_tasks(batch):
    """Paired difference in the number of tasks turned away at full load (column `failed`, all classes)."""
    c = {}
    for s in ('shared', 'mig', 'whole'):
        c[f'E1 {s} devcount-default'] = paired(batch, f'E1_{s}_default_devcount_ff_p0', f'E1_{s}_default_default_ff_p0', 'failed')
    c['mixed shared blend2-default'] = paired(batch, mx('shared', 'blend', 2), mx('shared', 'default'), 'failed')
    c['mixed shared blendall2-default'] = paired(batch, mx('shared', 'blendall', 2), mx('shared', 'default'), 'failed')
    return c


def failed_levels(batch):
    labs = {'E1 shared default': 'E1_shared_default_default_ff_p0', 'E1 shared devcount': 'E1_shared_default_devcount_ff_p0',
            'mixed shared blend2': mx('shared', 'blend', 2), 'mixed shared blendall2': mx('shared', 'blendall', 2)}
    return {k: round(fmean(x for x, _ in runs_by_seed(batch, v, 'failed').values()), 1) for k, v in labs.items()}


BASELINES = ('default', 'devcount', 'fgd', 'random', 'cpupack', 'bestfit', 'devcap')


def baselines(batch, scen='shared'):
    """Mean unallocated capacity at full load for every node policy in E1 (first fit; FGD with its device policy)."""
    out = {}
    for p in BASELINES:
        d = 'fgd' if p == 'fgd' else 'ff'
        lab = f'E1_{scen}_default_{p}_{d}_p0'
        try:
            out[p] = round(fmean(x for x, _ in runs_by_seed(batch, lab).values()), 2)
        except (KeyError, ValueError, StopIteration):
            continue
    return out


def idle_nodes(batch):
    """At full load, mixed shared: nodes whose GPUs are all idle (gpu_idle_nodes) and nodes with any idle GPU
    (idlegpu_nodes), mean over seeds, with the max of gpu_idle_nodes over seeds."""
    out = {}
    for p, lab in (('default', mx('shared', 'default')), ('devcount', mx('shared', 'devcount')),
                   ('blend2', mx('shared', 'blend', 2)), ('blendall2', mx('shared', 'blendall', 2))):
        g = [x for x, _ in runs_by_seed(batch, lab, 'gpu_idle_nodes').values()]
        i = [x for x, _ in runs_by_seed(batch, lab, 'idlegpu_nodes').values()]
        out[p] = {'gpu_idle_nodes mean,max': (round(fmean(g), 1), max(g)), 'idlegpu_nodes mean': round(fmean(i), 1)}
    return out


def _tasks(pods='default', trace=TRACE):
    """The pod list as drasim reads it (FILE(drasim/src/trace.go) loadTasks): GPU milli per task, duration."""
    out = []
    with open(os.path.join(trace, f'openb_pod_list_{pods}.csv'), newline='') as f:
        for r in csv.DictReader(f):
            ng, m = int(r['num_gpu']), int(r['gpu_milli'])
            if ng == 0:
                m = 0
            elif ng > 1 or m <= 0 or m > 1000:
                m = 1000
            c, d = int(r['creation_time']), int(r['deletion_time'])
            out.append({'num_gpu': ng, 'milli': m, 'dur': d - c if d > c else None})
    return out


def eight_gpu_share(caps=(0.95, 0.99, 0.999, None), pods='default', trace=TRACE):
    """Share (%) of offered GPU-time carried by 8-GPU tasks under churn, for each duration cap (quantile of the
    task durations, as drasim's -durcap; None = no cap). Same arithmetic as FILE(drasim/src/main.go:279-303):
    tasks without a valid duration get the median; durations are capped at durs[int(q*(len-1))]. Uniform task
    draws make the expected share the ratio over the pod list. Also: distinct 8-GPU tasks at the cap, and the
    share of 8-GPU GPU-time they carry."""
    ts = _tasks(pods, trace)
    durs = sorted(t['dur'] for t in ts if t['dur'] is not None)
    med = durs[len(durs) // 2]
    out = {}
    for q in caps:
        cap = float('inf') if q is None else durs[int(q * (len(durs) - 1))]
        w = [(t, t['num_gpu'] * t['milli'] * min(t['dur'] if t['dur'] is not None else med, cap)) for t in ts]
        tot = sum(x for _, x in w)
        e8 = [(t, x) for t, x in w if t['num_gpu'] == 8]
        s8 = sum(x for _, x in e8)
        at_cap = [x for t, x in e8 if t['dur'] is not None and t['dur'] >= cap]
        out['none' if q is None else str(q)] = {
            'share8 %': round(100 * s8 / tot, 1),
            'cap hours': None if q is None else round(cap / 3600, 1),
            '8gpu tasks at cap': len(at_cap),
            'their share of 8gpu time %': round(100 * sum(at_cap) / s8, 1) if s8 else 0.0}
    return out


def legacy(batch_r1='R1-2026-12-05'):
    """Contrasts under the legacy BalancedAllocation formula (R1), for the paper's threats paragraph."""
    from analysis import r1
    c = r1.contrasts(batch_r1)
    keys = ('D1 shared default bf-ff', 'D1 mig default ff-pref', 'D4 mixed shared blend w2-default',
            'D4 mixed mig blend w1-default', 'D4 mixed mig blend w2-default')
    return {k: c[k] for k in keys}


def numbers(batch='R6a-2026-12-05'):
    n = {}
    n['allocator placements ' + batch] = allocator_placements(batch)
    for k, r in failed_tasks(batch).items():
        n['failed ' + k] = _t(r)
    for k, v in failed_levels(batch).items():
        n['failed level ' + k] = v
    for s in ('shared', 'mig', 'whole'):
        n[f'baselines E1 {s}'] = baselines(batch, s)
    for p, d in idle_nodes(batch).items():
        for k, v in d.items():
            n[f'idle nodes mixed shared {p} {k}'] = v
    for q, d in eight_gpu_share().items():
        n[f'8gpu share durcap {q}'] = d
    for k, r in legacy().items():
        n['legacy ' + k] = _t(r)
    return n


if __name__ == '__main__':
    for key, v in numbers().items():
        print(f'{key} = {v}')
