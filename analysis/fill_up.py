"""Runs in which the cluster fills and nothing departs (sections 4 and 5 of the paper)."""
from statistics import fmean, median

from analysis.data import curves, rows, values
from analysis.stats import differences, interval, mean, paired, paired_change, welch
from analysis.trace import cpu_demand, cpu_only

GRID = 'main_grid:'
LOST = ('lost_multi_pct', 'lost_single_pct', 'lost_share_pct')
DEVICES = ('shared', 'mig', 'whole')
ONSET = 0.1  # points of capacity


def policy(devices, name):
    """A cell of the first part of the main grid: mixed cluster, all device models."""
    return f'{GRID}policies/{devices}/{name}'


def mixed(devices, name):
    return f'{GRID}weights/mixed/{devices}/{name}'


def reserved(devices, name):
    return f'{GRID}weights/reserved/{devices}/{name}'


def all_nodes(devices, name):
    return f'{GRID}weights/all_nodes/{devices}/{name}'


def lost(point):
    return sum(point[c] for c in LOST)


def onsets(cell, multi_gpu=False):
    """{seed: arrived load (%) at which demand is first lost}, all demand or multi-GPU only."""
    def hit(p):
        return p['lost_multi_pct'] > 0 if multi_gpu else lost(p) > ONSET
    return {s: next(p['arrived_pct'] for p in c if hit(p)) for s, c in curves(cell).items()}


def lost_at(cell, load):
    """Mean lost demand (multi-GPU, smaller requests), in points, at an arrived load."""
    points = [next(p for p in c if p['arrived_pct'] == load) for c in curves(cell).values()]
    return fmean(p[LOST[0]] for p in points), fmean(p[LOST[1]] + p[LOST[2]] for p in points)


def multi_gpu_lost(cell):
    """Lost multi-GPU demand of each run at full load, in points."""
    return [next(p for p in c if p['arrived_pct'] == 100)['lost_multi_pct'] for c in curves(cell).values()]


def lost_gap(a, b, load):
    """Lost demand of a minus b at an arrived load."""
    def at(cell):
        return {s: next(lost(p) for p in c if p['arrived_pct'] == load) for s, c in curves(cell).items()}
    x, y = at(a), at(b)
    return interval(x[s] - y[s] for s in x)


def crossover(a, b):
    """{seed: load from which a has lost over 0.3 points more than b until the end, or None}."""
    out = {}
    ca, cb = curves(a), curves(b)
    for seed in ca:
        since = None
        for p, q in zip(ca[seed], cb[seed]):
            if lost(p) - lost(q) > 0.3:
                since = since or p['arrived_pct']
            else:
                since = None
        out[seed] = since
    return out


def device_choice():
    out = {'shared, default score: best fit - first fit': paired(policy('shared', 'default-bf'), policy('shared', 'default')),
           'shared, devcount: best fit - first fit': paired(policy('shared', 'devcount-bf'), policy('shared', 'devcount'))}
    for p, name in (('default', 'default score'), ('devcount', 'devcount')):
        out[f'MIG, {name}: name order - preferred order'] = paired(policy('mig', p), policy('mig', f'{p}-pref'))
        out[f'MIG, {name}: preferred order - best fit'] = paired(policy('mig', f'{p}-pref'), policy('mig', f'{p}-bf'))
    return out


def node_choice():
    out = {}
    for d in DEVICES:
        out[f'{d}: default - devcount'] = paired(policy(d, 'default'), policy(d, 'devcount'))
        out[f'{d}: devcount - FGD'] = paired(policy(d, 'devcount'), policy(d, 'fgd'))
        names = [p for p in ('default', 'devcount', 'fgd', 'random', 'cpupack', 'bestfit', 'devcap')
                 if (d, p) != ('whole', 'devcap')]
        for p in names:
            out[f'{d}: unallocated under {p} (%)'] = mean(policy(d, p))
    out['MIG, preferred order: default - devcount'] = paired(policy('mig', 'default-pref'), policy('mig', 'devcount-pref'))
    out['MIG: default in name order - devcount in preferred order'] = paired(policy('mig', 'default'), policy('mig', 'devcount-pref'))
    for d in ('shared', 'mig'):
        out[f'{d}, reserved cluster: devcount - FGD'] = paired(reserved(d, 'devcount'), reserved(d, 'fgd'))
    # Weng et al.'s own simulator, same trace, shared GPUs
    out['shared: random - published 13.70'] = mean(policy('shared', 'random')) - 13.70
    out['shared: FGD - published 4.77'] = mean(policy('shared', 'fgd')) - 4.77
    return out


