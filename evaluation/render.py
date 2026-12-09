"""The render study behind the visibility budget B1 (DECISIONS.md G9).

Eq 12 (B0) bounds every coordinate at 3 sigma <= 0.15 pt because larger
deviations disturb glyph rendering and kerning pairs (PIC.pdf, Sec 7.2). The
Signal moves whole lines and blocks, not glyphs within a line, so its
line-level values may tolerate more; how much is a question of how visible
misaligned line starts and uneven line gaps are, which the paper does not
quantify. This script renders copies with a seeded Gaussian displacement of
growing RMS (no keys: split, add noise, inject, exactly as the client writes)
next to the original, for the user to judge, in two forms:

- "independent": every value moves on its own (shaping, the dither);
- "aligned": values the original aligns exactly (same axis and position)
  move together, one offset per group (the structure-preserving variant).

Outputs in build/evaluation/render/: per document and copy, page 1 at 100%
(96 dpi) and a crop at 400% (384 dpi), the same for the original, plus
render.json with the
coordinate measures of each copy (displacement RMS and 99.7% quantile in B0
units, raggedness of the original's aligned groups, line-gap variation).

    uv run python evaluation/render.py [--levels 0.05 0.1 0.15 0.2 0.3]
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
from common import RESULTS, log  # noqa: E402

OUT = RESULTS / "render"
LEVELS = [0.05, 0.1, 0.15, 0.2, 0.3]  # pt RMS; 0.05 = B0 (the watermark)
DOCUMENTS = ["writer-report", "latex-article", "integer", "PIC"]
CROP = (0.08, 0.06, 0.55, 0.30)  # fraction of the page: left, top, right, bottom


def document_pdf(name: str) -> bytes:
    import bench

    return bench.document_pdf(name)


def groups_of(values) -> list[list[int]]:
    """The original's exactly aligned groups: same axis, same position."""
    from snapping import _axis

    by = defaultdict(list)
    for i, v in enumerate(values):
        by[(_axis(v.operator, v.position), round(v.point, 6))].append(i)
    return [g for g in by.values() if len(g) > 1]


def displaced(pdf: bytes, rms: float, form: str, seed: int):
    """A copy with displacement of RMS `rms` pt, written as the client does."""
    from ldw import signal

    syntax, manifest, values = signal.split(pdf)
    rng = random.Random(seed)
    d = [rng.gauss(0, rms) for _ in values]
    if form == "aligned":
        # The groups are over the walk; a baseline zero (C14) is not a Signal
        # value and keeps its 0
        at = {w: j for j, w in enumerate(signal.signal_slots(manifest))}
        for g in groups_of(signal.signal_values(pdf)):
            shared = rng.gauss(0, rms)
            for i in g:
                if i in at:
                    d[at[i]] = shared
    return signal.inject(syntax, manifest, [v + x for v, x in zip(values, d)])


def measures(pdf: bytes, copy: bytes) -> dict:
    """Displacement from the original in B0 units, the spread inside the
    original's aligned groups, and the change of successive gaps."""
    from ldw import signal
    from snapping import _axis

    a, b = signal.signal_values(pdf), signal.signal_values(copy)
    P = np.array([v.point for v in a])
    Q = np.array([v.point for v in b])
    d = Q - P
    spread = []
    for g in groups_of(a):
        spread.extend(d[g] - d[g].mean())
    last: dict = {}
    gaps = []
    for i, v in enumerate(a):
        key = _axis(v.operator, v.position)
        if key in last:
            gaps.append(d[i] - d[last[key]])
        last[key] = i
    return {
        "rms_b0": float(np.sqrt(np.mean(d**2)) / 0.05),
        "q997_b0": float(np.quantile(np.abs(d), 0.997) / 0.15),
        "raggedness": float(np.sqrt(np.mean(np.square(spread)))) if spread else 0.0,
        "gap_variation": float(np.sqrt(np.mean(np.square(gaps)))) if gaps else 0.0,
    }


def save_crop(doc_bytes: bytes, path: Path) -> None:
    """Page 1's crop at 400% (384 dpi), at native resolution."""
    import pymupdf

    page = pymupdf.open(stream=doc_bytes, filetype="pdf")[0]
    r = page.rect
    x0, y0, x1, y1 = CROP
    clip = pymupdf.Rect(
        r.x0 + x0 * r.width,
        r.y0 + y0 * r.height,
        r.x0 + x1 * r.width,
        r.y0 + y1 * r.height,
    )
    page.get_pixmap(dpi=384, clip=clip, colorspace=pymupdf.csGRAY).save(path)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--levels", type=float, nargs="+", default=LEVELS)
    ap.add_argument("--documents", nargs="+", default=DOCUMENTS)
    args = ap.parse_args()
    import pymupdf

    OUT.mkdir(parents=True, exist_ok=True)
    report = {}
    for name in args.documents:
        pdf = document_pdf(name)
        copies, rows = {}, {}
        for form in ("independent", "aligned"):
            for k, rms in enumerate(args.levels):
                copy = displaced(pdf, rms, form, seed=1000 * k + (form == "aligned"))
                label = f"{form} {rms:g} pt RMS"
                copies[label] = copy
                rows[label] = measures(pdf, copy)
                page = pymupdf.open(stream=copy, filetype="pdf")[0]
                page.get_pixmap(dpi=96, colorspace=pymupdf.csGRAY).save(
                    OUT / f"{name}-{form}-{rms:g}.png"
                )
                save_crop(copy, OUT / f"{name}-{form}-{rms:g}-zoom.png")
        page = pymupdf.open(stream=pdf, filetype="pdf")[0]
        page.get_pixmap(dpi=96, colorspace=pymupdf.csGRAY).save(
            OUT / f"{name}-original.png"
        )
        save_crop(pdf, OUT / f"{name}-original-zoom.png")
        report[name] = rows
        log(f"render {name}: {len(copies)} copies")
    (OUT / "render.json").write_text(json.dumps(report, indent=1))
    for name, rows in report.items():
        for label, m in rows.items():
            print(
                f"{name:15} {label:26} rms/B0 {m['rms_b0']:5.2f}  q997/B0 "
                f"{m['q997_b0']:5.2f}  ragged {m['raggedness']:.3f}  "
                f"gaps {m['gap_variation']:.3f}"
            )


if __name__ == "__main__":
    main()
