"""Download the pinned wild corpus sample (DECISIONS.md F13).

    uv run python corpus/wild/fetch.py [--sample small|standard] [--prune]

Reads corpus/wild/sample.json and fetches each file of the chosen sample
(default small) into the data folder (LDW_WILD_CORPUS, by default
~/.cache/ldw/wild-corpus), under files/<shard>/<name>.pdf. Only the sampled
members are transferred: each shard's ZIP central directory and members are
read by HTTP range requests, so no shard archive (1-2.8 GB each) is ever
stored. Every file is checked against its pinned size and SHA-256 (and the
ZIP's CRC-32); files already present and correct are kept. --prune deletes
PDFs in the data folder that are not in the chosen sample.

The PDFs belong to their owners: never commit or redistribute them
(corpus/wild/README.md).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wildlib import data_dir, download, load_sample, local_path, log  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--sample", default="small", choices=["small", "standard"])
    parser.add_argument("--jobs", type=int, default=8, help="shards in parallel")
    parser.add_argument(
        "--prune", action="store_true", help="delete PDFs outside the sample"
    )
    args = parser.parse_args()
    root = data_dir()
    files = load_sample(args.sample)
    log(f"{args.sample}: {len(files)} files into {root}")
    results = download(files, root, jobs=args.jobs)
    errors = {f: r["error"] for f, r in results.items() if "error" in r}
    new = [f for f, r in results.items() if r.get("new")]
    size = sum(r["size"] for r in results.values() if "size" in r)
    log(
        f"{len(results) - len(errors)} files verified ({size / 1e9:.2f} GB), "
        f"{len(new)} downloaded, {len(errors)} failed"
    )
    for name, error in sorted(errors.items()):
        log(f"  {name}: {error}")
    if args.prune:
        keep = {local_path(root, f["file"]) for f in files}
        removed = 0
        for path in (root / "files").glob("*/*.pdf"):
            if path not in keep:
                path.unlink()
                removed += 1
        log(f"pruned {removed} files")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
