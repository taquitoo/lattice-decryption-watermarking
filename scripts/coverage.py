"""Measure test coverage of the engine and the middleware (DECISIONS.md F10).

    uv run python scripts/coverage.py            # fast tiers (about 2 min)
    uv run python scripts/coverage.py --all      # also the slow tiers

Builds the engine with gcov instrumentation (`-DLDW_COVERAGE=ON`, Debug) in
build/coverage, runs the C++ tests (CTest) and the Python tests (pytest), and
writes:

- build/coverage/engine.txt, engine.html: line and branch coverage of
  engine/src, engine/include and engine/python/module.cpp (gcovr), counting
  what both the C++ tests and the Python tests execute, since the middleware
  reaches the engine through the bindings;
- build/coverage/python.txt, python-html/: coverage of middleware/ldw
  (coverage.py, through pytest-cov), with branches.

The Python tests import the instrumented module: a small launcher removes
scikit-build-core's editable import hook (which always loads the venv's
module) and puts a copy of the ldw_engine package with the instrumented
`_native` first on sys.path. Exits non-zero if any test fails; the reports
are still written.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build" / "coverage"
PKG = BUILD / "pkg" / "ldw_engine"

# Runs pytest with the instrumented ldw_engine; argv[1] is the package's parent
LAUNCHER = """
import sys
sys.meta_path[:] = [f for f in sys.meta_path
                    if not type(f).__module__.startswith("_editable_skbc_ldw_engine")]
sys.path.insert(0, sys.argv[1])
import pytest
sys.exit(pytest.main(sys.argv[2:]))
"""


def run(cmd: list, **kw) -> int:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run(cmd, cwd=ROOT, **kw).returncode


def build() -> None:
    if run(
        [
            "cmake",
            "-S",
            "engine",
            "-B",
            BUILD,
            "-DCMAKE_BUILD_TYPE=Debug",
            "-DLDW_COVERAGE=ON",
            "-DLDW_BUILD_PYTHON=ON",
            "-DBUILD_EXAMPLES=OFF",
            f"-DPython_EXECUTABLE={sys.executable}",
        ]
    ):
        sys.exit("cmake configure failed")
    if run(["cmake", "--build", BUILD, "-j"]):
        sys.exit("cmake build failed")
    for counters in BUILD.rglob("*.gcda"):  # start from zero
        counters.unlink()


def shadow_package() -> None:
    """A copy of ldw_engine whose _native is the instrumented build."""
    if PKG.exists():
        shutil.rmtree(PKG)
    PKG.mkdir(parents=True)
    src = ROOT / "engine" / "python" / "ldw_engine"
    for f in src.iterdir():
        if f.suffix in (".py", ".pyi", ".typed"):
            shutil.copy(f, PKG / f.name)
    (module,) = BUILD.glob("_native*.so")
    shutil.copy(module, PKG / module.name)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--all", action="store_true", help="also run the slow tiers")
    args = ap.parse_args()

    build()
    shadow_package()
    failed = []
    ctest = ["ctest", "--test-dir", BUILD, "--output-on-failure", "-j4"]
    if run(ctest if args.all else [*ctest, "-L", "fast"]):
        failed.append("ctest")
    pytest = [
        sys.executable,
        "-c",
        LAUNCHER,
        PKG.parent,
        "-q",
        "-p",
        "pytest_cov",
        "--cov=ldw",
        "--cov-branch",
        f"--cov-report=html:{BUILD / 'python-html'}",
        "--cov-report=",
        *(["-m", ""] if args.all else []),
    ]
    env = dict(os.environ, COVERAGE_FILE=str(BUILD / ".coverage"))
    if run(pytest, env=env):
        failed.append("pytest")

    with open(BUILD / "python.txt", "w") as out:
        run(
            [sys.executable, "-m", "coverage", "report", "-m", "--skip-covered"],
            env=env,
            stdout=out,
        )
    gcovr = [
        sys.executable,
        "-m",
        "gcovr",
        "--root",
        ROOT,
        "--object-directory",
        BUILD,
        "--filter",
        "engine/src/",
        "--filter",
        "engine/include/",
        "--filter",
        "engine/python/module.cpp",
        "--exclude-throw-branches",
        "--exclude-unreachable-branches",
        "--txt",
        BUILD / "engine.txt",
        "--txt-metric",
        "line",
        "--html-details",
        BUILD / "engine.html",
        "--print-summary",
        BUILD,
    ]
    run(gcovr)
    print((BUILD / "engine.txt").read_text())
    print((BUILD / "python.txt").read_text())
    if failed:
        sys.exit(f"tests failed: {', '.join(failed)} (reports written)")


if __name__ == "__main__":
    main()
