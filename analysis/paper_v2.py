"""Every number the paper quotes, computed from the batches in runs/.
    python3 -m analysis.paper_v2      -> prints NAME = value lines (paper/numbers.txt)
"""
from statistics import fmean

from analysis import kt3, r1
from analysis.curves import lost_at, onset
from analysis.load import final_checks, read_jobs
from analysis.paired import paired, runs_by_seed
from analysis.curves import onsets_by_seed
from statistics import median
from analysis.r1 import RUNS, mx, rs
import csv
import os

# Batch sets. 'legacy-bal' = R1/KT3/R2 (BalancedAllocation in a legacy formula, superseded);
# 'r6' = the same job lists rerun with the v1.37.3 BalancedAllocation formula (R6a/R6k/R6c). Select with DRA_PAPER_SET.
SETS = {'legacy-bal': ('R1-2026-12-05', 'KT3-2026-12-05', 'R2-2026-12-05'),
        'r6': ('R6a-2026-12-05', 'R6k-2026-12-05', 'R6c-2026-12-05')}
R1, KT3, R2 = SETS[os.environ.get('DRA_PAPER_SET', 'r6')]

# Weng et al.'s simulator (github.com/hkust-adsl/kubernetes-scheduler-simulator, commit 8f3d641),
# experiments/analysis/expected_results/analysis_allo_discrete.csv (sha256 e00aff59...6ea1): workload
# openb_pod_list_default, 100 - column '100' (allocated % of 6,212 GPUs when arrived demand = capacity),
# mean of their 10 seeds (42-51). Cited, not our data.
WENG_UNALLOC_DEFAULT = {'random': 13.70, 'fgd': 4.77}


def validation(batch=R1):
    """Totals over valid runs: allocator feasibility checks, disagreements, prediction mismatches."""
    bd = os.path.join(RUNS, batch)
    hdr = {k: open(os.path.join(bd, f'header_{k}.txt')).read().strip().split(',') for k in ('inflate', 'churn')}
    ok = final_checks(bd)
    tot = {'runs': 0, 'val_checks': 0, 'val_disagree': 0, 'pred_mismatch': 0, 'placements': 0}
    for tag, labels, flags in read_jobs(bd):
        if ok[tag]['valid'] != '1':
            continue
        h = hdr['churn' if '-mode churn' in flags else 'inflate']
        row = dict(zip(h, next(csv.reader(open(os.path.join(bd, 'runs', tag + '.csv'))))[1:]))
        tot['runs'] += 1
        for k in ('val_checks', 'val_disagree', 'pred_mismatch'):
            tot[k] += int(row[k])
        tot['placements'] += int(row['placed'])
    return tot


def level(batch, label, col='unalloc_pct'):
    v = runs_by_seed(batch, label, col)
    return fmean(x for x, _ in v.values())


