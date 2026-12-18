"""R15: why the default node score loses its first multi-GPU request early.
R6a's runs of four cells rerun with `-q21 {aux}` (tools/make_jobs_r15.py), which adds per run
curves/<tag>.free8.csv and curves/<tag>.lost.csv (drasim/src/q21.go). Registered before the batch ran (docs/registrations.md, [REG] R15).
    python3 -m analysis.r15 R15-2026-12-16"""
import csv
import json
import math
import os
import sys

from analysis.kt2 import build_record
from analysis.load import final_checks, read_jobs
from analysis.paired import ROOT
from analysis.compare import compare_two

R6A = 'R6a-2026-12-05'
EXPECT = {'binary_sha256': '4baca51ba13ac8438012640681618f743d047ba14dfd2fa9cb11db3fc282fd00',
          'drasim_src_tree': '9eb563d3e604ccde10eba09ad68b8a774131140e',
          'k8s_commit': 'f81a9c5f95912fd97b7c8aa4966301aeae84a253'}  # [REG] R15
SUFFIX = ' -q21 {aux}'
MIXED, DEVCOUNT, RESERVED = 'E1_shared_default_default_ff_p0', 'E1_shared_default_devcount_ff_p0', 'E4gpuonly_shared_default_ff_w1'
RANDOM = 'E1_shared_default_random_ff_p0'  # spreading control (review round 1)
CELLS = (MIXED, DEVCOUNT, RESERVED, RANDOM)
N_JOBS = 40
MAJORITY = 8  # [REG] R15 V1: of 10 seeds
FEW_IDLE8 = 10  # [REG] R15, descriptive: "few" 8-GPU nodes with every GPU idle
RARE_STATIC = 100  # [REG] R15 G3 arm: a task fewer than this many empty nodes can hold (the G3-only tasks: 39)


def _read(path, cast=float):
    with open(path, newline='') as f:
        return [{k: cast(v) for k, v in r.items()} for r in csv.DictReader(f)]


def runs(batch, label, runs_root=os.path.join(ROOT, 'runs')):
    """{seed: tag} of the valid runs with this label."""
    bd = os.path.join(runs_root, batch)
    ok = final_checks(bd)
    out = {}
    for tag, labels, flags in read_jobs(bd):
        if labels == label and ok[tag]['valid'] == '1':
            f = flags.split()
            out[int(f[f.index('-seed') + 1])] = tag
    return out


def lost(batch, tag, runs_root=os.path.join(ROOT, 'runs')):
    return _read(os.path.join(runs_root, batch, 'curves', tag + '.lost.csv'))


def free8(batch, tag, runs_root=os.path.join(ROOT, 'runs')):
    return _read(os.path.join(runs_root, batch, 'curves', tag + '.free8.csv'))


def classify(row):
    """Among the nodes that could host the task when empty: 'resources' if some has enough idle devices
    now (so CPU or memory there is what is used up); else 'both' if none has enough free CPU and memory
    either; else 'device' (devices are used up, CPU and memory would suffice somewhere)."""
    if row['s_gpu'] > 0:
        return 'resources'
    return 'both' if row['s_cpu_mem'] == 0 else 'device'


def curve_row(row):
    """The inflation-curve percent that contains this loss: rows up to floor(arrived before) are already
    written, so the loss falls in floor(100 * arrived_before / cap) + 1 (exact integers)."""
    return int(row['arrived_before_milli']) * 100 // int(row['cap_milli']) + 1


def first_losses(batch, label, runs_root=os.path.join(ROOT, 'runs')):
    """{seed: first lost multi-GPU row + 'class'}, or None for a seed that loses none."""
    out = {}
    for seed, tag in sorted(runs(batch, label, runs_root).items()):
        rows = lost(batch, tag, runs_root)
        out[seed] = dict(rows[0], **{'class': classify(rows[0])}) if rows else None
    return out


def first_at(rows, col, at_most):
    """First arrived_pct whose `col` is <= at_most (nan if never)."""
    return next((r['arrived_pct'] for r in rows if r[col] <= at_most), float('nan'))