def when_demand_is_lost():
    out = {}
    for d in DEVICES:
        for p in ('default', 'devcount'):
            cell = policy(d, p)
            first = onsets(cell, multi_gpu=True).values()
            out[f'{d}, {p}: lost at full load (multi-GPU, smaller)'] = lost_at(cell, 100)
            out[f'{d}, {p}: first multi-GPU loss (mean, median, min, max)'] = (fmean(first), median(first), min(first), max(first))
        a, b = onsets(policy(d, 'devcount')), onsets(policy(d, 'default'))
        out[f'{d}: first 0.1 points lost, devcount - default'] = interval(a[s] - b[s] for s in a)
    for name in ('blend2', 'blendall2', 'fitmost3'):
        first = onsets(mixed('shared', name), multi_gpu=True).values()
        out[f'shared, {name}: first multi-GPU loss (mean, median, min, max)'] = (fmean(first), median(first), min(first), max(first))
    first = onsets(policy('shared', 'cpupack'), multi_gpu=True).values()
    out['shared, cpupack: first multi-GPU loss (mean, median, min, max)'] = (fmean(first), median(first), min(first), max(first))
    for name in ('blend2', 'blendall2'):
        out[f'shared, {name}: lost at full load (multi-GPU, smaller)'] = lost_at(mixed('shared', name), 100)
    for d in ('shared', 'mig'):
        out[f'{d}, reserved cluster, default: lost at full load (multi-GPU, smaller)'] = lost_at(reserved(d, 'default'), 100)
        out[f'{d}, default: lost multi-GPU demand, reserved - mixed cluster (unpaired)'] = welch(
            multi_gpu_lost(reserved(d, 'default')), multi_gpu_lost(policy(d, 'default')))
    return out


def scoped_score():
    """blend2 is the scoped score, blendall2 the extended score."""
    out = {}
    for d in ('shared', 'mig'):
        m = lambda name: mixed(d, name)
        r = lambda name: reserved(d, name)
        for name in ('default', 'devcount', 'fgd', 'blend2', 'blendall2'):
            out[f'{d}, mixed: unallocated under {name} (%)'] = mean(m(name))
        for name in ('default', 'devcount', 'fgd', 'blend2'):
            out[f'{d}, reserved: unallocated under {name} (%)'] = mean(r(name))
        for w in (1, 2, 10):
            out[f'{d}, mixed: blend{w} - default'] = paired(m(f'blend{w}'), m('default'))
        out[f'{d}, mixed: blendall2 - blend2'] = paired(m('blendall2'), m('blend2'))
        for w in (2, 10):
            out[f'{d}, mixed: blendall{w} - devcount'] = paired(m(f'blendall{w}'), m('devcount'))
        for name in ('cpupack', 'fitmost3', 'fitmost10'):
            out[f'{d}, mixed: {name} - default'] = paired(m(name), m('default'))
        out[f'{d}, reserved: blend2 - default'] = paired(r('blend2'), r('default'))
        out[f'{d}, reserved: blend2 - devcount'] = paired(r('blend2'), r('devcount'))
        out[f'{d}, with CPU-only nodes: blend2 - default'] = paired(all_nodes(d, 'blend2'), all_nodes(d, 'default'))
        out[f'{d}, with CPU-only nodes: blendall2 - devcount'] = paired(all_nodes(d, 'blendall2'), all_nodes(d, 'devcount'))
        out[f'{d}, with CPU-only nodes: default - devcount'] = paired(all_nodes(d, 'default'), all_nodes(d, 'devcount'))
        for load in (50, 85, 90, 95):
            out[f'{d}, mixed: lost by {load} % load, blend2 - default'] = lost_gap(m('blend2'), m('default'), load)
        out[f'{d}, mixed: load from which blend2 stays behind, by seed'] = tuple(crossover(m('blend2'), m('default')).values())
    for name in ('default', 'blend2'):
        out[f'shared, mixed: {name} lost by 85 % load (multi-GPU, smaller)'] = lost_at(mixed('shared', name), 85)
    for d, setting in (('whole', 'whole'), ('MIG in preferred order', 'mig_preferred')):
        for a, b in (('blend2', 'default'), ('blend2', 'blendall2'), ('blendall2', 'devcount')):
            out[f'{d}: {a} - {b}'] = paired(f'device_models:{setting}/{a}', f'device_models:{setting}/{b}')
    return out


