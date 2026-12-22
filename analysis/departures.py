"""Runs in which tasks arrive and depart (end of section 5).

Lost GPU-time (failed_work_pct) is in points of the GPU-time offered.
"""
from analysis.stats import interval, mean, paired, spread
from analysis.data import rows
from analysis.trace import eight_gpu_share

WORK = 'failed_work_pct'
LOADS = ('0.75', '0.9', '0.95', '1.0', '1.1', '1.25', '1.5', '2.0')
POLICIES = ('default', 'devcount', 'blend2', 'blendall2')
PAIRS = (('blend2', 'default'), ('blend2', 'blendall2'), ('blendall2', 'devcount'), ('default', 'devcount'))


def cell(policy, load):
    """Mixed cluster, shared GPUs. The runs at load 0.75 come from two experiments."""
    if load != '0.75':
        return f'high_load:mixed/shared/{policy}/load{load}'
    if policy in ('default', 'devcount'):
        return f'departures:mixed/shared/{policy}/load0.75'
    return f'main_grid:departures/mixed/shared/{policy}/load0.75'


def small_task_gap(a, b):
    """Lost GPU-time of all but 8-GPU tasks, a - b."""
    def rest(c):
        return {s: float(r[WORK]) - float(r['offered_time_8gpu_pct']) * float(r['rej_time_8gpu_pct']) / 100
                for s, r in rows(c).items()}
    x, y = rest(a), rest(b)
    return interval(x[s] - y[s] for s in x)


def loss_model():
    out = {}
    for load in LOADS:
        for a, b in PAIRS:
            out[f'load {load}: lost GPU-time, {a} - {b}'] = paired(cell(a, load), cell(b, load), WORK)
        for p in POLICIES:
            c = cell(p, load)
            out[f'load {load}, {p}: lost GPU-time (%)'] = mean(c, WORK)
            out[f'load {load}, {p}: lost share of 8-GPU GPU-time (mean, min, max)'] = spread(c, 'rej_time_8gpu_pct')
            out[f'load {load}, {p}: utilization (%)'] = mean(c, 'util_avg_pct')
            out[f'load {load}, {p}: tasks lost (% of arrivals)'] = 100 * mean(c, 'failed') / mean(c, 'tasks')
        out[f'load {load}: utilization, blend2 - default'] = paired(cell('blend2', load), cell('default', load), 'util_avg_pct')
        out[f'load {load}: lost GPU-time of smaller tasks, blend2 - default'] = small_task_gap(cell('blend2', load), cell('default', load))
    return out


def other_clusters():
    d, g = 'departures:', 'main_grid:departures/'
    out = {'MIG, load 0.9: blend2 - default': paired(d + 'mixed/mig/blend2/load0.9', g + 'mixed/mig/default/load0.9', WORK),
           'MIG, load 0.9: default - devcount': paired(g + 'mixed/mig/default/load0.9', g + 'mixed/mig/devcount/load0.9', WORK),
           'with CPU-only nodes, load 0.9: blend2 - default': paired(d + 'all_nodes/shared/blend2/load0.9', d + 'all_nodes/shared/default/load0.9', WORK)}
    for load in ('0.75', '0.9'):
        r = lambda p: f'{g}reserved/shared/{p}/load{load}'
        out[f'reserved, load {load}: default - devcount'] = paired(r('default'), r('devcount'), WORK)
        out[f'reserved, load {load}: blend2 - default'] = paired(r('blend2'), r('default'), WORK)
    return out


def duration_caps():
    out = {}
    for cap, name in (('0.95', '95th percentile'), ('0.999', '99.9th percentile'), ('none', 'no cap')):
        out[f'{name}: 8-GPU tasks\' share of GPU-time in the trace (%)'] = eight_gpu_share(None if cap == 'none' else float(cap))
        for load in ('0.75', '0.9'):
            c = lambda p: f'duration_caps:{p}/load{load}/cap{cap}'
            for a, b in PAIRS:
                out[f'{name}, load {load}: {a} - {b}'] = paired(c(a), c(b), WORK)
            for p in ('default', 'blend2'):
                out[f'{name}, load {load}, {p}: lost share of 8-GPU GPU-time (mean, min, max)'] = spread(c(p), 'rej_time_8gpu_pct')
            for p in POLICIES:
                out[f'{name}, load {load}, {p}: utilization (%)'] = mean(c(p), 'util_avg_pct')
    return out


def queue():
    out = {}
    for load in ('0.75', '0.9'):
        c = lambda p: f'queue:queue/{p}/load{load}'
        out[f'load {load}: measured window (h; mean, min, max)'] = spread(c('default'), 'horizon_h')
        for p in POLICIES:
            r = rows(c(p)).values()
            started = [100 * float(x['starts_8gpu_window']) / float(x['n_8gpu']) for x in r]
            waiting = [100 * float(x['censored_8gpu']) / float(x['n_8gpu']) for x in r]
            out[f'load {load}, {p}: 8-GPU tasks started, % of arrived (min, max)'] = (min(started), max(started))
            out[f'load {load}, {p}: 8-GPU tasks still waiting at the end, % (min, max)'] = (min(waiting), max(waiting))
            out[f'load {load}, {p}: median 8-GPU wait (h; mean, min, max)'] = spread(c(p), 'wait_med_8gpu_h')
            out[f'load {load}, {p}: mean 8-GPU wait (min)'] = 60 * mean(c(p), 'wait_mean_8gpu_h')
            out[f'load {load}, {p}: utilization (%)'] = mean(c(p), 'util_avg_pct')
        for a, b in PAIRS:
            out[f'load {load}: utilization, {a} - {b}'] = paired(c(a), c(b), 'util_avg_pct')
            out[f'load {load}: mean 8-GPU wait (h), {a} - {b}'] = paired(c(a), c(b), 'wait_mean_8gpu_h')
            out[f'load {load}: wait weighted by GPU-time (h), {a} - {b}'] = paired(c(a), c(b), 'wait_gpu_h')
    return out


SECTIONS = {'Tasks that do not fit are lost': loss_model, 'Other clusters': other_clusters,
            'Other caps on task duration': duration_caps, 'Tasks that do not fit wait': queue}
