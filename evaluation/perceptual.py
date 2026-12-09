"""A per-class render study for perceptual shaping.

Perceptual shaping would give each Signal value a public scale kappa_i, so a
coordinate the layout hides takes a larger shift and one that would show keeps
the 0.05 pt of BUDGET0 (Eq 12: 0.05 pt RMS, 99.7% within 0.15 pt). That needs
a visibility model per coordinate. This script defines classes of values that
are computable from the PDF at split time (the public `signal.signal_values`
API, C10, plus the page geometry), reports each class's share, and renders
copies where only one class moves, for the user to judge which classes stay
invisible at which RMS (BUDGET1, 0.2 pt RMS, is the opt-in ceiling studied
by render.py).

Classes (each value gets exactly one, in this order of precedence):

- furniture: the top or bottom text line of a page, with no other line
  within 1.5 leadings, at a height that recurs so on several pages (running
  headers, footers, page numbers), both axes;
- block: a `cm` translation (figures, images, placed Form XObjects);
- aligned-x: a text x equal (within 0.002 pt) to another text x on the page
  (left margins, indents, table columns);
- inline-x: an unaligned text x that continues a line (its y is on the
  previous text position's baseline, or within half the common leading):
  words and segments placed inside a line;
- isolated-x: any other text x (centred headings, a lone label);
- inline-y: a text y within half the common leading of the previous or the
  next text y on the page (the other segments of its line, sub- and
  superscripts, table rows): moving it breaks a baseline;
- leading-y: a text y whose step to the previous or next line equals a
  common line step of the document (within 1%): regular leading;
- other-y: any other text y (a line after a large gap, a heading, a lone
  line).

Copies are seeded noise, no keys: `signal.split`, a displacement on the
chosen class only, `signal.inject` (so the other values are written back
exactly, chains with error feedback, C7). The draws are the same at every
RMS (scaled), normalized so the RMS over the class's values on the rendered
page is exactly the level.

Outputs in build/perceptual-render/: shares.json, and per document and class
the rendered page at 100% (96 dpi) and a crop at 400% (384 dpi) chosen where
the class's displacement changes the most pixels, the original's alike,
render.json and viewer.html (from evaluation/perceptual_viewer.html).

    uv run python evaluation/perceptual.py shares
    uv run python evaluation/perceptual.py render [--levels ...] [--documents ...]
"""

from __future__ import annotations

import argparse
import bisect
import io
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
from common import ROOT, log  # noqa: E402

OUT = ROOT / "build" / "perceptual-render"
LEVELS = [0.05, 0.1, 0.15, 0.2, 0.3, 0.5]  # pt RMS; 0.05 = BUDGET0
RENDER_DOCUMENTS = ["writer-report", "latex-article", "PIC", "integer"]
SHARE_DOCUMENTS = [
    "latex-article",
    "xelatex-cjk",
    "lualatex-a0",
    "writer-report",
    "chromium-page",
    "reportlab-integer",
    "gs-redistilled",
    "cairo-slides",
    "scan",
    "PIC",
    "integer",
]
TOL = 0.002  # pt: equal positions (originals write 3 decimals, steps differ by 1e-3)
CROP = (0.47, 0.24)  # crop size, fraction of the page (as render.py)

CLASSES = {
    "furniture": (
        "Page furniture",
        "Running headers, footers and page numbers: text near the top or "
        "bottom edge that recurs at the same height on several pages. Both "
        "its x and y move.",
    ),
    "block": (
        "Blocks and figures",
        "The placement of figures, images and other drawn blocks (cm "
        "translations): the whole object moves, its contents stay intact.",
    ),
    "aligned-x": (
        "Aligned line starts",
        "The horizontal start of lines that share their x with other lines "
        "on the page: the left margin, paragraph indents, table columns. "
        "Moving them makes the margin ragged.",
    ),
    "inline-x": (
        "Segments inside a line",
        "The horizontal position of a word or segment that continues a line "
        "(after inline math, a font change, a kern): the gap before it "
        "widens or narrows.",
    ),
    "isolated-x": (
        "Unaligned line starts",
        "The horizontal start of lines aligned with nothing else on the "
        "page: centred headings and titles, lone labels.",
    ),
    "inline-y": (
        "Baselines inside a line",
        "The height of a segment that shares a baseline with its neighbours "
        "(the other parts of the same line, table rows, sub- and "
        "superscripts): the segment rises or sinks against its line.",
    ),
    "leading-y": (
        "Regular line spacing",
        "The height of a line whose distance to the previous or next line is "
        "the document's usual leading: the line spacing becomes uneven.",
    ),
    "other-y": (
        "Lines after a gap",
        "The height of lines with irregular space around them: headings, the "
        "first line after a figure or a large gap, lone lines.",
    ),
}