def tasks_turned_away():
    out = {}
    for name in ('default', 'devcount', 'blend2', 'blendall2'):
        out[f'shared, mixed: tasks lost under {name}'] = mean(mixed('shared', name), 'failed')
    for name in ('blend2', 'blendall2'):
        out[f'shared, mixed: tasks lost, {name} - default'] = paired(mixed('shared', name), mixed('shared', 'default'), 'failed')
    for d in DEVICES:
        out[f'{d}: tasks lost, devcount - default'] = paired(policy(d, 'devcount'), policy(d, 'default'), 'failed')
    return out


def why():
    """Tie-breaks, weights, CPU-only pods and where the idle GPUs sit. Shared GPUs, mixed cluster."""
    s = lambda name: f'score_mechanism:{name}'
    out = {}
    for ties in ('first', 'last', 'lowidx'):
        out[f'ties to {ties}: blend2 - default'] = paired(s(f'blend2/ties_{ties}'), s(f'default/ties_{ties}'))
    for w in ('0.25', '0.5', '1', '2'):
        out[f'weight {w}: blend - default'] = paired(s(f'blend{w}'), s('default'))
    out['device-first ranking (lex) - default'] = paired(s('lex'), s('default'))
    out['lex and blend10 are the same run for run'] = values(s('lex'), 'unalloc_pct') == values(mixed('shared', 'blend10'), 'unalloc_pct')
    out['lexall - devcount'] = paired(s('lexall'), s('devcount'))
    out['CPU requests of CPU-only pods x 0.5: change of the gap'] = paired_change(s('blend2/cpu0.5'), s('default/cpu0.5'), s('blend2'), s('default'))

    p = lambda name: f'pod_requests:{name}'
    for scale, name in (('cpu0.25', 'CPU x 0.25'), ('mem0.25', 'memory x 0.25'), ('cpu0.25_mem0.25', 'CPU and memory x 0.25')):
        out[f'CPU-only pods, {name}: blend2 - default'] = paired(p(f'blend2/{scale}'), p(f'default/{scale}'))
        out[f'CPU-only pods, {name}: change of the gap'] = paired_change(p(f'blend2/{scale}'), p(f'default/{scale}'), p('blend2'), p('default'))
    out['CPU-only pods, memory once CPU is cut: change of the gap'] = paired_change(
        p('blend2/cpu0.25_mem0.25'), p('default/cpu0.25_mem0.25'), p('blend2/cpu0.25'), p('default/cpu0.25'))

    b, d = mixed('shared', 'blend2'), mixed('shared', 'default')
    for name, cell in (('default', d), ('devcount', mixed('shared', 'devcount')), ('blend2', b)):
        out[f'idle GPUs under {name}'] = mean(cell, 'idle_gpus')
        out[f'nodes with an idle GPU under {name}'] = mean(cell, 'idlegpu_nodes')
        out[f'most nodes with every GPU idle under {name}'] = max(values(cell, 'gpu_idle_nodes').values())
    for name in ('default', 'blend2'):
        out[f'idle GPUs on nodes short of CPU under {name}'] = mean(f'cpu_only_placement:{name}', 'idle_gpus_cpu_starved')
    out['idle GPUs on nodes short of CPU, blend2 - default'] = paired('cpu_only_placement:blend2', 'cpu_only_placement:default', 'idle_gpus_cpu_starved')
    out['idle GPUs, blend2 - default'] = paired(b, d, 'idle_gpus')
    out['unallocated capacity in GPUs, blend2 - default'] = paired(b, d).mean * 62.12  # 1 % of 6,212 GPUs
    any_, memory = (values(c, 'idle_gpus_starved') for c in (b, d)), (values(c, 'idle_gpus_mem_starved') for c in (b, d))
    cpu_only = [{s: v - m[s] for s, v in a.items()} for a, m in zip(any_, memory)]
    out['idle GPUs on nodes short of CPU but not of memory, blend2 - default'] = interval(cpu_only[0][s] - cpu_only[1][s] for s in cpu_only[0])
    out['stranded GPUs, blend2 - default'] = paired(b, d, 'idle_gpus_starved')
    out['CPU allocated on GPU nodes (%), blend2 - default'] = paired(b, d, 'gpunode_cpu_alloc_pct')
    return out


