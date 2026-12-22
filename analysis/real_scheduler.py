"""The replay on an unmodified kube-scheduler, compared with the simulator."""
from analysis.data import rows
from analysis.stats import paired, paired_change

REAL, CHECKED = 'real_scheduler:', 'real_scheduler_checked:'
SIMULATED = {'mixed': 'main_grid:weights/mixed/shared/', 'reserved': 'main_grid:weights/reserved/shared/'}
EVERY_NODE = 'all_nodes_scored:shared/'
CONFIGS = ('mixed/default', 'mixed/blend2', 'mixed/blendall2', 'reserved/default', 'reserved/blend2')


def simulated(config):
    cluster, policy = config.split('/')
    return SIMULATED[cluster] + policy


def capacity():
    out = {'real: blend2 - default': paired(REAL + 'mixed/blend2', REAL + 'mixed/default')}
    for c in CONFIGS:
        out[f'{c}: real - simulated'] = paired(REAL + c, simulated(c))
    for cluster in SIMULATED:
        a, b = f'{cluster}/blend2', f'{cluster}/default'
        out[f'{cluster}, blend2 - default: real - simulated'] = paired_change(REAL + a, REAL + b, simulated(a), simulated(b))
    for p in ('default', 'blend2', 'blendall2'):
        out[f'second set, {p}: real - simulated'] = paired(CHECKED + f'mixed/{p}', simulated(f'mixed/{p}'))
        out[f'second set, {p}, every node scored: real - simulated'] = paired(CHECKED + f'mixed/{p}/every_node', EVERY_NODE + p)
    out['second set, real: blend2 - default'] = paired(CHECKED + 'mixed/blend2', CHECKED + 'mixed/default')
    out['second set, every node scored, real: blend2 - default'] = paired(CHECKED + 'mixed/blend2/every_node', CHECKED + 'mixed/default/every_node')
    out['old formula, mixed/blend2: real - simulated'] = paired(REAL + 'mixed/blend2', 'old_formula/' + simulated('mixed/blend2'))
    return out


def choices():
    """How often kube-scheduler picked a node below the simulator's best score: (checked, below)."""
    out = {}
    for suffix, name in (('/every_node', 'every node scored'), ('', 'a sample of nodes scored')):
        r = [row for p in ('default', 'blend2', 'blendall2') for row in rows(CHECKED + f'mixed/{p}{suffix}').values()]
        out[f'{name}: placements checked, below the best score'] = (sum(int(x['score_checked']) for x in r),
                                                                  sum(int(x['score_mismatch']) for x in r))
    return out


SECTIONS = {'Capacity, real against simulated': capacity, 'Node choice, real against simulated': choices}
