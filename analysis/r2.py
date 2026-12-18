"""R2: D4 under churn. Metric: failed_work_pct
(lost GPU-time, % of offered). Contrasts pair R2 cells with R1 churn cells by seed (same binary and
workload_fp checked by paired_x).
    python3 -m analysis.r2 R2-2026-12-05
    python3 -m analysis.r2 R6c-2026-12-05 R6a-2026-12-05     (second batch: the R1-list batch to pair with)"""
import os
import sys
from statistics import fmean

from analysis.paired import ROOT, fmt, paired, paired_x, runs_by_seed

R1 = 'R1-2026-12-05'
COL = 'failed_work_pct'
MIN_N = 8
REPORTED_COLS = ('rej_time_8gpu_pct', 'rej_time_1gpu_pct', 'rej_time_frac_pct', 'idle_gpus', 'idle_gpus_cpu_starved')
ALLNODES = ('allnodes_shared_default_r0.9', 'allnodes_shared_blend2_r0.9')


def check_allnodes(r2, runs_root):
    """The all-nodes cells must really include the CPU-only nodes (drasim column allnodes == true)."""
    for lab in ALLNODES:
        v = runs_by_seed(r2, lab, 'allnodes', runs_root=runs_root, cast=str)
        bad = sorted(s for s, (x, _) in v.items() if x != 'true')
        if bad:
            raise ValueError(f'{lab}: allnodes != true for seeds {bad}')


def judged(r2, r1=R1, runs_root=os.path.join(ROOT, 'runs')):
    """(name, batch_a, label_a, batch_b, label_b) of the C contrasts: a - b, a = blend2."""
    return [(f'C mixed shared r{rho} blend2-default', r1, f'mixed_shared_blend2_r{rho}', r2, f'mixed_shared_default_r{rho}')
            for rho in ('0.9', '0.75')] + [
        ('C mixed mig r0.9 blend2-default', r2, 'mixed_mig_blend2_ff_r0.9', r1, 'mixed_mig_default_ff_r0.9'),
        ('C allnodes shared r0.9 blend2-default', r2, 'allnodes_shared_blend2_r0.9', r2, 'allnodes_shared_default_r0.9')]


def contrasts(r2, r1=R1, runs_root=os.path.join(ROOT, 'runs')):
    check_allnodes(r2, runs_root)
    kw = {'runs_root': runs_root}
    c = {}
    for name, ba, la, bb, lb in judged(r2, r1):
        c[name] = paired_x(ba, la, bb, lb, COL, **kw)
        for col in REPORTED_COLS:  # size classes and locus: reported, never judged
            c[f'rep {name[2:]} [{col}]'] = paired_x(ba, la, bb, lb, col, **kw)
    for rho in ('0.9', '0.75'):
        c[f'rep mixed shared r{rho} default-devcount'] = paired(r2, f'mixed_shared_default_r{rho}', f'mixed_shared_devcount_r{rho}', COL, **kw)
        c[f'rep mixed shared r{rho} blendall2-devcount'] = paired_x(r1, f'mixed_shared_blendall2_r{rho}', r2, f'mixed_shared_devcount_r{rho}', COL, **kw)
    return c


def unpaired_levels(r2, r1=R1, runs_root=os.path.join(ROOT, 'runs')):
    """Mixed vs reserved default: different workloads (-gpuonly filters the task list), so means only."""
    m = lambda b, l: fmean(x for x, _ in runs_by_seed(b, l, COL, runs_root=runs_root).values())
    return {rho: (m(r2, f'mixed_shared_default_r{rho}'), m(r1, f'resv_shared_default_r{rho}')) for rho in ('0.9', '0.75')}


def verdict(c):
    """Rule fixed in advance, on the two mixed-shared C contrasts. Both resolved > 0 -> 'holds under churn';
    both resolved < 0 -> 'net loss lower under blend' (NOT 'the backfire disappears': size classes are
    reported to say whether small-job rejections still rise); otherwise 'unresolved'; n < MIN_N ->
    'insufficient n'."""
    keys = [k for k in c if k.startswith('C mixed shared')]
    if len(keys) != 2:
        raise ValueError(f'expected 2 mixed-shared C contrasts, got {keys}')
    if any(c[k]['n'] < MIN_N for k in keys):
        return 'insufficient n'
    if all(c[k]['resolved'] and c[k]['mean'] > 0 for k in keys):
        return 'holds under churn'
    if all(c[k]['resolved'] and c[k]['mean'] < 0 for k in keys):
        return 'net loss lower under blend'
    return 'unresolved'


def stranding_persists(c):
    """Fixed in advance: True if, at both rho, blend2 - default on the mixed shared cluster is
    resolved > 0 (CI excludes 0, mean >= 0.3) for rej_time_1gpu_pct or rej_time_frac_pct."""
    out = []
    for rho in ('0.9', '0.75'):
        rs = [c[f'rep mixed shared r{rho} blend2-default [{col}]'] for col in ('rej_time_1gpu_pct', 'rej_time_frac_pct')]
        out.append(any(r['resolved'] and r['mean'] > 0 for r in rs))
    return all(out)


def cell_signs(c):
    return {k: ('worse' if r['resolved'] and r['mean'] > 0 else 'better' if r['resolved'] and r['mean'] < 0 else 'not resolved')
            for k, r in c.items() if k.startswith('C ')}


if __name__ == '__main__':
    ref = sys.argv[2] if len(sys.argv) > 2 else R1
    c = contrasts(sys.argv[1], ref)
    for k, r in c.items():
        print(f'{k:62s} {fmt(r)}')
    for rho, (mix, resv) in unpaired_levels(sys.argv[1], ref).items():
        print(f'level default r{rho}: mixed {mix:.2f}  reserved {resv:.2f} (unpaired)')
    print('verdict:', verdict(c))
    print('stranding_persists:', stranding_persists(c))
    print(cell_signs(c))
