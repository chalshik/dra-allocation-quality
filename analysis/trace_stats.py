"""Trace counts quoted in the paper's method section (rule H: computed here, not by hand).
    uv run python -m analysis.trace_stats
Reads only trace/ (Alibaba cluster-trace-gpu-v2023, openb), never writes there."""
import csv
import os
from collections import Counter
from statistics import median

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACE = os.path.join(ROOT, 'trace')


def _rows(name, trace=TRACE):
    with open(os.path.join(trace, name), newline='') as f:
        return list(csv.DictReader(f))


def counts(trace=TRACE):
    gpu_nodes = _rows('openb_node_list_gpu_node.csv', trace)
    all_nodes = _rows('openb_node_list_all_node.csv', trace)
    pods = _rows('openb_pod_list_default.csv', trace)
    no_gpu = [p for p in pods if int(p['num_gpu']) == 0]
    frac = [p for p in pods if int(p['num_gpu']) == 1 and int(p['gpu_milli']) < 1000]
    multi = [p for p in pods if int(p['num_gpu']) > 1]
    return {
        'gpu_nodes': len(gpu_nodes),
        'gpus': sum(int(n['gpu']) for n in gpu_nodes),
        'cpu_only_nodes': sum(int(n['gpu']) == 0 for n in all_nodes),
        'tasks': len(pods),
        'tasks_no_gpu': len(no_gpu),
        'tasks_no_gpu_median_cores': median(int(p['cpu_milli']) for p in no_gpu) / 1000,
        'tasks_fractional_gpu': len(frac),
        'tasks_multi_gpu': len(multi),
        'tasks_8gpu': sum(int(p['num_gpu']) == 8 for p in pods),
        'gpu_nodes_by_gpus': dict(sorted(Counter(int(n['gpu']) for n in gpu_nodes).items())),
    }


if __name__ == '__main__':
    for k, v in counts().items():
        print(f'{k} = {v}')


def multi_gpu_static_fit(trace=TRACE):
    """For each multi-GPU task shape of the default pod list: how many tasks have it, and on how many GPU
    nodes it fits when the node is empty (GPUs, CPU, memory, GPU model). Also the GPU-node shapes.
    [REG] R15 (docs/registrations.md). Returns {'tasks': [(gpus, cpu_milli, mem_mib, spec, n_tasks, n_nodes)], 'nodes': [...]}."""
    nodes = _rows('openb_node_list_gpu_node.csv', trace)
    pods = _rows('openb_pod_list_default.csv', trace)
    shapes = Counter((int(p['num_gpu']), int(p['cpu_milli']), int(p['memory_mib']), p['gpu_spec'])
                     for p in pods if int(p['num_gpu']) > 1)
    out = []
    for (g, c, m, spec), k in sorted(shapes.items()):
        models = spec.split('|') if spec else None
        fit = sum(int(n['gpu']) >= g and int(n['cpu_milli']) >= c and int(n['memory_mib']) >= m
                  and (models is None or n['model'] in models) for n in nodes)
        out.append((g, c, m, spec, k, fit))
    ns = Counter((int(n['gpu']), n['model'], int(n['cpu_milli']), int(n['memory_mib'])) for n in nodes)
    return {'tasks': out, 'nodes': sorted(((*k, v) for k, v in ns.items()), key=lambda r: (-r[2], -r[3]))}
