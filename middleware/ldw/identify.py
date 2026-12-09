"""Which stored document a leaked PDF is (DECISIONS.md D16, D17).

The structural fingerprint (D5) recognizes a leak only while its content
streams keep the original's operators; a re-distilled copy ("print to PDF",
pdftocairo, mutool convert) rewrites them, and still shows the same page at
the same positions. Two fingerprints that do not depend on the operators are
stored for every document at encrypt time and scored against a leak:

- the layout fingerprint (method "layout", opt-in since 2026-12-07, D16): page count,
  page sizes and, per page, the absolute positions where text is shown,
  rounded to 1 pt. It is computed by a walk over the content streams like
  signal.py's, with full matrices (that walk keeps only their linear parts);
  no new dependency, and no text extraction (works without ToUnicode maps).
- the rendered-page hash (method "render", D17): a 64-bit perceptual hash
  (DCT pHash) of each page rendered at low resolution with pdfium
  (pypdfium2). Opt-in for comparison; not in the default chain.

trace.py computes neither by default (no leak fingerprint);
`ldw trace --identify layout|render` only names the probable document when
no trace accuses, above all when the leak has no candidate (a re-distilled
copy). Neither chooses or orders the documents traced (D16: they are traced
in order of their difference from the leak's values).

Both only rank stored documents: a score near 1 says "this leak shows that
document's pages", a low one only that this method does not recognize it.
Nothing here excludes a document, so a stripped or altered value can only
fail to help.

The positions are those of the first text-showing operator after each move
of the text position (Td, TD, T*, Tm, BT, ', "; a cm or q/Q inside a text
object): the walk knows no glyph widths, so a show that follows another show
without a move is skipped. A re-distiller that draws every glyph run (or
every glyph) at its own absolute position adds points; one that merges a
line's runs into one show removes some. A page pair is scored by the share
of points with a counterpart in the other page, counted over the smaller
of the two pages (the stored points found, over the stored or the leak's
count), times the share of text rows (baselines, which survive both) the
two pages have in common, which tells apart documents built from one
template that differ in their number of lines.
"""

from __future__ import annotations

import io
import math
import uuid

import pikepdf

LAYOUT_FORMAT = 1
RENDER_FORMAT = 1
METHODS = ("layout", "render")

# Positions are rounded to this grid (pt). The watermark moves a position by
# at most ~0.3 pt (5 sigma_w; more under a shaping map, C13), so a rounded
# value can cross a boundary: matching accepts the neighbouring cells
# (any two positions less than 1 pt apart match)
GRID = 1.0
# Stored points per page at most (an even subsample of the sorted points
# beyond that): bounds the record and the scoring time; recall is a mean,
# so a subsample estimates it
MAX_POINTS = 1024
# Page sizes closer than this (pt, each side) are the same size; a different
# size halves the page's similarity (a re-distiller may change the boxes)
SIZE_TOLERANCE = 2.0
# Pages compared beyond the diagonal: a leak with pages deleted or added is
# still aligned (the band also widens by the page count difference)
BAND = 4
# A page pair at or above this similarity explains the leak's page
PAGE_MATCH = 0.5
# A document scoring at or above this is a plausible identification
PLAUSIBLE = 0.5
# Walk limits for Form XObjects drawn inside Form XObjects
_MAX_DEPTH = 12

# Rendered-page hash (D17)
_HASH_SIDE = 32  # the pHash input: 32 x 32 gray levels
_HASH_LOW = 8  # its 8 x 8 lowest DCT frequencies give the 64 bits
_RENDER_WIDTH = 128  # pixels across the rendered page before averaging
# Hamming distances at or below this are the same page; at or above
# _RENDER_FAR unrelated (similarity linear in between)
_RENDER_NEAR = 6
_RENDER_FAR = 22


# Layout fingerprint


def _mul(m: tuple, n: tuple) -> tuple:
    """m x n for PDF matrices (a, b, c, d, e, f), row-vector convention."""
    a, b, c, d, e, f = m
    g, h, i, j, k, l_ = n
    return (
        a * g + b * i,
        a * h + b * j,
        c * g + d * i,
        c * h + d * j,
        e * g + f * i + k,
        e * h + f * j + l_,
    )


_IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _numbers(operands, count: int) -> tuple | None:
    if len(operands) != count:
        return None
    try:
        out = tuple(float(x) for x in operands)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(x) for x in out):
        return None
    return out


