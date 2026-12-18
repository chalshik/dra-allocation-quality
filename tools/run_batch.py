#!/usr/bin/env python3
"""Run a batch of drasim jobs into runs/<batch>/ (validity rules: docs/methods.md).

Job list: one job per line, three TAB-separated fields, '#' starts a comment line:
    <tag> TAB <labels> TAB <drasim flags>
  tag     unique file-safe name of the run
  labels  comma-separated values prepended to every output row ('' for none),
          e.g. 'E1' or 'mixed'
  flags   drasim flags; the token {curve} is replaced by runs/<batch>/curves/<tag>.csv and
          {aux} by the path prefix runs/<batch>/curves/<tag> (drasim -q21 writes <prefix>.<name>.csv)

Writes, and nothing else:
  runs/<batch>/jobs.txt      the job list, byte-for-byte
  runs/<batch>/build.txt     binary sha256, go version, k8s commit, repo commit, clean flag
  runs/<batch>/header_inflate.txt, header_churn.txt   the binary's CSV headers
  runs/<batch>/runs/<tag>.csv, <tag>.err; curves/<tag>.csv when {curve} is used;
  curves/<tag>.<name>.csv when {aux} is used
  runs/<batch>/checks.csv    one row per attempt with the validity checks
  runs/<batch>/batch.json    command, start/end time, counts
then runs tools/manifest.py create runs/<batch>.

Validity of a run: exit 0, empty stderr, pred_mismatch == 0 and
val_disagree == 0 on every output row, binary hash equal to build.txt, clean tree.
An invalid run's files are kept with suffix .attempt1 and the run is retried once.
A second failure stops the batch (no new jobs start; running ones finish).
"""
import argparse, csv, datetime, hashlib, json, os, shutil, subprocess, sys, threading
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def git(repo, *args):
    return subprocess.run(['git', '-C', repo, *args], capture_output=True, text=True, check=True).stdout.strip()


def parse_jobs(path):
    jobs, seen = [], set()
    with open(path) as f:
        for n, line in enumerate(f, 1):
            line = line.rstrip('\n')
            if not line.strip() or line.startswith('#'):
                continue
            parts = line.split('\t')
            if len(parts) != 3:
                sys.exit(f'{path}:{n}: expected 3 TAB-separated fields, got {len(parts)}')
            tag, labels, flags = parts
            if not tag or '/' in tag or tag in seen:
                sys.exit(f'{path}:{n}: bad or duplicate tag {tag!r}')
            seen.add(tag)
            jobs.append({'tag': tag, 'labels': labels, 'flags': flags.split()})
    if not jobs:
        sys.exit(f'{path}: no jobs')
    return jobs


def header_for(binary, flags, cwd):
    """Column names of drasim's output for this job's mode (churn has its own header)."""
    mode = []
    if '-mode' in flags:
        i = flags.index('-mode')
        mode = flags[i:i + 2]
    out = subprocess.run([binary, *mode, '-header'], capture_output=True, text=True, cwd=cwd, check=True).stdout
    return out.strip().split(',')


