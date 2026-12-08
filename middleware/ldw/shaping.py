"""Perceptual shaping: a public scale kappa per layout value (DECISIONS.md C13).

Each Signal value gets a class from the original's own layout (keyless, at encryption) and
each class an amplitude in pt RMS; the value's kappa is that amplitude over sigma_w =
0.05 pt (Eq 12). The broadcaster encrypts value / kappa, the client writes kappa times the
decrypted value, so the user's watermark on that value is kappa times the plain one, and
the tracer scores the leak against kappa times each user's expected watermark. A larger
watermark where the layout hides it lets the leaker be accused after a copy is rounded
back to round originals (EVALUATION.md X15). The scales are public: the manifest carries
them, and they follow from the Syntax anyway. The classes are computed over every walk
value; a baseline zero (C14) is no Signal value and gets no kappa.

Opt-in (the user, 2026-11-15): off unless the broadcaster asks for a map. Without a map
nothing changes (the plain watermark; a manifest without "shaping"). The default map is `map9`
(X15's map 9: every class at 0.15 pt, regular line spacing at 0.1, the baselines of
glyph-positioned lines at 0.05). A custom map gives some classes other amplitudes, the
rest keep sigma_w.

The classifier is X15's (`evaluation/perceptual.py` and `evaluation/shaping_maps.py`,
2026-11-15); `test_shaping.py` pins its classes on the
corpus to that one's, so X15's measurements hold for what this module does.

Trade-off (the user, 2026-11-10): an uneven map lowers the clean margin by
sqrt(M_eff/M), M_eff = (sum kappa^2)^2 / sum kappa^4, and the coalition size that can be
traced (c*) scales with M_eff: a map keeping 60% of the clean margin keeps about 36% of c*.
"""

from __future__ import annotations

import bisect
import math
import statistics
from collections import defaultdict

from . import signal

SIGMA_W = 0.05  # pt RMS: the plain watermark (Eq 12), what kappa = 1 gives
MIN_AMPLITUDE = SIGMA_W  # never below the plain watermark (and kappa >= 1 keeps the
# encrypted value / kappa inside the no-wrap bound whatever the value)
MAX_AMPLITUDE = 1.0  # pt RMS: far beyond any studied map (X15 went to 0.3)
TOL = 0.002  # pt: equal positions (originals write 3 decimals, steps differ by 1e-3)
GLYPH_STEP = 1.0  # leadings: a median x step within a line below this is glyph-level
GLYPH_MIN = 3  # positions on a line, at least, to call it glyph-positioned

# The classes, in the classifier's terms, with the names shown to people
CLASSES = {
    "furniture": "Page furniture",
    "block": "Blocks and figures",
    "aligned-x": "Aligned line starts",
    "inline-x": "Segments inside a line",
    "isolated-x": "Unaligned line starts",
    "td-x": "Line starts set by TD",
    "inline-y": "Baselines inside a line",
    "glyph-y": "Baselines of glyph-positioned lines",
    "leading-y": "Regular line spacing",
    "other-y": "Lines after a gap",
}

# Named maps (pt RMS per class). map9 = X15's map 9 (2026-11-15)
MAPS = {
    "map9": {**dict.fromkeys(CLASSES, 0.15), "leading-y": 0.1, "glyph-y": 0.05},
}
DEFAULT_MAP = "map9"


def _is_x(v: signal.SignalValue) -> bool:
    return v.position == (0 if v.operator in ("Td", "TD") else 4)


def _common_steps(steps: list[float]) -> tuple[list[float], float]:
    """The line steps that recur, and the leading. A step is common when at least
    max(3, 5%) of the non-zero steps lie within 1% of it; the leading is the step with
    the most such neighbours (0 if no step is common)."""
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


def _text_pairs(values) -> list[tuple[int | None, int]]:
    """(x index or None, y index) per text instruction, in walk order."""
    pending, text = {}, []
    for v in values:
        if v.operator == "cm":
            continue
        key = (v.operator, v.index - (0 if _is_x(v) else 1))
        if _is_x(v):
            pending[key] = v.index
        else:
            text.append((pending.pop(key, None), v.index))
    return text


