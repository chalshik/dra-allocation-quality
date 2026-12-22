"""Download the trace files into data/trace/ and check them.

    python3 data/download_trace.py

They come from https://github.com/alibaba/clusterdata (cluster-trace-gpu-v2023).
We do not ship them because that repository has no licence file.
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = 'https://raw.githubusercontent.com/alibaba/clusterdata/master/cluster-trace-gpu-v2023/csv/'


def main():
    (HERE / 'trace').mkdir(exist_ok=True)
    failed = False
    for line in (HERE / 'trace.sha256').read_text().splitlines():
        expected, name = line.split()
        path = HERE / 'trace' / name
        if not path.exists():
            with urllib.request.urlopen(SOURCE + name, timeout=120) as r:
                path.write_bytes(r.read())
        ok = hashlib.sha256(path.read_bytes()).hexdigest() == expected
        print('ok ' if ok else 'BAD', name)
        if not ok:
            path.unlink()
            failed = True
    return failed


if __name__ == '__main__':
    sys.exit(main())
