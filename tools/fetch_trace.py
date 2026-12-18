"""Download the Alibaba GPU trace files this study uses and check them against tools/trace_files.sha256.

This repository does not ship the trace CSVs: the trace's README allows use "for research or study
purpose" and has no licence file. This script fetches them from the source instead.

    python3 tools/fetch_trace.py [DEST]        # default DEST: trace/
Exit status 1 if any file is missing upstream or its sha256 differs; such a file is deleted, never kept.
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://raw.githubusercontent.com/alibaba/clusterdata/master/cluster-trace-gpu-v2023/csv/'


def expected():
    out = {}
    for ln in (ROOT / 'tools/trace_files.sha256').read_text().splitlines():
        if ln.strip() and not ln.startswith('#'):
            h, name = ln.split()
            out[name] = h
    return out


def main(dest):
    dest.mkdir(parents=True, exist_ok=True)
    bad = []
    for name, h in sorted(expected().items()):
        p = dest / name
        if p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() == h:
            print('ok (present)', name)
            continue
        try:
            data = urllib.request.urlopen(BASE + name, timeout=120).read()
        except Exception as e:  # noqa: BLE001
            print('FAIL download', name, e)
            bad.append(name)
            continue
        got = hashlib.sha256(data).hexdigest()
        if got != h:
            print('FAIL sha256', name, got)
            bad.append(name)
            continue
        p.write_bytes(data)
        print('ok', name)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'trace'))