def consistency(batch, runs_root=os.path.join(ROOT, 'runs')):
    """V2 over every lost multi-GPU row of every valid run. Harness: a_fit == 0 (the upstream allocator,
    asked on every node that could hold the task when empty, finds no node where devices, CPU, memory and
    model all fit) and a_disagree == 0 (allocator and mirror agree on devices there). n_fit == 0 and
    n_static >= 1 hold by construction (the mirror drops a task only if no node fits; every multi-GPU
    shape fits >= 39 empty nodes) and are kept as checks. Also: the first loss falls in the curve's first
    percent with lost multi-GPU demand."""
    out = {'rows': 0, 'a_fit_pos': 0, 'a_disagree_pos': 0, 'n_fit_pos': 0, 'n_static_zero': 0, 'onset_mismatch': []}
    for label in CELLS:
        for seed, tag in runs(batch, label, runs_root).items():
            rows = lost(batch, tag, runs_root)
            out['rows'] += len(rows)
            out['a_fit_pos'] += sum(r['a_fit'] > 0 for r in rows)
            out['a_disagree_pos'] += sum(r['a_disagree'] > 0 for r in rows)
            out['n_fit_pos'] += sum(r['n_fit'] > 0 for r in rows)
            out['n_static_zero'] += sum(r['n_static'] == 0 for r in rows)
            with open(os.path.join(runs_root, batch, 'curves', tag + '.csv'), newline='') as f:
                cur = [{k: float(v) for k, v in r.items()} for r in csv.DictReader(f)]
            on = next((p['arrived_pct'] for p in cur if p['lost_multi_pct'] > 0), None)
            first = curve_row(rows[0]) if rows else None
            if on != first:
                out['onset_mismatch'].append((tag, on, first))
    return out


def jobs_match(batch, ref=R6A, runs_root=os.path.join(ROOT, 'runs')):
    """True if every job is ref's job with the same tag and labels, flags + SUFFIX, and the cells are CELLS."""
    a = {t: (l, f) for t, l, f in read_jobs(os.path.join(runs_root, ref))}
    b = read_jobs(os.path.join(runs_root, batch))
    return (len(b) == N_JOBS and {l for _, l, _ in b} == set(CELLS)
            and all(t in a and a[t][0] == l and f == a[t][1] + SUFFIX for t, l, f in b))


