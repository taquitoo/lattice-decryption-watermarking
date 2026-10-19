#!/bin/sh
# The CI's test steps (DECISIONS.md F11), run inside the dev container, so a
# local run checks exactly what CI checks:
#   ./dev sh scripts/ci.sh fast       # every push: fast pytest tier, fast CTest
#   ./dev sh scripts/ci.sh nightly    # nightly: slow tiers, quick evaluation, coverage
set -eu
cd "$(dirname "$0")/.."

build_engine() {
    cmake -S engine -B build/container
    cmake --build build/container -j "$(nproc)"
}

case "${1:-}" in
fast)
    uv run pytest -q
    build_engine
    ctest --test-dir build/container -L fast --output-on-failure
    ;;
nightly)
    uv run pytest -q -m slow
    build_engine
    ctest --test-dir build/container -L slow --output-on-failure
    uv run python evaluation/run.py --quick
    uv run python scripts/coverage.py
    ;;
*)
    echo "usage: scripts/ci.sh fast|nightly" >&2
    exit 2
    ;;
esac