def cpu_share_gap(cell):
    """CPU-only pods' share of the allocated CPU, on nodes short of CPU minus other GPU nodes.

    Returns (share on short nodes, share elsewhere, difference), in %.
    """
    here, there = [], []
    for row in rows(cell).values():
        on_short = float(row['cpupod_cpu_on_starved_pct']) / 100  # part of their CPU on short nodes
        overall = float(row['gpunode_cpupod_cpuused_pct']) / 100
        short = float(row['starved_cpupod_cpuused_pct']) / 100
        here.append(100 * short)
        there.append(100 * (1 - on_short) * overall / (1 - on_short * overall / short))
    return fmean(here), fmean(there), interval(x - y for x, y in zip(here, there))


def cpu_only_pods():
    out = {}
    lists = {'cpu050': 'cpu_only_share:cpu050/', 'cpu100': 'device_models:cpu100/', 'default': mixed('shared', ''),
             'cpu200': 'cpu_only_share:cpu200/', 'cpu250': 'cpu_only_share:cpu250/'}
    gaps = {}
    for pods, cell in lists.items():
        share, number, cores = cpu_only(pods)
        name = f'{share:.0f} % CPU-only tasks'
        out[f'{name}: number, mean cores'] = (number, cores)
        out[f'{name}: blend2 - default'] = paired(cell + 'blend2', cell + 'default')
        out[f'{name}: blendall2 - devcount'] = paired(cell + 'blendall2', cell + 'devcount')
        out[f'{name}: blendall2 - default'] = paired(cell + 'blendall2', cell + 'default')
        gaps[name] = list(differences(cell + 'blend2', cell + 'default').values())
    names = list(gaps)
    for low, high in [*zip(names, names[1:]), (names[0], names[-1])]:
        out[f'blend2 - default, {high} against {low} (unpaired)'] = welch(gaps[high], gaps[low])

    c = lambda name: f'cpu_only_placement:{name}'
    for name in ('default', 'blend2'):
        here, there, gap = cpu_share_gap(c(name))
        out[f'{name}: CPU-only pods\' share of CPU on short nodes, elsewhere (%)'] = (here, there)
        out[f'{name}: the difference'] = gap
        out[f'{name}: CPU-only pods placed next to an idle GPU (%)'] = mean(c(name), 'cpupod_place_idlegpu_pct')
    out['CPU-only pods\' share of CPU on short nodes (%), blend2 - default'] = paired(c('blend2'), c('default'), 'starved_cpupod_cpuused_pct')
    out['ties of lex broken by packing: lexpack - lex'] = paired(c('lexpack'), c('lex'))
    out['ties of lexall broken by packing: lexpackall - lexall'] = paired(c('lexpackall'), c('lexall'))
    return out