def _inherited(page: pikepdf.Object, key: str):
    node, seen = page, 0
    while node is not None and seen < 64:
        if key in node:
            return node[key]
        node, seen = node.get("/Parent"), seen + 1
    return None


def _box(page: pikepdf.Object) -> tuple[float, float, float, float]:
    for key in ("/CropBox", "/MediaBox"):
        box = _inherited(page, key)
        values = _numbers(list(box), 4) if isinstance(box, pikepdf.Array) else None
        if values is not None:
            x0, y0, x1, y1 = values
            return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)
    return 0.0, 0.0, 612.0, 792.0


def _page_points(page: pikepdf.Object) -> list[tuple[float, float]]:
    """Default-user-space origins of the text shows on a page (see the
    module docstring), Form XObjects included at every Do."""
    points: list[tuple[float, float]] = []

    def walk(content, ctm, resources, depth, active):
        stack = []
        leading, render_mode = 0.0, 0
        tm = tlm = _IDENTITY
        fresh = False
        for item in content:
            if isinstance(item, pikepdf.ContentStreamInlineImage):
                continue
            operands, op = list(item.operands), str(item.operator)
            if op == "q":
                stack.append((ctm, leading, render_mode))
            elif op == "Q":
                if stack:
                    ctm, leading, render_mode = stack.pop()
                fresh = True
            elif op == "cm":
                m = _numbers(operands, 6)
                if m is not None:
                    ctm = _mul(m, ctm)
                    fresh = True
            elif op == "BT":
                tm = tlm = _IDENTITY
                fresh = True
            elif op == "Tm":
                m = _numbers(operands, 6)
                if m is not None:
                    tm = tlm = m
                    fresh = True
            elif op in ("Td", "TD"):
                t = _numbers(operands, 2)
                if t is not None:
                    if op == "TD":
                        leading = -t[1]
                    tm = tlm = _mul((1.0, 0.0, 0.0, 1.0, t[0], t[1]), tlm)
                    fresh = True
            elif op == "TL":
                t = _numbers(operands, 1)
                if t is not None:
                    leading = t[0]
            elif op == "Tr":
                t = _numbers(operands, 1)
                if t is not None:
                    render_mode = int(t[0])
            elif op in ("T*", "'", '"'):
                tm = tlm = _mul((1.0, 0.0, 0.0, 1.0, 0.0, -leading), tlm)
                fresh = True
            if op in ("Tj", "TJ", "'", '"'):
                # Invisible text (3: neither fill nor stroke, 7: clip only)
                # is what a re-distiller is most likely to drop
                if fresh and render_mode not in (3, 7):
                    m = _mul(tm, ctm)
                    points.append((m[4], m[5]))
                fresh = False  # the show advanced the position by its widths
            elif op == "Do" and operands and resources is not None:
                xobjects = resources.get("/XObject")
                xobj = xobjects.get(operands[0]) if xobjects is not None else None
                if (
                    not isinstance(xobj, pikepdf.Stream)
                    or xobj.get("/Subtype") != pikepdf.Name.Form
                    or depth >= _MAX_DEPTH
                ):
                    continue
                key = xobj.objgen if xobj.is_indirect else id(xobj)
                if key in active:  # a Form that draws itself
                    continue
                matrix = _numbers(list(xobj.get("/Matrix", [])), 6) or _IDENTITY
                try:
                    inner = pikepdf.parse_content_stream(xobj)
                except pikepdf.PdfError:
                    continue
                walk(
                    inner,
                    _mul(matrix, ctm),
                    xobj.get("/Resources", resources),
                    depth + 1,
                    active | {key},
                )

    unit = _numbers([page.get("/UserUnit", 1)], 1)
    u = unit[0] if unit is not None and unit[0] > 0 else 1.0
    walk(
        pikepdf.parse_content_stream(page),
        (u, 0.0, 0.0, u, 0.0, 0.0),
        _inherited(page, "/Resources"),
        0,
        frozenset(),
    )
    return points


def _display(page: pikepdf.Object, points):
    """(size, points) in the displayed page's frame: origin at the visible
    box's lower left, the page's /Rotate applied (a re-distiller may bake it
    into the content or move the box to the origin), in points (UserUnit)."""
    unit = _numbers([page.get("/UserUnit", 1)], 1)
    u = unit[0] if unit is not None and unit[0] > 0 else 1.0
    x0, y0, x1, y1 = (v * u for v in _box(page))
    w, h = x1 - x0, y1 - y0
    rotate = _numbers([_inherited(page, "/Rotate") or 0], 1)
    turns = int(rotate[0]) // 90 % 4 if rotate is not None else 0
    out = []
    for x, y in points:
        a, b = x - x0, y - y0
        if turns == 1:
            a, b = b, w - a
        elif turns == 2:
            a, b = w - a, h - b
        elif turns == 3:
            a, b = h - b, a
        out.append((a, b))
    size = (h, w) if turns % 2 else (w, h)
    return size, out


