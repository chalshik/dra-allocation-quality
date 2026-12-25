"""Draw the three figures of the paper into figures/.

    python3 -m analysis.figures

They use Linux Biolinum if a TeX installation has it, otherwise DejaVu Sans.
"""
from pathlib import Path
from statistics import fmean

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

from analysis.data import ROOT, curves, values
from analysis.fill_up import lost, mixed, reserved
from analysis.stats import paired

COLUMN, TEXT = 3.333, 7.005  # widths of an ACM sigconf page, inches
SIZE = 7  # font size, points
INK, SOFT, GREY = '#404040', '#6b6b6b', '#a8a8a8'

# policy: (label, colour, line style, marker)
STYLE = {'default': ('default', '#257de0', '-', 'o'),
         'devcount': ('devcount', '#f47230', '--', 's'),
         'fgd': ('FGD', '#00b894', ':', '^'),
         'blend2': ('scoped', '#f2a600', '-.', 'D'),
         'blendall2': ('extended', '#ee7fac', (0, (5, 1, 1, 1, 1, 1)), 'v')}


def font():
    folders = [Path.home() / 'Library/Caches/TectonicProject.Tectonic/bundles/data',
               Path.home() / '.cache/Tectonic/bundles/data',
               Path('/usr/share/texlive/texmf-dist/fonts/opentype/public/libertine'),
               *Path('/usr/local/texlive').glob('*/texmf-dist/fonts/opentype/public/libertine')]
    files = [f for d in folders for f in d.glob('**/LinBiolinum_R*.otf')]
    for f in files:
        font_manager.fontManager.addfont(f)
    return 'Linux Biolinum O' if files else 'DejaVu Sans'


def style():
    plt.rcParams.update({
        'pdf.fonttype': 42, 'font.family': font(), 'font.size': SIZE,
        'axes.labelsize': SIZE, 'axes.titlesize': SIZE, 'axes.titlelocation': 'left', 'axes.titlepad': 0.35 * SIZE,
        'axes.titlecolor': INK, 'axes.labelcolor': INK, 'axes.edgecolor': '#b8b8b8', 'axes.linewidth': 0.8,
        'axes.spines.top': False, 'axes.spines.right': False, 'axes.axisbelow': True,
        'axes.grid': True, 'axes.grid.axis': 'y', 'grid.color': '#ececec', 'grid.linewidth': 0.7,
        'xtick.color': '#b8b8b8', 'ytick.color': '#b8b8b8', 'xtick.labelcolor': INK, 'ytick.labelcolor': INK,
        'xtick.labelsize': 0.92 * SIZE, 'ytick.labelsize': 0.92 * SIZE,
        'xtick.major.size': 0.3 * SIZE, 'ytick.major.size': 0.3 * SIZE,
        'legend.frameon': False, 'legend.fontsize': 0.95 * SIZE, 'legend.handlelength': 2.4,
        'legend.labelcolor': INK, 'text.color': INK})


def name(ax, x, y, text, **kw):
    ax.text(x, y, text, fontweight='bold', fontsize=0.9 * SIZE, zorder=5, **{'va': 'center', **kw})


def top_legend(fig, handles, labels, ncol):
    fig.legend(handles, labels, loc='upper center', bbox_to_anchor=(0.5, 1), ncol=ncol,
               columnspacing=1.6, handletextpad=0.6, borderaxespad=0.2)


def figure1():
    """Lost demand while the cluster fills; shared GPUs. Line: mean, band: range over seeds."""
    fig, axs = plt.subplots(1, 2, figsize=(COLUMN, 2.0), sharey=True)
    panels = ((axs[0], mixed, ('default', 'blend2', 'blendall2', 'fgd', 'devcount'),
               '(a) Mixed cluster: the scoped\nscore loses less below 90% load'),
              (axs[1], reserved, ('default', 'blend2', 'fgd', 'devcount'),
               '(b) Reserved cluster: the default\nloses most'))
    for ax, cluster, policies, title in panels:
        for p in policies:
            by_load = {}
            for points in curves(cluster('shared', p)).values():
                for point in points:
                    by_load.setdefault(point['arrived_pct'], []).append(lost(point))
            x = sorted(by_load)
            label, colour, line, _ = STYLE[p]
            ax.fill_between(x, [min(by_load[a]) for a in x], [max(by_load[a]) for a in x], color=colour, alpha=0.15, lw=0)
            ax.plot(x, [fmean(by_load[a]) for a in x], color=colour, ls=line, lw=1.4, label=f'{label} (10 runs)')
        ax.set(title=title, xlabel='Arrived load (%)', xlim=(0, 100), ylim=(0, 13.5))
    axs[0].set_ylabel('Lost demand (points) ↓')
    name(axs[0], 30, 2.2, 'default', va='bottom')
    name(axs[0], 93, 12.6, 'scoped', ha='right')
    name(axs[1], 30, 3.0, 'default', va='bottom')
    for ax, text in ((axs[0], 'extended,\nFGD, devcount'), (axs[1], 'scoped,\nFGD, devcount')):
        ax.annotate(text, xy=(98.5, 5.8), xytext=(90, 8.6), ha='right', va='center', fontsize=0.9 * SIZE,
                    fontweight='bold', linespacing=1.05,
                    arrowprops=dict(arrowstyle='-', color=GREY, lw=0.6, shrinkA=1, shrinkB=1))
    top_legend(fig, *axs[0].get_legend_handles_labels(), ncol=2)
    fig.tight_layout(rect=(0, 0, 1, 0.73), w_pad=0.6)
    return fig


