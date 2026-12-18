#!/usr/bin/env python3
"""Checksum manifests for batch folders.

  python3 tools/manifest.py create runs/<batch>        -> manifests/<batch>.sha256 (refuses to overwrite)
  python3 tools/manifest.py verify <batch> [<copy_dir>] -> checks runs/<batch> (or a copy) against its manifest
"""
import hashlib, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP = {".DS_Store"}


def digest(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def walk(d: Path):
    for p in sorted(d.rglob("*")):
        if p.is_file() and p.name not in SKIP:
            yield p.relative_to(d).as_posix(), p


def create(batch_dir: str) -> int:
    d = (ROOT / batch_dir).resolve()
    out = ROOT / "manifests" / f"{d.name}.sha256"
    if out.exists():
        print(f"refusing to overwrite {out}"); return 1
    lines = [f"{digest(p)}  {rel}" for rel, p in walk(d)]
    out.write_text("\n".join(lines) + "\n")
    print(f"{out.relative_to(ROOT)}: {len(lines)} files"); return 0


def verify(batch: str, copy: str | None = None) -> int:
    man = ROOT / "manifests" / f"{batch}.sha256"
    d = Path(copy) if copy else ROOT / "runs" / batch
    want = dict(reversed(l.split("  ", 1)) for l in man.read_text().splitlines() if l)
    have = {rel: p for rel, p in walk(d)}
    missing = [r for r in want if r not in have]
    extra = [r for r in have if r not in want]
    diff = [r for r in want if r in have and digest(have[r]) != want[r]]
    print(f"{batch}: {len(want)} listed, {len(missing)} missing, {len(diff)} different, {len(extra)} extra")
    for tag, xs in (("MISSING", missing), ("DIFFERENT", diff), ("EXTRA", extra)):
        for r in xs[:20]:
            print(f"  {tag} {r}")
    return 0 if not (missing or diff) else 1


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] == "create":
        sys.exit(create(a[1]))
    if len(a) >= 2 and a[0] == "verify":
        sys.exit(verify(a[1], a[2] if len(a) > 2 else None))
    print(__doc__); sys.exit(2)
