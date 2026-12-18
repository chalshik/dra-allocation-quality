"""R12: where CPU-only pods land and a packing tie-break for the device score.
Fill-up, mixed cluster, shared devices, first fit, seeds 2-11, build 10e46b90.
    python3 -m analysis.r12 R12-2026-12-07

New columns (FILE(drasim/src/main.go), R12 comments), all at full load; in fill-up nothing departs:
  starved_cpupod_cpuused_pct  CPU of CPU-only pods as % of the allocated CPU on nodes holding a CPU-starved idle GPU
  gpunode_cpupod_cpuused_pct  the same over all GPU nodes
  cpupod_cpu_on_starved_pct   % of CPU-only pods' CPU on GPU nodes that sits on nodes holding a CPU-starved idle GPU
  cpupod_place_idlegpu_pct, cpupod_place_idlegpus_mean  at placement time (reported only; near 100 % under every
    policy, since fill-up starts empty: not for quoting)"""
import os
import sys
from statistics import fmean

from analysis.curves import curve, tags
from analysis.paired import ROOT, fmt, paired, runs_by_seed, summarize

R6K = 'R6k-2026-12-05'
REPL = ('default', 'devcount', 'blend2', 'blendall2', 'lex', 'lexall')
POLS = REPL + ('lexpack', 'lexpackall')
COMP_MARGIN = 2.0   # points of allocated CPU, for J1 and J2 (fixed before the run)
TIMING = ('alloc_ms', 'wall_ms')
NEW = ('cpupod_placed_gpunodes', 'cpupod_place_idlegpu_pct', 'cpupod_place_idlegpus_mean',
       'gpunode_cpupod_cpuused_pct', 'starved_cpupod_cpuused_pct', 'cpupod_cpu_on_starved_pct')


def resolved(r, margin):
    return (r['lo'] > 0 or r['hi'] < 0) and abs(r['mean']) >= margin


def sign(r, margin=0.3):
    if r['n'] >= 2 and resolved(r, margin):
        return 'positive' if r['mean'] > 0 else 'negative'
    return 'not resolved'


def starved_seeds(batch, label, **kw):
    """Seeds whose run has at least one CPU-starved idle GPU (else the starved composition is undefined)."""
    return {s for s, (v, _) in runs_by_seed(batch, label, 'idle_gpus_cpu_starved', **kw).items() if v > 0}


def _pair_on(batch, a, b, column, seeds, **kw):
    x, y = runs_by_seed(batch, a, column, **kw), runs_by_seed(batch, b, column, **kw)
    for s in seeds:
        if x[s][1] != y[s][1]:
            raise ValueError(f'seed {s}: workload_fp differs between {a} and {b}')
    return summarize([x[s][0] - y[s][0] for s in sorted(seeds)])


def nonstarved_share(x, g, s):
    """CPU-only share (%) of allocated CPU on GPU nodes that hold no CPU-starved idle GPU, from the three columns
    (all in %): x = cpupod_cpu_on_starved_pct, g = gpunode_cpupod_cpuused_pct, s = starved_cpupod_cpuused_pct.
    With C = CPU-only CPU and U = allocated CPU on GPU nodes: g = C/U, starved part x*C over x*C/s, so the rest is
    (1-x)C / (U - xC/s) = (1-x) g / (1 - x g / s). None if undefined."""
    x, g, s = x / 100, g / 100, s / 100
    if s <= 0 or g <= 0:
        return None
    den = 1 - x * g / s
    return None if den <= 0 else 100 * (1 - x) * g / den


def composition(batch, label, **kw):
    """{seed: (starved share, non-starved share)} over seeds with a CPU-starved idle GPU."""
    cols = {c: runs_by_seed(batch, label, c, **kw) for c in
            ('cpupod_cpu_on_starved_pct', 'gpunode_cpupod_cpuused_pct', 'starved_cpupod_cpuused_pct')}
    out = {}
    for k in sorted(starved_seeds(batch, label, **kw)):
        x, g, s = (cols[c][k][0] for c in ('cpupod_cpu_on_starved_pct', 'gpunode_cpupod_cpuused_pct', 'starved_cpupod_cpuused_pct'))
        n = nonstarved_share(x, g, s)
        if n is not None:
            out[k] = (s, n)
    return out


def contrasts(batch, **kw):
    """Judged: J2 within blend2, starved minus non-starved GPU nodes in the CPU-only share of allocated CPU
    (margin 2 points); J3 lexpack - lex, J4 lexpackall - lexall in unalloc_pct (margin 0.3).
    Reported: J1 blend2 - default and blendall2 - default in starved_cpupod_cpuused_pct (reported only:
    ceiling, the default's idle GPUs are nearly all CPU-starved too); the J2 quantity for default and blendall2;
    cpupod_cpu_on_starved_pct blend2 - default; lexpack - lex idle_gpus; lex - default; lexpack - default."""
    out = {}
    both = starved_seeds(batch, 'blend2', **kw) & starved_seeds(batch, 'default', **kw)
    out['J1 blend2-default starved_cpupod_cpuused_pct'] = _pair_on(batch, 'blend2', 'default', 'starved_cpupod_cpuused_pct', both, **kw)
    for p in ('blend2', 'default', 'blendall2'):
        c = composition(batch, p, **kw)
        out[f'J2 {p} starved-nonstarved cpuused'] = summarize([a - b for a, b in c.values()]) if c else {'n': 0, 'mean': float('nan'), 'lo': float('nan'), 'hi': float('nan'), 'resolved': False}
    for k in [k for k in out if k.startswith(('J1', 'J2'))]:
        out[k]['resolved'] = out[k]['n'] >= 2 and resolved(out[k], COMP_MARGIN)   # printed status uses the 2-point margin
    out['J3 lexpack-lex'] = paired(batch, 'lexpack', 'lex', **kw)
    out['J4 lexpackall-lexall'] = paired(batch, 'lexpackall', 'lexall', **kw)
    both2 = starved_seeds(batch, 'blendall2', **kw) & starved_seeds(batch, 'default', **kw)
    out['blendall2-default starved_cpupod_cpuused_pct'] = _pair_on(batch, 'blendall2', 'default', 'starved_cpupod_cpuused_pct', both2, **kw)
    out['blend2-default cpupod_cpu_on_starved_pct'] = paired(batch, 'blend2', 'default', 'cpupod_cpu_on_starved_pct', **kw)
    out['lexpack-lex idle_gpus'] = paired(batch, 'lexpack', 'lex', 'idle_gpus', **kw)
    out['lexpack-default'] = paired(batch, 'lexpack', 'default', **kw)
    out['lex-default'] = paired(batch, 'lex', 'default', **kw)
    return out


