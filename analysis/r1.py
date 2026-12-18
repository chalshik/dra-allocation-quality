"""R1 (paired core grid) contrasts and decision rules, as fixed before the batch ran.

    python3 -m analysis.r1 R1-2026-12-05
Cells are addressed by job label (the run tag without its seed).
"""
import math
import os
import sys
from statistics import fmean

from analysis.curves import onsets_by_seed
from analysis.load import read_jobs
from analysis.paired import RESOLUTION, fmt, paired, runs_by_seed, summarize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = os.path.join(ROOT, 'runs')
MIN_N = 8  # a contrast with fewer paired seeds is not resolved
E1 = 'E1_{s}_default_{n}_{d}_p0'
MX, RS = 'E4mixed_{s}_{n}_{d}_w{w}', 'E4gpuonly_{s}_{n}_{d}_w{w}'


def mx(s, n, w=1, d='ff'):
    return MX.format(s=s, n=n, d='fgd' if n == 'fgd' else d, w=w)


def rs(s, n, w=1, d='ff'):
    return RS.format(s=s, n=n, d='fgd' if n == 'fgd' else d, w=w)


def e1(s, n, d='ff'):
    return E1.format(s=s, n=n, d='fgd' if n == 'fgd' else d)


def onset_paired(batch, a, b, runs_root=RUNS):
    """onset(a) - onset(b) over common seeds; a seed with no onset (nan) on either side is dropped and listed."""
    oa, ob = onsets_by_seed(batch, a, runs_root), onsets_by_seed(batch, b, runs_root)
    fa, fb = runs_by_seed(batch, a, runs_root=runs_root), runs_by_seed(batch, b, runs_root=runs_root)
    common = sorted(set(oa) & set(ob))
    for s in common:
        if fa[s][1] != fb[s][1]:
            raise ValueError(f'seed {s}: workload_fp differs between {a} and {b}')
    keep = [s for s in common if not (math.isnan(oa[s]) or math.isnan(ob[s]))]
    r = summarize([oa[s] - ob[s] for s in keep])
    r.update(seeds=keep, dropped=sorted((set(oa) ^ set(ob)) | (set(common) - set(keep))))
    return r


EMPTY = {'n': 0, 'mean': float('nan'), 'lo': float('nan'), 'hi': float('nan'), 'resolved': False, 'diffs': [], 'seeds': []}


def _safe(f, *a, **k):
    """A contrast with no common seed is reported as n = 0 instead of raising."""
    try:
        return f(*a, **k)
    except Exception as e:  # statistics.StatisticsError on an empty list
        if 'at least' in str(e) or 'empty' in str(e).lower() or isinstance(e, ZeroDivisionError):
            return dict(EMPTY, dropped=['all'])
        raise


def _derived(batch, a, b, cols, fn, runs_root=RUNS):
    """Paired difference a - b of a per-run quantity fn(*cols) (workload_fp checked by paired())."""
    va = [runs_by_seed(batch, a, c, runs_root=runs_root) for c in cols]
    vb = [runs_by_seed(batch, b, c, runs_root=runs_root) for c in cols]
    seeds = sorted(set(va[0]) & set(vb[0]))
    for s_ in seeds:
        if va[0][s_][1] != vb[0][s_][1]:
            raise ValueError(f'seed {s_}: workload_fp differs between {a} and {b}')
    r = summarize([fn(*(v[s_][0] for v in va)) - fn(*(v[s_][0] for v in vb)) for s_ in seeds])
    r.update(seeds=seeds, dropped=sorted(set(va[0]) ^ set(vb[0])))
    return r


