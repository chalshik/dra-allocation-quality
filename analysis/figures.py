"""Paper figures: one function per figure, each taking batch names; output in analysis/figures/. Every plotted value comes from a batch through analysis/ functions.

    python3 -m analysis.figures            # writes analysis/figures/fig{1,2,3}.{pdf,png}

Colour follows the policy, never its rank. The palette is checked for colour-vision deficiency; four
colours have contrast below 3:1, so every series also has its own line style or marker and a direct label.
Look: analysis/figstyle.py (presentation only).
"""
import os
import sys
from statistics import fmean

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

from analysis.curves import CLASSES, curve, tags  # noqa: E402
from analysis.paired import paired, runs_by_seed  # noqa: E402
from analysis.r1 import mx, rs  # noqa: E402
from analysis import figstyle as fs  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'analysis', 'figures')
from analysis.paper_v2 import R1, KT3  # noqa: E402  (batch set chosen by DRA_PAPER_SET)

# policy -> (label, colour, line style, marker); fixed for all figures (the captions name them)
STYLE = {'default': ('default', '#257de0', '-', 'o'),
         'devcount': ('devcount', '#f47230', '--', 's'),
         'fgd': ('FGD', '#00b894', ':', '^'),
         'blend2': ('blend(2)', '#f2a600', '-.', 'D'),
         'blendall2': ('blend+avoid(2)', '#ee7fac', (0, (5, 1, 1, 1, 1, 1)), 'v')}
FONT = 7          # points as printed: each figure is drawn at the width main.tex prints it at
COL_W = 3.333     # ACM sigconf column width (241.14 pt), inches
TEXT_W = 7.005    # ACM sigconf text width (506.30 pt), inches


def _runs(n):
    """'(10 runs)': the run count of a series, from the data."""
    return f'({n} runs)'


def _cell_key(pol, cluster, scen='shared'):
    f = mx if cluster == 'mixed' else rs
    return {'default': f(scen, 'default'), 'devcount': f(scen, 'devcount'), 'fgd': f(scen, 'fgd'),
            'blend2': f(scen, 'blend', 2), 'blendall2': f(scen, 'blendall', 2)}[pol]


def loss_curves(batch, key):
    """{arrived_pct: [cumulative lost demand (points) per run]} for cell `key` (all valid seeds)."""
    out = {}
    for t in tags(batch, f'R1_{key}_s*'):
        for p in curve(batch, t):
            out.setdefault(p['arrived_pct'], []).append(sum(p[k] for k in CLASSES))
    return out


