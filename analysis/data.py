"""Read the result files.

A cell is written 'experiment:config', for example
'main_grid:policies/shared/default'. Each cell has one run per seed.
"""
import csv
import gzip
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / 'results'


@lru_cache(maxsize=None)
def runs(experiment):
    """{config: {seed: row}}"""
    out = {}
    with open(RESULTS / f'{experiment}.csv', newline='') as f:
        for row in csv.DictReader(f):
            out.setdefault(row['config'], {})[int(row['seed'])] = row
    return out


def rows(cell):
    """{seed: row} of one cell."""
    experiment, config = cell.split(':')
    return runs(experiment)[config]


def values(cell, column):
    """{seed: number} of one column."""
    return {seed: float(row[column]) for seed, row in rows(cell).items()}


@lru_cache(maxsize=None)
def _series(experiment, kind):
    out = {}
    with gzip.open(RESULTS / f'{experiment}_{kind}.csv.gz', 'rt', newline='') as f:
        for row in csv.DictReader(f):
            config, seed = row.pop('config'), int(row.pop('seed'))
            out.setdefault(config, {}).setdefault(seed, []).append({k: float(v) for k, v in row.items()})
    return out


def curves(cell, kind='curves'):
    """{seed: [point, ...]}: the state at each percent of arrived load."""
    experiment, config = cell.split(':')
    series = _series(experiment, kind)[config]
    return {seed: series.get(seed, []) for seed in rows(cell)}