def document_pdf(name: str) -> bytes:
    import bench

    return bench.document_pdf(name)


def _is_x(v) -> bool:
    return v.position == (0 if v.operator in ("Td", "TD") else 4)


def page_of(pdf: bytes) -> list[int]:
    """The page of each Signal value, from the counts of growing prefixes of
    the document (the walk visits pages in order and each Form XObject at its
    first `Do`, so a prefix's walk is a prefix of the whole walk)."""
    import pikepdf

    from ldw import signal

    with pikepdf.open(io.BytesIO(pdf)) as src:
        n = len(src.pages)
        out = []
        done = 0
        for p in range(1, n + 1):
            dst = pikepdf.new()
            for page in src.pages[:p]:
                dst.pages.append(page)
            buf = io.BytesIO()
            dst.save(buf)
            c = signal.count(buf.getvalue())
            out.extend([p - 1] * (c - done))
            done = c
    return out


def page_heights(pdf: bytes) -> list[tuple[float, float]]:
    import pikepdf

    with pikepdf.open(io.BytesIO(pdf)) as src:
        return [(float(p.mediabox[1]), float(p.mediabox[3])) for p in src.pages]


def common_steps(steps: list[float]) -> tuple[list[float], float]:
    """The line steps that recur, and the leading. A step is common when at
    least max(3, 5%) of the non-zero steps lie within 1% of it; the leading
    is the step with the most such neighbours. Returns the sorted common
    steps (to compare others against) and the leading (0 if none)."""
    s = sorted(abs(x) for x in steps if abs(x) > TOL)
    need = max(3, 0.05 * len(s))
    out, leading, most = [], 0.0, 0
    for x in s:
        lo = bisect.bisect_left(s, x * 0.99)
        hi = bisect.bisect_right(s, x * 1.01)
        if hi - lo >= need:
            out.append(x)
        if hi - lo > most:
            leading, most = x, hi - lo
    return out, (leading if out else 0.0)


def _near(x: float, common: list[float]) -> bool:
    i = bisect.bisect_left(common, abs(x) * 0.99)
    return i < len(common) and common[i] <= abs(x) * 1.01


def classify(pdf: bytes):
    """(values, pages, classes, info): each Signal value's class."""
    from ldw import signal

    values = signal.signal_values(pdf)
    pages = page_of(pdf)
    assert len(pages) == len(values)
    npages = len(page_heights(pdf))
    cls: list[str | None] = [None] * len(values)

    # text instructions: (x index, y index) pairs in walk order, per page
    text = []
    pending = {}
    for v in values:
        if v.operator == "cm":
            cls[v.index] = "block"
            continue
        key = (v.operator, v.index - (0 if _is_x(v) else 1))
        if _is_x(v):
            pending[key] = v.index
        else:
            text.append((pending.pop(key, None), v.index))
    by_page = defaultdict(list)
    for xi, yi in text:
        by_page[pages[yi]].append((xi, yi))

    # line steps between successive text positions on a page
    steps = []
    for pairs in by_page.values():
        for (_, a), (_, b) in zip(pairs, pairs[1:]):
            steps.append(values[a].point - values[b].point)
    common, leading = common_steps(steps)
    half = 0.5 * leading if leading else TOL

    # furniture: the page's top or bottom line, apart from the rest, at a
    # height that recurs so on several pages
    ys = {
        p: sorted(values[yi].point for _, yi in pairs) for p, pairs in by_page.items()
    }

    def edge(yi):
        """The top or bottom line of its page, with no other line within 1.5
        leadings (a full page's last body line is one leading from the line
        above it)."""
        y, row = values[yi].point, ys[pages[yi]]
        if not (abs(y - row[0]) <= TOL or abs(y - row[-1]) <= TOL):
            return False
        gap = 1.5 * leading if leading else 0.0
        lo = bisect.bisect_left(row, y - gap)
        hi = bisect.bisect_right(row, y + gap)
        return all(abs(t - y) <= TOL for t in row[lo:hi])

    edges = [(xi, yi) for xi, yi in text if edge(yi)]
    edge_y = defaultdict(set)
    for _, yi in edges:
        edge_y[round(values[yi].point / TOL)].add(pages[yi])
    need = 2 if npages <= 3 else max(3, 0.25 * npages)
    for xi, yi in edges:
        b = round(values[yi].point / TOL)
        if len(set().union(*(edge_y.get(b + d, set()) for d in (-1, 0, 1)))) >= need:
            cls[yi] = "furniture"
            if xi is not None:
                cls[xi] = "furniture"

    for p, pairs in by_page.items():
        xs = sorted(values[xi].point for xi, _ in pairs if xi is not None)
        for j, (xi, yi) in enumerate(pairs):
            y = values[yi].point
            up = y - values[pairs[j - 1][1]].point if j else None
            down = values[pairs[j + 1][1]].point - y if j + 1 < len(pairs) else None
            near = [abs(d) < half for d in (up, down) if d is not None]
            if cls[yi] is None:
                if any(near):
                    cls[yi] = "inline-y"
                elif any(_near(d, common) for d in (up, down) if d is not None):
                    cls[yi] = "leading-y"
                else:
                    cls[yi] = "other-y"
            if xi is None or cls[xi] is not None:
                continue
            x = values[xi].point
            k = bisect.bisect_left(xs, x - TOL)
            shared = bisect.bisect_right(xs, x + TOL) - k > 1
            if shared:
                cls[xi] = "aligned-x"
            elif up is not None and abs(up) < half:
                cls[xi] = "inline-x"
            else:
                cls[xi] = "isolated-x"
    # an x without a y in the walk (`TD`'s ty is not in the Signal; an
    # unpaired operand): no line to align with, so it is an unaligned start
    unpaired = [i for i, c in enumerate(cls) if c is None]
    cls = [c or "isolated-x" for c in cls]
    info = {
        "unpaired_x": len(unpaired),
        "unpaired_index": unpaired,
        "pages": npages,
        "leading": round(leading, 3),
        "common_steps": sorted({round(c, 2) for c in common}),
    }
    return values, pages, cls, info