def layout_fingerprint(pdf_bytes: bytes, max_points: int | None = MAX_POINTS) -> dict:
    """The layout fingerprint of a PDF (format LAYOUT_FORMAT):
    {"format", "pages": [{"size": [w, h], "points": [x0, y0, x1, y1, ...]}]},
    sizes rounded to 0.01 pt, points to GRID, sorted, without duplicates and
    at most `max_points` per page (the stored fingerprint; None for a leak's,
    which is not stored, so the stored subsample's recall stays unbiased). A
    page whose content cannot be parsed has no points. Raises ValueError if
    the file cannot be opened."""
    try:
        pdf = pikepdf.open(io.BytesIO(pdf_bytes))
    except pikepdf.PdfError as e:
        raise ValueError(f"cannot read the PDF ({e})") from e
    pages = []
    with pdf:
        for page in pdf.pages:
            try:
                raw = _page_points(page.obj)
            except (pikepdf.PdfError, ValueError, TypeError, RecursionError):
                raw = []
            (w, h), shown = _display(page.obj, raw)
            cells = sorted(
                {
                    (round(x / GRID), round(y / GRID))
                    for x, y in shown
                    if -GRID <= x <= w + GRID and -GRID <= y <= h + GRID
                }
            )
            if max_points is not None and len(cells) > max_points:
                step = len(cells) / max_points
                cells = [cells[int(i * step)] for i in range(max_points)]
            pages.append(
                {
                    "size": [round(w, 2), round(h, 2)],
                    "points": [c for cell in cells for c in cell],
                }
            )
    return {"format": LAYOUT_FORMAT, "pages": pages}


# Rendered-page hash


def _dct_rows() -> list[list[float]]:
    n = _HASH_SIDE
    return [
        [math.cos(math.pi * (2 * x + 1) * u / (2 * n)) for x in range(n)]
        for u in range(_HASH_LOW)
    ]


_DCT = _dct_rows()


