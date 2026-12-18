"""KT3: isolation of the backfire mechanism (tie-break, weight, lexicographic order, reserved
cluster, avoidance). Contrasts and decision rules as fixed before the batch ran.

    python3 -m analysis.kt3 KT3-2026-12-05
"""
import statistics
import sys

from analysis.curves import lost_at, onset
from analysis.paired import diff_of_diffs, fmt, paired, runs_by_seed


def ge2(r):
    return r['resolved'] and r['mean'] >= 2.0 and r['n'] >= 8


def contrasts(batch):
    P = lambda a, b, col='unalloc_pct': paired(batch, a, b, col)
    out = {
        'K1 blend2-default': P('blend2', 'default'),
        'K2 blend2_first-default_first': P('blend2_first', 'default_first'),
        'K3 blend2_last-default_last': P('blend2_last', 'default_last'),
        'K3b blend2_lowidx-default_lowidx': P('blend2_lowidx', 'default_lowidx'),
        'Kw1 blend_w1-default': P('blend_w1', 'default'),
        'K6 blend_w0.5-default': P('blend_w0.5', 'default'),
        'K7 blend_w0.25-default': P('blend_w0.25', 'default'),
        'K4 resv_blend2-resv_default': P('resv_blend2', 'resv_default'),
        'K5 dd(cps0.25)': diff_of_diffs(batch, 'blend2_cps0.25', 'default_cps0.25', 'blend2', 'default'),
        "K5' dd(cps0.5)": diff_of_diffs(batch, 'blend2_cps0.5', 'default_cps0.5', 'blend2', 'default'),
        'K9 blendall2-blend2': P('blendall2', 'blend2'),
        'obs idle_gpus blend2-default': P('blend2', 'default', 'idle_gpus'),
        'obs gpunode_cpu_alloc_pct blend2-default': P('blend2', 'default', 'gpunode_cpu_alloc_pct'),
        'K8 lex-default': P('lex', 'default'),
        'K8 lexall-devcount': P('lexall', 'devcount'),
        'K8 blendall2-devcount': P('blendall2', 'devcount'),
    }
    for tb in ('first', 'last', 'lowidx'):
        out[f'rep default_{tb}-default'] = P(f'default_{tb}', 'default')
        out[f'rep blend2_{tb}-blend2'] = P(f'blend2_{tb}', 'blend2')
    out['rep blend2_cps0.25-devcount'] = P('blend2_cps0.25', 'devcount')
    return out


def levels(batch, labels, col='unalloc_pct'):
    return {l: statistics.fmean(v for v, _ in runs_by_seed(batch, l, col).values()) for l in labels}


def verdict(c, idle_ratio):
    k1, ties = ge2(c['K1 blend2-default']), all(ge2(c[k]) for k in (
        'K2 blend2_first-default_first', 'K3 blend2_last-default_last', 'K3b blend2_lowidx-default_lowidx'))
    weight_ok = all(ge2(c[k]) for k in ('Kw1 blend_w1-default', 'K6 blend_w0.5-default', 'K7 blend_w0.25-default'))
    k4 = c['K4 resv_blend2-resv_default']
    k5 = c['K5 dd(cps0.25)']
    k1m = c['K1 blend2-default']['mean']
    if k5['resolved'] and k5['mean'] < 0:
        k5v = 'CPU channel supported' if abs(k5['mean']) >= k1m / 2 else 'CPU channel partial'
    else:
        k5v = 'CPU channel not supported (memory untested)'
    k9 = c['K9 blendall2-blend2']
    idle = c['obs idle_gpus blend2-default']
    obs_idle = idle_ratio >= 3 and (idle['lo'] > 0)
    obs_cpu = c['obs gpunode_cpu_alloc_pct blend2-default']['resolved'] and c['obs gpunode_cpu_alloc_pct blend2-default']['mean'] > 0
    return {'KT3': 'PASS' if (k1 and ties) else 'FAIL',
            'weight rule (every w >= +2)': 'holds' if weight_ok else 'fails',
            'K4 reserved': 'gap without CPU-only pods' if (k4['resolved'] and k4['mean'] > 0) else 'ok (no gap without claim-less pods)',
            'K5': k5v,
            'K9': 'ok (avoidance helps)' if (k9['resolved'] and k9['mean'] < 0) else 'mechanism not supported',
            'observables': 'ok' if (obs_idle and obs_cpu) else f'mechanism not supported (idle ok={obs_idle}, cpu ok={obs_cpu})'}


if __name__ == '__main__':
    b = sys.argv[1]
    c = contrasts(b)
    for k, r in c.items():
        print(f'{k:44s} {fmt(r)}' + (f"  dropped={r['dropped']}" if r.get('dropped') else ''))
    lv = levels(b, ['default', 'devcount', 'blend2', 'blendall2', 'lex', 'lexall', 'blend_w1', 'blend_w0.5',
                    'blend_w0.25', 'default_cps0.25', 'blend2_cps0.25', 'resv_default', 'resv_blend2'])
    print('levels (mean unalloc_pct):', {k: round(v, 2) for k, v in lv.items()})
    il = levels(b, ['blend2', 'default'], 'idle_gpus')
    ratio = il['blend2'] / il['default']
    print(f"idle GPUs: blend2 {il['blend2']:.1f}, default {il['default']:.1f}, ratio {ratio:.2f}")
    for k, v in verdict(c, ratio).items():
        print(f'VERDICT {k}: {v}')
    for lab in ('devcount', 'blendall2', 'lex', 'lexall', 'default'):
        pat = f'KT3_{lab}_s*'
        la = lost_at(b, pat, 80)
        print(f'secondary {lab:10s} onset {onset(b, pat)[0]:.1f}  lost multi by 80%: {la["lost_multi_pct"]:.2f}')