GLYPH_STEP = 1.0  # leadings: a median x step within a line below this is glyph-level
GLYPH_MIN = 3  # positions on the line, at least


def glyph_baselines(values, pages, cls, leading: float) -> list[int]:
    """The Baselines inside a line (inline-y) that sit on a glyph-positioned line.

    A line is a run of successive text positions on a page whose y stay within half the
    common leading of each other (as `classify`'s inline-y). It is glyph-positioned when it
    has at least GLYPH_MIN positions and the median step between successive x is below
    GLYPH_STEP leadings: a glyph is about half an em wide and the leading about 1.2 em, so
    glyph steps are about 0.4 leading, word or segment steps two or more. Keyless and
    computable at split time (the values and the document's own leading)."""
    if not leading:
        return []
    half = 0.5 * leading
    pending, rows = {}, defaultdict(list)  # rows: page -> [(x index or None, y index)]
    for v in values:
        if v.operator == "cm":
            continue
        key = (v.operator, v.index - (0 if _is_x(v) else 1))
        if _is_x(v):
            pending[key] = v.index
        else:
            rows[pages[v.index]].append((pending.pop(key, None), v.index))
    out = []
    for pairs in rows.values():
        line = []
        for j, pair in enumerate(pairs + [None]):
            near = (
                pair is not None
                and line
                and (abs(values[pair[1]].point - values[line[-1][1]].point) < half)
            )
            if near:
                line.append(pair)
                continue
            xs = [values[xi].point for xi, _ in line if xi is not None]
            steps = np.abs(np.diff(xs))
            if (
                len(line) >= GLYPH_MIN
                and len(steps)
                and np.median(steps) < GLYPH_STEP * leading
            ):
                out += [yi for _, yi in line if cls[yi] == "inline-y"]
            line = [pair] if pair is not None else []
    return sorted(out)


def shares(documents) -> dict:
    out = {}
    for name in documents:
        values, pages, cls, info = classify(document_pdf(name))
        c = Counter(cls)
        out[name] = {
            "M": len(values),
            **info,
            "counts": {k: c.get(k, 0) for k in CLASSES},
        }
        log(f"classified {name}: M = {len(values)}")
    return out


def print_shares(table: dict) -> None:
    keys = list(CLASSES)
    print(f"{'document':18} {'M':>6} " + " ".join(f"{k:>10}" for k in keys))
    total = Counter()
    for name, row in table.items():
        m = row["M"]
        total.update(row["counts"])
        cells = " ".join(f"{100 * row['counts'][k] / m:9.1f}%" for k in keys)
        print(f"{name:18} {m:6d} {cells}")