def fig1(batch=R1):
    """Cumulative lost GPU demand vs arrived load, shared devices. (a) mixed cluster, (b) reserved.
    Line = mean over seeds, band = min..max. Printed at 0.84 column width."""
    with plt.rc_context(fs.rc(FONT)):
        fig, axs = plt.subplots(1, 2, figsize=(0.84 * COL_W, 1.85), sharey=True)
        data, n = {}, {}
        for ax, cluster, pols, letter, title, finding in (
                (axs[0], 'mixed', ('default', 'blend2', 'blendall2', 'fgd', 'devcount'), 'a', 'Mixed cluster', 'blend(2)\nloses less below 90% load'),
                (axs[1], 'gpuonly', ('default', 'blend2', 'fgd', 'devcount'), 'b', 'Reserved cluster', 'FGD\noverlaps devcount')):
            for pol in pols:
                c = loss_curves(batch, _cell_key(pol, cluster))
                x = sorted(c)
                m = [fmean(c[a]) for a in x]
                lab, col, ls, _ = STYLE[pol]
                ax.fill_between(x, [min(c[a]) for a in x], [max(c[a]) for a in x], color=col, alpha=0.15, linewidth=0)
                ax.plot(x, m, color=col, linestyle=ls, linewidth=1.4, label=lab)
                data[(cluster, pol)] = (x, m)
                n[pol] = {len(c[a]) for a in x} | n.get(pol, set())
            fs.panel_title(ax, letter, title, finding)
            ax.set_xlabel('Arrived load (%)')
            ax.set_xlim(0, 100)
            ax.set_ylim(0, 13.5)
        axs[0].set_ylabel('Lost demand (points) ↓')
        # series named next to their lines (fgd and devcount overlap: one name for both)
        fs.callout(axs[0], 30, 2.2, 'default', 'default', va='bottom')
        fs.callout(axs[0], 93, 12.6, 'blend(2)', 'blend2', ha='right')
        fs.callout(axs[1], 30, 3.0, 'default', 'default', va='bottom')
        for ax, names in ((axs[0], 'blend+avoid(2),\nFGD, devcount'), (axs[1], 'blend(2),\nFGD, devcount')):
            ax.annotate(names, xy=(98.5, 5.8), xytext=(90, 8.6), ha='right', va='center', fontsize=FONT * 0.9,
                        fontweight='bold', color=fs.text_color('fgd'), linespacing=1.05,
                        arrowprops=dict(arrowstyle='-', color=fs.STYLE['neutral'], lw=0.6, shrinkA=1, shrinkB=1))
        h, l = axs[0].get_legend_handles_labels()  # (a) has every policy of (b), same styles
        l = [f'{x} {_runs(min(n[p]))}' for x, p in zip(l, ('default', 'blend2', 'blendall2', 'fgd', 'devcount'))]
        fs.top_legend(fig, h, l, ncol=2)
        fs.fit_titles(fig, lambda: fig.tight_layout(rect=(0, 0, 1, 0.73), w_pad=0.6))
    return fig, data


def dose(kt3=KT3, r1=R1):
    """blend(w) - default on the mixed cluster, paired. Shared: w = 1/4, 1/2, 1, 2 (KT3) and 10 (R1);
    MIG: w = 1, 2, 10 (R1). Returns {scenario: [(w, mean, lo, hi, n)]}."""
    shared = [(0.25, paired(kt3, 'blend_w0.25', 'default')), (0.5, paired(kt3, 'blend_w0.5', 'default')),
              (1, paired(kt3, 'blend_w1', 'default')), (2, paired(kt3, 'blend2', 'default')),
              (10, paired(r1, mx('shared', 'blend', 10), mx('shared', 'default')))]
    mig = [(w, paired(r1, mx('mig', 'blend', w), mx('mig', 'default'))) for w in (1, 2, 10)]
    f = lambda L: [(w, r['mean'], r['lo'], r['hi'], r['n']) for w, r in L]
    return {'shared': f(shared), 'mig': f(mig)}


def fig2(kt3=KT3, r1=R1):
    """D4 dose-response: extra unallocated capacity of blend(w) over default, mixed cluster, 95 % CI.
    Printed at 0.56 column width."""
    d = dose(kt3, r1)
    with plt.rc_context(fs.rc(FONT)):
        fig, ax = plt.subplots(figsize=(0.56 * COL_W, 1.4))
        hs, ls_ = [], []
        for scen, mk, lab, dx in (('shared', 'o', 'shared devices', 1.0), ('mig', 's', 'MIG', 1.08)):
            col = fs.STYLE['color'][scen]
            pts = d[scen]
            x = [w * dx for w, *_ in pts]
            y = [m for _, m, *_ in pts]
            h = ax.errorbar(x, y, yerr=[[m - lo for _, m, lo, _, _ in pts], [hi - m for _, m, _, hi, _ in pts]],
                            color=col, marker=mk, markersize=4, linewidth=1.1, capsize=2)
            fs.callout(ax, x[-1] * 1.25, y[-1], lab, scen)
            hs.append(h)
            ls_.append(f'{lab} ({min(n for *_, n in pts)} run pairs per weight)')
        ax.axhline(0, color=fs.STYLE['neutral'], linewidth=0.8)
        ax.set_xscale('log')
        ax.set_xticks([0.25, 0.5, 1, 2, 10])
        ax.set_xticklabels(['¼', '½', '1', '2', '10'])
        ax.minorticks_off()
        ax.set_xlim(0.18, 60)
        ax.set_xlabel('Device-score weight w (log scale)')
        ax.set_ylabel('blend(w) − default ↓\n(points, 95 % CI)')
        fs.top_legend(fig, hs, ls_, ncol=1)
        fig.tight_layout(rect=(0, 0, 1, 0.79))
    return fig, d