def classify(values: list[signal.SignalValue], pages: int) -> list[str]:
    """Each value's class (a key of CLASSES), from the document's own layout.

    `values` is the document's `signal.signal_values`, `pages` its page count. In order
    of precedence: a `cm` translation is a block; the top or bottom text line of a page,
    apart from the rest and at a height that recurs on several pages, is furniture (both
    axes); a text x is aligned (shared with another x on its page within TOL), inline
    (continuing a line) or isolated; a text y is inline (within half the leading of its
    neighbour), regular spacing (a common line step away) or other; an inline y on a
    glyph-positioned line is glyph-y; an x without its y (`TD`) is td-x.

    It classifies every walk value, the baseline zeros included (C14: they shape the
    lines it sees, as in X15); the kappas are taken for the Signal values only
    (`signal.signal_slots`)."""
    cls: list[str | None] = [None] * len(values)
    for v in values:
        if v.operator == "cm":
            cls[v.index] = "block"
    text = _text_pairs(values)
    by_page = defaultdict(list)
    for xi, yi in text:
        by_page[values[yi].page].append((xi, yi))

    steps = []
    for pairs in by_page.values():
        for (_, a), (_, b) in zip(pairs, pairs[1:]):
            steps.append(values[a].point - values[b].point)
    common, leading = _common_steps(steps)
    half = 0.5 * leading if leading else TOL

    ys = {
        p: sorted(values[yi].point for _, yi in pairs) for p, pairs in by_page.items()
    }

    def edge(yi: int) -> bool:
        """The top or bottom line of its page, with no other line within 1.5 leadings."""
        y, row = values[yi].point, ys[values[yi].page]
        if not (abs(y - row[0]) <= TOL or abs(y - row[-1]) <= TOL):
            return False
        gap = 1.5 * leading if leading else 0.0
        lo = bisect.bisect_left(row, y - gap)
        hi = bisect.bisect_right(row, y + gap)
        return all(abs(t - y) <= TOL for t in row[lo:hi])

    edges = [(xi, yi) for xi, yi in text if edge(yi)]
    edge_y = defaultdict(set)
    for _, yi in edges:
        edge_y[round(values[yi].point / TOL)].add(values[yi].page)
    need = 2 if pages <= 3 else max(3, 0.25 * pages)
    for xi, yi in edges:
        b = round(values[yi].point / TOL)
        if len(set().union(*(edge_y.get(b + d, set()) for d in (-1, 0, 1)))) >= need:
            cls[yi] = "furniture"
            if xi is not None:
                cls[xi] = "furniture"

    for pairs in by_page.values():
        xs = sorted(values[xi].point for xi, _ in pairs if xi is not None)
        for j, (xi, yi) in enumerate(pairs):
            y = values[yi].point
            up = y - values[pairs[j - 1][1]].point if j else None
            down = values[pairs[j + 1][1]].point - y if j + 1 < len(pairs) else None
            if cls[yi] is None:
                if any(abs(d) < half for d in (up, down) if d is not None):
                    cls[yi] = "inline-y"
                elif any(_near(d, common) for d in (up, down) if d is not None):
                    cls[yi] = "leading-y"
                else:
                    cls[yi] = "other-y"
            if xi is None or cls[xi] is not None:
                continue
            x = values[xi].point
            k = bisect.bisect_left(xs, x - TOL)
            if bisect.bisect_right(xs, x + TOL) - k > 1:
                cls[xi] = "aligned-x"
            elif up is not None and abs(up) < half:
                cls[xi] = "inline-x"
            else:
                cls[xi] = "isolated-x"

    # The leading to 3 decimals, as X15's classifier passed it (lines whose median step
    # is within 5e-4 pt of the threshold would otherwise switch: PIC.pdf has some)
    for yi in _glyph_baselines(values, text, cls, round(leading, 3)):
        cls[yi] = "glyph-y"
    # an x without a y in the walk (`TD`'s ty is not in the Signal)
    return [c or "td-x" for c in cls]


def _glyph_baselines(values, text, cls, leading: float) -> list[int]:
    """The inline-y values on glyph-positioned lines: a line is a run of successive text
    positions on a page whose y stay within half the leading of each other; it is
    glyph-positioned with at least GLYPH_MIN positions and a median step between
    successive x below GLYPH_STEP leadings (a glyph is about half an em wide, the leading
    about 1.2 em, a word or segment step two leadings or more)."""
    if not leading:
        return []
    half = 0.5 * leading
    rows = defaultdict(list)
    for xi, yi in text:
        rows[values[yi].page].append((xi, yi))
    out = []
    for pairs in rows.values():
        line: list = []
        for pair in [*pairs, None]:
            if (
                pair is not None
                and line
                and abs(values[pair[1]].point - values[line[-1][1]].point) < half
            ):
                line.append(pair)
                continue
            xs = [values[xi].point for xi, _ in line if xi is not None]
            steps = [abs(b - a) for a, b in zip(xs, xs[1:])]
            if (
                len(line) >= GLYPH_MIN
                and steps
                and statistics.median(steps) < GLYPH_STEP * leading
            ):
                out += [yi for _, yi in line if cls[yi] == "inline-y"]
            line = [pair] if pair is not None else []
    return out