def _phash(gray: list[list[float]]) -> str:
    """64-bit DCT pHash (as imagehash.phash): the 8 x 8 lowest frequencies
    of the 32 x 32 image's DCT-II, one bit per coefficient above their
    median; 16 hex digits."""
    # rows: C X, then (C X) C^T, keeping 8 frequencies each way
    half = [
        [sum(c[x] * gray[y][x] for x in range(_HASH_SIDE)) for c in _DCT]
        for y in range(_HASH_SIDE)
    ]
    coeffs = [
        sum(_DCT[v][y] * half[y][u] for y in range(_HASH_SIDE))
        for v in range(_HASH_LOW)
        for u in range(_HASH_LOW)
    ]
    median = sorted(coeffs)[len(coeffs) // 2 - 1 : len(coeffs) // 2 + 1]
    threshold = sum(median) / 2
    bits = 0
    for c in coeffs:
        bits = (bits << 1) | (c > threshold)
    return f"{bits:016x}"


def _average(buffer, width: int, height: int, stride: int) -> list[list[float]]:
    """Box average of a gray bitmap to _HASH_SIDE x _HASH_SIDE."""
    data = bytes(buffer)
    xs = [round(i * width / _HASH_SIDE) for i in range(_HASH_SIDE + 1)]
    ys = [round(i * height / _HASH_SIDE) for i in range(_HASH_SIDE + 1)]
    out = []
    for j in range(_HASH_SIDE):
        sums = [0] * _HASH_SIDE
        for y in range(ys[j], max(ys[j + 1], ys[j] + 1)):
            row = data[y * stride : y * stride + width]
            for i in range(_HASH_SIDE):
                sums[i] += sum(row[xs[i] : max(xs[i + 1], xs[i] + 1)])
        rows = max(ys[j + 1] - ys[j], 1)
        out.append([s / (rows * max(xs[i + 1] - xs[i], 1)) for i, s in enumerate(sums)])
    return out


def render_fingerprint(pdf_bytes: bytes) -> dict:
    """The rendered-page hashes of a PDF (format RENDER_FORMAT):
    {"format", "pages": [{"size": [w, h], "hash": 16 hex digits}]}, each
    page rendered in gray about _RENDER_WIDTH pixels wide by pdfium. Raises
    ValueError if pdfium cannot open the file."""
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(pdf_bytes)
    except pdfium.PdfiumError as e:
        raise ValueError(f"cannot render the PDF ({e})") from e
    pages = []
    try:
        for index in range(len(pdf)):
            page = pdf[index]
            try:
                w, h = page.get_size()  # the displayed size (rotation applied)
                scale = _RENDER_WIDTH / max(w, 1.0)
                bitmap = page.render(scale=scale, grayscale=True)
                try:
                    gray = _average(
                        bitmap.buffer, bitmap.width, bitmap.height, bitmap.stride
                    )
                finally:
                    bitmap.close()
            finally:
                page.close()
            pages.append({"size": [round(w, 2), round(h, 2)], "hash": _phash(gray)})
    except pdfium.PdfiumError as e:
        raise ValueError(f"cannot render the PDF ({e})") from e
    finally:
        pdf.close()
    return {"format": RENDER_FORMAT, "pages": pages}


# Scoring


def _cells(flat: list[int]) -> list[tuple[int, int]]:
    return list(zip(flat[0::2], flat[1::2]))


def _dilate(values) -> set:
    """Every value and its neighbours on the grid (cells or rows)."""
    out = set()
    for v in values:
        if isinstance(v, tuple):
            x, y = v
            out.update((x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1))
        else:
            out.update((v - 1, v, v + 1))
    return out


def _same_size(a, b) -> bool:
    return abs(a[0] - b[0]) <= SIZE_TOLERANCE and abs(a[1] - b[1]) <= SIZE_TOLERANCE


def _align(n_stored: int, n_leak: int, sim, weights: list[float]) -> float:
    """Score of the best monotone alignment of stored pages to leak pages
    (each page used once, pages may be left out: deleted or added), within
    BAND of the diagonal: A (1 + B) / 2, where A = sum of w_i sim(i, j)
    over the aligned pairs / sum of w_i (how much of the stored document the
    leak shows) and B = the share of leak pages aligned with similarity at
    least PAGE_MATCH (how much of the leak the document explains). So a
    deleted page costs its share of A, and added pages cost at most half
    the score (a leak made of two stored documents' pages scores each at
    about A = 1, B = their share). The band widens by the page count
    difference, except for a document that could not reach PLAUSIBLE even
    with every page matched (far more or fewer pages than the leak): its
    score is then computed within BAND, a lower bound (it is below
    PLAUSIBLE either way), which keeps the time per document bounded."""
    if n_stored == 0 or n_leak == 0:
        return 0.0
    weight = sum(weights)
    m = min(n_stored, n_leak)
    reach = sum(sorted(weights, reverse=True)[:m]) / weight * (1 + m / n_leak) / 2
    band = BAND + abs(n_stored - n_leak) if reach >= PLAUSIBLE else BAND
    best: dict[tuple[int, int], tuple[float, int]] = {}

    def get(i, j):
        if i < 0 or j < 0:
            return (0.0, 0)
        return best.get((i, j), (0.0, 0))

    for i in range(n_stored):
        for j in range(max(0, i - band), min(n_leak, i + band + 1)):
            s = sim(i, j)
            here = get(i - 1, j - 1)
            take = (here[0] + weights[i] * s, here[1] + (s >= PAGE_MATCH))
            options = [take, get(i - 1, j), get(i, j - 1)]
            best[(i, j)] = max(options)
    total = max(best.values()) if best else (0.0, 0)
    a = total[0] / weight
    return a * (1 + min(total[1], n_leak) / n_leak) / 2


class _Pages:
    """A layout fingerprint's pages, prepared for scoring: per page its size,
    cells, rows (baselines) and the rows dilated by one grid step; with
    `leak`, the cells dilated as well."""

    def __init__(self, fp: dict, leak: bool = False):
        self.pages = []
        for p in fp["pages"]:
            cells = set(_cells(p["points"]))
            rows = {y for _, y in cells}
            near = _dilate(cells) if leak else None
            self.pages.append((tuple(p["size"]), cells, near, rows, _dilate(rows)))


def _layout_score(stored: dict, leak: _Pages) -> float:
    mine = _Pages(stored).pages

    def sim(i, j):
        size, cells, _, rows, near_rows = mine[i]
        lsize, lcells, lnear_cells, lrows, lnear_rows = leak.pages[j]
        if not cells or not lcells:
            s = 1.0 if not cells and not lcells else 0.0
        else:
            # Stored points with a leak point within one grid step, over the
            # smaller of the two counts: a re-distiller that splits runs adds
            # points (the share of the stored ones found stays), one that
            # merges them removes points (each leak point still has its
            # stored one)
            found = len(cells & lnear_cells)
            points = min(1.0, found / min(len(cells), len(lcells)))
            # Baselines survive both; two-sided, so a document with fewer
            # or more lines scores lower (Dice with the grid tolerance)
            matched = len(rows & lnear_rows) + len(lrows & near_rows)
            s = points * matched / (len(rows) + len(lrows))
        return s if _same_size(size, lsize) else s / 2

    weights = [1.0 + len(p[1]) for p in mine]
    return _align(len(mine), len(leak.pages), sim, weights)


def _render_score(stored: dict, leak: dict) -> float:
    def sim(i, j):
        a, b = stored["pages"][i], leak["pages"][j]
        d = bin(int(a["hash"], 16) ^ int(b["hash"], 16)).count("1")
        s = min(1.0, max(0.0, (_RENDER_FAR - d) / (_RENDER_FAR - _RENDER_NEAR)))
        return s if _same_size(a["size"], b["size"]) else s / 2

    n = len(stored["pages"])
    return _align(n, len(leak["pages"]), sim, [1.0] * n)


def fingerprint(method: str, pdf_bytes: bytes, leak: bool = False) -> dict:
    """The fingerprint of `method` ("layout" or "render") of a PDF: as
    stored for a document, or (leak=True) as computed for a leak."""
    if method == "layout":
        return layout_fingerprint(pdf_bytes, None if leak else MAX_POINTS)
    if method == "render":
        return render_fingerprint(pdf_bytes)
    raise ValueError(f"unknown identification method {method!r} (use {METHODS})")


def scores(method: str, stored: dict[str, dict], leak: dict) -> dict[str, float]:
    """Each stored document's score (0 to 1) against the leak's fingerprint
    of the same method; `stored` maps a document id to its fingerprint."""
    if method == "layout":
        prepared = _Pages(leak, leak=True)
        return {d: _layout_score(fp, prepared) for d, fp in stored.items()}
    if method == "render":
        return {d: _render_score(fp, leak) for d, fp in stored.items()}
    raise ValueError(f"unknown identification method {method!r} (use {METHODS})")


def valid(method: str, fp) -> bool:
    """Whether a stored fingerprint has the current format of `method` and
    the expected shape (anything else counts as absent, never as an error)."""
    fmt = LAYOUT_FORMAT if method == "layout" else RENDER_FORMAT
    if not isinstance(fp, dict) or fp.get("format") != fmt:
        return False
    pages = fp.get("pages")
    if not isinstance(pages, list):
        return False
    for p in pages:
        if not isinstance(p, dict):
            return False
        size = p.get("size")
        if not (
            isinstance(size, list)
            and len(size) == 2
            and all(isinstance(v, (int, float)) for v in size)
        ):
            return False
        if method == "layout":
            pts = p.get("points")
            if not (
                isinstance(pts, list)
                and len(pts) % 2 == 0
                and all(isinstance(v, int) and not isinstance(v, bool) for v in pts)
            ):
                return False
        else:
            h = p.get("hash")
            if not (isinstance(h, str) and len(h) == 16):
                return False
            try:
                int(h, 16)
            except ValueError:
                return False
    return True


# Naming a document


def resolve_document(documents: dict[str, dict], ref: str) -> str:
    """The stored document that `ref` names: its id (with or without
    dashes, any case), a unique id prefix, or its stored name. `documents`
    is Store.documents(). An unknown or ambiguous reference is a ValueError
    (an ambiguous one lists the matches)."""
    try:
        canonical = uuid.UUID(ref).hex
    except ValueError:
        canonical = None
    if canonical in documents:
        return canonical
    prefix = ref.replace("-", "").lower()
    matches = set()
    if prefix and all(c in "0123456789abcdef" for c in prefix):
        matches |= {d for d in documents if d.startswith(prefix)}
    matches |= {d for d, meta in documents.items() if meta.get("name") == ref}
    if len(matches) == 1:
        return matches.pop()
    if not matches:
        raise ValueError(f"no stored document has the id, id prefix or name {ref!r}")
    listed = ", ".join(
        f"{d} ({documents[d].get('name') or 'no name'})" for d in sorted(matches)
    )
    raise ValueError(
        f"{ref!r} names {len(matches)} stored documents: {listed}; give more "
        "of the id"
    )