def median_or_never(xs):
    """Median of per-seed arrived % values, where nan means "never reached" and ranks above every value.
    Returns (median or 'never', n_never)."""
    srt = sorted(xs, key=lambda x: (math.isnan(x), x))
    m = srt[(len(srt) - 1) // 2], srt[len(srt) // 2]
    never = sum(math.isnan(x) for x in xs)
    if any(math.isnan(x) for x in m):
        return 'never', never
    return (m[0] + m[1]) / 2, never


def spread(batch, label, runs_root=os.path.join(ROOT, 'runs')):
    """Descriptive: median over seeds (never-reached ranks last) of the arrived % at which no G3 node, at
    most FEW_IDLE8 8-GPU nodes, and no 8-GPU node has every GPU idle."""
    tags = runs(batch, label, runs_root)
    out = {}
    for name, col, k in (('g3_zero', 'gpuidle8_g3', 0), ('idle8_le_few', 'gpuidle_nodes8', FEW_IDLE8),
                         ('idle8_zero', 'gpuidle_nodes8', 0)):
        xs = [first_at(free8(batch, t, runs_root), col, k) for t in tags.values()]
        out[name] = median_or_never(xs) + (len(xs),)
    return out


def g3_arm(firsts):
    """Seeds whose first lost multi-GPU task is one fewer than RARE_STATIC empty nodes can hold."""
    k = sum(1 for r in firsts.values() if r is not None and r['n_static'] < RARE_STATIC)
    return {'rare_first': k, 'n': sum(1 for r in firsts.values() if r is not None)}


def first_common_losses(batch, label, runs_root=os.path.join(ROOT, 'runs')):
    """{seed: first lost multi-GPU row of a task >= RARE_STATIC empty nodes can hold, + 'class'}, or None."""
    out = {}
    for seed, tag in sorted(runs(batch, label, runs_root).items()):
        r = next((r for r in lost(batch, tag, runs_root) if r['n_static'] >= RARE_STATIC), None)
        out[seed] = None if r is None else dict(r, **{'class': classify(r)})
    return out


def rare_first_classes(firsts):
    """Classes of the first losses that are rare (G3-only) tasks, reported separately."""
    return sorted(r['class'] for r in firsts.values() if r is not None and r['n_static'] < RARE_STATIC)


def later(a, b):
    """True if arrived % a is strictly later than b; nan means never and is later than any number;
    never vs never is not later."""
    if math.isnan(a):
        return not math.isnan(b)
    return not math.isnan(b) and a > b


def per_seed_at(batch, label, col, k, runs_root=os.path.join(ROOT, 'runs')):
    """{seed: first arrived % with col <= k, nan if never}."""
    return {seed: first_at(free8(batch, tag, runs_root), col, k) for seed, tag in runs(batch, label, runs_root).items()}


def random_later(batch, runs_root=os.path.join(ROOT, 'runs')):
    """[REG] R15 spreading test, paired by seed: seeds where random reaches <= FEW_IDLE8 idle 8-GPU nodes
    strictly later than default (never counts as later; ties and never-vs-never do not)."""
    d = per_seed_at(batch, MIXED, 'gpuidle_nodes8', FEW_IDLE8, runs_root)
    r = per_seed_at(batch, RANDOM, 'gpuidle_nodes8', FEW_IDLE8, runs_root)
    common = sorted(set(d) & set(r))
    k = sum(later(r[s], d[s]) for s in common)
    return {'random_later': k, 'n': len(common),
            'label': 'spreading-specific' if k >= MAJORITY else 'device-blind in general'}


def g3_first(batch, label, runs_root=os.path.join(ROOT, 'runs')):
    """[REG] R15 size test: seeds where no G3 node is all-GPU-idle strictly before <= FEW_IDLE8 8-GPU nodes are
    (g3_zero_at < idle8_le_few_at; nan = never, so never-vs-number is not earlier, number-vs-never is)."""
    g = per_seed_at(batch, label, 'gpuidle8_g3', 0, runs_root)
    f = per_seed_at(batch, label, 'gpuidle_nodes8', FEW_IDLE8, runs_root)
    return {'g3_first': sum(later(f[s], g[s]) for s in g), 'n': len(g)}


def first_common(batch, label, runs_root=os.path.join(ROOT, 'runs')):
    """{seed: curve percent of the first lost multi-GPU task that >= RARE_STATIC empty nodes can hold}."""
    out = {}
    for seed, tag in sorted(runs(batch, label, runs_root).items()):
        r = next((r for r in lost(batch, tag, runs_root) if r['n_static'] >= RARE_STATIC), None)
        out[seed] = None if r is None else curve_row(r)
    return out


def summary(batch, label, runs_root=os.path.join(ROOT, 'runs')):
    """Descriptive, per seed: first loss (arrived %, GPUs, cores, class, s_* counts) and the arrived %
    at which at most FEW_IDLE8 and no 8-GPU nodes have every GPU idle."""
    fl = first_losses(batch, label, runs_root)
    out = {}
    for seed, tag in sorted(runs(batch, label, runs_root).items()):
        fr = free8(batch, tag, runs_root)
        r = fl[seed]
        out[seed] = {'first': None if r is None else {k: r[k] for k in (
            'arrived_pct', 'gpus', 'cpu', 'mem', 'class', 'n_static', 's_gpu', 's_gpu_cpu', 's_gpu_mem', 's_cpu_mem', 'a_gpu')},
            'idle8_le_few_at': first_at(fr, 'gpuidle_nodes8', FEW_IDLE8), 'idle8_zero_at': first_at(fr, 'gpuidle_nodes8', 0)}
    return out


def v1(firsts):
    """V1 from {seed: first-loss row or None}: 'device-side' if >= MAJORITY seeds have no suitable node with
    idle devices (classes device + both), 'resource-side' if >= MAJORITY are 'resources', else 'split'."""
    c = {k: sum(1 for r in firsts.values() if r is not None and r['class'] == k) for k in ('device', 'both', 'resources')}
    n = sum(c.values())
    label = ('device-side' if c['device'] + c['both'] >= MAJORITY else
             'resource-side' if c['resources'] >= MAJORITY else 'split')
    return c | {'n': n, 'label': label}


def short_resource(batch, runs_root=os.path.join(ROOT, 'runs')):
    """Exploratory (after [RESULT] R15, not registered): for the mixed default cell's resource-side first losses
    (G3-only first losses and first common losses), how many have no node with enough idle GPUs and enough free
    CPU (s_gpu_cpu == 0), and how many have no such node with enough free memory either (s_gpu_mem == 0)."""
    rare = [r for r in first_losses(batch, MIXED, runs_root).values()
            if r is not None and r['n_static'] < RARE_STATIC and r['class'] == 'resources']
    common = [r for r in first_common_losses(batch, MIXED, runs_root).values()
              if r is not None and r['class'] == 'resources']
    out = {}
    for name, rows in (('rare', rare), ('common', common)):
        out[name] = {'n': len(rows), 'cpu_short_all': sum(r['s_gpu_cpu'] == 0 for r in rows),
                     'mem_short_all': sum(r['s_gpu_mem'] == 0 for r in rows)}
    return out


def v2_label(cons):
    """'harness' (stop) if the allocator could place a lost task, disagrees with the mirror, the mirror's own
    filter passes somewhere, or a first loss misses its curve percent; else 'infeasible-task' if some task
    fits no empty node; else 'consistent'."""
    if cons['a_fit_pos'] or cons['a_disagree_pos'] or cons['n_fit_pos'] or cons['onset_mismatch']:
        return 'harness'
    return 'infeasible-task' if cons['n_static_zero'] else 'consistent'


def identity_label(ident):
    """'identical' only if all N_JOBS runs are compared and identical; anything else stops the reading."""
    ok = ident['identical'] == N_JOBS and not ident['differs'] and not ident['skipped']
    return 'identical' if ok else 'incomplete or differs'


def median_range(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None
    s = sorted(xs)
    return ((s[(len(s) - 1) // 2] + s[len(s) // 2]) / 2, s[0], s[-1], len(s))


def verdict(batch, runs_root=os.path.join(ROOT, 'runs')):
    rec = build_record(batch, runs_root)
    ident = compare_two(batch, R6A, runs_a=runs_root, runs_b=runs_root)
    ident = {'identical': ident['identical'], 'differs': len(ident['differs']), 'skipped': len(ident['skipped'])}
    cons = consistency(batch, runs_root)
    firsts = first_losses(batch, MIXED, runs_root)
    common = first_common(batch, MIXED, runs_root)
    return {'build_ok': all(rec.get(k) == v for k, v in EXPECT.items()) and rec.get('clean_tree') == 'true',
            'jobs_ok': jobs_match(batch, runs_root=runs_root),
            'identity': ident | {'label': identity_label(ident)},
            'V2': cons | {'label': v2_label(cons)},
            'V1': v1(firsts),
            'V1 common': v1(first_common_losses(batch, MIXED, runs_root)),
            'G3 arm': g3_arm(firsts) | {'rare_first_classes': rare_first_classes(firsts)},
            'first common loss (mixed default)': common,
            'first common loss median,min,max,n': median_range(common.values()),
            'random later': random_later(batch, runs_root),
            'G3 first': {lab: g3_first(batch, lab, runs_root) for lab in (MIXED, RANDOM)},
            'spread': {lab: spread(batch, lab, runs_root) for lab in CELLS},
            'V1 reserved (reported; device + both by construction for 8-GPU losses)': v1(first_losses(batch, RESERVED, runs_root)),
            'V1 devcount (reported)': v1(first_losses(batch, DEVCOUNT, runs_root)),
            'V1 random (reported)': v1(first_losses(batch, RANDOM, runs_root))}


if __name__ == '__main__':
    b = sys.argv[1]
    print(json.dumps(verdict(b), indent=1, default=str))
    for lab in CELLS:
        print(lab)
        for seed, v in summary(b, lab).items():
            print(' ', seed, json.dumps(v, default=str))