def check_rows(stdout, header):
    """Return (n_rows, pred_mismatch_total, val_disagree_total, problem or '')."""
    rows = [r for r in csv.reader(stdout.splitlines()) if r]
    if not rows:
        return 0, '', '', 'no output row'
    pm = vd = 0
    for r in rows:
        if len(r) != len(header):
            return len(rows), '', '', f'row has {len(r)} columns, header {len(header)}'
        d = dict(zip(header, r))
        try:
            pm += int(d['pred_mismatch'])
            vd += int(d['val_disagree'])
        except (KeyError, ValueError) as e:
            return len(rows), '', '', f'cannot read check column: {e}'
    return len(rows), pm, vd, ''


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('batch', help='batch name, e.g. R0-2026-12-06')
    ap.add_argument('jobs', help='committed job list')
    ap.add_argument('-P', type=int, default=2, help='parallel runs (default 2)')
    ap.add_argument('--binary', default=os.path.join(ROOT, 'drasim', 'drasim'))
    ap.add_argument('--go', default=os.path.join(ROOT, '.build', 'go1.26.6', 'bin', 'go'))
    ap.add_argument('--k8s', default=os.path.join(ROOT, '.build', 'kubernetes'))
    ap.add_argument('--repo', default=ROOT, help='repo whose cleanliness is checked; run cwd')
    ap.add_argument('--runs-dir', default=None, help='parent of the batch folder (default <repo>/runs)')
    ap.add_argument('--allow-dirty', action='store_true',
                    help='for tests only: run from a dirty tree; every run is then marked invalid')
    ap.add_argument('--no-manifest', action='store_true', help='for tests only')
    ap.add_argument('--expect-sha256', help='refuse to run unless the binary has this sha256 (the expected build)')
    a = ap.parse_args(argv)

    repo = os.path.abspath(a.repo)
    out = os.path.join(os.path.abspath(a.runs_dir or os.path.join(repo, 'runs')), a.batch)
    if os.path.exists(out):
        sys.exit(f'{out} exists: batches are immutable; choose a new batch name')
    dirty = git(repo, 'status', '--porcelain') != ''
    if dirty and not a.allow_dirty:
        sys.exit('git tree is dirty: commit the job list first')
    jobs_rel = os.path.relpath(os.path.abspath(a.jobs), repo)
    tracked = subprocess.run(['git', '-C', repo, 'ls-files', '--error-unmatch', jobs_rel],
                             capture_output=True).returncode == 0
    if not dirty and not tracked:
        sys.exit(f'{jobs_rel} is not committed')
    jobs = parse_jobs(a.jobs)

    bin_hash = sha256(a.binary)
    if a.expect_sha256 and bin_hash != a.expect_sha256:
        sys.exit(f'binary sha256 {bin_hash} != expected {a.expect_sha256}: rebuild with tools/setup_build.sh')
    go_ver = subprocess.run([a.go, 'version', a.binary], capture_output=True, text=True).stdout.strip() \
        if os.path.exists(a.go) else 'unknown'
    k8s_commit = git(a.k8s, 'rev-parse', 'HEAD') if os.path.isdir(a.k8s) else 'unknown'

    hp = subprocess.run(['git', '-C', repo, 'rev-parse', 'HEAD'], capture_output=True, text=True)
    head = hp.stdout.strip() if hp.returncode == 0 else 'none'
    st = subprocess.run(['git', '-C', repo, 'rev-parse', 'HEAD:drasim/src'], capture_output=True, text=True)
    src_tree = st.stdout.strip() if st.returncode == 0 else 'none'
    os.makedirs(os.path.join(out, 'runs'))
    os.makedirs(os.path.join(out, 'curves'))
    shutil.copyfile(a.jobs, os.path.join(out, 'jobs.txt'))
    with open(os.path.join(out, 'build.txt'), 'w') as f:
        f.write(f'binary_sha256 {bin_hash}\ngo_version {go_ver}\nk8s_commit {k8s_commit}\n'
                f'repo_commit {head}\ndrasim_src_tree {src_tree}\nclean_tree {str(not dirty).lower()}\n'
                f'jobs_sha256 {sha256(a.jobs)}\n')
    for mode, extra in (('inflate', []), ('churn', ['-mode', 'churn'])):
        hdr = subprocess.run([a.binary, *extra, '-header'], capture_output=True, text=True, cwd=repo, check=True)
        with open(os.path.join(out, f'header_{mode}.txt'), 'w') as f:
            f.write(hdr.stdout)
    started = datetime.datetime.now().astimezone().isoformat(timespec='seconds')

    headers, lock, stop = {}, threading.Lock(), threading.Event()
    tags = {j['tag'] for j in jobs}
    checks = []

    def attempt(job, n):
        tag = job['tag']
        flags = [x.replace('{curve}', os.path.join(out, 'curves', f'{tag}.csv'))
                 .replace('{aux}', os.path.join(out, 'curves', tag)) for x in job['flags']]
        key = ' '.join(flags[flags.index('-mode'):flags.index('-mode') + 2]) if '-mode' in flags else ''
        with lock:
            if key not in headers:
                headers[key] = header_for(a.binary, flags, repo)
            header = headers[key]
        hash_ok = sha256(a.binary) == bin_hash
        p = subprocess.run([a.binary, *flags], capture_output=True, text=True, cwd=repo)
        prefix = job['labels'] + ',' if job['labels'] else ''
        base = os.path.join(out, 'runs', tag)
        with open(base + '.csv', 'w') as f:
            f.writelines(prefix + line + '\n' for line in p.stdout.splitlines() if line)
        with open(base + '.err', 'w') as f:
            f.write(p.stderr)
        nrows, pm, vd, problem = check_rows(p.stdout, header)
        valid = (p.returncode == 0 and p.stderr == '' and not problem and pm == 0 and vd == 0
                 and hash_ok and not dirty)
        row = {'tag': tag, 'attempt': n, 'exit': p.returncode, 'err_bytes': len(p.stderr.encode()),
               'rows': nrows, 'pred_mismatch': pm, 'val_disagree': vd, 'binary_hash_ok': int(hash_ok),
               'clean_tree': int(not dirty), 'problem': problem, 'valid': int(valid)}
        return valid, row

    def run(job):
        if stop.is_set():
            return
        valid, row = attempt(job, 1)
        rows = [row]
        if not valid:
            base = os.path.join(out, 'runs', job['tag'])
            for ext in ('.csv', '.err'):
                os.rename(base + ext, base + ext + '.attempt1')
            curve = os.path.join(out, 'curves', job['tag'] + '.csv')
            if os.path.exists(curve):
                os.rename(curve, curve + '.attempt1')
            cdir = os.path.join(out, 'curves')
            for fn in os.listdir(cdir):  # {aux} files: <tag>.<name>.csv, never another job's curve <tag2>.csv
                if (fn.startswith(job['tag'] + '.') and fn.endswith('.csv') and fn[:-4] not in tags
                        and fn.count('.') == job['tag'].count('.') + 2):
                    os.rename(os.path.join(cdir, fn), os.path.join(cdir, fn + '.attempt1'))
            valid, row2 = attempt(job, 2)
            rows.append(row2)
            if not valid:
                stop.set()
        with lock:
            checks.extend(rows)

    with ThreadPoolExecutor(max_workers=a.P) as ex:
        list(ex.map(run, jobs))

    fields = ['tag', 'attempt', 'exit', 'err_bytes', 'rows', 'pred_mismatch', 'val_disagree',
              'binary_hash_ok', 'clean_tree', 'problem', 'valid']
    order = {j['tag']: i for i, j in enumerate(jobs)}
    checks.sort(key=lambda r: (order[r['tag']], r['attempt']))
    with open(os.path.join(out, 'checks.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(checks)
    done = {r['tag'] for r in checks}
    final_valid = {r['tag'] for r in checks if r['valid']}
    summary = {'command': sys.argv if argv is None else ['run_batch.py', *argv], 'started': started,
               'ended': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
               'jobs': len(jobs), 'run': len(done), 'valid': len(final_valid),
               'invalid_first_attempt': sorted({r['tag'] for r in checks if r['attempt'] == 1 and not r['valid']}),
               'not_run': [j['tag'] for j in jobs if j['tag'] not in done],
               'stopped_early': stop.is_set()}
    with open(os.path.join(out, 'batch.json'), 'w') as f:
        json.dump(summary, f, indent=1)
    if not a.no_manifest:
        subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'manifest.py'), 'create', out], check=True)
    print(json.dumps(summary))
    return 1 if stop.is_set() or len(final_valid) != len(jobs) else 0


if __name__ == '__main__':
    sys.exit(main())
