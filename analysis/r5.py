"""R5: the real kube-scheduler replay. Real runs pair with R1's
simulator runs by seed (same PCG task stream); the pairing is checked by equal task count and arrived
demand per seed.
    python3 -m analysis.r5 R5-2026-12-05"""
import csv
import os
import sys

from analysis.load import final_checks, read_jobs
from analysis.paired import ROOT, fmt, runs_by_seed, summarize
from analysis.r1 import mx, rs

R1 = 'R1-2026-12-05'
MIN_N = 8
NODES, CAP = {'mixed': '1213', 'resv': '1213'}, '6212000'  # full cluster, 6,212 GPUs
SIM = {'mixed_default': mx('shared', 'default'), 'mixed_blend2': mx('shared', 'blend', 2),
       'mixed_blendall2': mx('shared', 'blendall', 2), 'resv_default': rs('shared', 'default'),
       'resv_blend2': rs('shared', 'blend', 2)}


def real_rows(batch, label, runs_root=os.path.join(ROOT, 'runs')):
    """{seed: row dict} for the valid real runs of `label`."""
    bd = os.path.join(runs_root, batch)
    hdr = open(os.path.join(bd, 'header_real.txt')).read().strip().split(',')
    ok = final_checks(bd)
    out = {}
    for tag, lab, _ in read_jobs(bd):
        if lab != label or ok.get(tag, {}).get('valid') != '1':
            continue
        row = next(csv.reader(open(os.path.join(bd, 'runs', tag + '.csv'))))[1:]
        d = dict(zip(hdr, row))
        s = int(d['seed'])
        if d['nodes'] != NODES[label.split('_')[0]] or d['cap_milli'] != CAP:
            raise ValueError(f'{tag}: nodes {d["nodes"]} cap {d["cap_milli"]}: not the full cluster')
        if s in out:
            raise ValueError(f'{label}: seed {s} twice')
        out[s] = d
    return out


def sim_rows(label, cols, r1=R1, runs_root=os.path.join(ROOT, 'runs')):
    out = {}
    for c in cols:
        for s, (v, _) in runs_by_seed(r1, SIM[label], c, runs_root=runs_root, cast=str).items():
            out.setdefault(s, {})[c] = v
    return out


def check_pairing(real, sim):
    """Same workload per seed: task count and arrived demand must be equal."""
    for s, d in real.items():
        if s not in sim:
            raise ValueError(f'seed {s}: no simulator run')
        for c in ('tasks', 'arrived_milli'):
            if d[c] != sim[s][c]:
                raise ValueError(f'seed {s}: {c} real {d[c]} != sim {sim[s][c]}: workloads differ')


def real_contrast(batch, a, b, col='unalloc_pct', r1=R1, **kw):
    ra, rb = real_rows(batch, a, **kw), real_rows(batch, b, **kw)
    for lab, rr in ((a, ra), (b, rb)):  # both arms replay R1's task sequence for their seed
        check_pairing(rr, sim_rows(lab, ['tasks', 'arrived_milli'], r1, **kw))
    seeds = sorted(set(ra) & set(rb))
    r = summarize([float(ra[s][col]) - float(rb[s][col]) for s in seeds])
    r.update(seeds=seeds, dropped=sorted(set(ra) ^ set(rb)))
    return r


def real_vs_sim(batch, label, col='unalloc_pct', r1=R1, **kw):
    real = real_rows(batch, label, **kw)
    sim = sim_rows(label, ['tasks', 'arrived_milli', col], r1, **kw)
    check_pairing(real, sim)
    seeds = sorted(real)
    r = summarize([float(real[s][col]) - float(sim[s][col]) for s in seeds])
    simall = [float(v[col]) for v in sim.values()]
    r.update(seeds=seeds, real=[float(real[s][col]) for s in seeds], sim_min=min(simall), sim_max=max(simall),
             real_mean=sum(float(real[s][col]) for s in seeds) / max(len(seeds), 1))
    return r


def d6_rule(r):
    """D6, range rule: supports if >= 3 real runs and every run inside [sim min - 0.1, sim max + 0.1];
    refutes if the real mean is outside [sim min, sim max] by > 0.3; otherwise partial."""
    if len(r['real']) < 3:
        return 'insufficient n'
    lo, hi = r['sim_min'], r['sim_max']
    if all(lo - 0.1 <= x <= hi + 0.1 for x in r['real']):
        return 'supports'
    if r['real_mean'] < lo - 0.3 or r['real_mean'] > hi + 0.3:
        return 'refutes'
    return 'partial'


def d6_paired(r, margin=0.3):
    """D6 rule: paired real - sim per configuration. 'equivalent' if the 95 % CI
    of the mean paired difference lies inside [-margin, +margin]; 'differs' if resolved (CI excludes 0 and
    |mean| >= margin); otherwise 'not resolved'. n < 3 -> 'insufficient n'."""
    if r['n'] < 3:
        return 'insufficient n'
    if -margin <= r['lo'] and r['hi'] <= margin:
        return 'equivalent'
    if r['resolved']:
        return 'differs'
    return 'not resolved'


def verdict(j1):
    """Judged J1 = real mixed blend2 - real default: 'backfire reproduced' if resolved > 0, 'not reproduced'
    if resolved <= 0 or not resolved, 'insufficient n' if n < MIN_N."""
    if j1['n'] < MIN_N:
        return 'insufficient n'
    return 'backfire reproduced' if j1['resolved'] and j1['mean'] > 0 else 'not reproduced'


def report(batch, **kw):
    j1 = real_contrast(batch, 'mixed_blend2', 'mixed_default', **kw)
    rows = {'J1 real mixed blend2-default': j1,
            'rep real mixed blend2-default idle_gpus': real_contrast(batch, 'mixed_blend2', 'mixed_default', 'idle_gpus', **kw)}
    d6 = {lab: real_vs_sim(batch, lab, **kw) for lab in SIM}
    return j1, rows, d6


if __name__ == '__main__':
    j1, rows, d6 = report(sys.argv[1])
    for k, r in rows.items():
        print(f'{k:45s} {fmt(r)}')
    for lab, r in d6.items():
        print(f'D6 {lab:16s} real-sim {fmt(r)}  real {[round(x, 2) for x in r["real"]]}  sim [{r["sim_min"]:.2f}, {r["sim_max"]:.2f}]  -> range rule: {d6_rule(r)}; paired rule: {d6_paired(r)}')
    print('verdict J1:', verdict(j1))
