#!/usr/bin/env python3
"""Run a batch of real kube-scheduler replays (drasim/real, TestReplay) into runs/<batch>/.

Job list: <tag> TAB <label> TAB <DRA_* assignments, space-separated>, e.g.
    R5_mixed_default_s2  mixed_default  DRA_SCEN=shared DRA_POLICY=default DRA_W=2 DRA_SEED=2
The runner sets DRA_ROOT=<repo> and DRA_CURVE=runs/<batch>/curves/<tag>.csv.

Writes runs/<batch>/: jobs.txt, build.txt, header_real.txt, runs/<tag>.csv (label + row), runs/<tag>.log
(the test's stdout and stderr; kube-scheduler logs to stderr, so it is not empty), curves/, checks.csv,
batch.json; then tools/manifest.py create.

Validity of a real run: exit 0; the test printed PASS and exactly one result row with the
header's column count; mirror_infeasible == 0 and mirror_feasible_but_unsched == 0 (the scheduler never
bound a pod the mirror says does not fit, and never rejected a pod that fits on some node); binary hash
equal to build.txt; clean tree. stderr (scheduler logs) is kept in <tag>.log and its size recorded, not
judged. Inherited DRA_* variables are removed; the effective DRA_* environment heads each log. An invalid
run is kept (.attempt1) and retried once; a second failure stops the batch.
"""
import argparse, csv, datetime, json, os, shutil, subprocess, sys, threading
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_batch import ROOT, git, sha256  # noqa: E402

FIELDS = ['tag', 'attempt', 'exit', 'stderr_bytes', 'rows', 'mirror_infeasible', 'mirror_feasible_but_unsched',
          'binary_hash_ok', 'clean_tree', 'problem', 'valid']


def parse_jobs(path):
    jobs, seen = [], set()
    for n, line in enumerate(open(path), 1):
        line = line.rstrip('\n')
        if not line.strip() or line.startswith('#'):
            continue
        tag, label, assigns = line.split('\t')
        if not tag or '/' in tag or tag in seen:
            sys.exit(f'{path}:{n}: bad or duplicate tag {tag!r}')
        seen.add(tag)
        env = dict(a.split('=', 1) for a in assigns.split())
        if not all(k.startswith('DRA_') for k in env) or {'DRA_ROOT', 'DRA_CURVE'} & set(env):
            sys.exit(f'{path}:{n}: only DRA_* variables, and not DRA_ROOT/DRA_CURVE')
        jobs.append({'tag': tag, 'label': label, 'env': env})
    if not jobs:
        sys.exit(f'{path}: no jobs')
    return jobs


