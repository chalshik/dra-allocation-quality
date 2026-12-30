"""Counts from the trace. Needs data/trace (python3 data/download_trace.py)."""
import csv
from collections import Counter
from statistics import fmean, median

from analysis.data import ROOT

TRACE = ROOT / 'data' / 'trace'


def read(name):
    with open(TRACE / f'openb_{name}.csv', newline='') as f:
        return list(csv.DictReader(f))


def counts():
    nodes, pods = read('node_list_gpu_node'), read('pod_list_default')
    gpus = [int(p['num_gpu']) for p in pods]
    by_size = Counter(int(n['gpu']) for n in nodes)
    return {
        'GPU nodes': len(nodes),
        'GPUs': sum(int(n['gpu']) for n in nodes),
        'nodes with 8, 4, 2, 1 GPUs': tuple(by_size[k] for k in (8, 4, 2, 1)),
        '8-GPU nodes with 128 cores': sum(n['gpu'] == '8' and int(n['cpu_milli']) == 128000 for n in nodes),
        'CPU-only nodes': sum(n['gpu'] == '0' for n in read('node_list_all_node')),
        'tasks': len(pods),
        'CPU-only tasks': gpus.count(0),
        'median cores of a CPU-only task': median(int(p['cpu_milli']) for p in pods if p['num_gpu'] == '0') / 1000,
        'tasks with a fraction of a GPU': sum(p['num_gpu'] == '1' and int(p['gpu_milli']) < 1000 for p in pods),
        'tasks with one whole GPU': sum(p['num_gpu'] == '1' and int(p['gpu_milli']) >= 1000 for p in pods),
        'tasks with several GPUs': sum(g > 1 for g in gpus),
        'tasks with 8 GPUs': gpus.count(8),
    }


def cpu_only(pod_list):
    """(share of tasks in %, number of tasks, mean cores) of the CPU-only tasks in a pod list."""
    pods = read(f'pod_list_{pod_list}')
    cores = [int(p['cpu_milli']) / 1000 for p in pods if p['num_gpu'] == '0']
    return 100 * len(cores) / len(pods), len(cores), fmean(cores)


def cpu_demand():
    """CPU the arrived tasks are expected to request when their GPU demand equals the capacity, in % of the GPU nodes' CPU."""
    nodes, pods = read('node_list_gpu_node'), read('pod_list_default')
    per_gpu = sum(int(p['cpu_milli']) for p in pods) / sum(int(p['num_gpu']) * int(p['gpu_milli']) for p in pods)
    return 100 * per_gpu * 1000 * sum(int(n['gpu']) for n in nodes) / sum(int(n['cpu_milli']) for n in nodes)


def eight_gpu_share(quantile):
    """Share (%) of GPU-time that belongs to 8-GPU tasks when durations are capped at a quantile.

    Same rules as the simulator: a task without a valid duration gets the median.
    """
    tasks = []
    for p in read('pod_list_default'):
        n, milli = int(p['num_gpu']), int(p['gpu_milli'])
        if n > 1 or not 0 < milli <= 1000:
            milli = 1000
        length = int(p['deletion_time']) - int(p['creation_time'])
        tasks.append((n, n * milli, length if length > 0 else None))
    known = sorted(t for *_, t in tasks if t is not None)
    middle = known[len(known) // 2]
    cap = known[int(quantile * (len(known) - 1))] if quantile else float('inf')
    work = [(n, gpu * min(t or middle, cap)) for n, gpu, t in tasks]
    return 100 * sum(w for n, w in work if n == 8) / sum(w for _, w in work)