def contrasts(batch, runs_root=RUNS):
    P = lambda a, b, col='unalloc_pct': _safe(paired, batch, a, b, col, runs_root=runs_root)
    c = {}
    # D1: device choice within a node (E1, default cluster)
    c['D1 shared default bf-ff'] = P(e1('shared', 'default', 'bf'), e1('shared', 'default'))
    c['D1 shared devcount bf-ff'] = P(e1('shared', 'devcount', 'bf'), e1('shared', 'devcount'))
    c['D1 mig default ff-pref'] = P(e1('mig', 'default'), e1('mig', 'default', 'pref'))
    c['D1 mig default pref-bf'] = P(e1('mig', 'default', 'pref'), e1('mig', 'default', 'bf'))
    c['D1 mig devcount ff-pref'] = P(e1('mig', 'devcount'), e1('mig', 'devcount', 'pref'))
    c['D1 mig devcount pref-bf'] = P(e1('mig', 'devcount', 'pref'), e1('mig', 'devcount', 'bf'))
    # D2: onset (points of arrived load) devcount - default, and churn lost GPU-time default - devcount
    for s in ('shared', 'mig', 'whole'):
        c[f'D2 onset {s} devcount-default'] = _safe(onset_paired, batch, e1(s, 'devcount'), e1(s, 'default'), runs_root)
    for rho in ('0.9', '0.75'):
        c[f'D2 churn resv r{rho} default-devcount'] = P(f'resv_shared_default_r{rho}', f'resv_shared_devcount_r{rho}', 'failed_work_pct')
    c['D2 churn mig r0.9 default-devcount'] = P('mixed_mig_default_ff_r0.9', 'mixed_mig_devcount_ff_r0.9', 'failed_work_pct')
    # D3: devcount - fgd
    for s in ('shared', 'mig', 'whole'):
        c[f'D3 E1 {s} devcount-fgd'] = P(e1(s, 'devcount'), e1(s, 'fgd'))
    for s in ('shared', 'mig'):
        c[f'D3 reserved {s} devcount-fgd'] = P(rs(s, 'devcount'), rs(s, 'fgd'))
        c[f'D3 mixed {s} devcount-fgd'] = P(mx(s, 'devcount'), mx(s, 'fgd'))
    # D4: blend - default on mixed, reserved, avoidance
    for s in ('shared', 'mig'):
        for w in (1, 2, 10):
            c[f'D4 mixed {s} blend w{w}-default'] = P(mx(s, 'blend', w), mx(s, 'default'))
        c[f'D4 reserved {s} blend w2-default'] = P(rs(s, 'blend', 2), rs(s, 'default'))  # reported
        c[f'D4 mixed {s} blendall w2-blend w2'] = P(mx(s, 'blendall', 2), mx(s, 'blend', 2))  # reported
        c[f'D4 resv-approx {s} blend w2-devcount'] = P(rs(s, 'blend', 2), rs(s, 'devcount'))  # judged: ~ devcount
        c[f'D4 avoid-approx {s} blendall w2-devcount'] = P(mx(s, 'blendall', 2), mx(s, 'devcount'))  # judged
    # D4 mechanism (per-node columns), mixed shared, blend w2 - default
    B2, D0 = mx('shared', 'blend', 2), mx('shared', 'default')
    for col in ('idle_gpus', 'idle_gpus_starved', 'idlegpu_node_cpu_free_pct', 'idlegpu_node_mem_free_pct',
                'gpunode_cpu_alloc_pct'):
        c[f'D4mech {col}'] = P(B2, D0, col)
    SC = ('idle_gpus_cpu_starved', 'idle_gpus_mem_starved', 'idle_gpus_starved')
    c['D4mech cpu_only'] = _safe(_derived, batch, B2, D0, SC, lambda cs, ms, any_: any_ - ms, runs_root)
    c['D4mech mem_only'] = _safe(_derived, batch, B2, D0, SC, lambda cs, ms, any_: any_ - cs, runs_root)
    c['D4mech both'] = _safe(_derived, batch, B2, D0, SC, lambda cs, ms, any_: cs + ms - any_, runs_root)
    # D5: model-constrained mix and multi-GPU share
    c['D5 gpuspec33 devcount-default'] = P('E2_shared_gpuspec33_devcount_ff_p0', 'E2_shared_gpuspec33_default_ff_p0')
    for m in (20, 30, 40, 50):
        c[f'D5 multigpu{m} default-devcount'] = P(f'E2_shared_multigpu{m}_default_ff_p0', f'E2_shared_multigpu{m}_devcount_ff_p0')
    for r in c.values():  # fixed in advance: n < 8 counts as not resolved
        if r['n'] < MIN_N:
            r['resolved'] = False
    return c


def res_pos(r):
    return r['resolved'] and r['mean'] > 0


def res_neg(r):
    return r['resolved'] and r['mean'] < 0


def enough(*rs):
    return all(r['n'] >= MIN_N for r in rs)