def parse_output(stdout):
    """(header, row, passed): the line after the line starting 'mode,' is the result row."""
    lines = stdout.splitlines()
    hdr = row = None
    for i, l in enumerate(lines):
        if l.startswith('mode,') and i + 1 < len(lines):
            hdr, row = l.split(','), lines[i + 1].split(',')
    return hdr, row, any(l.strip() == 'PASS' for l in lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('batch'); ap.add_argument('jobs')
    ap.add_argument('-P', type=int, default=2)
    ap.add_argument('--binary', default=os.path.join(ROOT, 'drasim', 'real', 'drareplay.test'))
    ap.add_argument('--go', default=os.path.join(ROOT, '.build', 'go1.26.6', 'bin', 'go'))
    ap.add_argument('--k8s', default=os.path.join(ROOT, '.build', 'kubernetes'))
    ap.add_argument('--expect-sha256', required=True)
    ap.add_argument('--timeout', default='30m', help='go test timeout per run')
    a = ap.parse_args(argv)

    out = os.path.join(ROOT, 'runs', a.batch)
    if os.path.exists(out):
        sys.exit(f'{out} exists: batches are immutable')
    dirty = git(ROOT, 'status', '--porcelain') != ''
    if dirty:
        sys.exit('git tree is dirty: commit the job list first')
    jobs_rel = os.path.relpath(os.path.abspath(a.jobs), ROOT)
    if subprocess.run(['git', '-C', ROOT, 'ls-files', '--error-unmatch', jobs_rel], capture_output=True).returncode:
        sys.exit(f'{jobs_rel} is not committed')
    jobs = parse_jobs(a.jobs)
    bin_hash = sha256(a.binary)
    if bin_hash != a.expect_sha256:
        sys.exit(f'binary sha256 {bin_hash} != expected {a.expect_sha256}')
    go_ver = subprocess.run([a.go, 'version', a.binary], capture_output=True, text=True).stdout.strip()
    os.makedirs(os.path.join(out, 'runs')); os.makedirs(os.path.join(out, 'curves'))
    shutil.copyfile(a.jobs, os.path.join(out, 'jobs.txt'))
    with open(os.path.join(out, 'build.txt'), 'w') as f:
        f.write(f'binary_sha256 {bin_hash}\ngo_version {go_ver}\nk8s_commit {git(a.k8s, "rev-parse", "HEAD")}\n'
                f'repo_commit {git(ROOT, "rev-parse", "HEAD")}\ndrasim_src_tree {git(ROOT, "rev-parse", "HEAD:drasim/src")}\n'
                f'drasim_real_tree {git(ROOT, "rev-parse", "HEAD:drasim/real")}\nclean_tree true\njobs_sha256 {sha256(a.jobs)}\n')
    started = datetime.datetime.now().astimezone().isoformat(timespec='seconds')
    lock, stop, checks, header = threading.Lock(), threading.Event(), [], {}

    def attempt(job, n):
        tag = job['tag']
        base_env = {k: v for k, v in os.environ.items() if not k.startswith('DRA_')}
        env = dict(base_env, **job['env'], DRA_ROOT=ROOT, DRA_CURVE=os.path.join(out, 'curves', tag + '.csv'))
        eff = ' '.join(f'{k}={v}' for k, v in sorted(env.items()) if k.startswith('DRA_'))
        hash_ok = sha256(a.binary) == bin_hash
        p = subprocess.run([a.binary, '-test.run', '^TestReplay$', '-test.timeout', a.timeout],
                           capture_output=True, text=True, cwd=ROOT, env=env)
        base = os.path.join(out, 'runs', tag)
        with open(base + '.log', 'w') as f:
            f.write('# env ' + eff + '\n' + p.stdout + '\n--- stderr ---\n' + p.stderr)
        hdr, row, passed = parse_output(p.stdout)
        problem, mi, mf = '', '', ''
        if hdr is None or row is None or len(row) != len(hdr):
            problem = 'no result row'
        elif not passed:
            problem = 'test did not PASS'
        else:
            d = dict(zip(hdr, row)); mi, mf = int(d['mirror_infeasible']), int(d['mirror_feasible_but_unsched'])
            with lock:
                if 'h' not in header:
                    header['h'] = hdr
                    open(os.path.join(out, 'header_real.txt'), 'w').write(','.join(hdr) + '\n')
                elif header['h'] != hdr:
                    problem = 'header differs between runs'
            with open(base + '.csv', 'w') as f:
                f.write(job['label'] + ',' + ','.join(row) + '\n')
        valid = p.returncode == 0 and not problem and mi == 0 and mf == 0 and hash_ok
        return valid, {'tag': tag, 'attempt': n, 'exit': p.returncode, 'stderr_bytes': len(p.stderr.encode()),
                       'rows': 0 if row is None else 1, 'mirror_infeasible': mi, 'mirror_feasible_but_unsched': mf,
                       'binary_hash_ok': int(hash_ok), 'clean_tree': 1, 'problem': problem, 'valid': int(valid)}

    def safe(job, n):
        try:
            return attempt(job, n)
        except Exception as e:  # never lose checks.csv and the manifest to one bad run
            return False, {'tag': job['tag'], 'attempt': n, 'exit': '', 'stderr_bytes': '', 'rows': 0,
                           'mirror_infeasible': '', 'mirror_feasible_but_unsched': '', 'binary_hash_ok': '',
                           'clean_tree': 1, 'problem': f'runner exception: {e!r}'[:200], 'valid': 0}

    def run(job):
        if stop.is_set():
            return
        valid, row = safe(job, 1)
        rows = [row]
        if not valid:
            base = os.path.join(out, 'runs', job['tag'])
            for p in (base + '.csv', base + '.log', os.path.join(out, 'curves', job['tag'] + '.csv')):
                if os.path.exists(p):
                    os.rename(p, p + '.attempt1')
            valid, row2 = safe(job, 2)
            rows.append(row2)
            if not valid:
                stop.set()
        with lock:
            checks.extend(rows)

    with ThreadPoolExecutor(max_workers=a.P) as ex:
        list(ex.map(run, jobs))
    order = {j['tag']: i for i, j in enumerate(jobs)}
    checks.sort(key=lambda r: (order[r['tag']], r['attempt']))
    with open(os.path.join(out, 'checks.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS); w.writeheader(); w.writerows(checks)
    final = {}
    for r in checks:
        final[r['tag']] = r
    summary = {'command': sys.argv, 'started': started,
               'ended': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
               'jobs': len(jobs), 'run': len(final), 'valid': sum(r['valid'] for r in final.values()),
               'invalid_first_attempt': [r['tag'] for r in checks if r['attempt'] == 1 and not r['valid']],
               'not_run': [j['tag'] for j in jobs if j['tag'] not in final], 'stopped_early': stop.is_set()}
    json.dump(summary, open(os.path.join(out, 'batch.json'), 'w'), indent=1)
    print(json.dumps(summary))
    subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'manifest.py'), 'create', out], check=True)


if __name__ == '__main__':
    main()
