"""Keep evaluation results in git (DECISIONS.md G1).

    uv run python scripts/freeze_results.py --note "run of 2026-10-22" X1 X2 X3

Results are written to the git-ignored build/evaluation/, where a cleaned
build directory or a removed worktree loses them (the raw data of X8, X11,
X12 and X13 went that way). This compresses build/evaluation/<name>.json into
docs/evaluation/data/<name>.json.gz and records it in MANIFEST.json there:
its size, SHA-256, the date the result file was written, the commit checked
out when it was frozen, and a note saying which run it is. evaluation/
common.load() reads the frozen copy when build/evaluation/ has none, so
figures.py works on a fresh clone.

The commit recorded is the one checked out at freezing time, which is the
commit that produced the results only when they are frozen right after the
run: say so in the note otherwise.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "build" / "evaluation"
DATA = ROOT / "docs" / "evaluation" / "data"


def _commit() -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return out.stdout.strip()


def freeze(names: list[str], note: str) -> dict:
    """Freeze the named results; returns the manifest written. Every result
    is checked to exist before anything is written."""
    sources = {name: RESULTS / f"{name}.json" for name in names}
    for path in sources.values():
        if not path.is_file():
            raise FileNotFoundError(f"no result to freeze: {path}")
    DATA.mkdir(parents=True, exist_ok=True)
    manifest_path = DATA / "MANIFEST.json"
    manifest = (
        json.loads(manifest_path.read_text())
        if manifest_path.is_file()
        else {"files": {}}
    )
    commit = _commit()
    for name, path in sources.items():
        raw = path.read_bytes()
        # mtime=0: the same result always gives the same bytes
        (DATA / f"{name}.json.gz").write_bytes(gzip.compress(raw, 9, mtime=0))
        written = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        manifest["files"][name] = {
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "result_written": written.date().isoformat(),
            "frozen_at_commit": commit,
            "note": note,
        }
    manifest["files"] = dict(sorted(manifest["files"].items()))
    manifest_path.write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="+", help="experiments, e.g. X1 X7")
    parser.add_argument("--note", required=True, help="which run these results are")
    args = parser.parse_args()
    try:
        manifest = freeze(args.names, args.note)
    except FileNotFoundError as e:
        print(f"freeze_results: {e}", file=sys.stderr)
        return 1
    for name in args.names:
        print(f"{name}: {manifest['files'][name]['bytes']} bytes frozen")
    return 0


if __name__ == "__main__":
    sys.exit(main())