GRID_TOL = 1e-6  # pt (positions) or operand units: "exactly on the grid"


def _on(x: float, g: float) -> bool:
    return abs(x / g - round(x / g)) * g < GRID_TOL


def grid(documents) -> dict:
    """Per class, the share of the original's values that a rounding attack
    can restore exactly (keyless): the position (page points) on a whole,
    half or tenth point, and the written operand (PDF units, a `Td`
    difference for chained lines) an integer or a multiple of 0.1."""
    tests = {
        "pos 1": lambda v: _on(v.point, 1.0),
        "pos 0.5": lambda v: _on(v.point, 0.5),
        "pos 0.1": lambda v: _on(v.point, 0.1),
        "op 1": lambda v: _on(float(v.written), 1.0),
        "op 0.1": lambda v: _on(float(v.written), 0.1),
    }
    out = {}
    for name in documents:
        values, _pages, cls, _info = classify(document_pdf(name))
        row = {}
        for klass in CLASSES:
            vs = [v for v, c in zip(values, cls) if c == klass]
            row[klass] = {"count": len(vs)} | {
                t: (sum(f(v) for v in vs) / len(vs) if vs else None)
                for t, f in tests.items()
            }
        out[name] = {"M": len(values), "classes": row}
        log(f"grid {name}: M = {len(values)}")
    return out


# ---------------------------------------------------------------------------
# Rendering


def displaced(pdf, cls, pages, klass, page, rms, seed):
    """A copy where only the class's values move, normalized so the RMS over
    the class's values on `page` is exactly `rms` (the same draws at every
    level). `cls` and `pages` are over the walk; the displacement returned is
    over the Signal (C14: the baseline zeros keep their 0 and follow their
    line, as the client writes them). Returns (copy, displacement)."""
    from ldw import signal

    syntax, manifest, signal_ = signal.split(pdf)
    slots = signal.signal_slots(manifest)
    rng = random.Random(seed)
    z = np.array([rng.gauss(0, 1) if cls[i] == klass else 0.0 for i in slots])
    on = np.array([cls[i] == klass and pages[i] == page for i in slots])
    z /= np.sqrt(np.mean(z[on] ** 2))
    d = rms * z
    return signal.inject(syntax, manifest, list(np.array(signal_) + d)), d


def _gray(doc: bytes, page: int, dpi: int, clip=None) -> np.ndarray:
    import pymupdf

    pg = pymupdf.open(stream=doc, filetype="pdf")[page]
    pm = pg.get_pixmap(dpi=dpi, clip=clip, colorspace=pymupdf.csGRAY)
    return np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.stride)[
        :, : pm.width
    ]


def best_crop(pdf: bytes, copy: bytes, page: int):
    """The crop window (CROP of the page) where the copy differs most."""
    import pymupdf

    a = _gray(pdf, page, 72).astype(int)
    b = _gray(copy, page, 72).astype(int)
    diff = (np.abs(a - b) > 24).astype(np.int64)
    h, w = diff.shape
    ch, cw = int(CROP[1] * h), int(CROP[0] * w)
    s = np.zeros((h + 1, w + 1), np.int64)
    s[1:, 1:] = diff.cumsum(0).cumsum(1)
    win = s[ch:, cw:] - s[:-ch, cw:] - s[ch:, :-cw] + s[:-ch, :-cw]
    if win.max() == 0:  # nothing changed: the upper left (render.py's place)
        y, x = int(0.06 * h), int(0.08 * w)
    else:
        y, x = np.unravel_index(int(win.argmax()), win.shape)
        # centre the window on the changed pixels it holds
        ys, xs = np.nonzero(diff[y : y + ch, x : x + cw])
        y = int(np.clip(y + ys.mean() - ch / 2, 0, h - ch))
        x = int(np.clip(x + xs.mean() - cw / 2, 0, w - cw))
    r = pymupdf.open(stream=pdf, filetype="pdf")[page].rect
    sx, sy = r.width / w, r.height / h
    return pymupdf.Rect(
        r.x0 + x * sx, r.y0 + y * sy, r.x0 + (x + cw) * sx, r.y0 + (y + ch) * sy
    )


def save_page(doc: bytes, page: int, path: Path, clip=None) -> None:
    import pymupdf

    pg = pymupdf.open(stream=doc, filetype="pdf")[page]
    dpi = 384 if clip is not None else 96
    pg.get_pixmap(dpi=dpi, clip=clip, colorspace=pymupdf.csGRAY).save(path)


