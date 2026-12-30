"""Checks on the simulator: agreement with the allocator, repeated runs, other Kubernetes versions."""
import csv

from analysis.data import RESULTS, rows, runs

TIMINGS = {'config', 'alloc_ms', 'wall_ms'}


def agreement():
    out = {}
    every = [r for by_seed in runs('main_grid').values() for r in by_seed.values()]
    calls = [(r['dev'], int(r['alloc_calls']) - int(r['val_checks'])) for r in every]
    out['main grid: runs'] = len(every)
    out['main grid: allocator calls'] = sum(n for _, n in calls)
    out['main grid: of these, not under first fit'] = sum(n for dev, n in calls if dev != 'ff')
    out['main grid: calls that chose another device than predicted'] = sum(int(r['pred_mismatch']) for r in every)
    out['main grid: feasibility checks'] = sum(int(r['val_checks']) for r in every)
    out['main grid: feasibility checks that disagree'] = sum(int(r['val_disagree']) for r in every)
    return out


def equal(a, b):
    """True if two cells have the same output for every seed, in the columns both have."""
    ra, rb = rows(a), rows(b)
    return set(ra) == set(rb) and all(
        ra[s][c] == rb[s][c] for s in ra for c in (ra[s].keys() & rb[s].keys()) - TIMINGS)


REPEATED = [
    ('pod_requests:default', 'score_mechanism:default'),
    ('pod_requests:blend2/cpu0.25', 'score_mechanism:blend2/cpu0.25'),
    ('high_load:mixed/shared/default/load0.9', 'departures:mixed/shared/default/load0.9'),
    ('high_load:mixed/shared/blend2/load0.9', 'main_grid:departures/mixed/shared/blend2/load0.9'),
    ('device_models:whole/default', 'main_grid:policies/whole/default'),
    ('device_models:mig_preferred/devcount', 'main_grid:policies/mig/devcount-pref'),
    ('cpu_only_share:cpu100/blend2', 'device_models:cpu100/blend2'),
    ('duration_caps:blend2/load0.9/cap0.99', 'high_load:mixed/shared/blend2/load0.9'),
    ('cpu_only_placement:lexall', 'score_mechanism:lexall'),
    ('queue:no_queue/default/load0.9', 'high_load:mixed/shared/default/load0.9'),
    ('first_loss:policies/shared/default', 'main_grid:policies/shared/default'),
    ('cpu_supply:default', 'cpu_only_placement:default'),
    ('cpu_supply:blend2', 'cpu_only_placement:blend2'),
    ('cpu_supply:blendall2', 'cpu_only_placement:blendall2'),
    ('cpu_supply:devcount', 'cpu_only_placement:devcount'),
]


def repeated():
    return {f'{a} = {b}': equal(a, b) for a, b in REPEATED}


def versions():
    with open(RESULTS / 'version_checks.csv', newline='') as f:
        return {f"Kubernetes {r['kubernetes']}, {r['allocator_features']} features: runs, identical": (int(r['runs']), int(r['identical_runs']))
                for r in csv.DictReader(f)}


SECTIONS = {'Agreement with the allocator': agreement, 'Cells run twice': repeated, 'Other Kubernetes versions': versions}
