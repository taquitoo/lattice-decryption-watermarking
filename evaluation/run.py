"""Run the evaluation experiments and save their results (DECISIONS.md G1).

    uv run python evaluation/run.py                 # X1-X6, full sizes
    uv run python evaluation/run.py --quick         # small sizes, a smoke test
    uv run python evaluation/run.py --only X2 X3    # selected experiments
    uv run python evaluation/run.py --only X7       # the calibration (~45 min)
    uv run python evaluation/run.py --only X8       # coalition bounds (~30 min)
    uv run python evaluation/run.py --only X10      # written precision (~15 min)
    uv run python evaluation/run.py --only X11      # blind snapping (~35 min)
    uv run python evaluation/run.py --only X12      # detectability (~4 h with the wild sample)
    uv run python evaluation/run.py --only X13      # multi-block estimate (~1 h)
    uv run python evaluation/run.py --only X16      # performance (~10 min)
    uv run python evaluation/figures.py             # figures from the results

Results go to build/evaluation/<experiment>.json. The default run takes about
20 minutes, mostly the 306 user keys (~0.75 s each at N = 2^15) and X2's three
datasets. X7 keeps its 1,000 users in build/evaluation/X7-store between runs.
X7, X8, X10, X11, X13 and X16 run only when named (X8, X10, X11, X13 and X16 are in
the default --quick run, so the nightly smoke test covers them). X10 and X11 keep their
20 users in build/evaluation/X10-store and X11-store. X12 runs only when
named, not even in --quick (it needs the wild corpus, corpus/wild/fetch.py;
without it, only the corpus part runs); its wild results are kept in
build/evaluation/X12-wild.jsonl, so a rerun resumes.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ldw_engine import Engine  # noqa: E402

import detectability  # noqa: E402
import experiments  # noqa: E402
import multiblock  # noqa: E402
import performance  # noqa: E402
import snapping  # noqa: E402
from common import RESULTS, Population, log, save  # noqa: E402

FULL = {
    "X1": {
        "Ms": [16, 64, 256, 1024, 4096, 16384, 65536],
        "innocents": 50,
        "records": 5,
    },
    "X2": {
        "deltas": [0.01, 0.03, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 1, 1.5, 2]
        + [3, 4, 6, 8, 12, 16],
        "innocents": 50,
        "records": 3,
    },
    "X3": {
        "Ms": [4096, 16384],
        "cs": [1, 2, 4, 8, 16, 32, 64, 96, 128, 192, 256],
        "innocents": 50,
        "records": 2,
    },
    # Not in the default run (about 10 minutes): run with --only X3b. Noise
    # RMS in units of sigma_w (0: plain averaging, the control)
    "X3b": {
        "Ms": [1024, 4096, 16384],
        "cs": [1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64],
        "noises": [0, 0.5, 1, 2],
        "innocents": 50,
        "records": 3,
    },
    "X4": {"users": 20},
    "X5": {"users": 20, "amplitudes": [0, 0.25, 0.5, 0.75, 1, 1.5, 2], "records": 3},
    "X6": {"blocks": 80, "per_block": 50, "users": 20},
    # Not in the default run (about 45 minutes): run with --only X7
    "X7": {"users": 1000, "Ms": [256, 4096], "records": 40, "coalition": 4},
    # Not in the default run (about 30 minutes): run with --only X8. Factors
    # of c*: dense around c*/4 (0.25) and around c* (1)
    "X8": {
        "Ms": [1024, 4096],
        "factors": [0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5, 0.6, 0.75]
        + [0.85, 0.95, 1, 1.05, 1.15, 1.3, 1.5],
        "users": 200,
        "records": 100,
    },
    # Not in the default run (about 15 minutes): run with --only X10.
    # Documents with M < 500 get small_records records
    "X10": {"users": 20, "records": 6, "small_records": 15},
    # Not in the default run: run with --only X11. Documents with M < 500
    # get small_records records
    "X11": {"users": 20, "records": 3, "small_records": 5},
    # Not in any default run (about 4 h with the wild standard sample): run
    # with --only X12
    "X12": {"users": 3, "wild_jobs": 2},
    # Not in the default run (about 1 hour): run with --only X13
    "X13": {"blocks": [1, 1.5, 2, 3, 5], "users": 128, "records": 100, "coalition": 16},
    # Not in the default run (about 10 minutes, and timings want a quiet
    # machine): run with --only X16
    "X16": {
        "repeats": 30,
        "users": 5,
        "documents": ["xelatex-cjk", "writer-report", "latex-article", "PIC"],
        "threads": [1, None],
    },
}
QUICK = {
    "X1": {"Ms": [64, 1024], "innocents": 5, "records": 1},
    "X2": {"deltas": [0.1, 2], "innocents": 5, "records": 1},
    "X3": {"Ms": [1024], "cs": [1, 2, 4], "innocents": 5, "records": 1},
    "X3b": {"Ms": [1024], "cs": [1, 4], "noises": [1], "innocents": 5, "records": 1},
    "X4": {"users": 4},
    "X5": {"users": 4, "amplitudes": [0, 1], "records": 1},
    "X6": {"blocks": 8, "per_block": 50, "users": 4},
    "X7": {"users": 8, "Ms": [256], "records": 2, "coalition": 2},
    "X8": {
        "Ms": [256],
        "factors": [0.25, 1],
        "users": 12,
        "records": 2,
        "min_innocents": 4,
    },
    "X10": {
        "users": 4,
        "records": 1,
        "small_records": 1,
        "documents": ["cairo-slides", "writer-report", "scan"],
    },
    "X11": {
        "users": 4,
        "records": 1,
        "small_records": 1,
        "documents": ["cairo-slides", "writer-report"],
        "attacks": "quick",
    },
    "X12": {
        "users": 1,
        "documents": ["latex-article", "writer-report"],
        "wild_jobs": 2,
        "wild_limit": 20,
    },
    "X13": {"blocks": [1.5], "users": 6, "records": 2, "coalition": 3},
    "X16": {
        "repeats": 2,
        "users": 2,
        "documents": ["writer-report"],
        "threads": [None],
    },
}
DEFAULT = [
    x for x in FULL if x not in ("X3b", "X7", "X8", "X10", "X11", "X12", "X13", "X16")
]
QUICK_DEFAULT = [x for x in FULL if x not in ("X7", "X12")]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--quick", action="store_true", help="small sizes")
    parser.add_argument("--only", nargs="+", choices=list(FULL))
    args = parser.parse_args()
    if args.only is None:
        args.only = QUICK_DEFAULT if args.quick else DEFAULT
    sizes = QUICK if args.quick else FULL
    suffix = "-quick" if args.quick else ""

    start = time.time()
    pop = Population(Engine())
    log(f"engine: {pop.engine.config}")
    if "X1" in args.only:
        save("X1" + suffix, experiments.separation(pop, **sizes["X1"]))
    if "X2" in args.only:
        data = experiments.datasets()
        save("X2" + suffix, experiments.quantization(pop, data, **sizes["X2"]))
    if "X3" in args.only:
        save("X3" + suffix, experiments.collusion(pop, **sizes["X3"]))
    if "X3b" in args.only:
        save("X3b" + suffix, experiments.collusion_noise(pop, **sizes["X3b"]))
    if "X4" in args.only:
        store = RESULTS / ("X4-store" + suffix)
        shutil.rmtree(store, ignore_errors=True)
        result = experiments.pdf_attacks(store, **sizes["X4"])
        shutil.rmtree(store, ignore_errors=True)
        save("X4" + suffix, result)
    if "X5" in args.only:
        store = RESULTS / ("X5-store" + suffix)
        shutil.rmtree(store, ignore_errors=True)
        save("X5" + suffix, experiments.dither(store, **sizes["X5"]))
        shutil.rmtree(store, ignore_errors=True)
    if "X6" in args.only:
        save("X6" + suffix, experiments.invisible_offsets(pop, **sizes["X6"]))
    if "X7" in args.only:
        # The users are kept between runs: generating 1,000 keys takes ~15 min
        store = RESULTS / ("X7-store" + suffix)
        save("X7" + suffix, experiments.calibration(store, **sizes["X7"]))
    if "X8" in args.only:
        save("X8" + suffix, experiments.coalition_bounds(pop, **sizes["X8"]))
    if "X10" in args.only:
        # The full run keeps its 20 users in build/evaluation/X10-store
        store = RESULTS / ("X10-store" + suffix)
        if args.quick:
            shutil.rmtree(store, ignore_errors=True)
        save("X10" + suffix, experiments.written_precision(store, **sizes["X10"]))
        if args.quick:
            shutil.rmtree(store, ignore_errors=True)
    if "X11" in args.only:
        # The full run keeps its 20 users in build/evaluation/X11-store
        store = RESULTS / ("X11-store" + suffix)
        if args.quick:
            shutil.rmtree(store, ignore_errors=True)
        save("X11" + suffix, snapping.snapping(store, **sizes["X11"]))
        if args.quick:
            shutil.rmtree(store, ignore_errors=True)
    if "X12" in args.only:
        # The wild part resumes from build/evaluation/X12-wild<suffix>.jsonl
        store = RESULTS / ("X12-store" + suffix)
        save(
            "X12" + suffix,
            detectability.experiment(store, suffix=suffix, **sizes["X12"]),
        )
    if "X13" in args.only:
        save("X13" + suffix, multiblock.multiblock(pop, **sizes["X13"]))
    if "X16" in args.only:
        store = RESULTS / ("X16-store" + suffix)
        save("X16" + suffix, performance.performance(store, **sizes["X16"]))
    log(f"total {time.time() - start:.0f} s")


if __name__ == "__main__":
    main()