def saturation(batch=R1):
    """{(scenario, cluster, policy): [unallocated % per seed]} at saturation."""
    out = {}
    for scen in ('shared', 'mig'):
        for cluster in ('mixed', 'gpuonly'):
            for pol in ('default', 'devcount', 'fgd', 'blend2') + (('blendall2',) if cluster == 'mixed' else ()):
                v = runs_by_seed(batch, _cell_key(pol, cluster, scen))
                out[(scen, cluster, pol)] = [v[s][0] for s in sorted(v)]
    return out


def fig3(batch=R1):
    """Unallocated GPU capacity at saturation by policy: seeds as small points, mean as open marker.
    Printed at 0.72 text width."""
    d = saturation(batch)
    pols = ('default', 'devcount', 'fgd', 'blend2', 'blendall2')
    with plt.rc_context(fs.rc(FONT)):
        fig, axs = plt.subplots(1, 2, figsize=(0.72 * TEXT_W, 1.9), sharey=False)
        n = {}
        for ax, scen, letter, title, finding in (
                (axs[0], 'shared', 'a', 'Shared devices', 'devcount and FGD\nbeat the default on both clusters'),
                (axs[1], 'mig', 'b', 'MIG in name order', 'blend(2) beats the default\nonly on the reserved cluster')):
            ticks, names = [], []
            for ci, (cluster, cl) in enumerate((('mixed', 'mixed'), ('gpuonly', 'reserved'))):
                for pi, pol in enumerate(pols):
                    if (scen, cluster, pol) not in d:
                        continue
                    v = d[(scen, cluster, pol)]
                    n[pol] = min(n.get(pol, len(v)), len(v))
                    x = ci * (len(pols) + 1) + pi
                    lab, col, _, mk = STYLE[pol]
                    ax.scatter([x] * len(v), v, s=4, color=col, alpha=0.8, linewidths=0, zorder=4)  # seeds over the mean
                    ax.scatter([x], [fmean(v)], s=30, facecolors='white', edgecolors=col, marker=mk, linewidths=1.3,
                               label=lab if (ci == 0 and scen == 'shared') else None, zorder=3)
                    ticks.append(x)
                    names.append(lab)
                fs.note(ax, ci * (len(pols) + 1) + 2, 0.02, cl, ha='center', coords='xaxis')
            ax.set_xticks(ticks)
            ax.set_xticklabels(names, rotation=40, ha='right', rotation_mode='anchor', fontweight='bold')
            ax.tick_params(axis='x', length=0, pad=2)
            fs.panel_title(ax, letter, title, finding)
            ax.set_ylim(bottom=0)
        axs[0].set_ylabel('Unallocated GPU capacity (%) ↓')
        h, l = axs[0].get_legend_handles_labels()
        fs.top_legend(fig, h, [f'{x} {_runs(n[p])}' for x, p in zip(l, pols)])
        fs.fit_titles(fig, lambda: fig.tight_layout(rect=(0, 0, 1, 0.90), w_pad=1.5))
    return fig, d


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    for name in (sys.argv[1:] or ['fig1', 'fig2', 'fig3']):
        fig, _ = globals()[name]()
        for ext in ('pdf', 'png'):
            with plt.rc_context(fs.rc(FONT)):   # pdf.fonttype 42 at save time: no Type 3 fonts
                fig.savefig(os.path.join(OUT, f'{name}.{ext}'), dpi=300, bbox_inches='tight', pad_inches=0.02)
        print('wrote', name)
