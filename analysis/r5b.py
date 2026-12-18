"""R5b + R6: real kube-scheduler vs the simulator
(BalancedAllocation in the v1.37.3 formula). Real runs pair with simulated runs by seed (same task stream; checked by task count and
arrived demand).
    python3 -m analysis.r5b"""
import os

from analysis.load import final_checks, read_jobs
from analysis.paired import ROOT, fmt, runs_by_seed, summarize
from analysis.r5 import SIM as R5SIM, check_pairing, d6_paired, real_rows, real_vs_sim

R5, R5B, R6A, R6P = 'R5-2026-12-05', 'R5b-2026-12-05', 'R6a-2026-12-05', 'R6p-2026-12-05'
MIN_N = 8
POL = ('default', 'blend2', 'blendall2')
P100 = {'default': 'E4mixed_shared_default_ff_w1_p100', 'blend2': 'E4mixed_shared_blend_ff_w2_p100',
        'blendall2': 'E4mixed_shared_blendall_ff_w2_p100'}
RUNS = os.path.join(ROOT, 'runs')


def gap(real_batch, real_label, sim_batch, sim_label, col='unalloc_pct', runs_root=RUNS):
    """Paired real - sim over the real run's seeds; every real seed needs a simulated run of the same workload."""
    real = real_rows(real_batch, real_label, runs_root=runs_root)
    sim = {}
    for c in ('tasks', 'arrived_milli', col):
        for s, (v, _) in runs_by_seed(sim_batch, sim_label, c, runs_root=runs_root, cast=str).items():
            sim.setdefault(s, {})[c] = v
    check_pairing(real, sim)
    seeds = sorted(real)
    r = summarize([float(real[s][col]) - float(sim[s][col]) for s in seeds])
    r.update(seeds=seeds)
    return r


def _rows(batch, runs_root=RUNS):
    bd = os.path.join(runs_root, batch)
    hdr = open(os.path.join(bd, 'header_real.txt')).read().strip().split(',')
    ok = final_checks(bd)
    for tag, lab, _ in read_jobs(bd):
        if ok.get(tag, {}).get('valid') == '1':
            yield tag, lab, dict(zip(hdr, open(os.path.join(bd, 'runs', tag + '.csv')).read().strip().split(',')[1:]))


def diagnostics(batch=R5B, runs_root=RUNS):
    """Per label: runs, pods checked, choice mismatches, batching hints used; and cache misses (blend runs)."""
    per, cache_bad = {}, []
    for tag, lab, d in _rows(batch, runs_root):
        p = per.setdefault(lab, {'runs': 0, 'checked': 0, 'mismatch': 0, 'hint_used': 0, 'runs_with_mismatch': 0,
                                 'runs_uncovered': 0})
        p['runs'] += 1
        p['checked'] += int(d['score_checked'])
        p['mismatch'] += int(d['score_mismatch'])
        p['runs_with_mismatch'] += int(d['score_mismatch']) > 0
        # every bound pod must have been checked (a stuck counter must not read 'exact')
        p['runs_uncovered'] += not (int(d['placed']) > 0 and int(d['score_checked']) == int(d['placed']))
        p['hint_used'] += max(0, int(d['batch_hint_used']))
        if 'blend' in lab and not (d['cache_pools'] == d['slice_pools'] == d['nodes'] and d['cache_devices'] == d['slice_devices']):
            cache_bad.append(tag)
    return per, cache_bad


def choice_verdict(per, cache_bad):
    """Judged: 'exact' if no p100 run has a choice mismatch, every p100 label has 8 runs, every bound pod of
    those runs was checked (score_checked == placed > 0) and the cache is complete."""
    if cache_bad:
        return 'cache incomplete'
    p100 = [per.get(f'mixed_{p}_p100', {'runs': 0}) for p in POL]
    if any(x['runs'] < MIN_N for x in p100):
        return 'insufficient n'
    if any(x.get('runs_uncovered', 0) for x in p100):
        return 'check incomplete'
    return 'exact' if sum(x['mismatch'] for x in p100) == 0 else 'inexact'


def d6(real=R5, sim=R6A, runs_root=RUNS):
    """Judged (D6): R5's five configurations, real - sim (v1.37.3 BalancedAllocation), paired by seed."""
    return {lab: real_vs_sim(real, lab, r1=sim, runs_root=runs_root) for lab in R5SIM}


def d6_verdict(rs):
    v = [d6_paired(r) for r in rs.values()]
    if any(r['n'] < MIN_N for r in rs.values()):
        return 'insufficient n'
    if 'differs' in v:
        return 'refutes'
    return 'supports' if all(x == 'equivalent' for x in v) else 'not resolved'


def reported(real=R5B, r6a=R6A, r6p=R6P, runs_root=RUNS):
    from analysis.r1 import mx
    p0 = {'default': mx('shared', 'default'), 'blend2': mx('shared', 'blend', 2), 'blendall2': mx('shared', 'blendall', 2)}
    out = {}
    for p in POL:
        out[f'real-sim {p} p0 (R5b vs R6a)'] = gap(real, f'mixed_{p}', r6a, p0[p], runs_root=runs_root)
        out[f'real-sim {p} p100 (R5b vs R6p)'] = gap(real, f'mixed_{p}_p100', r6p, P100[p], runs_root=runs_root)
    for suf in ('', '_p100'):
        a, b = real_rows(real, f'mixed_blend2{suf}', runs_root=runs_root), real_rows(real, f'mixed_default{suf}', runs_root=runs_root)
        out[f'real blend2-default{suf or " p0"} (R5b)'] = summarize([float(a[s]['unalloc_pct']) - float(b[s]['unalloc_pct']) for s in sorted(set(a) & set(b))])
    return out


if __name__ == '__main__':
    per, bad = diagnostics()
    for lab, p in sorted(per.items()):
        print(f'{lab:22s} {p}')
    print('cache incomplete:', bad, '-> choice verdict:', choice_verdict(per, bad))
    rs = d6()
    for lab, r in rs.items():
        print(f'D6 {lab:16s} real-sim {fmt(r)} -> {d6_paired(r)}')
    print('D6 verdict:', d6_verdict(rs))
    for k, r in reported().items():
        print(f'{k:36s} {fmt(r)}' + (f' -> {d6_paired(r)}' if k.startswith('real-sim') else ''))
