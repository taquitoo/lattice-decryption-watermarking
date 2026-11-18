"""Check the documents against the code: the parts of "keep the repository
coherent" that a script can check.

    uv run python scripts/check_docs.py      # prints each problem; exit 1 if any

1. Every pytest function and every C++ test area is named in docs/TESTS.md.
2. Every DECISIONS id used in the code and the guidance files (A15, C7, ...)
   is a heading of docs/DECISIONS.md.
3. Every experiment label used in the guidance files (X1, X2, ...) is a
   section of docs/EVALUATION.md, unless it is in RETIRED.

It does not replace reading the documents after a change: it catches a test
without a description and a reference to something that does not exist.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Tokens that look like a DECISIONS id and are not one, with what they are
NOT_DECISIONS = {
    "B0",  # the old name of BUDGET0 in evaluation/bench.py and render.py
    "A0",  # the paper size (corpus: lualatex-a0)
    "D0",  # the structure check behind C12 (evaluation/structure.py)
}
# Experiment labels with no section in EVALUATION.md, on purpose: X9 is on
# the unmerged branch feature/non-derived-report, X14 was retired on
# 2026-11-10 (the robustness harness, DECISIONS.md G9)
RETIRED = {"X9", "X14"}

TEST_GLOBS = ("middleware/tests/test_*.py", "engine/python/tests/test_*.py")
ID_GLOBS = (
    "engine/include/*.hpp",
    "engine/src/*.cpp",
    "engine/python/*.cpp",
    "engine/tests/*.cpp",
    "engine/tests/*.hpp",
    "middleware/ldw/*.py",
    "evaluation/*.py",
    "CLAUDE.md",
    "*/CLAUDE.md",
    "README.md",
    "docs/THREAT_MODEL.md",
)
LABEL_GLOBS = (
    "CLAUDE.md",
    "*/CLAUDE.md",
    "README.md",
    "evaluation/README.md",
    "docs/THREAT_MODEL.md",
)

_TEST = re.compile(r"^def (test_\w+)", re.M)
_ID = re.compile(r"(?<![\w.#/-])([A-G]\d{1,2})(?![\w-])")
_LABEL = re.compile(r"(?<![\w.#/-])(X\d{1,2})(?![\w-])")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _files(root: Path, globs) -> list[Path]:
    return sorted(p for g in globs for p in root.glob(g) if p.is_file())


def problems(root: Path = ROOT) -> list[str]:
    """One line per inconsistency; empty when the documents match the code.
    A missing file or directory is skipped."""
    out: list[str] = []
    tests = _read(root / "docs/TESTS.md")
    for path in _files(root, TEST_GLOBS):
        for name in _TEST.findall(_read(path)):
            if name not in tests:
                out.append(
                    f"{path.relative_to(root)}: {name} is not described in "
                    "docs/TESTS.md"
                )
    for path in _files(root, ("engine/tests/test_*.cpp",)):
        if path.stem not in tests:
            out.append(
                f"{path.relative_to(root)}: {path.stem} is not described in "
                "docs/TESTS.md"
            )

    decisions = set(
        re.findall(r"^### ([A-G]\d{1,2})\.", _read(root / "docs/DECISIONS.md"), re.M)
    )
    for path in _files(root, ID_GLOBS):
        for name in sorted(set(_ID.findall(_read(path))) - decisions - NOT_DECISIONS):
            out.append(
                f"{path.relative_to(root)}: {name} is not an entry of "
                "docs/DECISIONS.md"
            )

    sections = set(
        re.findall(r"^## (X\d{1,2})\.", _read(root / "docs/EVALUATION.md"), re.M)
    )
    for path in _files(root, LABEL_GLOBS):
        for name in sorted(set(_LABEL.findall(_read(path))) - sections - RETIRED):
            out.append(
                f"{path.relative_to(root)}: {name} is not a section of "
                "docs/EVALUATION.md"
            )
    return out


def main() -> int:
    found = problems()
    for line in found:
        print(line)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