def verdicts(c):
    v = {}
    need = {  # verdict -> contrast-name prefixes it reads; any with n < MIN_N -> 'insufficient n'
        'D1': ('D1 shared default', 'D1 mig default'), 'D2 onset': ('D2 onset',), 'D2 churn': ('D2 churn',),
        'D3': ('D3',), 'D4 mixed': ('D4 mixed',), 'D4 reserved': ('D4 resv-approx',), 'D4 avoid': ('D4 avoid-approx',),
        'D4 mechanism': ('D4mech',),
        'D5 gpuspec33': ('D5 gpuspec33',)}
    v['D1'] = ('supports' if (not c['D1 shared default bf-ff']['resolved'] and res_pos(c['D1 mig default ff-pref'])
                             and c['D1 mig default ff-pref']['mean'] >= 1 and not c['D1 mig default pref-bf']['resolved'])
               else 'refutes' if (c['D1 shared default bf-ff']['resolved'] or res_pos(c['D1 mig default pref-bf']))
               else 'partial')
    v['D2 onset'] = 'supports' if all(res_pos(c[f'D2 onset {s} devcount-default']) for s in ('shared', 'mig', 'whole')) else 'not in every model'
    v['D2 churn'] = 'supports' if all(res_pos(c[k]) for k in c if k.startswith('D2 churn')) else 'not in every cell'
    d3 = [c[k] for k in c if k.startswith('D3')]
    v['D3'] = ('refutes' if any(r['resolved'] and r['mean'] >= 0.5 for r in d3)
               else 'supports' if all(abs(r['mean']) <= 0.35 and r['lo'] >= -0.5 and r['hi'] <= 0.5 for r in d3)
               else 'partial')
    v['D4 mixed'] = 'supports' if all(res_pos(c[k]) for k in c if k.startswith('D4 mixed') and 'blend w' in k and 'blendall' not in k) else 'refutes'
    # Reserved: blend ~ devcount; blend+avoid ~ devcount (~: paired difference not resolved)
    v['D4 reserved'] = 'supports' if not any(c[f'D4 resv-approx {s} blend w2-devcount']['resolved'] for s in ('shared', 'mig')) else 'refutes'
    v['D4 avoid'] = 'supports' if not any(c[f'D4 avoid-approx {s} blendall w2-devcount']['resolved'] for s in ('shared', 'mig')) else 'refutes'
    # Locus (not mechanism): where blend2's extra idle GPUs sit. A class "carries" the extra idle GPUs if its
    # paired difference has a CI above 0 and a mean >= 1/2 of the extra idle GPUs. No class has priority.
    idle = c['D4mech idle_gpus']
    carry = [name for name, k in (('CPU only', 'D4mech cpu_only'), ('memory only', 'D4mech mem_only'),
                                  ('CPU and memory', 'D4mech both'))
             if c[k]['lo'] > 0 and c[k]['mean'] >= 0.5 * idle['mean']]
    v['D4 mechanism'] = ('locus: nodes starved of ' + carry[0]) if len(carry) == 1 else \
        ('locus: mixed (' + ', '.join(carry) + ')' if carry else 'locus open (no class carries half the extra idle GPUs)')
    v['D5 gpuspec33'] = 'supports' if res_pos(c['D5 gpuspec33 devcount-default']) else 'refutes'
    for name, prefixes in need.items():
        rs = [r for k, r in c.items() if k.startswith(prefixes)]
        if not enough(*rs):
            v[name] = 'insufficient n'
    return v


def ci_only(c, prefixes=('D2 onset', 'D2 churn')):
    """Sensitivity variant: the same contrasts with 'resolved' = CI excludes 0 (n >= MIN_N), no 0.3 floor,
    for the contrasts not in unallocated points (onset, failed_work_pct). Returns a new dict."""
    out = {}
    for k, r in c.items():
        r = dict(r)
        if k.startswith(prefixes):
            r['resolved'] = r['n'] >= MIN_N and (r['lo'] > 0 or r['hi'] < 0)
        out[k] = r
    return out


def levels(batch, column='unalloc_pct', runs_root=RUNS):
    """{cell: (mean, n)} over valid runs, for every cell in the batch's job list."""
    labs = []
    for _, lab, _ in read_jobs(os.path.join(runs_root, batch)):
        if lab not in labs:
            labs.append(lab)
    out = {}
    for lab in labs:
        col = 'failed_work_pct' if lab.startswith(('mixed_', 'resv_')) else column
        v = [x for x, _ in runs_by_seed(batch, lab, col, runs_root=runs_root).values()]
        out[lab] = (fmean(v) if v else float('nan'), len(v), col)
    return out


if __name__ == '__main__':
    b = sys.argv[1]
    rr = sys.argv[sys.argv.index('--runs-root') + 1] if '--runs-root' in sys.argv else RUNS
    c = contrasts(b, rr)
    for k, r in c.items():
        print(f'{k:48s} {fmt(r)}' + (f"  dropped={r['dropped']}" if r.get('dropped') else ''))
    v, v2 = verdicts(c), verdicts(ci_only(c))
    for k, x in v.items():
        print(f'VERDICT {k}: {x}' + (f'   [CI-only rule: {v2[k]}]' if v2[k] != x else ''))
