"""Print every number of the paper, by topic.

    python3 -m analysis.report
    python3 -m analysis.report | diff - results/expected_report.txt
"""
from analysis import checks, departures, fill_up, first_loss, real_scheduler, trace
from analysis.stats import Interval


def show(value):
    if isinstance(value, Interval):
        note = '' if value.resolved else '  (not resolved)'
        return f'{value}{note}'
    if isinstance(value, tuple):
        return ', '.join(map(show, value))
    if isinstance(value, dict):
        return ', '.join(f'{k}: {v}' for k, v in value.items())
    if isinstance(value, float):
        return f'{value:.2f}'
    if value is None:
        return 'never'
    if isinstance(value, bool):
        return 'yes' if value else 'no'
    return str(value)


def sections():
    yield 'The trace', trace.counts
    for module in (fill_up, real_scheduler, first_loss, departures, checks):
        yield from module.SECTIONS.items()


def main():
    print('Points of GPU capacity (or of offered GPU-time) unless a line says otherwise.')
    print('A - B: mean [95 % interval] of the paired difference.')
    for title, compute in sections():
        print(f'\n{title}')
        for name, value in compute().items():
            print(f'  {name}: {show(value)}')


if __name__ == '__main__':
    main()
