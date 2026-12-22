"""What the cluster looks like when the default first loses a multi-GPU task (section 4)."""
from collections import Counter
from statistics import median

from analysis.data import curves, rows

DEFAULT = 'first_loss:policies/shared/default'
RANDOM = 'first_loss:policies/shared/random'
DEVCOUNT = 'first_loss:policies/shared/devcount'
COMMON = 100  # a task is common if at least this many empty nodes can hold it


def cause(task):
    """Why no node could take a lost task."""
    if task['s_gpu'] > 0:
        return 'CPU or memory'  # some suitable node still has enough idle GPUs
    return 'GPUs and CPU or memory' if task['s_cpu_mem'] == 0 else 'GPUs'


def first(cell, common=False):
    """{seed: first lost multi-GPU task}"""
    return {s: next(t for t in tasks if t['n_static'] >= COMMON or not common)
            for s, tasks in curves(cell, 'lost_tasks').items()}


def few_idle_at(cell, column='gpuidle_nodes8', at_most=10):
    """Median arrived load at which at most this many 8-GPU nodes are fully idle (inf = never)."""
    return median(next((p['arrived_pct'] for p in c if p[column] <= at_most), float('inf'))
                  for c in curves(cell, 'idle_nodes').values())


def load_of(task):
    """The arrived percent in whose interval the task was lost."""
    return int(task['arrived_before_milli']) * 100 // int(task['cap_milli']) + 1


def summary():
    any_task, common = first(DEFAULT), first(DEFAULT, common=True)
    loads = [load_of(t) for t in common.values()]
    lost = [t for cell in (DEFAULT, RANDOM, DEVCOUNT) for ts in curves(cell, 'lost_tasks').values() for t in ts]
    return {
        'seeds': len(rows(DEFAULT)),
        'first loss needs one of the 39 largest 8-GPU nodes (seeds)': sum(t['n_static'] < COMMON for t in any_task.values()),
        'CPU request of those tasks (cores, min)': min(t['cpu'] for t in any_task.values() if t['n_static'] < COMMON) / 1000,
        'what ran out at the first loss (seeds)': dict(sorted(Counter(map(cause, any_task.values())).items())),
        'what ran out at the first loss of another task (seeds)': dict(sorted(Counter(map(cause, common.values())).items())),
        'load of that loss (%; median, min, max)': (median(loads), min(loads), max(loads)),
        'load at which 10 or fewer 8-GPU nodes are idle: default, random, devcount': tuple(few_idle_at(c) for c in (DEFAULT, RANDOM, DEVCOUNT)),
        'load at which none of the 39 is idle: default': few_idle_at(DEFAULT, 'gpuidle8_g3', 0),
        'lost tasks the allocator could have placed': sum(t['a_fit'] > 0 for t in lost),
    }


SECTIONS = {'The first lost multi-GPU task': summary}