def verdict(c):
    """J2 sign (2-point margin); J3, J4 signs (0.3); and the registered J3/J4 rule: 'tie-break matters' if the
    contrast is resolved negative with |mean| >= half of lex - default (same batch)."""
    half = c['lex-default']['mean'] / 2
    v = {'J2': sign(c['J2 blend2 starved-nonstarved cpuused'], COMP_MARGIN),
         'J3': sign(c['J3 lexpack-lex']), 'J4': sign(c['J4 lexpackall-lexall'])}
    for j, k in (('J3', 'J3 lexpack-lex'), ('J4', 'J4 lexpackall-lexall')):
        v[j + ' tie-break matters'] = v[j] == 'negative' and abs(c[k]['mean']) >= half
    return v


def levels(batch, **kw):
    """Reported: per-label means of unalloc_pct, idle_gpus, idle_gpus_cpu_starved and the new columns; n of seeds."""
    out = {}
    for p in POLS:
        row = {}
        for col in ('unalloc_pct', 'idle_gpus', 'idle_gpus_cpu_starved') + NEW:
            v = runs_by_seed(batch, p, col, **kw)
            row[col] = round(fmean(x for x, _ in v.values()), 2)
        row['n'] = len(v)
        row['seeds with starved idle GPU'] = len(starved_seeds(batch, p, **kw))
        out[p] = row
    return out


def onset_multi(batch, runs_root=os.path.join(ROOT, 'runs')):
    """Reported: mean, min, max, n of the first arrived load (%) at which any multi-GPU demand is lost
    (lost_multi_pct > 0, as curves.onset_multi; not the 0.1-point onset of docs/definitions.md), and the number of
    runs that never lose any."""
    out = {}
    for p in POLS:
        on = [next((q['arrived_pct'] for q in curve(batch, t, runs_root) if q['lost_multi_pct'] > 0), None)
              for t in tags(batch, f'R12_{p}_s*', runs_root)]
        got = [x for x in on if x is not None]
        out[p] = (round(fmean(got), 1), min(got), max(got), len(got), len(on) - len(got)) if got else (None, None, None, 0, len(on))
    return out


def read_row(path):
    """The single CSV row of a run file (as analysis.repro.read_row)."""
    import csv
    with open(path, newline='') as f:
        rows = [r for r in csv.reader(f) if r]
    if len(rows) != 1:
        raise ValueError(f'{path}: expected one row, found {len(rows)}')
    return rows[0]


def replicates(r12, r6k=R6K, runs_root=os.path.join(ROOT, 'runs')):
    """The six R6k labels must equal R6k per seed in every column R6k wrote (timings excepted) and in the curve,
    for all ten seeds. Returns {label: [problems]} (empty = replicated)."""
    from analysis.load import final_checks, read_jobs
    bad = {}
    rows = {}
    for b in (r12, r6k):
        bd = os.path.join(runs_root, b)
        h = open(os.path.join(bd, 'header_inflate.txt')).read().strip().split(',')
        ok = final_checks(bd)
        for tag, lab, flags in read_jobs(bd):
            if lab not in REPL:
                continue
            f = flags.split()
            seed = int(f[f.index('-seed') + 1])
            r = read_row(os.path.join(bd, 'runs', tag + '.csv'))
            nl = len(lab.split(','))
            if len(r) != nl + len(h):
                raise ValueError(f'{b}/{tag}: row length does not match its header')
            cpath = os.path.join(bd, 'curves', tag + '.csv')
            rows[(b, lab, seed)] = (ok[tag]['valid'] == '1', dict(zip(h, r[nl:])), open(cpath, 'rb').read())
    for lab in REPL:
        for seed in range(2, 12):
            a, o = rows.get((r12, lab, seed)), rows.get((r6k, lab, seed))
            if a is None or o is None or not a[0] or not o[0]:
                bad.setdefault(lab, []).append((seed, 'missing or invalid'))
                continue
            d = [c for c in o[1] if c not in TIMING and o[1][c] != a[1].get(c)]
            if d:
                bad.setdefault(lab, []).append((seed, d))
            if a[2] != o[2]:
                bad.setdefault(lab, []).append((seed, 'curve'))
    return bad


if __name__ == '__main__':
    b = sys.argv[1]
    bad = replicates(b)
    if bad:
        raise SystemExit(f'REPLICATION differs from R6k: {bad}; stop and diagnose before any reading')
    c = contrasts(b)
    for k, r in c.items():
        print(f'{k:48s} {fmt(r)}')
    for p, row in levels(b).items():
        print('level', p, row)
    for p, v in onset_multi(b).items():
        print('onset_multi', p, v)
    print('VERDICT', verdict(c))