def numbers():
    c, k = r1.contrasts(R1), kt3.contrasts(KT3)
    n = {}
    for key, r in list(c.items()) + [('KT3 ' + a, b) for a, b in k.items()]:
        n[key] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])
    for scen in ('shared', 'mig'):
        for pol, lab in (('default', mx(scen, 'default')), ('devcount', mx(scen, 'devcount')), ('fgd', mx(scen, 'fgd')),
                         ('blend2', mx(scen, 'blend', 2)), ('blendall2', mx(scen, 'blendall', 2)),
                         ('resv_default', rs(scen, 'default')), ('resv_devcount', rs(scen, 'devcount')),
                         ('resv_fgd', rs(scen, 'fgd')), ('resv_blend2', rs(scen, 'blend', 2))):
            n[f'level {scen} {pol}'] = round(level(R1, lab), 2)
    n['level mig default pref'] = round(level(R1, 'E1_mig_default_default_pref_p0'), 2)
    n['idle shared default'] = round(level(R1, mx('shared', 'default'), 'idle_gpus'), 1)
    n['idle shared blend2'] = round(level(R1, mx('shared', 'blend', 2), 'idle_gpus'), 1)
    n['idle shared devcount'] = round(level(R1, mx('shared', 'devcount'), 'idle_gpus'), 1)
    for s in ('shared', 'mig', 'whole'):
        for pol in ('default', 'devcount'):
            m, lo, hi, nn = onset(R1, f'R1_E1_{s}_default_{pol}_ff_p0_s*')
            n[f'onset {s} {pol}'] = (round(m, 1), lo, hi, nn)
    for pol in ('default', 'devcount', 'blendall', 'blend'):
        w = 2 if pol.startswith('blend') else 1
        key = mx('shared', pol, w)
        la = lost_at(R1, f'R1_{key}_s*', 100)
        n[f'lost multi at 100 {pol}'] = round(la['lost_multi_pct'], 2)
        n[f'lost small at 100 {pol}'] = round(la['lost_single_pct'] + la['lost_share_pct'], 2)
        n[f'onset mixed shared {pol}'] = round(onset(R1, f'R1_{key}_s*')[0], 1)
    for rho in ('0.9', '0.75'):
        for pol in ('default', 'devcount', 'blend2'):
            n[f'churn resv {pol} r{rho}'] = round(level(R1, f'resv_shared_{pol}_r{rho}', 'failed_work_pct'), 2)
        for pol in ('blend2', 'blendall2'):
            n[f'churn mixed {pol} r{rho}'] = round(level(R1, f'mixed_shared_{pol}_r{rho}', 'failed_work_pct'), 2)
    # Exploratory (not among the contrasts fixed before R1 ran)
    def pc(a, b, col='unalloc_pct'):
        r = paired(R1, a, b, col)
        return (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])
    for s in ('shared', 'mig'):
        A, M = f'E4allnodes_{s}_', f'E4mixed_{s}_'
        n[f'X allnodes {s} blend2-default'] = pc(A + 'blend_ff_w2', A + 'default_ff_w1')
        n[f'X allnodes {s} blendall2-devcount'] = pc(A + 'blendall_ff_w2', A + 'devcount_ff_w1')
        n[f'X allnodes {s} default-devcount'] = pc(A + 'default_ff_w1', A + 'devcount_ff_w1')
        n[f'X allnodes {s} idle blend2-default'] = pc(A + 'blend_ff_w2', A + 'default_ff_w1', 'idle_gpus')
    for m in ('shared', 'mig', 'whole'):
        n[f'X E1 {m} default-devcount'] = pc(f'E1_{m}_default_default_ff_p0', f'E1_{m}_default_devcount_ff_p0')
    for a in ('cpupack_ff_w1', 'fitmost_ff_w3', 'fitmost_ff_w10'):
        n[f'X mixed shared {a}-default'] = pc('E4mixed_shared_' + a, 'E4mixed_shared_default_ff_w1')
    n['X mixed shared blend2-default idle_node_cpu_free'] = pc(mx('shared', 'blend', 2), mx('shared', 'default'), 'idlegpu_node_cpu_free_pct')
    n['X mixed shared blend2-default idle_node_mem_free'] = pc(mx('shared', 'blend', 2), mx('shared', 'default'), 'idlegpu_node_mem_free_pct')
    n['X mixed shared blend2-default starved'] = pc(mx('shared', 'blend', 2), mx('shared', 'default'), 'idle_gpus_starved')
    o = onsets_by_seed(R1, 'E1_shared_default_default_ff_p0')
    n['X onset shared default median'] = median(o.values())
    for rho in ('0.9', '0.75'):
        v = runs_by_seed(R1, f'resv_shared_default_r{rho}', 'rej_time_8gpu_pct')
        n[f'X churn resv default r{rho} rej_8gpu min,max'] = (min(x for x, _ in v.values()), max(x for x, _ in v.values()))
    # R2 (churn on clusters with pods without claims), r2.contrasts
    from analysis import r2 as _r2
    from analysis.paired import paired_x
    c2 = _r2.contrasts(R2, r1=R1)
    for k, r in c2.items():
        n['R2 ' + k] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])
    n['R2 verdict'] = _r2.verdict(c2)
    n['R2 stranding_persists'] = _r2.stranding_persists(c2)
    for rho in ('0.9', '0.75'):
        r = paired_x(R1, f'mixed_shared_blend2_r{rho}', R2, f'mixed_shared_devcount_r{rho}', 'failed_work_pct')
        n[f'X R2 mixed shared r{rho} blend2-devcount'] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])
        r = paired(R1, f'mixed_shared_blend2_r{rho}', f'mixed_shared_blendall2_r{rho}', column='failed_work_pct')
        n[f'X churn mixed shared r{rho} blend2-blendall2'] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])
        n[f'R2 level mixed shared default r{rho}'] = round(level(R2, f'mixed_shared_default_r{rho}', 'failed_work_pct'), 2)
    # Exploratory: 8-GPU rejection under churn, load scope
    # of the backfire, per-seed onsets, trace counts.
    for b_, lab in ((R1, 'mixed_shared_blend2_r0.9'), (R1, 'mixed_shared_blend2_r0.75'), (R2, 'mixed_shared_default_r0.9'),
                    (R2, 'mixed_shared_default_r0.75'), (R2, 'mixed_mig_blend2_ff_r0.9'), (R2, 'allnodes_shared_blend2_r0.9'),
                    (R2, 'allnodes_shared_default_r0.9')):
        v = [x for x, _ in runs_by_seed(b_, lab, 'rej_time_8gpu_pct').values()]
        n[f'X rej_8gpu {lab} mean,min,max'] = (round(fmean(v), 1), round(min(v), 1), round(max(v), 1))
    from analysis.loadscope import scope
    for scen in ('shared', 'mig'):
        sc = scope(R1, mx(scen, 'blend', 2), mx(scen, 'default'))
        n[f'X scope mixed {scen} blend2-default crossover by seed'] = [sc['crossover'][x] for x in sorted(sc['crossover'])]
        for x in (50, 85, 90, 95):
            r = sc['at'][x]
            n[f'X scope mixed {scen} blend2-default at {x}'] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])
    n['X onset shared default by seed'] = [o[s] for s in sorted(o)]
    # Real kube-scheduler (R5, R5b) against the simulator (r5b)
    from analysis import r5, r5b
    j1 = r5.real_contrast(r5b.R5, 'mixed_blend2', 'mixed_default', r1=R1)
    n['real R5 blend2-default'] = (round(j1['mean'], 2), round(j1['lo'], 2), round(j1['hi'], 2), j1['n'])
    d6r = r5b.d6(sim=R1)
    for lab, r in d6r.items():
        n[f'D6 real-sim {lab}'] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'], r5.d6_paired(r))
    n['D6 verdict'] = r5b.d6_verdict(d6r)
    per, bad = r5b.diagnostics()
    n['choice verdict'] = r5b.choice_verdict(per, bad)
    n['choice p100 checked,mismatch'] = (sum(per[f'mixed_{p}_p100']['checked'] for p in r5b.POL), sum(per[f'mixed_{p}_p100']['mismatch'] for p in r5b.POL))
    n['choice p0 checked,mismatch'] = (sum(per[f'mixed_{p}']['checked'] for p in r5b.POL), sum(per[f'mixed_{p}']['mismatch'] for p in r5b.POL))
    n['batch hints used'] = sum(p['hint_used'] for p in per.values())
    for k, r in r5b.reported(r6a=R1).items():
        n['R5b ' + k] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])
    # First multi-GPU loss, loss by class for all device
    # models, lex vs blend(10), validated cells, 4-GPU churn rejection, idle == starved, free-CPU levels.
    from analysis.curves import onset_multi
    for s_ in ('shared', 'mig', 'whole'):
        for pol in ('default', 'devcount'):
            m, lo, hi, nn = onset_multi(R1, f'R1_E1_{s_}_default_{pol}_ff_p0_s*')
            n[f'onset_multi {s_} {pol}'] = (round(m, 1), lo, hi, nn)
            la = lost_at(R1, f'R1_E1_{s_}_default_{pol}_ff_p0_s*', 100)
            n[f'lost multi,small at 100 E1 {s_} {pol}'] = (round(la['lost_multi_pct'], 2), round(la['lost_single_pct'] + la['lost_share_pct'], 2))
    for pol in ('blendall', 'blend'):
        m, lo, hi, nn = onset(R1, f'R1_{mx("shared", pol, 2)}_s*')
        n[f'onset mixed shared {pol} min,max'] = (lo, hi)
        n[f'onset_multi mixed shared {pol}'] = tuple(round(x, 1) for x in onset_multi(R1, f'R1_{mx("shared", pol, 2)}_s*'))
    lx, w10 = runs_by_seed(KT3, 'lex'), runs_by_seed(R1, mx('shared', 'blend', 10))
    n['X lex - blend10 per seed max abs'] = max(abs(lx[k][0] - w10[k][0]) for k in lx)
    bd = os.path.join(RUNS, R1)
    ok = final_checks(bd)
    vc = set()
    for tag, lab, flags in read_jobs(bd):
        if ok[tag]['valid'] == '1' and '-validate' in flags:
            vc.add(lab)
    n['validated cells'] = len(vc)
    n['cells'] = len({lab for _, lab, _ in read_jobs(bd)})
    for b2, lab in ((R2, 'mixed_shared_default_r0.9'), (R1, 'mixed_shared_blend2_r0.9'), (R2, 'mixed_shared_default_r0.75'), (R1, 'mixed_shared_blend2_r0.75')):
        for col in ('rej_time_4gpu_pct', 'rej_time_2gpu_pct', 'rej_time_1gpu_pct', 'rej_time_frac_pct'):
            v = [x for x, _ in runs_by_seed(b2, lab, col).values()]
            n[f'X {col} {lab} max'] = max(v)
    for pol in ('default', 'blend2'):
        key = mx('shared', 'default') if pol == 'default' else mx('shared', 'blend', 2)
        ig, st = runs_by_seed(R1, key, 'idle_gpus'), runs_by_seed(R1, key, 'idle_gpus_starved')
        n[f'idle == starved all seeds {pol}'] = all(ig[k][0] == st[k][0] for k in ig)
        n[f'level idlegpu_node_cpu_free_pct {pol}'] = round(level(R1, key, 'idlegpu_node_cpu_free_pct'), 2)
        n[f'level idlegpu_node_mem_free_pct {pol}'] = round(level(R1, key, 'idlegpu_node_mem_free_pct'), 2)
    # R7 (memory scaling of CPU-only pods), r7.contrasts
    from analysis import r7
    c7 = r7.contrasts('R7-2026-12-05')
    for k, r in c7.items():
        n['R7 ' + k] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])
    n['R7 verdict'] = r7.verdict(c7)
    n['R7 replication differs'] = r7.replicates('R7-2026-12-05', KT3)
    # R8 (churn at rho 0.9-2.0), r8.contrasts and r8.reported
    from analysis import r8
    c8 = r8.contrasts('R8-2026-12-05')
    for k, r in c8.items():
        n['R8 ' + k] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])
    n['R8 verdict'] = r8.verdict(c8)
    n['R8 replication differs'] = r8.replicates('R8-2026-12-05')
    rp = r8.reported('R8-2026-12-05')
    for rho in r8.RHOS:
        u = [rp[(rho, p_)]['util_avg_pct'] for p_ in ('default', 'devcount', 'blend2', 'blendall2')]
        n[f'R8 util r{rho} min,max over policies'] = (min(u), max(u))
        n[f'R8 rej8 r{rho} default,devcount,blend2,blendall2'] = tuple(rp[(rho, p_)]['rej_time_8gpu_pct'] for p_ in ('default', 'devcount', 'blend2', 'blendall2'))
    # R9 (robustness): r9.b1-b4 on R6a/R6c/R8/R5, r9.contrasts on R9
    from analysis import r9

    def put(d):
        for k, r in d.items():
            n['R9 ' + k] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n']) if isinstance(r, dict) else r
    c91, c92, c93 = r9.b1(), r9.b2(), r9.b3()
    put(c91); put(c92); put(c93); put(r9.b2_reported()); put(r9.b4())
    n['R9 B1 verdict'], n['R9 B2 verdict'], n['R9 B3 verdict'] = r9.b1_verdict(c91), r9.b2_verdict(c92), r9.b3_verdict(c93)
    c9 = r9.contrasts('R9-2026-12-06')
    put(c9); put(r9.levels('R9-2026-12-06'))
    n['R9 verdict'] = r9.verdict(c9)
    n['R9 replication differs'] = r9.replicates('R9-2026-12-06')
    # R10 (dose-response in the CPU-only share), r10
    from analysis import r10
    B10 = 'R10-2026-12-07'

    def put10(d):
        for k, r in d.items():
            n['R10 ' + k] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n']) if isinstance(r, dict) else r
    n['R10 replication differs'], n['R10 gpu tasks differ'] = r10.replicates(B10), r10.gpu_tasks_match()
    c10, a10, s10 = r10.contrasts(B10), r10.adjacent(B10), r10.span(B10)
    put10(c10); put10(a10); put10(r10.reported(B10))
    put10({'span highest-lowest share': s10})
    for d, sh, r in r10.dose(B10):
        n[f'R10 dose {d} ({sh} % CPU-only) blend2-default'] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])
    for d in ('cpu050', 'cpu100', 'default', 'cpu200', 'cpu250'):
        n[f'R10 cpu-only {d} count,total cores,cores per task'] = r10.cpu_only(d)
    n['R10 verdict'] = r10.verdict(c10, a10, s10)
    from analysis import robust
    n.update(robust.numbers(R1))
    # Our FGD and random placement against Weng et al.'s result file (exploratory)
    base = robust.baselines(R1)
    for p, v in WENG_UNALLOC_DEFAULT.items():
        n[f'weng {p} default (cited)'] = v
        n[f'weng ours-theirs {p}'] = round(base[p] - v, 2)
    # R11: churn under other duration caps
    from analysis import r11
    B11 = 'R11-2026-12-07'
    n['R11 replication differs'] = r11.replicates(B11)
    c11, rng11 = r11.contrasts(B11), r11.rej8_range(B11)
    for k, r in c11.items():
        n['R11 ' + k] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])
    for (cap, rho), v in rng11.items():
        n[f'R11 default rej8 min,max c{cap} r{rho}'] = v
    for (cap, rho), v in r11.rej8_range(B11, 'blend2').items():
        n[f'R11 blend2 rej8 min,max c{cap} r{rho}'] = v
    for k, v in r11.reported(B11).items():
        n['R11 level ' + ' '.join(k)] = v
    for cap in ('0.95', '0.99', '0.999', 'none'):
        for rho in (0.75, 0.9):
            n[f'R11 horizon c{cap} r{rho}'] = r11.horizon(cap, rho)
    n['R11 verdict'] = r11.verdict(c11, rng11)
    # R12: where CPU-only pods land; packing tie-break
    from analysis import r12
    from analysis.paired import paired as _pd
    B12 = 'R12-2026-12-07'
    n['R12 replication differs'] = r12.replicates(B12)
    c12 = r12.contrasts(B12)
    for k, r in c12.items():
        n['R12 ' + k] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])
    n['R12 verdict'] = r12.verdict(c12)
    for p_, row in r12.levels(B12).items():
        n['R12 level ' + p_] = row
    for p_, v in r12.onset_multi(B12).items():
        n['R12 onset_multi ' + p_] = v
    for col in ('cpupod_place_idlegpu_pct', 'cpupod_place_idlegpus_mean'):
        r = _pd(B12, 'blend2', 'default', col)
        n[f'R12 blend2-default {col}'] = (round(r['mean'], 2), round(r['lo'], 2), round(r['hi'], 2), r['n'])
    # R13: queueing replay
    from analysis import r13
    B13 = 'R13-2026-12-07'
    n['R13 replication differs'] = r13.replicates(B13)
    n['R13 invariant problems'] = r13.invariant(B13)
    for k, r in r13.contrasts(B13).items():
        n['R13 ' + k] = (round(r['mean'], 3), round(r['lo'], 3), round(r['hi'], 3), r['n'])
    for (rho, p_), row in r13.levels(B13).items():
        n[f'R13 level r{rho} {p_}'] = row
    n['R13 verdict'] = r13.verdict(B13)
    from analysis.paired import runs_by_seed as _rbs
    for rho in r13.RHOS:
        w = [x for x, _ in _rbs(B13, r13.lab('default', rho), 'horizon_h').values()]
        n[f'R13 window h r{rho} min,max'] = (min(w), max(w))
    from analysis.trace_stats import counts
    n['trace'] = counts()
    n['validation ' + R2] = validation(R2)
    n['validation ' + R1] = validation(R1)
    n['validation ' + KT3] = validation(KT3)
    return n


if __name__ == '__main__':
    for key, v in numbers().items():
        print(f'{key} = {v}')
