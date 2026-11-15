#!/bin/sh
# The CI's test steps (DECISIONS.md F11), run inside the dev container, so a
# local run checks exactly what CI checks:
#   ./dev sh scripts/ci.sh fast       # every push: fast pytest tier, fast CTest
#   ./dev sh scripts/ci.sh nightly    # nightly: slow tiers, quick evaluation, coverage
#   ./dev sh scripts/ci.sh wild       # weekly: the wild corpus's small sample (F13)
set -eu
cd "$(dirname "$0")/.."

build_engine() {
    cmake -S engine -B build/container
    cmake --build build/container -j "$(nproc)"
}

case "${1:-}" in
fast)
    uv run python scripts/check_docs.py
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
wild)
    # Downloaded fresh on every run and never cached or uploaded: the PDFs
    # belong to their owners (corpus/wild/README.md)
    export LDW_WILD_CORPUS="${LDW_WILD_CORPUS:-$PWD/build/wild-data}"
    uv run python corpus/wild/fetch.py --sample small
    uv run python corpus/wild/run.py --sample small --jobs 2 --strict
    ;;
*)
    echo "usage: scripts/ci.sh fast|nightly|wild" >&2
    exit 2
    ;;
esac
