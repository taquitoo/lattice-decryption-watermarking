"""X11: blind regularity snapping (TODO.md, "Experiments: blind regularity
snapping and detectability"; DECISIONS.md G6).

An attacker holding only their own decrypted copy (no keys, no original, no
other copy) repairs the layout's regularity, which the 0.05 pt watermark
breaks: originals repeat line steps, share alignments, use round numbers and
exact zeros. Each attack predicts the original from the copy alone and snaps
values onto the prediction. Copies come from the real pipeline (encrypt with
a store, decrypt as one user); every attack writes the decrypted PDF with the
public `signal.rewrite_signal` (C10), and every attacked copy is traced with
the per-trace threshold (A15) in both domains (E3).

    uv run python evaluation/run.py --only X11        # corpus + PIC.pdf
    uv run python evaluation/snapping.py --wild       # the wild per-family subset

Attacks (all blind; each takes the copy's values in walk order):
  zero        operands within t of 0 set to exactly 0
  step        line steps (differences to the previous value of the same
              sequence: the text-line chain, or else the previous value of the
              same operator and operand) clustered per class, axis and unit:
              sorted values with gaps below g, clusters of >= m replaced by
              their median rounded to the copy's decimals
  align       absolute positions per axis clustered the same way (aligned
              line and block starts, shared baselines)
  grid        values within t of a multiple of g pt (operands or absolute
              positions) rounded to it; "auto" infers the grid from the copy
  repeat      (x, y) pairs of one operator repeated at near-equal positions
              (running heads, footers, logos) set to their median pair
  prog        runs of near-constant steps in a sequence (constant leading,
              constant x) projected onto a least-squares progression
  metric      a run's start predicted from the previous run's start plus its
              advance width (font /Widths or /W, Tf, Tc, Tw, Tz, TJ kerning)
  drift       step snapping followed by a smooth coherent displacement of
              at most d pt, a function of the position (or the drift alone):
              noise that drowns the watermark and keeps the layout regular
  combined    pipelines of the above

Scoring shortcut (as X8, G4): each user's expected watermark is computed once
per record and every attacked copy is scored with the formulas
trace_document uses (absolute and operand domains, thresholds from the
engine's trace_threshold, epsilon split over the domains). On every record
the shortcut is checked against trace_document itself for the clean copy and
the strongest combined attack, and must agree to 1e-9.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import statistics
import sys
import time
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402

from common import (  # noqa: E402
    EPSILON,
    RESULTS,
    ROOT,
    SIGMA_W,
    corpus_pdf,
    log,
    save,
)

# Documents: the committed corpus (F7) and PIC.pdf. The scan (M = 2) cannot
# be traced at all and is left out.
DOCUMENTS = [
    "latex-article",
    "xelatex-cjk",
    "lualatex-a0",
    "writer-report",
    "chromium-page",
    "reportlab-integer",
    "gs-redistilled",
    "cairo-slides",
    "PIC",
]
TOL = 1e-6  # pt: "exactly" for positions (below every write step that matters)
WILD_SUBSET = ROOT / "build" / "wild-corpus" / "standard-subset.json"


def document_pdf(name: str) -> bytes:
    if name == "PIC":
        return (ROOT / "docs" / "PIC.pdf").read_bytes()
    return corpus_pdf(name)


# ---------------------------------------------------------------------------
# The copy as the attacker sees it


def _axis(operator: str, position: int) -> str:
    if operator in ("Td", "TD"):
        return "x" if position == 0 else "y"
    return "x" if position == 4 else "y"


def _class(operator: str) -> str:
    return "Td" if operator in ("Td", "TD") else operator


class View:
    """A PDF's walk values (`signal_values`) in walk order, with the relations
    the attacks use. prev: the text-line chain (C8), as the PDF encodes it;
    seq: the previous value of the same sequence (the chain, or else the
    previous value of the same operator and operand position).

    With the document's `manifest` (a copy's view), `slots` are the walk
    indices of its Signal values and `pinned` the rest, the baseline zeros
    (C14): residuals and scores are over `slots`, chained by `sprev` (each
    Signal value's nearest Signal ancestor, as `Layout.signal_chains`), and
    `write` keeps every pinned operand at its 0. Without a manifest (the
    original, or a manifest before format 4) every walk value is a Signal
    value."""

    def __init__(self, values, manifest=None):
        from ldw import signal

        self.values = values
        self.M = len(values)
        self.ops = [v.operator for v in values]
        self.axis = [_axis(v.operator, v.position) for v in values]
        self.cls = [_class(v.operator) for v in values]
        self.k = [v.k for v in values]
        self.prev = [v.prev for v in values]
        self.points = [v.point for v in values]
        self.written = [v.written for v in values]
        self.slots = (
            list(range(self.M)) if manifest is None else signal.signal_slots(manifest)
        )
        self.pinned = set(range(self.M)) - set(self.slots)
        at = {w: j for j, w in enumerate(self.slots)}
        self.sprev: list[int | None] = []
        for w in self.slots:
            q = self.prev[w]
            while q is not None and q in self.pinned:
                q = self.prev[q]
            self.sprev.append(None if q is None else at[q])
        last: dict = {}
        self.seq: list[int | None] = []
        for i, v in enumerate(values):
            if v.prev is not None:
                self.seq.append(v.prev)
            else:
                key = (v.operator, v.position)
                self.seq.append(last.get(key))
                last[key] = i
        # Apparent precision: the copy's own decimals per class (under C7
        # those of the original, at least 3 at k = 1)
        self.decimals: dict[str, int] = {}
        for v in values:
            d = max(0, -v.written.as_tuple().exponent)
            self.decimals[self.cls[v.index]] = max(
                self.decimals.get(self.cls[v.index], 0), d
            )

    def operands(self, T: list[float]) -> list[float]:
        """Chain-relative operand values in pt (T_i - T_prev)."""
        return [t - (T[q] if q is not None else 0.0) for t, q in zip(T, self.prev)]

    def positions(self, ops_pt: list[float]) -> list[float]:
        T: list[float] = []
        for o, q in zip(ops_pt, self.prev):
            T.append(o + (T[q] if q is not None else 0.0))
        return T

    def signal(self, xs) -> np.ndarray:
        """The Signal values' entries of a walk-indexed array."""
        return np.asarray(xs, dtype=float)[self.slots]

    def moved(self, d) -> list[float]:
        """Walk positions with the Signal values displaced by d (Signal
        order); the pinned values follow their chain (write keeps them 0)."""
        T = np.array(self.points, dtype=float)
        T[self.slots] += np.asarray(d, dtype=float)
        return T.tolist()

    def round_pt(self, i: int, x: float) -> float:
        """x (pt) rounded to the copy's decimals of value i's unit."""
        k = self.k[i]
        return round(x / k, self.decimals[self.cls[i]]) * k


def _linkage(xs: list[float], gap: float, min_size: int) -> list[list[int]]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    out, run = [], []
    for i in order:
        if run and xs[i] - xs[run[-1]] >= gap:
            if len(run) >= min_size:
                out.append(run)
            run = []
        run.append(i)
    if len(run) >= min_size:
        out.append(run)
    return out


def clusters(
    xs: list[float], gap: float, min_size: int, method: str = "mode"
) -> list[list[int]]:
    """Groups of xs that the attacker treats as one original value, with at
    least min_size members; lists of indices into xs.

    "link": single linkage, sorted values whose consecutive gaps are below
    `gap` (TODO.md's first method). Dense values chain into wide clusters
    (line steps that differ by a few hundredths merge), so its medians move
    whole groups. "mode": median shift, each value moves to the median of
    the values within +-gap of it until nothing moves, and values that
    reach the same mode form a group; groups stay about 2 gap wide."""
    if method == "link":
        return _linkage(xs, gap, min_size)
    if not xs:
        return []
    s = np.sort(np.asarray(xs, dtype=float))
    y = np.asarray(xs, dtype=float)
    for _ in range(20):
        lo = np.searchsorted(s, y - gap, "left")
        hi = np.searchsorted(s, y + gap, "right")
        # The window's median, from the sorted values (np.median's result)
        new = (s[(lo + hi - 1) // 2] + s[(lo + hi) // 2]) / 2
        if np.array_equal(new, y):
            break
        y = new
    return _linkage(y.tolist(), max(gap / 20, 1e-9), min_size)


def _median(xs: list[float]) -> float:
    return statistics.median(xs)


# ---------------------------------------------------------------------------
# Attacks: each maps (view, T) -> T, positions in pt in walk order


def zero_restore(view: View, T: list[float], t: float) -> list[float]:
    ops_pt = view.operands(T)
    return view.positions([0.0 if abs(o) < t else o for o in ops_pt])


def step_snap(
    view: View, T, gap: float, m: int, axes: str = "y", method: str = "mode"
) -> list[float]:
    """Cluster the steps T_i - T_seq(i) per (class, axis, unit) and set each
    clustered step to its cluster's median (rounded to the copy's
    decimals). Chained values carry their step as their operand, so the
    lines after them follow. Unchained ones (absolute lines) are placed by
    `_place_runs`: anchored to the copy's own positions, with no drift."""
    groups = defaultdict(list)
    for i in range(view.M):
        q = view.seq[i]
        if q is not None and view.axis[i] in axes:
            groups[(view.cls[i], view.axis[i], round(view.k[i], 9))].append(i)
    new_step: dict[int, float] = {}
    cluster_of: dict[int, int] = {}
    for idx in groups.values():
        steps = [T[i] - T[view.seq[i]] for i in idx]
        for c in clusters(steps, gap, m, method):
            med = view.round_pt(idx[c[0]], _median([steps[j] for j in c]))
            cid = len(set(cluster_of.values()))
            for j in c:
                new_step[idx[j]] = med
                cluster_of[idx[j]] = cid
    if not new_step:
        return T
    placed = _place_runs(view, T, new_step, cluster_of)
    ops_pt = view.operands(T)
    out: list[float] = []
    for i in range(view.M):
        q = view.prev[i]
        if i in placed:  # an absolute line
            out.append(placed[i])
        elif i in new_step:  # a chained operand: the step itself
            out.append(out[q] + new_step[i])
        else:
            out.append(ops_pt[i] + (out[q] if q is not None else 0.0))
    return out


def _place_runs(view: View, T, new_step, cluster_of) -> dict[int, float]:
    """The absolute (unchained) lines whose step was snapped, placed.

    A run is a value of a sequence followed by the values whose steps were
    snapped, so its positions are c_r + (the sum of its snapped steps so
    far). Each step cluster's value d_k and each run's offset c_r are fitted
    jointly by least squares to the copy's own positions (d_k as the
    median plus the smallest correction that fits). The attacker writes
    absolute positions, so it need not chain them: before 2026-11-09 each
    line was placed from its snapped predecessor, without limit, and the
    medians' rounding errors accumulated along the whole document (seq
    links absolute lines across pages, page breaks included): 6.8 pt on
    reportlab-integer from a median of -13.999 for -14. Returns only the
    values of runs of two or more; the write rounds the positions."""
    run_of: dict[int, int] = {}
    runs: list[list[int]] = []
    for i in range(view.M):
        if view.prev[i] is not None:
            continue
        p = view.seq[i]  # unchained values follow unchained ones
        if i in new_step and p is not None:
            run_of[i] = run_of[p]
            runs[run_of[i]].append(i)
        else:
            run_of[i] = len(runs)
            runs.append([i])
    runs = [r for r in runs if len(r) > 1]
    if not runs:
        return {}
    ids = sorted({cluster_of[i] for r in runs for i in r[1:]})
    col = {k: j for j, k in enumerate(ids)}
    med = np.zeros(len(ids))
    for r in runs:
        for i in r[1:]:
            med[col[cluster_of[i]]] = new_step[i]
    rows = [i for r in runs for i in r]
    N = np.zeros((len(rows), len(ids)))  # snapped steps of each cluster so far
    y = np.array([T[i] for i in rows], dtype=float)
    spans, at = [], 0
    for r in runs:
        count = np.zeros(len(ids))
        for t, i in enumerate(r):
            if t:
                count[col[cluster_of[i]]] += 1
            N[at + t] = count
        spans.append((at, at + len(r)))
        at += len(r)
    # Eliminate the offsets: center each run
    target = y - N @ med
    Nc, tc = N.copy(), target.copy()
    for a, b in spans:
        Nc[a:b] -= Nc[a:b].mean(axis=0)
        tc[a:b] -= tc[a:b].mean()
    corr = np.linalg.lstsq(Nc, tc, rcond=None)[0]
    fitted = N @ (med + corr)
    out: dict[int, float] = {}
    for (a, b), r in zip(spans, runs):
        c = float(np.mean(y[a:b] - fitted[a:b]))
        for t, i in enumerate(r):
            out[i] = c + float(fitted[a + t])
    return out


DRIFT_WAVELENGTH = 250.0  # pt: about a third of a page, so neighbours move alike


def drift(view: View, T, d: float, axes: str = "y") -> list[float]:
    """A smooth, coherent displacement of every value of the given axes, at
    most d pt: T + d sin(2 pi T / DRIFT_WAVELENGTH + phase), the same
    function of the position on every page. Neighbouring lines move almost
    alike (a 14 pt leading changes by at most 0.35 d), values at the same
    position move exactly alike (alignments and repeated elements stay
    shared), and the displacement is unrelated to the watermark: noise that
    drowns it without making the layout less regular. Not a prediction of
    the original, so it is no stage of the combined pipelines (2026-11-09:
    the unbounded chaining of absolute lines in step_snap produced this
    by accident; it is measured here on purpose)."""
    phase = {"x": 0.7, "y": 0.0}  # fixed: the attack is deterministic
    out = list(T)
    for i in range(view.M):
        a = view.axis[i]
        if a in axes:
            out[i] = T[i] + d * math.sin(
                2 * math.pi * T[i] / DRIFT_WAVELENGTH + phase[a]
            )
    return out


def align_snap(
    view: View, T, gap: float, m: int, axes: str = "x", method: str = "mode"
) -> list[float]:
    """Cluster absolute positions per axis; clusters of >= m set to their
    median (rounded to the copy's decimals). Other values keep their
    absolute positions."""
    out = list(T)
    for axis in axes:
        idx = [i for i in range(view.M) if view.axis[i] == axis]
        xs = [T[i] for i in idx]
        for c in clusters(xs, gap, m, method):
            med = view.round_pt(idx[c[0]], _median([xs[j] for j in c]))
            for j in c:
                out[idx[j]] = med
    return out


GRIDS = [1.0, 0.5, 0.25, 0.1]


def infer_grid(xs: list[float], t: float) -> float | None:
    """The coarsest grid g whose multiples hold clearly more of xs (within
    t) than uniform fractional parts would (2t/g): ratio > 2 and at least
    10% of the values. None when no grid stands out."""
    for g in GRIDS:
        if 2 * t >= g:
            continue
        near = sum(abs(x / g - round(x / g)) * g < t for x in xs) / max(len(xs), 1)
        if near > 2 * (2 * t / g) and near > 0.1:
            return g
    return None


def grid_snap(view: View, T, g, t: float, domain: str) -> list[float]:
    """Values within t of a multiple of g rounded to it, in the operand
    domain (operands; chained lines follow) or the absolute one. g = "auto"
    infers it from the copy's own values."""
    xs = view.operands(T) if domain == "operand" else list(T)
    grid = infer_grid(xs, t) if g == "auto" else g
    if grid is None:
        return T
    snapped = [
        round(x / grid) * grid if abs(x / grid - round(x / grid)) * grid < t else x
        for x in xs
    ]
    return view.positions(snapped) if domain == "operand" else snapped


def repeat_snap(view: View, T, gap: float, m: int) -> list[float]:
    """Pairs (x, y) of the same instruction (operator, unit), clustered in x
    then in y; clusters of >= m pairs set to the median pair. Catches
    elements drawn at the same place on many pages."""
    pairs = defaultdict(list)
    for i in range(view.M - 1):
        if (
            view.axis[i] == "x"
            and view.axis[i + 1] == "y"
            and view.ops[i] == view.ops[i + 1]
            and view.values[i + 1].position == view.values[i].position + 1
        ):
            pairs[(view.ops[i], round(view.k[i], 9))].append(i)
    out = list(T)
    for idx in pairs.values():
        xs = [T[i] for i in idx]
        for cx in clusters(xs, gap, m):
            sub = [idx[j] for j in cx]
            ys = [T[i + 1] for i in sub]
            for cy in clusters(ys, gap, m):
                members = [sub[j] for j in cy]
                mx = view.round_pt(members[0], _median([T[i] for i in members]))
                my = view.round_pt(members[0] + 1, _median([T[i + 1] for i in members]))
                for i in members:
                    out[i], out[i + 1] = mx, my
    return out


def sequences(view: View) -> list[list[int]]:
    """The layout's sequences in walk order: each text-line chain (C8,
    from its anchor), and for values in no chain, the successive values of
    one operator and operand position (absolute lines, Tm runs)."""
    nxt: dict[int, int] = {}
    for i, q in enumerate(view.prev):
        if q is not None:
            nxt[q] = i
    out = []
    loose = defaultdict(list)
    for i in range(view.M):
        if view.prev[i] is not None:
            continue
        if i in nxt:
            chain = [i]
            while chain[-1] in nxt:
                chain.append(nxt[chain[-1]])
            out.append(chain)
        else:
            loose[(view.ops[i], view.values[i].position)].append(i)
    return out + list(loose.values())


def prog_fit(view: View, T, tol: float, m: int, axes: str = "xy") -> list[float]:
    """Within each sequence, runs of consecutive steps that stay within tol
    of the median of the run's last 9 steps (and below 100 pt) are fitted by least squares
    to a + b j and projected onto it (not rounded; the write rounds):
    constant leading in y, constant x down a block."""
    out = list(T)
    for chain in sequences(view):
        if view.axis[chain[0]] not in axes or len(chain) < m:
            continue
        steps = [T[chain[j + 1]] - T[chain[j]] for j in range(len(chain) - 1)]
        j = 0
        while j < len(steps):
            run = [j]
            while run[-1] + 1 < len(steps):
                nxt = steps[run[-1] + 1]
                # Against the median of the run's last (up to) 9 steps
                recent = [steps[r] for r in run[-9:]]
                if abs(nxt - _median(recent)) < tol and abs(nxt) < 100:
                    run.append(run[-1] + 1)
                else:
                    break
            if len(run) + 1 >= m and abs(steps[j]) < 100:
                members = chain[run[0] : run[-1] + 2]
                ys = np.array([T[i] for i in members])
                js = np.arange(len(members))
                # Not rounded: a leading of 11.9552 pt written with 3
                # decimals alternates 11.955 and 11.956, and the write
                # rounds each position
                b, a = np.polyfit(js, ys, 1)
                for jj, i in enumerate(members):
                    out[i] = a + b * jj
                j = run[-1] + 1
            else:
                j += 1
    return out


# Metric reconstruction ------------------------------------------------------


def _font_metrics(font):
    """(width(code) in glyph units / 1000, bytes per code, space code) for a
    simple, Type3 or Type0 font with explicit widths; None otherwise."""
    import pikepdf

    subtype = str(font.get("/Subtype", ""))
    if subtype == "/Type0":
        desc = font.get("/DescendantFonts")
        if desc is None or len(desc) == 0:
            return None
        desc = desc[0]
        dw = float(desc.get("/DW", 1000))
        widths: dict[int, float] = {}
        w = list(desc.get("/W", []))
        j = 0
        while j < len(w):
            first = int(w[j])
            if isinstance(w[j + 1], pikepdf.Array):
                for n, x in enumerate(w[j + 1]):
                    widths[first + n] = float(x)
                j += 2
            else:
                last, x = int(w[j + 1]), float(w[j + 2])
                for c in range(first, last + 1):
                    widths[c] = x
                j += 3
        return (lambda c: widths.get(c, dw) / 1000.0), 2, None
    if "/Widths" not in font:
        return None
    first = int(font.get("/FirstChar", 0))
    ws = [float(x) for x in font.Widths]
    scale = 1 / 1000.0
    if subtype == "/Type3":
        scale = float(font.FontMatrix[0])
    missing = 0.0
    fd = font.get("/FontDescriptor")
    if fd is not None:
        missing = float(fd.get("/MissingWidth", 0))

    def width(c):
        x = ws[c - first] if 0 <= c - first < len(ws) else missing
        return x * scale

    return width, 1, 32


def _advance(metrics, data: bytes, size: float, tc: float, tw: float, th: float):
    width, nbytes, space = metrics
    tx = 0.0
    for j in range(0, len(data) - nbytes + 1, nbytes):
        code = int.from_bytes(data[j : j + nbytes], "big")
        tx += (
            width(code) * size + tc + (tw if nbytes == 1 and code == space else 0.0)
        ) * th
    return tx


BASELINE = 0.3  # pt


def metric_predictions(pdf_bytes: bytes, view: View) -> dict[int, tuple] | None:
    """For each Signal value that starts a new run on the same baseline as
    the previous run, (base, font): the operand (in the value's own unit)
    the font metrics predict without the gap between the runs, i.e. the
    previous run's start plus its advance width. A Td's x is relative to the
    line start (base = the advance since it); a Tm's e is absolute (base =
    the previous Tm's e plus the advance times its scale, also across BT/ET,
    as Chromium writes one BT per run). The gap (a word space the producer
    did not draw, kerning) is learned from the copy by metric_snap. Walks
    the content as signal.py does (pages, then each Form XObject at its
    first Do) and checks that it finds exactly the copy's Signal operands,
    else returns None."""
    import pikepdf

    found: list[tuple[str, Decimal]] = []
    predictions: dict[int, tuple] = {}
    visited: set = set()

    def num(x):
        return isinstance(x, (int, float, Decimal)) and not isinstance(x, bool)

    def same_line(y_index, dy):
        # The watermark moves the baseline too: "the same line" is within
        # BASELINE pt, in the y operand's unit
        if y_index >= view.M or view.axis[y_index] != "y":
            return False
        return abs(dy) * view.k[y_index] < BASELINE

    def visit(resources, parsed):
        fonts = resources.get("/Font") if resources is not None else None
        metrics = font = None
        size = tc = tw = 0.0
        th = 1.0
        line_adv = None  # advance since the line start (Td), None if unknown
        tm = None  # last Tm operands, kept across BT/ET
        tm_adv = None  # advance since that Tm
        for item in parsed:
            if isinstance(item, pikepdf.ContentStreamInlineImage):
                continue
            ops, op = list(item.operands), str(item.operator)
            if op == "BT":
                line_adv = None
            elif op == "Tf" and len(ops) == 2 and num(ops[1]):
                size = float(ops[1])
                f = fonts.get(ops[0]) if fonts is not None else None
                metrics = _font_metrics(f) if f is not None else None
                font = (str(ops[0]), size)
            elif op == "Tc" and ops and num(ops[0]):
                tc = float(ops[0])
            elif op == "Tw" and ops and num(ops[0]):
                tw = float(ops[0])
            elif op == "Tz" and ops and num(ops[0]):
                th = float(ops[0]) / 100
            elif op in ("Tj", "'", '"', "TJ"):
                if op in ("'", '"'):
                    line_adv = tm_adv = None
                if metrics is None:
                    line_adv = tm_adv = None
                    continue
                adv = 0.0
                if op == "TJ":
                    for el in ops[0]:
                        if isinstance(el, pikepdf.String):
                            adv += _advance(metrics, bytes(el), size, tc, tw, th)
                        elif num(el):
                            adv -= float(el) / 1000 * size * th
                else:
                    adv = _advance(metrics, bytes(ops[-1]), size, tc, tw, th)
                if line_adv is not None:
                    line_adv += adv
                if tm_adv is not None:
                    tm_adv += adv
            elif op == "T*":
                line_adv = tm_adv = None
            elif op in ("cm", "Tm"):
                if len(ops) != 6 or not all(num(x) for x in ops):
                    continue
                base = len(found)
                found.append((op, Decimal(str(ops[4]))))
                found.append((op, Decimal(str(ops[5]))))
                if op == "cm":
                    tm = tm_adv = line_adv = None
                    continue
                vals = [float(x) for x in ops]
                if (
                    tm is not None
                    and tm_adv is not None
                    and vals[:4] == tm[:4]
                    and same_line(base + 1, vals[5] - tm[5])
                ):
                    predictions[base] = (tm[4] + tm_adv * tm[0], font)
                tm, tm_adv, line_adv = vals, 0.0, 0.0
            elif op in ("Td", "TD"):
                if len(ops) != 2 or not all(num(x) for x in ops):
                    continue
                base = len(found)
                found.append((op, Decimal(str(ops[0]))))
                if op == "Td":
                    found.append((op, Decimal(str(ops[1]))))
                if line_adv is not None and same_line(base + 1, float(ops[1])):
                    predictions[base] = (line_adv, font)
                line_adv, tm, tm_adv = 0.0, None, None
            elif op in ("q", "Q"):
                tm = tm_adv = None
            elif op == "Do" and ops and resources is not None:
                xobjects = resources.get("/XObject")
                xobj = xobjects.get(ops[0]) if xobjects is not None else None
                if (
                    xobj is None
                    or not isinstance(xobj, pikepdf.Stream)
                    or xobj.get("/Subtype") != pikepdf.Name.Form
                ):
                    continue
                key = xobj.objgen if xobj.is_indirect else id(xobj)
                if key in visited:
                    continue
                visited.add(key)
                visit(
                    xobj.get("/Resources", resources),
                    pikepdf.parse_content_stream(xobj),
                )

    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            node, resources = page.obj, None
            while node is not None:
                if "/Resources" in node:
                    resources = node.Resources
                    break
                node = node.get("/Parent")
            visit(resources, pikepdf.parse_content_stream(page))
    # The walk must find exactly the copy's Signal operands (signal.py skips
    # operands with k < WRITE_STEP; such documents are not handled here)
    if len(found) != view.M or any(
        op != view.ops[i] or w != view.written[i] for i, (op, w) in enumerate(found)
    ):
        return None
    return predictions


def metric_snap(view: View, T, predictions, t: float, m: int = 3) -> list[float]:
    """For each predicted run start, the gap g = operand - base (in pt) the
    copy shows; per font and size, gaps that cluster (mode within t, at
    least m) are the producer's constant gap (a word space, or none), and
    each member's operand is set to base + that gap, rounded to the copy's
    decimals. Absolute positions of every other value are kept."""
    if not predictions:
        return T
    ops_pt = view.operands(T)

    def current(i):  # the predicted quantity, in pt
        return T[i] if view.prev[i] is None and view.ops[i] == "Tm" else ops_pt[i]

    by_font = defaultdict(list)
    for i, (base, font) in predictions.items():
        by_font[(font, round(view.k[i], 9))].append(i)
    target: dict[int, float] = {}
    for idx in by_font.values():
        gaps = [current(i) - predictions[i][0] * view.k[i] for i in idx]
        for c in clusters(gaps, t, m):
            gap = _median([gaps[j] for j in c])
            for j in c:
                i = idx[j]
                target[i] = view.round_pt(i, predictions[i][0] * view.k[i] + gap)
    if not target:
        return T
    res: list[float] = []
    for i in range(view.M):
        q = view.prev[i]
        if i in target:
            if view.ops[i] == "Tm" or q is None:
                res.append(target[i] if view.ops[i] == "Tm" else target[i])
            else:
                res.append(res[q] + target[i])
        else:
            res.append(T[i])
    return res


# ---------------------------------------------------------------------------
# Attack catalogue: name -> list of (attack, params) steps


def _sweep() -> dict[str, dict]:
    gaps = [0.01, 0.02, 0.05, 0.1, 0.15, 0.2, 0.3, 0.5]
    out: dict[str, dict] = {}

    def add(family, name, steps, **params):
        out[name] = {"family": family, "steps": steps, "params": params}

    add("none", "none", [])
    for t in [0.02, 0.05, 0.1, 0.15, 0.2, 0.3]:
        add("zero", f"zero t={t}", [("zero", {"t": t})], t=t)
    for family, axes_list in (("step", ("y", "xy")), ("align", ("x", "xy"))):
        for axes in axes_list:
            for g in gaps:
                for m in (2, 3, 5):
                    add(
                        family,
                        f"{family} {axes} g={g} m={m}",
                        [(family, {"gap": g, "m": m, "axes": axes})],
                        gap=g,
                        m=m,
                        axes=axes,
                        method="mode",
                    )
            # TODO.md's first method, single linkage, at a few gaps
            for g in (0.05, 0.15, 0.3):
                add(
                    family,
                    f"{family}-link {axes} g={g} m=3",
                    [(family, {"gap": g, "m": 3, "axes": axes, "method": "link"})],
                    gap=g,
                    m=3,
                    axes=axes,
                    method="link",
                )
    for domain in ("operand", "absolute"):
        for g, ts in (
            (1.0, [0.1, 0.2, 0.3]),
            (0.5, [0.1, 0.2]),
            (0.1, [0.03]),
            ("auto", [0.1, 0.2]),
        ):
            for t in ts:
                add(
                    "grid",
                    f"grid {domain} g={g} t={t}",
                    [("grid", {"g": g, "t": t, "domain": domain})],
                    g=g,
                    t=t,
                    domain=domain,
                )
    for g in [0.05, 0.1, 0.2, 0.5]:
        for m in (2, 3, 5):
            add(
                "repeat",
                f"repeat g={g} m={m}",
                [("repeat", {"gap": g, "m": m})],
                gap=g,
                m=m,
            )
    for tol in [0.05, 0.1, 0.2, 0.5]:
        for m in (3, 5):
            add(
                "prog",
                f"prog tol={tol} m={m}",
                [("prog", {"tol": tol, "m": m})],
                tol=tol,
                m=m,
            )
    for t in [0.05, 0.1, 0.2, 0.5]:
        add("metric", f"metric t={t}", [("metric", {"t": t})], t=t)
    # Step snapping followed by a coherent drift (and the drift alone): the
    # attacker hides the watermark under a smooth displacement instead of
    # restoring the original
    for axes in ("y", "xy"):
        for d in (0.05, 0.1, 0.2, 0.3):
            add(
                "drift",
                f"drift {axes} d={d}",
                [
                    ("step", {"gap": 0.15, "m": 3, "axes": axes}),
                    ("drift", {"d": d, "axes": axes}),
                ],
                d=d,
                axes=axes,
                gap=0.15,
                m=3,
            )
    for d in (0.1, 0.2):
        add(
            "drift",
            f"drift-only y d={d}",
            [("drift", {"d": d, "axes": "y"})],
            d=d,
            axes="y",
        )
    for name, steps in COMBINED.items():
        add("combined", name, steps)
    return out


# The combined pipelines: from a cautious one to an aggressive one. Order:
# zeros first (they are steps too), then the structure that is most certain
# (metrics, repeated elements), steps, alignment, progressions, the grid.
COMBINED = {
    "C1 light": [
        ("zero", {"t": 0.1}),
        ("step", {"gap": 0.05, "m": 3, "axes": "y"}),
        ("align", {"gap": 0.05, "m": 3, "axes": "x"}),
    ],
    "C2 medium": [
        ("zero", {"t": 0.15}),
        ("metric", {"t": 0.2}),
        ("repeat", {"gap": 0.2, "m": 3}),
        ("step", {"gap": 0.15, "m": 3, "axes": "xy"}),
        ("align", {"gap": 0.15, "m": 3, "axes": "xy"}),
    ],
    "C3 strong": [
        ("zero", {"t": 0.2}),
        ("metric", {"t": 0.2}),
        ("repeat", {"gap": 0.2, "m": 2}),
        ("step", {"gap": 0.2, "m": 2, "axes": "xy"}),
        ("align", {"gap": 0.2, "m": 2, "axes": "xy"}),
        ("prog", {"tol": 0.2, "m": 3}),
        ("grid", {"g": "auto", "t": 0.2, "domain": "absolute"}),
    ],
    "C4 aggressive": [
        ("zero", {"t": 0.3}),
        ("metric", {"t": 0.5}),
        ("repeat", {"gap": 0.5, "m": 2}),
        ("step", {"gap": 0.5, "m": 2, "axes": "xy"}),
        ("align", {"gap": 0.5, "m": 2, "axes": "xy"}),
        ("prog", {"tol": 0.5, "m": 3}),
        ("grid", {"g": 1.0, "t": 0.3, "domain": "absolute"}),
    ],
}
STRONGEST = "C3 strong"  # checked against trace_document on every record

QUICK_ATTACKS = ["none", "zero t=0.1", "step y g=0.15 m=3", "align x g=0.15 m=3"]
QUICK_ATTACKS += ["grid operand g=1.0 t=0.2", "repeat g=0.2 m=3", "prog tol=0.2 m=3"]
QUICK_ATTACKS += ["metric t=0.2", "drift y d=0.1", "C1 light", STRONGEST]


def apply(view: View, steps, predictions) -> list[float]:
    T = list(view.points)
    for attack, p in steps:
        if attack == "zero":
            T = zero_restore(view, T, p["t"])
        elif attack == "step":
            T = step_snap(view, T, p["gap"], p["m"], p["axes"], p.get("method", "mode"))
        elif attack == "align":
            T = align_snap(
                view, T, p["gap"], p["m"], p["axes"], p.get("method", "mode")
            )
        elif attack == "grid":
            T = grid_snap(view, T, p["g"], p["t"], p["domain"])
        elif attack == "repeat":
            T = repeat_snap(view, T, p["gap"], p["m"])
        elif attack == "prog":
            T = prog_fit(view, T, p["tol"], p["m"])
        elif attack == "drift":
            T = drift(view, T, p["d"], p["axes"])
        elif attack == "metric":
            if predictions is not None:
                T = metric_snap(view, T, predictions, p["t"])
        else:
            raise ValueError(attack)
    return T


def write(copy: bytes, view: View, T: list[float], manifest: dict):
    """The attacked copy: each value whose position (or chain predecessor)
    changed gets the operand that writes T, rounded to the copy's decimals
    with error feedback along chains (as the client writes), through
    rewrite_signal with exact Decimals. A pinned value (a baseline zero,
    C14) keeps its operand 0 whatever T says, as the client writes it.
    Returns (pdf, read-back positions)."""
    from ldw import signal

    new: dict[int, Decimal] = {}
    R: list[float] = []
    for i in range(view.M):
        q = view.prev[i]
        base = R[q] if q is not None else 0.0
        if i in view.pinned:
            R.append(base)
            continue
        if T[i] == view.points[i] and (q is None or R[q] == view.points[q]):
            R.append(view.points[i])
            continue
        k = view.k[i]
        x = signal.format_operand((T[i] - base) / k, view.decimals[view.cls[i]])
        new[i] = x
        R.append(float(x) * k + base)
    if not new:
        return copy, R
    pdf = signal.rewrite_signal(copy, lambda v: new.get(v.index), manifest)
    return pdf, R


# ---------------------------------------------------------------------------
# Measurement


def predictable(view: View) -> dict:
    """The original's attack surface, value by value: exact zeros (operand
    0), repeated steps (a step to the sequence's previous value that occurs
    again in its class and axis), shared positions (an absolute position
    another value of the axis repeats), round positions (whole or half
    points), repeated pairs ((x, y) of one operator repeated exactly)."""
    M = view.M
    ops_pt = view.operands(view.points)
    zero = [o == 0 for o in ops_pt]
    steps = {}
    for i in range(M):
        q = view.seq[i]
        if q is not None:
            steps[i] = (
                view.cls[i],
                view.axis[i],
                round(view.points[i] - view.points[q], 6),
            )
    sc = Counter(steps.values())
    step = [i in steps and sc[steps[i]] > 1 for i in range(M)]
    pc = Counter((view.axis[i], round(view.points[i], 6)) for i in range(M))
    shared = [pc[(view.axis[i], round(view.points[i], 6))] > 1 for i in range(M)]
    grid = [abs(p * 2 - round(p * 2)) < TOL for p in view.points]
    pairs = {}
    for i in range(M - 1):
        if (
            view.axis[i] == "x"
            and view.axis[i + 1] == "y"
            and view.ops[i] == view.ops[i + 1]
        ):
            pairs[i] = (
                view.ops[i],
                round(view.points[i], 6),
                round(view.points[i + 1], 6),
            )
    rc = Counter(pairs.values())
    repeat = [False] * M
    for i, key in pairs.items():
        if rc[key] > 1:
            repeat[i] = repeat[i + 1] = True
    flags = {
        "zero": zero,
        "step": step,
        "shared": shared,
        "grid": grid,
        "repeat": repeat,
    }
    flags["any"] = [any(f[i] for f in flags.values()) for i in range(M)]
    return flags


def _rms(xs) -> float:
    xs = np.asarray(xs, dtype=float)
    return float(np.sqrt(np.mean(xs * xs))) if xs.size else 0.0


def _seq_diff(view: View, T) -> np.ndarray:
    return np.array([T[i] - T[q] for i, q in enumerate(view.seq) if q is not None])


def _chain_diff(prev, r: np.ndarray) -> np.ndarray:
    d = r.copy()
    for i, q in enumerate(prev):
        if q is not None:
            d[i] -= r[q]
    return d


def _accounting(w: np.ndarray, r: np.ndarray) -> dict:
    """The attacker's implicit estimate e = w - r of the watermark w, given
    the residual r it leaves: the watermark amplitude kept a = <r, w>/<w, w>,
    the noise added (energy of r - a w over that of w), and corr(e, w). The
    leaker's score is about a / (a^2 + noise)."""
    ww = float(w @ w)
    if ww == 0:
        return {}
    a = float(r @ w) / ww
    noise = float(((r - a * w) @ (r - a * w))) / ww
    e = w - r
    ne = float(np.linalg.norm(e))
    corr = float(e @ w) / (ne * math.sqrt(ww)) if ne else 0.0
    return {"kept": a, "noise": noise, "corr": corr}


class Scorer:
    """trace_document's two domains (E3) from cached expected watermarks.

    With `kappa` (a public per-value scale, perceptual shaping), user j's
    expected watermark is kappa * W_j. Scores stay linear in the residual, so
    the per-trace threshold (A15) applies to the transformed residual v:
    <r, kappa W_j>/<r, r> = <v, W_j>/<v, v> * (<v, v>/<r, r>) with v = kappa r,
    and the threshold takes the same factor (the operand domain likewise, with
    v = kappa * D^T D r). Without `kappa` it is exactly trace_document."""

    def __init__(self, engine, record, keys, msk, prev, epsilon=EPSILON, kappa=None):
        self.engine, self.record, self.prev = engine, record, prev
        self.n = len(keys)
        self.kappa = None if kappa is None else np.asarray(kappa, dtype=float)
        W = np.array([engine.expected_watermark(record, k, msk) for k in keys])
        self.W = W if self.kappa is None else W * self.kappa
        self.has_chains = any(q is not None for q in prev)
        self.eps = epsilon / 2 if self.has_chains else epsilon
        if self.has_chains:
            self.DW = np.array([_chain_diff(prev, w) for w in self.W])

    def _threshold(self, v: np.ndarray, norm: float) -> float:
        """The per-trace threshold of the score <kappa v, W_j>/norm."""
        if self.kappa is not None:
            v = v * self.kappa
        t = self.engine.trace_threshold(v.tolist(), self.record, self.n, self.eps)
        return t * (float(v @ v) / norm)

    def score(self, r: np.ndarray) -> dict:
        rr = float(r @ r)
        out = {
            "scores": (self.W @ r / rr).tolist(),
            "threshold": self.engine.trace_threshold(
                r.tolist(), self.record, self.n, self.eps
            )
            if self.kappa is None
            else self._threshold(r, rr),
        }
        if self.has_chains:
            d = _chain_diff(self.prev, r)
            dtd = d.copy()
            for i, q in enumerate(self.prev):
                if q is not None:
                    dtd[q] -= d[i]
            dd = float(d @ d)
            if dd == 0:
                out["operand_scores"] = [0.0] * self.n
                out["operand_threshold"] = math.inf
            else:
                out["operand_scores"] = (self.DW @ d / dd).tolist()
                out["operand_threshold"] = self._threshold(dtd, dd)
        return out


def _ensure_store(path: Path, users: int):
    from ldw import Store

    store = Store(path) if (path / "config.json").is_file() else Store.create(path, {})
    ids = [f"user{j:02d}" for j in range(users)]
    have = set(store.user_ids())
    log(f"X11: {users} users ({len(have & set(ids))} reused)")
    for u in ids:
        if u not in have:
            store.add_user(u)
    if set(store.user_ids()) != set(ids):
        raise ValueError(f"X11: the store at {path} has other users")
    return store, ids


class Encoding:
    """How the broadcaster protects a document, for the attack harness.

    `encrypt(store, pdf)` returns the payload; `shape(copy, view, w, manifest,
    orig_view)` turns the leaker's decrypted copy into the copy this encoding
    would publish and returns (copy, kappa) with kappa the public per-value
    scale (None: unscaled). `w` and kappa are over the Signal values
    (`view.slots`; since C14 the baseline zeros are not among them). The baseline is the current pipeline; subclasses
    simulate a defence before (or instead of) implementing it in `ldw`."""

    name = "baseline"
    trace_check = True  # trace_document traces this encoding's copies

    def encrypt(self, store, pdf: bytes):
        from ldw import encrypt_document

        return encrypt_document(store, pdf)

    def shape(self, copy, view, w, manifest, orig_view):
        return copy, None


CURRENT = Encoding()  # the current pipeline


class CopyCase:
    """One record of one document: the leaker's (encoded) copy and everything
    the attacks and the scorer need."""

    def __init__(self, store, ids, keys, pdf, orig_view, rec, encoding):
        from ldw import Payload, decrypt_document, signal

        engine, msk = store.engine, store.master_key
        self.leaker = ids[rec % len(ids)]
        self.li = ids.index(self.leaker)
        payload = Payload.from_bytes(encoding.encrypt(store, pdf).to_bytes())
        self.doc_id = payload.doc_id.hex
        self.record, original, self.manifest = store.document(self.doc_id)
        copy = decrypt_document(payload, store.credential(self.leaker))
        view = View(signal.signal_values(copy), self.manifest)
        self.offsets = np.array(
            [
                float(self.manifest["offsets"].get(str(i), 0.0))
                for i in range(len(view.slots))
            ]
        )
        self.orig = np.array(original)
        w = view.signal(view.points) - self.offsets - self.orig
        copy, self.kappa = encoding.shape(copy, view, w, self.manifest, orig_view)
        if self.kappa is not None:
            view = View(signal.signal_values(copy), self.manifest)
            w = view.signal(view.points) - self.offsets - self.orig
        self.copy, self.view, self.w = copy, view, w
        self.scorer = Scorer(
            engine, self.record, keys, msk, view.sprev, kappa=self.kappa
        )


def run_document(
    store,
    ids,
    keys,
    name,
    pdf,
    records,
    attacks,
    check=True,
    encoding=CURRENT,
    catalogue=None,
) -> dict:
    """Every attack on `records` fresh copies of one document, protected by
    `encoding` (default: the current pipeline). `catalogue` maps attack names
    to specs (default: X11's sweep)."""
    from ldw import signal, trace_document

    orig_view = View(signal.signal_values(pdf))
    M = orig_view.M  # the walk until the first copy gives the Signal
    surface = predictable(orig_view)
    catalogue = catalogue or _sweep()
    rows = []
    start = time.time()
    check = check and encoding.trace_check
    for rec in range(records):
        case = CopyCase(store, ids, keys, pdf, orig_view, rec, encoding)
        li, doc_id, manifest = case.li, case.doc_id, case.manifest
        copy, view, offsets, orig, w = (
            case.copy,
            case.view,
            case.offsets,
            case.orig,
            case.w,
        )
        preds = metric_predictions(copy, view)
        scorer = case.scorer
        M = len(view.slots)  # the Signal; the walk is orig_view.M
        Dw = _chain_diff(view.sprev, w)
        orig_pts = np.array(orig_view.points)
        orig_ops = orig_view.written
        orig_seq = _seq_diff(orig_view, orig_view.points)
        copy_seq = _seq_diff(view, view.points)
        groups = defaultdict(list)  # the original's aligned groups per axis
        for i in range(orig_view.M):
            groups[(orig_view.axis[i], round(orig_view.points[i], 6))].append(i)
        groups = [g for g in groups.values() if len(g) > 1]

        def spread(T):
            dev = []
            for g in groups:
                mean = statistics.fmean(T[j] for j in g)
                dev.extend(T[i] - mean for i in g)
            return _rms(dev) if dev else None

        copy_spread = spread(view.points)
        traced: dict[str, dict] = {}
        for attack in attacks:
            spec = catalogue[attack]
            T = apply(view, spec["steps"], preds)
            attacked, R = write(copy, view, T, manifest)
            key = hashlib.sha256(attacked).hexdigest()
            back = signal.signal_values(attacked)
            P = np.array([v.point for v in back])
            # The read-back positions are what write() intended
            assert np.max(np.abs(P - np.array(R))) < 1e-9, (name, attack)
            r = view.signal(P) - offsets - orig
            row = {
                "document": name,
                "encoding": encoding.name,
                "record": rec,
                "attack": attack,
                "family": spec["family"],
                "params": spec["params"],
                "M": M,
            }
            changed = [b.written != c for b, c in zip(back, view.written)]
            restored_op = [b.written == o for b, o in zip(back, orig_ops)]
            restored_abs = np.abs(P - orig_pts) < TOL
            restored = [a or bool(b) for a, b in zip(restored_op, restored_abs)]
            # Within 0.01 pt of the original (a fifth of sigma_w): restored
            # up to decimals the copy cannot write
            near = np.abs(P - orig_pts) < 0.01
            row.update(
                snapped=sum(changed),
                restored=sum(c and x for c, x in zip(changed, restored)),
                restored_total=sum(restored),
                restored_near=int(sum(c and bool(x) for c, x in zip(changed, near))),
                exploited={
                    f: (
                        sum(x and fl for x, fl in zip(restored, flags)) / sum(flags)
                        if sum(flags)
                        else None
                    )
                    for f, flags in surface.items()
                },
                disp_copy_rms=_rms(P - np.array(view.points)),
                disp_copy_max=float(np.max(np.abs(P - np.array(view.points)))),
                disp_orig_rms=_rms(P - orig_pts),
                disp_orig_max=float(np.max(np.abs(P - orig_pts))),
                # Eq 12's budget is on the 99.7% quantile (G9)
                disp_orig_q997=float(np.quantile(np.abs(P - orig_pts), 0.997)),
                rel_copy_rms=_rms(_seq_diff(view, P) - copy_seq),
                rel_orig_rms=_rms(_seq_diff(view, P) - orig_seq),
                rel_copy_vs_orig_rms=_rms(copy_seq - orig_seq),
                align_spread=spread(P),
                align_spread_copy=copy_spread,
                abs_acc=_accounting(w, r),
                op_acc=_accounting(Dw, _chain_diff(view.sprev, r))
                if scorer.has_chains
                else None,
            )
            if not np.any(r):
                row.update(
                    erased=True, caught=False, false_accusations=0, untraceable=True
                )
            else:
                if key not in traced:
                    traced[key] = scorer.score(r)
                t = traced[key]
                s = t["scores"]
                accused = {j for j, x in enumerate(s) if x > t["threshold"]}
                op_margin = None
                if "operand_scores" in t:
                    os_ = t["operand_scores"]
                    accused |= {
                        j for j, x in enumerate(os_) if x > t["operand_threshold"]
                    }
                    op_margin = os_[li] / t["operand_threshold"]
                abs_margin = s[li] / t["threshold"]
                row.update(
                    erased=False,
                    score=s[li],
                    threshold=t["threshold"],
                    margin=abs_margin,
                    operand_score=t.get("operand_scores", [None] * len(ids))[li],
                    operand_threshold=t.get("operand_threshold"),
                    operand_margin=op_margin,
                    best_margin=max(
                        abs_margin, op_margin if op_margin is not None else -math.inf
                    ),
                    caught=li in accused,
                    false_accusations=len(accused - {li}),
                    untraceable=t["threshold"] >= 1
                    and t.get("operand_threshold", math.inf) >= 1,
                )
                if check and attack in ("none", STRONGEST):
                    # The shortcut against the real tracer
                    real = trace_document(store, attacked, doc_id=doc_id)
                    assert abs(real.threshold - t["threshold"]) < 1e-9 * max(
                        1, t["threshold"]
                    ), (name, attack)
                    for j, u in enumerate(ids):
                        assert abs(real.scores[u] - s[j]) < 1e-9, (name, attack, u)
                        if real.operand_scores is not None:
                            assert (
                                abs(real.operand_scores[u] - t["operand_scores"][j])
                                < 1e-9
                            )
                    assert sorted(real.accused) == sorted(ids[j] for j in accused)
                    row["checked"] = True
            rows.append(row)
        none = next(x for x in rows if x["record"] == rec and x["attack"] == "none")
        log(
            f"X11 {name} r={rec}: M={M}, clean margins {none['margin']:.2f}/"
            f"{none['operand_margin'] if none['operand_margin'] is None else round(none['operand_margin'], 2)}, "
            f"{len(traced)} distinct copies, metric "
            f"{'n/a' if preds is None else len(preds)}, {time.time() - start:.0f} s"
        )
    return {
        "M": M,
        "walk": orig_view.M,
        "records": records,
        "surface": {f: sum(x) / orig_view.M for f, x in surface.items()},
        "metric_available": preds is not None,
        "metric_candidates": None if preds is None else len(preds),
        "decimals": View(signal.signal_values(pdf)).decimals,
        "seconds": time.time() - start,
        "rows": rows,
    }


def snapping(
    store_path,
    users: int,
    records: int,
    small_records: int,
    documents=None,
    attacks=None,
) -> dict:
    """X11 on the committed corpus and PIC.pdf (G6)."""
    path = Path(store_path)
    store, ids = _ensure_store(path, users)
    keys = [k for batch in store.iter_users(64) for _, k in batch]
    attacks = QUICK_ATTACKS if attacks == "quick" else attacks or list(_sweep())
    docs = {}
    start = time.time()
    for name in documents or DOCUMENTS:
        pdf = document_pdf(name)
        from ldw import signal

        n = records if signal.count(pdf) >= 500 else small_records
        docs[name] = run_document(store, ids, keys, name, pdf, n, attacks)
    return {
        "users": users,
        "epsilon": EPSILON,
        "sigma_w": SIGMA_W,
        "attacks": {a: _sweep()[a] for a in attacks},
        "seconds": time.time() - start,
        "documents": docs,
    }


# The wild stage: one document per producer family, the attacks that
# mattered on the corpus
WILD_ATTACKS = [
    "none",
    "zero t=0.1",
    "step y g=0.15 m=3",
    "step xy g=0.15 m=3",
    "align x g=0.15 m=3",
    "align xy g=0.15 m=3",
    "grid absolute g=auto t=0.2",
    "grid operand g=1.0 t=0.2",
    "repeat g=0.2 m=3",
    "prog tol=0.2 m=3",
    "metric t=0.2",
    "C1 light",
    "C2 medium",
    "C3 strong",
    "C4 aggressive",
]


def wild(store_path, users: int, records: int, subset: Path = WILD_SUBSET) -> dict:
    """X11 on the wild per-family subset (corpus/wild/run.py --export-subset):
    file ids and aggregates only, the PDFs stay in the local cache."""
    sys.path.insert(0, str(ROOT / "corpus" / "wild"))
    import wildlib

    chosen = json.loads(Path(subset).read_text())
    store, ids = _ensure_store(Path(store_path), users)
    keys = [k for batch in store.iter_users(64) for _, k in batch]
    docs = {}
    start = time.time()
    for family, entry in sorted(chosen.items()):
        path = wildlib.local_path(wildlib.data_dir(), entry["file"])
        if not path.is_file():
            log(f"X11 wild: {entry['file']} not in the cache, skipped")
            continue
        try:
            result = run_document(
                store,
                ids,
                keys,
                entry["file"],
                path.read_bytes(),
                records,
                WILD_ATTACKS,
            )
        except Exception as e:  # noqa: BLE001 - one bad file must not stop the run
            log(f"X11 wild: {entry['file']} failed: {type(e).__name__}: {e}")
            docs[family] = {"file": entry["file"], "error": f"{type(e).__name__}: {e}"}
            continue
        result["file"] = entry["file"]
        docs[family] = result
    return {
        "users": users,
        "epsilon": EPSILON,
        "attacks": WILD_ATTACKS,
        "seconds": time.time() - start,
        "families": docs,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--wild", action="store_true", help="the wild subset stage")
    parser.add_argument("--records", type=int, default=1)
    parser.add_argument("--users", type=int, default=20)
    parser.add_argument(
        "--subset",
        type=Path,
        default=WILD_SUBSET,
        help="corpus/wild/run.py --export-subset's file (default: %(default)s)",
    )
    args = parser.parse_args()
    if args.wild:
        save(
            "X11-wild",
            wild(RESULTS / "X11-store", args.users, args.records, args.subset),
        )


if __name__ == "__main__":
    main()


# ---------------------------------------------------------------------------
# Summaries and figures (figures.py calls figures())


def summarize(data: dict) -> dict:
    """Per document and attack: the means over records of the costs and
    margins (best = the larger of the two domains' margins, the one that
    decides an accusation), and how many records caught the leaker."""
    out = {}
    for name, doc in data["documents"].items():
        by = defaultdict(list)
        for r in doc["rows"]:
            by[r["attack"]].append(r)
        rows = {}
        for attack, rs in by.items():

            def mean(f, rs=rs):
                xs = [r[f] for r in rs if r.get(f) is not None]
                return statistics.fmean(xs) if xs else None

            rows[attack] = {
                "family": rs[0]["family"],
                "records": len(rs),
                "caught": sum(r["caught"] for r in rs),
                "false_accusations": sum(r["false_accusations"] for r in rs),
                "untraceable": sum(bool(r.get("untraceable")) for r in rs),
                "best_margin": max(
                    (r.get("best_margin", 0.0) for r in rs), default=0.0
                ),  # the most favourable record for the tracer
                "mean_best_margin": mean("best_margin"),
                "margin": mean("margin"),
                "operand_margin": mean("operand_margin"),
                **{
                    f: mean(f)
                    for f in (
                        "disp_copy_rms",
                        "disp_copy_max",
                        "disp_orig_rms",
                        "rel_copy_rms",
                        "rel_orig_rms",
                        "align_spread",
                        "align_spread_copy",
                        "snapped",
                        "restored",
                        "restored_near",
                    )
                },
                "kept": statistics.fmean(r["abs_acc"]["kept"] for r in rs),
                "noise": statistics.fmean(r["abs_acc"]["noise"] for r in rs),
                "op_kept": mean_acc(rs, "kept"),
                "op_noise": mean_acc(rs, "noise"),
                "exploited": statistics.fmean(r["exploited"]["any"] or 0 for r in rs),
            }
        # The cheapest attack (displacement from the copy) that leaves the
        # leaker unaccused in every record
        escapes = [(v["disp_copy_rms"], a) for a, v in rows.items() if v["caught"] == 0]
        out[name] = {
            "M": doc["M"],
            "surface": doc["surface"],
            "attacks": rows,
            "cheapest_escape": min(escapes)[1] if escapes else None,
        }
    return out


def mean_acc(rs, f):
    xs = [r["op_acc"][f] for r in rs if r.get("op_acc")]
    return statistics.fmean(xs) if xs else None


def pareto(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """The attacker's frontier: sorted by cost, the points whose margin is
    below every cheaper point's."""
    out, best = [], math.inf
    for cost, margin in sorted(points):
        if margin < best:
            out.append((cost, margin))
            best = margin
    return out


XMAX = 0.6  # pt: the figures' cost axis


def figures(plt, series, ink2, muted, figures_dir, data) -> None:
    summary = summarize(data)
    for field, label, fname, xmax in (
        (
            "disp_copy_rms",
            "attacker's displacement from the copy, RMS (pt)",
            "x11-tradeoff.png",
            XMAX,
        ),
        (
            "rel_orig_rms",
            "relative error left: neighbour distances vs the original, RMS (pt)",
            "x11-relative.png",
            0.25,
        ),
    ):
        names = list(summary)
        cols = 3
        rows_ = math.ceil(len(names) / cols)
        fig, axes = plt.subplots(rows_, cols, figsize=(11, 3.1 * rows_), squeeze=False)
        for ax, name in zip(axes.flat, names):
            doc = summary[name]
            pts, comb, erased = [], [], []
            for attack, v in doc["attacks"].items():
                if v[field] is None:
                    continue
                if v["mean_best_margin"] is None:  # the copy equals the original
                    erased.append((v[field], 0.01))
                    continue
                y = max(v["mean_best_margin"], 0.01)
                (comb if v["family"] == "combined" else pts).append((v[field], y))
            if erased:
                ax.scatter(
                    *zip(*erased),
                    s=36,
                    marker="x",
                    color=series[2],
                    label="erased",
                    zorder=5,
                )
            if pts:
                ax.scatter(
                    *zip(*pts), s=10, color=muted, label="single attacks", zorder=2
                )
            if comb:
                ax.scatter(
                    *zip(*comb), s=28, color=series[0], label="combined", zorder=3
                )
            front = pareto(pts + comb + erased)
            if front:
                ax.step(
                    *zip(*front),
                    where="post",
                    color=series[1],
                    lw=1.5,
                    label="frontier",
                    zorder=4,
                )
            ax.axhline(1, color=ink2, lw=1, ls="--")
            ax.set_yscale("log")
            ax.set_xlim(0, xmax)  # costlier attacks are visible anyway
            ax.set_title(f"{name} (M = {doc['M']:,})")
            if field == "rel_orig_rms":
                ax.axvline(
                    doc["attacks"]["none"]["rel_orig_rms"], color=muted, lw=1, ls=":"
                )
        for ax in axes.flat[len(names) :]:
            ax.axis("off")
        handles = {}
        for ax in axes.flat:
            for h, name_ in zip(*ax.get_legend_handles_labels()):
                handles.setdefault(name_, h)
        axes[0][0].legend(handles.values(), handles.keys(), loc="lower left")
        fig.supxlabel(label, color=ink2)
        fig.supylabel(
            "leaker's margin (score / threshold, best domain, mean over records)",
            color=ink2,
        )
        fig.suptitle(
            f"X11. Blind snapping: accused above the dashed line (x > {xmax} pt not shown)"
            + ("; dotted: the copy's own" if field == "rel_orig_rms" else ""),
            x=0.01,
            ha="left",
            fontweight="bold",
        )
        fig.tight_layout()
        fig.savefig(figures_dir / fname, dpi=140)
        plt.close(fig)