def amplitudes(shape: str | dict) -> tuple[str, dict[str, float]]:
    """(map name, amplitude per class in pt RMS) for a named map or a custom one.

    A custom map gives some classes an amplitude; the others keep SIGMA_W. Each must be a
    number between MIN_AMPLITUDE and MAX_AMPLITUDE."""
    if isinstance(shape, str):
        if shape not in MAPS:
            raise ValueError(
                f"unknown shaping map {shape!r}: the named maps are {', '.join(MAPS)}"
            )
        return shape, dict(MAPS[shape])
    if not isinstance(shape, dict) or not shape:
        raise ValueError(
            "a shaping map is a name or a non-empty mapping class -> pt RMS"
        )
    out = dict.fromkeys(CLASSES, SIGMA_W)
    for c, a in shape.items():
        if c not in CLASSES:
            raise ValueError(
                f"unknown class {c!r} in the shaping map: the classes are "
                + ", ".join(f"{k} ({name})" for k, name in CLASSES.items())
            )
        if (
            isinstance(a, bool)
            or not isinstance(a, (int, float))
            or not MIN_AMPLITUDE <= a <= MAX_AMPLITUDE
        ):
            raise ValueError(
                f"shaping amplitude for {c!r} must be a number from {MIN_AMPLITUDE} "
                f"(the plain watermark) to {MAX_AMPLITUDE} pt RMS, got {a!r}"
            )
        out[c] = float(a)
    return "custom", out


def kappa(classes: list[str], amp: dict[str, float]) -> list[float]:
    """Each value's scale: its class's amplitude over SIGMA_W."""
    return [amp[c] / SIGMA_W for c in classes]


def effective_count(kappas: list[float]) -> float:
    """M_eff = (sum kappa^2)^2 / sum kappa^4: the plain-watermark document of equal
    statistical weight (M for kappa = 1 everywhere). The a-priori accusation threshold
    and c* follow M_eff."""
    s2 = sum(k * k for k in kappas)
    s4 = sum(k**4 for k in kappas)
    return s2 * s2 / s4 if s4 else 0.0


def shape(
    manifest: dict, name: str, amp: dict[str, float], kappas: list[float]
) -> dict:
    """The manifest of a shaped document: the plain one plus the map, one kappa per
    Signal value. Format 4 (split's, C14) stays 4; format 2 (a document split before
    C14) becomes 3."""
    fmt = manifest.get("format")
    if fmt not in (signal.PRE_C14_MANIFEST_FORMAT, signal.MANIFEST_FORMAT):
        raise ValueError(f"cannot shape a Signal manifest of format {fmt!r}")
    if fmt == signal.PRE_C14_MANIFEST_FORMAT:
        fmt = signal.SHAPED_MANIFEST_FORMAT
    return {
        **manifest,
        "format": fmt,
        "shaping": {"map": name, "amplitudes": amp, "kappa": kappas},
    }


def kappa_of(manifest: dict) -> list[float] | None:
    """The manifest's scales, checked, or None for a document without shaping
    (format 3 is always shaped, format 4 when it has "shaping", C14)."""
    fmt = manifest.get("format")
    shaped = fmt == signal.SHAPED_MANIFEST_FORMAT or (
        fmt == signal.MANIFEST_FORMAT and "shaping" in manifest
    )
    if not shaped:
        if "shaping" in manifest:
            raise ValueError("malformed Signal manifest: shaping in an unshaped format")
        return None
    entry = manifest.get("shaping")
    k = entry.get("kappa") if isinstance(entry, dict) else None
    if not isinstance(k, list) or len(k) != manifest.get("count"):
        raise ValueError("malformed Signal manifest: shaping needs one kappa per value")
    lo, hi = MIN_AMPLITUDE / SIGMA_W, MAX_AMPLITUDE / SIGMA_W
    for i, x in enumerate(k):
        if (
            isinstance(x, bool)
            or not isinstance(x, (int, float))
            or not math.isfinite(x)
            or not lo <= x <= hi
        ):
            raise ValueError(
                f"malformed Signal manifest: kappa {i} is {x!r}, not in [{lo}, {hi}]"
            )
    return [float(x) for x in k]