def figure2():
    """Unallocated capacity of the full cluster by policy. Dots: seeds, open marker: mean."""
    fig, axs = plt.subplots(1, 2, figsize=(0.72 * TEXT, 1.9))
    panels = ((axs[0], 'shared', '(a) Shared devices: devcount and FGD\nbeat the default on both clusters'),
              (axs[1], 'mig', '(b) MIG in name order: the scoped score beats\nthe default only on the reserved cluster'))
    for ax, devices, title in panels:
        ticks, names = [], []
        for start, cluster, cluster_name in ((0, mixed, 'mixed'), (6, reserved, 'reserved')):
            for i, (p, (label, colour, _, marker)) in enumerate(STYLE.items(), start):
                if cluster is reserved and p == 'blendall2':
                    continue
                v = list(values(cluster(devices, p), 'unalloc_pct').values())
                ax.scatter([i] * len(v), v, s=4, color=colour, alpha=0.8, lw=0, zorder=4)
                ax.scatter([i], [fmean(v)], s=30, fc='white', ec=colour, marker=marker, lw=1.3, zorder=3,
                           label=f'{label} ({len(v)} runs)' if start == 0 else None)
                ticks.append(i)
                names.append(label)
            ax.text(start + 2, 0.02, f'{cluster_name} cluster', transform=ax.get_xaxis_transform(), ha='center', va='bottom',
                    color=SOFT, fontsize=SIZE)
        ax.set_xticks(ticks, names, rotation=40, ha='right', rotation_mode='anchor', fontweight='bold')
        ax.tick_params(axis='x', length=0, pad=2)
        ax.set_title(title)
        ax.set_ylim(bottom=0)
    axs[0].set_ylabel('Unallocated GPU capacity (%) ↓')
    top_legend(fig, *axs[0].get_legend_handles_labels(), ncol=5)
    fig.tight_layout(rect=(0, 0, 1, 0.90), w_pad=1.5)
    return fig


def figure3():
    """Extra unallocated capacity of the scoped score by its weight; mixed cluster."""
    score = lambda w: paired(f'score_mechanism:blend{w}', 'score_mechanism:default')
    grid = lambda d, w: paired(mixed(d, f'blend{w}'), mixed(d, 'default'))
    series = (('shared devices', '#257de0', 'o', 1.0,
               {0.25: score('0.25'), 0.5: score('0.5'), 1: score('1'), 2: score('2'), 10: grid('shared', 10)}),
              ('MIG, name order', '#f47230', 's', 1.08, {w: grid('mig', w) for w in (1, 2, 10)}))
    fig, ax = plt.subplots(figsize=(0.8 * COLUMN, 1.5))
    handles, labels = [], []
    for label, colour, marker, shift, points in series:
        x, y = [w * shift for w in points], list(points.values())
        handles.append(ax.errorbar(x, [i.mean for i in y], yerr=[[i.mean - i.lo for i in y], [i.hi - i.mean for i in y]],
                                   color=colour, marker=marker, markersize=4, lw=1.1, capsize=2))
        labels.append(f'{label} ({y[0].n} run pairs per weight)')
        name(ax, 1.25 * x[-1], y[-1].mean, label)
    ax.axhline(0, color=GREY, lw=0.8)
    ax.set_xscale('log')
    ax.set_xticks([0.25, 0.5, 1, 2, 10], ['¼', '½', '1', '2', '10'])
    ax.minorticks_off()
    ax.set(xlim=(0.18, 250), xlabel='Device-score weight w (log scale)', ylabel='Scoped − default ↓\n(points, 95 % CI)')
    top_legend(fig, handles, labels, ncol=1)
    fig.tight_layout(rect=(0, 0, 1, 0.79))
    return fig


if __name__ == '__main__':
    style()
    out = ROOT / 'figures'
    out.mkdir(exist_ok=True)
    for figure in (figure1, figure2, figure3):
        fig = figure()
        for kind in ('pdf', 'png'):
            fig.savefig(out / f'{figure.__name__}.{kind}', dpi=300, bbox_inches='tight', pad_inches=0.02)
        print(f'wrote figures/{figure.__name__}')
