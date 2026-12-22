"""Paired comparisons. docs/methods.md explains the rules."""
import math
import statistics
from typing import NamedTuple

from analysis.data import rows, values

MARGIN = 0.3  # points; smaller differences are not called resolved

# 97.5 % quantiles of Student's t by degrees of freedom
T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262,
        10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110,
        18: 2.101, 19: 2.093, 20: 2.086, 25: 2.060, 30: 2.042, 40: 2.021, 60: 2.000, 120: 1.980}


def t975(df):
    """Between two table entries, use the smaller df (a wider interval)."""
    return T975[max(k for k in T975 if k <= df)]


class Interval(NamedTuple):
    """A mean with its 95 % interval."""
    mean: float
    lo: float
    hi: float
    n: int

    @property
    def resolved(self):
        return (self.lo > 0 or self.hi < 0) and abs(self.mean) >= MARGIN

    @property
    def equivalent(self):
        return -MARGIN <= self.lo and self.hi <= MARGIN

    def __str__(self):
        return f'{self.mean:+.2f} [{self.lo:+.2f}, {self.hi:+.2f}]'


def interval(xs):
    xs = list(xs)
    m = statistics.fmean(xs)
    half = t975(len(xs) - 1) * statistics.stdev(xs) / math.sqrt(len(xs))
    return Interval(m, m - half, m + half, len(xs))


def same_tasks(a, b):
    """True if two runs drew the same tasks."""
    if 'workload_fp' in a and 'workload_fp' in b:
        return a['workload_fp'] == b['workload_fp']
    return (a['tasks'], a['arrived_milli']) == (b['tasks'], b['arrived_milli'])


def differences(a, b, column='unalloc_pct'):
    """{seed: a - b} over the seeds both cells have. A pair must have drawn the same tasks."""
    ra, rb = rows(a), rows(b)
    seeds = sorted(set(ra) & set(rb))
    for s in seeds:
        if not same_tasks(ra[s], rb[s]):
            raise ValueError(f'{a} and {b} drew different tasks for seed {s}')
    va, vb = values(a, column), values(b, column)
    return {s: va[s] - vb[s] for s in seeds}


def paired(a, b, column='unalloc_pct'):
    """Mean of a - b with its 95 % interval."""
    return interval(differences(a, b, column).values())


def paired_change(a1, b1, a2, b2, column='unalloc_pct'):
    """How much the gap a - b differs between two settings: (a1 - b1) - (a2 - b2), over common seeds."""
    d1, d2 = differences(a1, b1, column), differences(a2, b2, column)
    return interval(d1[s] - d2[s] for s in sorted(set(d1) & set(d2)))


def welch(xs, ys):
    """Mean of xs minus mean of ys for unpaired samples."""
    vx, vy = statistics.variance(xs) / len(xs), statistics.variance(ys) / len(ys)
    df = (vx + vy) ** 2 / (vx ** 2 / (len(xs) - 1) + vy ** 2 / (len(ys) - 1))
    m = statistics.fmean(xs) - statistics.fmean(ys)
    half = t975(math.floor(df)) * math.sqrt(vx + vy)
    return Interval(m, m - half, m + half, min(len(xs), len(ys)))


def mean(cell, column='unalloc_pct'):
    return statistics.fmean(values(cell, column).values())


def spread(cell, column):
    """(mean, min, max) over seeds."""
    v = values(cell, column).values()
    return statistics.fmean(v), min(v), max(v)
