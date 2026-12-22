"""Run one experiment and write its results in the same format as results/.

    python3 experiments/run.py main_grid
    python3 experiments/run.py main_grid --seeds 2 --compare
    python3 experiments/run.py real_scheduler --jobs 3

The run list is experiments/<name>.txt: one configuration per line, then its
simulator flags. Every configuration runs once per seed. Output goes to
new_results/. With --compare, the runs are also checked against results/.
"""
import argparse
import csv
import gzip
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMINGS = {'alloc_ms', 'wall_ms', 'setup_s', 'run_s', 'ms_per_pod'}


def read_list(name):
    """Return (settings, [(config, flags)]) from a run list."""
    settings, runs = {}, []
    for line in (ROOT / 'experiments' / f'{name}.txt').read_text().splitlines():
        if line.startswith('#'):
            key, _, value = line[1:].partition(':')
            settings[key.strip()] = value.strip()
        elif line.strip():
            config, _, flags = line.partition(' ')
            runs.append((config, flags.split()))
    return settings, runs


def seed_range(text):
    lo, _, hi = text.partition('-')
    return range(int(lo), int(hi or lo) + 1)


def flags_for(settings, flags, seed):
    """The simulator flags of one run, without its output files."""
    out = flags + ['-seed', str(seed)]
    if settings.get('validate seed') == str(seed) and 'churn' not in flags:
        out += ['-validate', '100']
    return out


def read_csv(text):
    return [r for r in csv.reader(text.splitlines()) if r]


def simulate(binary, settings, flags, seed, tmp):
    """Run the simulator once; return its row."""
    cmd = [binary, *flags_for(settings, flags, seed)]
    churn = 'churn' in flags
    if not churn:
        cmd += ['-curve', f'{tmp}/curves.csv']
    if 'lost detail' in settings:
        cmd += ['-lostdetail', f'{tmp}/x']
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    if p.returncode or p.stderr:
        raise RuntimeError(p.stderr.strip() or f'exit status {p.returncode}')
    mode = ['-mode', 'churn'] if churn else []
    header = subprocess.run([binary, *mode, '-header'], capture_output=True, text=True, check=True).stdout
    row = dict(zip(header.strip().split(','), p.stdout.strip().split(',')))
    if row['pred_mismatch'] != '0' or row['val_disagree'] != '0':
        raise RuntimeError('the simulator and the allocator disagree')
    if row.get('queue_invariant_viol', '0') != '0':
        raise RuntimeError('a waiting task would have fitted a node')
    return row


def replay(binary, flags, seed, tmp):
    """Run the real-scheduler replay once; return its row."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('DRA_')}
    env |= dict(f.split('=') for f in flags)
    env |= {'DRA_SEED': str(seed), 'DRA_ROOT': str(ROOT), 'DRA_CURVE': f'{tmp}/curves.csv'}
    p = subprocess.run([binary, '-test.run', '^TestReplay$', '-test.timeout', '60m'],
                       capture_output=True, text=True, cwd=ROOT, env=env)
    lines = p.stdout.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith('mode,')), None)
    if p.returncode or start is None or 'PASS' not in lines:
        raise RuntimeError(p.stdout[-1000:] + p.stderr[-1000:])
    row = dict(zip(lines[start].split(','), lines[start + 1].split(',')))
    if row['mirror_infeasible'] != '0' or row['mirror_feasible_but_unsched'] != '0':
        raise RuntimeError('kube-scheduler and our feasibility test disagree')
    return row


def run_one(args, settings, config, flags, seed):
    with tempfile.TemporaryDirectory() as tmp:
        if settings.get('scheduler') == 'real':
            row = replay(args.binary, flags, seed, tmp)
        else:
            row = simulate(args.binary, settings, flags + args.extra.split(), seed, tmp)
        files = {}
        for path in Path(tmp).glob('*.csv'):
            files[path.name.removeprefix('x.').removesuffix('.csv')] = read_csv(path.read_text())
    print(f'  {config} seed {seed}', flush=True)
    return config, seed, row, files


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'wt', newline='') as f:
        csv.writer(f, lineterminator='\n').writerows(rows)


def compare(path, reference):
    """Count the runs in path that equal the same run in reference, timings excepted."""
    def load(p):
        with open(p, newline='') as f:
            return {(r['config'], r['seed']): r for r in csv.DictReader(f)}
    new, old = load(path), load(reference)
    skip = TIMINGS | ({'cache_pools', 'cache_devices'} if 'real' in path.name else set())
    different = [k for k, r in new.items()
                 if any(r.get(c) != v for c, v in old[k].items() if c not in skip)]
    print(f'{len(new) - len(different)} of {len(new)} runs equal {reference.relative_to(ROOT)}')
    for config, seed in different:
        print(f'  differs: {config} seed {seed}')
    return not different


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('experiment')
    ap.add_argument('--seeds', help='for example 2 or 2-4 (default: all seeds of the experiment)')
    ap.add_argument('--jobs', type=int, default=4, help='parallel runs (default 4)')
    ap.add_argument('--binary', help='default: .build/drasim, or .build/real_scheduler.test')
    ap.add_argument('--extra', default='', help='more simulator flags for every run, as one string')
    ap.add_argument('--out', help='output name under new_results/ (default: the experiment)')
    ap.add_argument('--compare', action='store_true', help='compare with results/')
    args = ap.parse_args()

    settings, configs = read_list(args.experiment)
    real = settings.get('scheduler') == 'real'
    args.binary = os.path.abspath(args.binary or ROOT / '.build' / ('real_scheduler.test' if real else 'drasim'))
    name = args.out or args.experiment
    work = [(c, f, s) for c, f in configs for s in seed_range(args.seeds or settings['seeds'])]
    with ThreadPoolExecutor(args.jobs) as pool:
        done = list(pool.map(lambda w: run_one(args, settings, *w), work))

    columns = max((list(row) for _, _, row, _ in done), key=len)
    out = ROOT / 'new_results' / f'{name}.csv'
    write(out, [['config', *columns]] + [[c, *(row.get(k, '') for k in columns)] for c, _, row, _ in done])
    for kind in sorted({k for *_, files in done for k in files}):
        rows = []
        for config, seed, _, files in done:
            if kind in files:
                header, *body = files[kind]
                rows += [[config, seed, *r] for r in body]
        write(out.with_name(f'{out.stem}_{kind}.csv.gz'), [['config', 'seed', *header], *rows])
    print(f'wrote {len(done)} runs to {out.relative_to(ROOT)}')
    if args.compare and not compare(out, ROOT / 'results' / f'{name}.csv'):
        sys.exit(1)


if __name__ == '__main__':
    main()
