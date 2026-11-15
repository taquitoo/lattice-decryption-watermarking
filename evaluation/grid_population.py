"""Grid shares per class over a large population (keyless).

For every Signal value of every document, its perceptual class (`perceptual.classify`)
and whether its original position lies on a whole point (what rounding positions to
1 pt restores exactly). Documents: the corpus, PIC.pdf, X5's whole-number report and
the wild `standard` sample (each wild file in a limited subprocess, like
corpus/wild/run.py). Output: build/perceptual-render/grid-population.jsonl (one line
per document, resumable) and a table per class: all values, and subsets.

    uv run python evaluation/grid_population.py [--jobs 3]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
OUT = HERE.parent / "build" / "perceptual-render" / "grid-population-v2.jsonl"
LOCAL = [
    "latex-article", "xelatex-cjk", "lualatex-a0", "writer-report", "chromium-page",
    "reportlab-integer", "gs-redistilled", "cairo-slides", "PIC", "integer",
]  # fmt: skip
GROUP = {  # corpus document -> producer group
    "latex-article": "tex", "xelatex-cjk": "tex", "lualatex-a0": "tex", "PIC": "tex",
    "chromium-page": "chromium",
}  # fmt: skip
WILD_GROUP = {"tex": "tex", "skia-chrome": "chromium"}


def measure(data: bytes) -> dict:
    import perceptual

    values, _pages, cls, info = perceptual.classify(data)
    out = defaultdict(lambda: [0, 0])
    for i in info["unpaired_index"]:  # `TD` x values (no y in the Signal)
        cls[i] = "td-x"
    for v, c in zip(values, cls):
        out[c][0] += 1
        out[c][1] += perceptual._on(v.point, 1.0)
    return dict(out)


def worker(path: str, memory_mb: int, cpu_s: int) -> None:
    import resource

    import pymupdf  # noqa: F401  (loaded before the limit)

    resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 5))
    resource.setrlimit(resource.RLIMIT_AS, (memory_mb * 2**20,) * 2)
    print(json.dumps({"classes": measure(Path(path).read_bytes())}))


def run_wild(entry, root, args) -> dict:
    base = {"doc": entry["file"], "source": "wild", "family": entry["family"]}
    path = root / "files" / entry["shard"] / entry["file"]
    if not path.exists():
        return {**base, "status": "missing"}
    cmd = [sys.executable, "-I", __file__, "--worker", str(path)]
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=args.timeout,
                           env={**os.environ, "OMP_NUM_THREADS": "1"})  # fmt: skip
    except subprocess.TimeoutExpired:
        return {**base, "status": "timeout"}
    lines = p.stdout.decode(errors="replace").strip().splitlines()
    if p.returncode or not lines:
        return {
            **base,
            "status": "error",
            "error": p.stderr.decode(errors="replace")[-300:],
        }
    return {**base, "status": "ok", **json.loads(lines[-1])}


def table(rows) -> None:
    import perceptual

    groups = {"all": lambda r: True, "corpus": lambda r: r["source"] == "corpus",
              "wild": lambda r: r["source"] == "wild", "TeX": lambda r: r["group"] == "tex",
              "Chromium": lambda r: r["group"] == "chromium"}  # fmt: skip
    ok = [r for r in rows if r["status"] == "ok"]
    for r in ok:
        r["group"] = (
            GROUP.get(r["doc"])
            if r["source"] == "corpus"
            else WILD_GROUP.get(r["family"])
        )
    print(f"documents: {len(ok)} ok of {len(rows)}")
    print(f"{'class':12}" + "".join(f"{g:>22}" for g in groups))
    for k in [*perceptual.CLASSES, "td-x"]:
        cells = []
        for g, f in groups.items():
            rs = [r["classes"][k] for r in ok if f(r) and r["classes"].get(k, [0])[0]]
            n, on = sum(c[0] for c in rs), sum(c[1] for c in rs)
            doc = sum(c[1] / c[0] for c in rs) / len(rs) if rs else 0
            cells.append(
                f"{100 * on / n:5.1f}% / {100 * doc:5.1f}% ({len(rs)} d)" if n else "-"
            )
        print(f"{k:12}" + "".join(f"{c:>26}" for c in cells))
    print("cells: values pooled / documents weighted equally (number of documents)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--worker")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--table", action="store_true", help="only print the table")
    args = ap.parse_args()
    if args.worker:
        return worker(args.worker, 3072, args.timeout)
    done = {}
    if OUT.exists():
        for line in OUT.read_text().splitlines():
            r = json.loads(line)
            done[(r["source"], r["doc"])] = r
    if not args.table:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        with OUT.open("a") as f:
            import perceptual

            for name in LOCAL:
                if ("corpus", name) not in done:
                    r = {"doc": name, "source": "corpus", "status": "ok",
                         "classes": measure(perceptual.document_pdf(name))}  # fmt: skip
                    done[("corpus", name)] = r
                    f.write(json.dumps(r) + "\n")
            root = Path(
                os.environ.get(
                    "LDW_WILD_CORPUS", Path.home() / ".cache/ldw/wild-corpus"
                )
            )
            sample = json.loads((HERE.parent / "corpus/wild/sample.json").read_text())[
                "files"
            ]
            todo = [
                e
                for e in sample
                if "standard" in e["sizes"] and ("wild", e["file"]) not in done
            ]
            start, n = time.time(), 0
            with ThreadPoolExecutor(args.jobs) as ex:
                for r in ex.map(lambda e: run_wild(e, root, args), todo):
                    done[("wild", r["doc"])] = r
                    f.write(json.dumps(r) + "\n")
                    f.flush()
                    n += 1
                    if n % 100 == 0:
                        print(
                            f"{n}/{len(todo)} wild files, {time.time() - start:.0f} s",
                            flush=True,
                        )
    table(list(done.values()))


if __name__ == "__main__":
    main()
