"""How exposed are real layouts to snapping? (TODO.md, "Resist rounding to
round originals without visible cost" and "The protection is still
detectable from the content streams")

    uv run python evaluation/exposure.py

For each corpus PDF (corpus/manifest.json), measures how many Signal values an
attacker could predict without any key, i.e. restore by snapping a copy:
values on a coarse grid (whole points, tenths of a point), x positions shared
by several values (aligned line starts), and text-line steps equal to their
chain's most common step (constant leading). Also compares the decimals the
producer wrote with the decimals the client writes after decryption (the
written-precision giveaway, DECISIONS.md C7). Measurements only: no keys, no
engine. Writes build/evaluation/exposure.json and prints a table.
"""

from __future__ import annotations

import io
import json
import random
import statistics
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

import pikepdf

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import CORPUS, RESULTS, log  # noqa: E402

from ldw import signal  # noqa: E402

TOL = 1e-6  # pt: below the written precision, so "on a grid" means exactly


def _on_grid(p: float, step: float) -> bool:
    return abs(p / step - round(p / step)) * step < TOL


def _decimals(operand) -> int:
    if isinstance(operand, Decimal):
        return max(0, -operand.as_tuple().exponent)
    return 0


def _axis(operator: str, operand: int) -> str:
    if operator in ("Td", "TD"):
        return "x" if operand == 0 else "y"
    return "x" if operand == 4 else "y"  # cm, Tm: e, f


def measure(pdf_bytes: bytes) -> dict:
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        streams, slots = signal._walk(pdf)
        positions = signal._positions(streams, slots)
        operators = [streams[s.stream].instructions[s.instruction][1] for s in slots]
        written = [_decimals(signal._operands(streams, s)[s.operand]) for s in slots]
        operand_values = [float(signal._operands(streams, s)[s.operand]) for s in slots]
    m = len(slots)
    axes = [_axis(str(op), s.operand) for op, s in zip(operators, slots)]
    whole = [_on_grid(p, 1.0) for p in positions]
    tenth = [_on_grid(p, 0.1) for p in positions]
    xs = Counter(round(p, 4) for p, a in zip(positions, axes) if a == "x")
    shared_x = [a == "x" and xs[round(p, 4)] > 1 for p, a in zip(positions, axes)]
    # Constant leading: a chained y operand (a relative Td step) equal to the
    # most common step of the document
    steps = [
        round(v, 4)
        for v, a, s in zip(operand_values, axes, slots)
        if a == "y" and s.prev is not None
    ]
    common_step = Counter(steps).most_common(1)[0][0] if steps else None
    constant_step = [
        a == "y" and s.prev is not None and round(v, 4) == common_step
        for v, a, s in zip(operand_values, axes, slots)
    ]
    predictable = [any(t) for t in zip(tenth, shared_x, constant_step)]

    # What the client writes after decryption (C7: a step of 1e-6 to 1e-5 pt):
    # the values plus a stand-in watermark of 0.05 pt (seeded)
    syntax, manifest, values = signal.split(pdf_bytes)
    rng = random.Random(5)
    noisy = [v + rng.gauss(0, 0.05) for v in values]
    injected = signal.inject(syntax, manifest, noisy)
    with pikepdf.open(io.BytesIO(injected)) as pdf:
        streams, slots2 = signal._walk(pdf)
        ours = [_decimals(signal._operands(streams, s)[s.operand]) for s in slots2]

    def frac(flags):
        return round(sum(flags) / m, 4) if m else None

    return {
        "M": m,
        "whole_points": frac(whole),
        "tenth_points": frac(tenth),
        "shared_x": frac(shared_x),
        "constant_leading": frac(constant_step),
        "predictable": frac(predictable),
        "producer_decimals": {
            "median": statistics.median(written) if written else None,
            "max": max(written) if written else None,
        },
        "client_decimals": {
            "median": statistics.median(ours) if ours else None,
            "max": max(ours) if ours else None,
        },
    }


def main() -> None:
    manifest = json.loads((CORPUS / "manifest.json").read_text())
    rows = {}
    for name, entry in manifest["documents"].items():
        if entry["signal_count"] <= 50:
            continue  # the scan: nothing to measure
        rows[name] = {
            "producer": entry["producer"],
            **measure((CORPUS / entry["file"]).read_bytes()),
        }
        r = rows[name]
        log(
            f"{name:18} M={r['M']:>6} whole {r['whole_points']:.3f} "
            f"tenth {r['tenth_points']:.3f} shared-x {r['shared_x']:.3f} "
            f"leading {r['constant_leading']:.3f} predictable {r['predictable']:.3f} "
            f"decimals {r['producer_decimals']} -> {r['client_decimals']}"
        )
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "exposure.json").write_text(json.dumps(rows, indent=1))
    log(f"wrote {RESULTS / 'exposure.json'}")


if __name__ == "__main__":
    main()