SUPPLY = ('0.75', '0.9', '1', '1.1', '1.25', '1.5')  # node CPU, times the trace's


def supply_cell(name, scale):
    return f'cpu_supply:{name}' if scale == '1' else f'cpu_supply:{name}/cpu{scale}'


def lost_split(scale):
    """({seed: multi-GPU}, {seed: smaller}): lost demand at full load, blend2 - default."""
    b, d = (curves(supply_cell(name, scale)) for name in ('blend2', 'default'))
    return tuple({s: sum(b[s][-1][c] - d[s][-1][c] for c in columns) for s in b} for columns in (LOST[:1], LOST[1:]))


def cpu_supply():
    """Every node's CPU scaled, memory and GPUs unchanged. Shared GPUs, mixed cluster."""
    out = {}
    for k in SUPPLY:
        c = lambda name: supply_cell(name, k)
        out[f'CPU x {k}: CPU requested at full load (% of the GPU nodes\' CPU)'] = cpu_demand() / float(k)
        for name in ('default', 'blend2', 'blendall2', 'devcount'):
            out[f'CPU x {k}: unallocated under {name} (%)'] = mean(c(name))
        for a, b in (('blend2', 'default'), ('blendall2', 'default'), ('default', 'devcount')):
            out[f'CPU x {k}: {a} - {b}'] = paired(c(a), c(b))
        for column, short in (('idle_gpus', ''), ('idle_gpus_cpu_starved', ' on nodes short of CPU'), ('idle_gpus_mem_starved', ' on nodes short of memory')):
            out[f'CPU x {k}: idle GPUs{short}, blend2 - default'] = paired(c('blend2'), c('default'), column)
        if k != '1':
            out[f'CPU x {k}: change of the gap blend2 - default'] = paired_change(c('blend2'), c('default'), 'cpu_supply:blend2', 'cpu_supply:default')
            for part, new, old in zip(('multi-GPU', 'smaller'), lost_split(k), lost_split('1')):
                out[f'CPU x {k}: change of the gap, {part} requests'] = interval(new[s] - old[s] for s in new)
    return out


def pod_lists():
    p = lambda pods, name: f'{GRID}pod_lists/{pods}/{name}'
    out = {f'{k} % of demand from multi-GPU tasks: default - devcount':
           paired(p(f'multigpu{k}', 'default'), p(f'multigpu{k}', 'devcount')) for k in (20, 30, 40, 50)}
    out['33 % of GPU tasks name a GPU model: devcount - default'] = paired(p('gpuspec33', 'devcount'), p('gpuspec33', 'default'))
    return out


def old_formula():
    """The same contrasts with the wrong BalancedAllocation formula we used at first."""
    old = lambda cell: 'old_formula/' + cell
    out = {'shared: best fit - first fit': paired(old(policy('shared', 'default-bf')), old(policy('shared', 'default'))),
           'MIG: name order - preferred order': paired(old(policy('mig', 'default')), old(policy('mig', 'default-pref')))}
    for d in ('shared', 'mig'):
        for w in (1, 2, 10):
            out[f'{d}: blend{w} - default'] = paired(old(mixed(d, f'blend{w}')), old(mixed(d, 'default')))
        out[f'{d}, with CPU-only nodes: blend2 - default'] = paired(old(all_nodes(d, 'blend2')), old(all_nodes(d, 'default')))
    for w in ('0.25', '0.5', '1', '2'):
        out[f'weight {w}: blend - default'] = paired(f'old_formula/score_mechanism:blend{w}', 'old_formula/score_mechanism:default')
    return out


SECTIONS = {'Device choice within a node': device_choice, 'Node choice': node_choice,
            'When demand is lost': when_demand_is_lost, 'The scoped and the extended score': scoped_score,
            'Tasks turned away': tasks_turned_away, 'Why the scoped score backfires': why,
            'CPU-only pods': cpu_only_pods, 'CPU supply': cpu_supply, 'Other pod lists': pod_lists, 'With the old formula': old_formula}