def choose_page(cls, pages, klass, default: int) -> int | None:
    count = Counter(p for c, p in zip(cls, pages) if c == klass)
    if not count:
        return None
    best = max(count.values())
    if count.get(default, 0) >= 0.7 * best:
        return default
    return min(p for p, n in count.items() if n == best)


DEFAULT_PAGE = {"writer-report": 0, "latex-article": 1, "PIC": 1, "integer": 0}


def render(documents, levels, classes=None) -> dict:
    """Render each document's classes (all, or `classes`); the result is merged
    into an existing render.json, so documents can be added one run at a time."""
    from ldw import signal

    OUT.mkdir(parents=True, exist_ok=True)
    existing = OUT / "render.json"
    report = json.loads(existing.read_text()) if existing.is_file() else {}
    for name in documents:
        pdf = document_pdf(name)
        values, pages, cls, info = classify(pdf)
        default = DEFAULT_PAGE.get(name, 0)
        doc = report.get(name) or {"M": len(values), "classes": {}}
        for ci, klass in enumerate(CLASSES):
            if classes and klass not in classes:
                continue
            page = choose_page(cls, pages, klass, default)
            n_doc = sum(c == klass for c in cls)
            if page is None:
                doc["classes"][klass] = {"count": 0}
                continue
            seed = 7919 * (ci + 1) + sum(map(ord, name))
            top, _ = displaced(pdf, cls, pages, klass, page, max(levels), seed)
            clip = best_crop(pdf, top, page)
            save_page(pdf, page, OUT / f"{name}-{klass}-original.png")
            save_page(pdf, page, OUT / f"{name}-{klass}-original-zoom.png", clip)
            # Measured over the Signal values (C14: a baseline zero follows
            # its line and is not a coordinate of its own)
            slots = signal.signal_slots(signal.split(pdf)[1])
            on = [cls[i] == klass and pages[i] == page for i in slots]
            rows = {}
            for rms in levels:
                copy, d = displaced(pdf, cls, pages, klass, page, rms, seed)
                save_page(copy, page, OUT / f"{name}-{klass}-{rms:g}.png")
                save_page(copy, page, OUT / f"{name}-{klass}-{rms:g}-zoom.png", clip)
                # displacement as written back (rounding included)
                got = np.array([v.point for v in signal.signal_values(copy)])[slots]
                ref = np.array([v.point for v in values])[slots]
                moved = (got - ref)[on]
                rest = np.abs((got - ref)[[cls[i] != klass for i in slots]])
                rows[f"{rms:g}"] = {
                    "rms": float(np.sqrt(np.mean(moved**2))),
                    "max": float(np.max(np.abs(moved))),
                    "others_max": float(rest.max()) if rest.size else 0.0,
                }
            doc["classes"][klass] = {
                "count": n_doc,
                "on_page": int(sum(on)),
                "page": page + 1,
                "crop": [round(c, 1) for c in clip],
                "levels": rows,
            }
            log(f"render {name} {klass}: page {page + 1}, {sum(on)} values")
        report[name] = doc
    (OUT / "render.json").write_text(json.dumps(report, indent=1))
    return report


def viewer(levels) -> Path:
    """viewer.html next to the PNGs, from perceptual_viewer.html."""
    report = json.loads((OUT / "render.json").read_text())
    page = (Path(__file__).parent / "perceptual_viewer.html").read_text()
    for key, data in (
        ("RENDER", report),
        ("CLASSES", CLASSES),
        ("LEVELS", [f"{x:g}" for x in levels]),
    ):
        page = page.replace(f"/*{key}*/null", json.dumps(data))
    path = OUT / "viewer.html"
    path.write_text(page)
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=["shares", "grid", "render"])
    ap.add_argument("--levels", type=float, nargs="+", default=LEVELS)
    ap.add_argument("--documents", nargs="+")
    ap.add_argument("--classes", nargs="+", choices=CLASSES, help="render only these")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.what == "shares":
        table = shares(args.documents or SHARE_DOCUMENTS)
        (OUT / "shares.json").write_text(json.dumps(table, indent=1))
        print_shares(table)
    elif args.what == "grid":
        table = grid(args.documents or SHARE_DOCUMENTS)
        (OUT / "grid.json").write_text(json.dumps(table, indent=1))
    else:
        render(args.documents or RENDER_DOCUMENTS, args.levels, args.classes)
        log(f"viewer: {viewer(args.levels)}")


if __name__ == "__main__":
    main()
