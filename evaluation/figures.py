"""Figures for docs/EVALUATION.md from build/evaluation/*.json.

    uv run python evaluation/figures.py

Static PNGs (light surface) for the Markdown report. Colors follow a fixed
categorical order: the leaker / coalition is always slot 1 (blue), the
threshold is always the secondary ink, innocents are muted gray.
"""

from __future__ import annotations

import statistics
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import FIGURES, RESULTS, load  # noqa: E402

SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
MUTED = "#a3a29c"
GRID = "#e6e5e0"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]  # blue, orange, aqua

plt.rcParams.update(
    {
        "figure.facecolor": SURFACE,
        "axes.facecolor": SURFACE,
        "axes.edgecolor": GRID,
        "axes.labelcolor": INK_2,
        "axes.titlecolor": INK,
        "axes.titlesize": 11,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "xtick.color": INK_2,
        "ytick.color": INK_2,
        "font.size": 9,
        "legend.frameon": False,
        "lines.linewidth": 2,
        "lines.markersize": 5,
    }
)


def _mean_by(rows, key, field):
    groups = defaultdict(list)
    for r in rows:
        groups[r[key]].append(r[field])
    xs = sorted(groups)
    return xs, [statistics.fmean(groups[x]) for x in xs]


def _min_by(rows, key, field):
    groups = defaultdict(list)
    for r in rows:
        groups[r[key]].append(r[field])
    xs = sorted(groups)
    return xs, [min(groups[x]) for x in xs]


def separation() -> None:
    data = load("X1")
    rows = data["rows"]
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    xs, guilty = _mean_by(rows, "M", "guilty")
    _, threshold = _mean_by(rows, "M", "threshold")
    ax.scatter(
        [r["M"] for r in rows],
        [r["innocent_max"] for r in rows],
        s=14,
        color=MUTED,
        label=f"largest innocent score ({data['n'] - 1} users)",
        zorder=2,
    )
    ax.plot(xs, guilty, marker="o", color=SERIES[0], label="leaker", zorder=3)
    ax.plot(
        xs,
        threshold,
        color=INK_2,
        linestyle="--",
        linewidth=1.5,
        label=f"threshold (ε = {data['epsilon']:g})",
    )
    ax.set_xscale("log", base=2)
    ax.set_xlabel("watermarked values M")
    ax.set_ylabel("normalized score")
    ax.set_title("X1. Leaker and innocent scores as the document grows")
    ax.legend(loc="upper right")
    fig.tight_layout()
    fig.savefig(FIGURES / "x1-separation.png", dpi=160)
    plt.close(fig)


def quantization() -> None:
    data = load("X2")
    names = list(data["datasets"])
    fig, axes = plt.subplots(1, len(names), figsize=(6.4 * len(names), 3.8))
    if len(names) == 1:
        axes = [axes]
    labels = {
        "grid": "rounding, unrelated grid (Eq 9 model)",
        "noise": "Gaussian noise, same variance",
        "aligned": "rounding to multiples of δ",
    }
    for ax, name in zip(axes, names):
        info = data["datasets"][name]
        rows = [r for r in data["rows"] if r["dataset"] == name and not r["erased"]]
        for i, attack in enumerate(["grid", "noise", "aligned"]):
            sub = [r for r in rows if r["attack"] == attack]
            for r in sub:
                r["margin"] = max(r["guilty"], 1e-6) / r["threshold"]
            xs, ys = _mean_by(sub, "delta", "margin")
            ax.plot(xs, ys, marker="o", color=SERIES[i], label=labels[attack])
        ax.axhline(1, color=INK_2, linestyle="--", linewidth=1.5, label="threshold")
        for value, text in (
            (info["delta_fixed"], "δ* fixed τ"),
            (info["delta_per_trace"], "δ* per trace"),
            (info["delta_paper"], "δ* Eq 9"),
        ):
            ax.axvline(value, color=MUTED, linewidth=1)
            ax.text(value, 30, text, color=INK_2, ha="center", va="bottom", fontsize=8)
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_ylim(0.01, 30)
        ax.set_xlabel("quantization step δ (pt)")
        ax.set_ylabel("leaker's score / threshold")
        ax.set_title(f"X2. {name}, M = {info['M']:,}", pad=16)
    axes[0].legend(loc="lower left")  # caught above 1, missed below
    fig.tight_layout()
    fig.savefig(FIGURES / "x2-quantization.png", dpi=160)
    plt.close(fig)


def collusion() -> None:
    data = load("X3")
    rows = data["rows"]
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    for i, M in enumerate(sorted({r["M"] for r in rows})):
        sub = [r for r in rows if r["M"] == M]
        xs, caught = _mean_by(sub, "c", "caught")
        ax.plot(xs, caught, marker="o", color=SERIES[i], label=f"M = {M:,}: members")
        for r in sub:
            r["false_rate"] = r["false_accusations"] / data["innocents"]
        _, false = _mean_by(sub, "c", "false_rate")
        ax.plot(
            xs,
            false,
            color=SERIES[i],
            linestyle="--",
            linewidth=1.5,
            label=f"M = {M:,}: innocents",
        )
        c_star = statistics.fmean(r["c_star"] for r in sub if r["c"] == max(xs))
        ax.axvline(c_star, color=SERIES[i], linewidth=1, linestyle=":")
        ax.text(c_star, 0.05, f" c* ≈ {c_star:.0f}", color=INK_2, fontsize=8)
    ax.set_xscale("log", base=2)
    ax.set_ylim(-0.03, 1.05)
    ax.set_xlabel("coalition size c (copies averaged)")
    ax.set_ylabel("fraction accused")
    ax.set_title("X3. Averaging coalitions, per-trace threshold")
    ax.legend(loc="center left")
    fig.tight_layout()
    fig.savefig(FIGURES / "x3-collusion.png", dpi=160)
    plt.close(fig)


def dither() -> None:
    data = load("X5")
    rows = data["rows"]
    fig, (left, right) = plt.subplots(1, 2, figsize=(12.8, 3.8))
    for i, attack in enumerate(
        ["operands to whole units", "positions to whole points"]
    ):
        sub = [r for r in rows if r["attack"] == attack]
        for r in sub:
            best = 0.0
            if not r["erased"]:
                best = max(r["absolute_margin"], r["operand_margin"])
            r["best"] = max(best, 1e-2)
        xs, ys = _mean_by(sub, "amplitude", "best")
        left.plot(xs, ys, marker="o", color=SERIES[i], label=f"leaker {attack}")
    left.axhline(1, color=INK_2, linestyle="--", linewidth=1.5, label="threshold")
    left.set_yscale("log")
    left.set_ylim(0.01, 10)
    left.set_xlabel("dither width A (pt)")
    left.set_ylabel("leaker's best score / threshold")
    left.set_title(f"X5. Rounding an integer-coordinate PDF, M = {data['M']:,}")
    left.legend(loc="lower right")
    sub = [r for r in rows if r["attack"] == "none"]
    xs, rms = _mean_by(sub, "amplitude", "shift_rms")
    _, worst = _mean_by(sub, "amplitude", "shift_max")
    right.plot(xs, worst, marker="o", color=SERIES[1], label="largest shift")
    right.plot(xs, rms, marker="o", color=SERIES[0], label="RMS shift")
    right.axhline(0.15, color=MUTED, linewidth=1)
    right.text(0, 0.16, "0.15 pt (Eq 12)", color=INK_2, fontsize=8, va="bottom")
    right.set_xlabel("dither width A (pt)")
    right.set_ylabel("displacement from the clean layout (pt)")
    right.set_title("X5. What every user's copy pays")
    right.legend(loc="upper left")
    fig.tight_layout()
    fig.savefig(FIGURES / "x5-dither.png", dpi=160)
    plt.close(fig)


def calibration() -> None:
    """X7: the tail of innocent scores normalized by their trace's
    TraceDeviation, against N(0, 1) (the deviation is the scores' standard
    deviation) and the sub-Gaussian bound 2 exp(-t^2 / 2) that the per-trace
    threshold rests on (A15)."""
    import math

    data = load("X7")
    z = sorted(abs(v) for row in data["rows"] for v in row["z"])
    n = len(z)
    ts = [0.5 * i for i in range(1, 13)]
    measured = []
    for t in ts:
        # fraction of |z| above t (binary search on the sorted list)
        lo, hi = 0, n
        while lo < hi:
            mid = (lo + hi) // 2
            if z[mid] > t:
                hi = mid
            else:
                lo = mid + 1
        measured.append((n - lo) / n)
    gaussian = [math.erfc(t / math.sqrt(2)) for t in ts]
    bound = [min(1.0, 2 * math.exp(-t * t / 2)) for t in ts]
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    shown = [(t, m) for t, m in zip(ts, measured) if m > 0]
    ax.plot(
        *zip(*shown),
        marker="o",
        color=SERIES[0],
        label=f"measured ({n:,} innocent scores)",
    )
    ax.plot(ts, gaussian, color=SERIES[1], linewidth=1.5, label="N(0, 1)")
    ax.plot(
        ts,
        bound,
        color=INK_2,
        linestyle="--",
        linewidth=1.5,
        label="bound: 2 exp(-t²/2)",
    )
    ax.set_yscale("log")
    ax.set_ylim(max(0.5 / n, 1e-9), 1.2)
    ax.set_xlabel("|innocent score| / TraceDeviation")
    ax.set_ylabel("fraction above")
    ax.set_title("X7. The innocent tail against the per-trace bound")
    ax.legend(loc="lower left")
    fig.tight_layout()
    fig.savefig(FIGURES / "x7-calibration.png", dpi=160)
    plt.close(fig)


def coalition_bounds(name: str = "X8", out: Path | None = None) -> None:
    """X8: the fraction of coalition members accused against c/c*, with the
    Gaussian member model's prediction, and the members' spread against
    sqrt((1 + 1/l)(c - 1)/M) (A14). `name` and `out` let a quick run be
    drawn elsewhere (e.g. "X8-quick" into a scratch file)."""
    data = load(name)
    rows = data["rows"]
    Ms = sorted({r["M"] for r in rows})
    fig, axes = plt.subplots(
        2, len(Ms), figsize=(3.4 * len(Ms) + 0.4, 5.6), squeeze=False
    )
    for i, M in enumerate(Ms):
        sub = [r for r in rows if r["M"] == M]
        c_star = sub[0]["c_star"]
        for r in sub:
            r["x"] = r["c"] / c_star
            r["one"] = 1.0 if r["at_least_one"] else 0.0
        xs, caught = _mean_by(sub, "x", "caught")
        _, worst = _min_by(sub, "x", "caught")
        _, one = _mean_by(sub, "x", "one")
        _, pred = _mean_by(sub, "x", "pred_caught")
        _, pred_apriori = _mean_by(sub, "x", "pred_caught_apriori")
        ax = axes[0][i]
        ax.plot(xs, pred_apriori, color=INK_2, linewidth=1.5, label="model, a priori")
        ax.plot(
            xs,
            pred,
            color=INK_2,
            linestyle="--",
            linewidth=1.5,
            label="model, per-trace τ",
        )
        ax.plot(xs, caught, marker="o", color=SERIES[0], label="members caught (mean)")
        ax.plot(
            xs,
            worst,
            marker="v",
            linewidth=1,
            color=SERIES[0],
            alpha=0.5,
            label="worst trace",
        )
        ax.plot(
            xs,
            one,
            marker="s",
            linewidth=1,
            color=SERIES[1],
            label="≥ 1 member accused",
        )
        for x, text in ((0.25, "c*/4"), (1, "c*")):
            ax.axvline(x, color=MUTED, linewidth=1, linestyle=":")
            ax.text(x, 1.06, text, color=INK_2, fontsize=8, ha="center")
        ax.set_ylim(-0.03, 1.05)
        ax.set_xlabel(f"c / c*   (c* ≈ {c_star:.0f})")
        ax.set_title(f"M = {M:,}", pad=14)
        if i == 0:
            ax.set_ylabel("fraction of members accused")
            ax.legend(loc="lower left", fontsize=7)

        ax = axes[1][i]
        _, measured = _mean_by(sub, "x", "member_std")
        _, predicted = _mean_by(sub, "x", "member_std_pred")
        ax.plot(
            xs, predicted, color=INK_2, linewidth=1.5, label="√((1 + 1/ℓ)(c − 1)/M)"
        )
        ax.plot(xs, measured, marker="o", color=SERIES[0], label="measured")
        ax.set_xlabel("c / c*")
        if i == 0:
            ax.set_ylabel("member score std")
            ax.legend(loc="upper left", fontsize=7)
    fig.suptitle(
        f"X8. Coalitions near c*/4 and c*\n{data['records']} records per "
        f"point, n = {data['users']} users scored",
        x=0.01,
        ha="left",
        fontsize=11,
        fontweight="bold",
        color=INK,
    )
    fig.tight_layout()
    fig.savefig(out or FIGURES / "x8-coalition-bounds.png", dpi=160)
    plt.close(fig)
    member_tail_figure(data, None if out is None else out.with_name("x8-tail.png"))


def member_tail_figure(data: dict, out: Path | None = None) -> None:
    """X8 (c): the lower tail of members' normalized scores against the
    Gaussian member model, the distribution behind the predicted miss rate
    at c*/4 (computed from the member scores, so older X8 results work too)."""
    import math

    from common import member_tail

    ts = [0.5 * i for i in range(2, 10)]
    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    for i, M in enumerate(sorted({r["M"] for r in data["rows"]})):
        tail = member_tail([r for r in data["rows"] if r["M"] == M], data["width"], ts)
        shown = [(t, tail["below"][str(t)]) for t in ts if tail["below"][str(t)] > 0]
        ax.plot(
            *zip(*shown),
            marker="o",
            color=SERIES[i],
            label=f"M = {M:,} ({tail['count']:,} member scores)",
        )
    ax.plot(
        ts,
        [0.5 * math.erfc(t / math.sqrt(2)) for t in ts],
        color=INK_2,
        linestyle="--",
        linewidth=1.5,
        label="model: N(0, 1)",
    )
    ax.set_yscale("log")
    ax.set_xlabel("t, with z = (S − 1) / √((1 + 1/ℓ)(c − 1)/M)")
    ax.set_ylabel("fraction of members with z < −t")
    ax.set_title("X8. The members' lower tail against the Gaussian model")
    ax.legend(loc="lower left", fontsize=8)
    fig.tight_layout()
    fig.savefig(out or FIGURES / "x8-member-tail.png", dpi=160)
    plt.close(fig)


def _precision_mean(rows, doc, rule, field):
    vals = [
        r[field]
        for r in rows
        if r["document"] == doc and r["rule"] == rule and r.get(field) is not None
    ]
    return statistics.fmean(vals) if vals else None


def _precision_ratio(rows, doc, rule, field):
    """Mean over records of field(rule) / field(R0), the former rule (C7
    before 2026-10-27)."""
    base = {
        r["record"]: r[field]
        for r in rows
        if r["document"] == doc and r["rule"] == "R0" and r.get(field)
    }
    vals = [
        r[field] / base[r["record"]]
        for r in rows
        if r["document"] == doc
        and r["rule"] == rule
        and r.get(field) is not None
        and r["record"] in base
    ]
    return statistics.fmean(vals) if vals else None


# X10: documents drawn in color (the others are muted gray)
PRECISION_HIGHLIGHT = {
    "cairo-slides": SERIES[0],  # large units k = 8-40
    "reportlab-integer": SERIES[1],  # whole numbers: the cap decides
    "PIC": SERIES[2],
}


def _precision_line(ax, x, y, doc, **kw):
    color = PRECISION_HIGHLIGHT.get(doc, MUTED)
    main = doc in PRECISION_HIGHLIGHT
    ax.plot(
        x,
        y,
        marker="o",
        color=color,
        lw=2 if main else 1,
        markersize=5 if main else 3,
        label=doc if main else None,
        zorder=3 if main else 2,
        **kw,
    )


def precision() -> None:
    """X10: added error, leaker score and detectability by written-precision
    rule (R0-R4), one line per document."""
    data = load("X10")
    rows = data["rows"]
    docs = [d for d in data["documents"] if d != "scan"]  # 2 values
    rules = ["R0", "R1", "R2", "R3", "R4"]
    sigma = data["sigma_w"]

    fig, axes = plt.subplots(1, 3, figsize=(13, 4.2))
    ax = axes[0]
    for doc in docs:
        y = [_precision_mean(rows, doc, r, "error_rms") for r in rules]
        _precision_line(ax, rules, y, doc)
    ax.axhline(0.1 * sigma, color=INK_2, ls="--", lw=1)
    ax.text(4, 0.1 * sigma * 1.15, "10% of σ_w", color=INK_2, fontsize=8, ha="right")
    ax.set_yscale("log")
    ax.set_ylabel("added error, RMS (pt)")
    ax.set_title("Added error by rule")
    ax.legend(loc="lower right", fontsize=8)

    ax = axes[1]
    for doc in docs:
        y = [_precision_mean(rows, doc, r, "score") for r in rules]
        _precision_line(ax, rules, y, doc)
    ax.set_ylabel("leaker's score (absolute domain)")
    ax.set_title("Leaker's score by rule")

    ax = axes[2]
    for doc in docs:
        y = [100 * _precision_mean(rows, doc, r, "above_max") for r in rules]
        _precision_line(ax, rules, y, doc)
    ax.set_ylabel("operands with more decimals than the original's max (%)")
    ax.set_title("Detectability by rule")
    fig.suptitle(
        "X10. Written precision: R0 the former C7 step, R1/R2 3 decimals without/with "
        "feedback, R3/R4 the document's decimals (per document/operator)",
        fontsize=9,
        color=INK_2,
        x=0.01,
        ha="left",
    )
    fig.tight_layout()
    fig.savefig(FIGURES / "x10-precision.png", dpi=160)
    plt.close(fig)


def precision_limits() -> None:
    """X10: the limits of matching. The coarsest step allowed (the cap) swept
    for R3 (the document's decimals) and for 3 decimals with feedback (D3)."""
    data = load("X10")
    rows = data["rows"]
    docs = [d for d in data["documents"] if d != "scan"]
    caps = data["caps"]
    sigma = data["sigma_w"]

    def name(family, cap):
        if family == "R3" and cap == data["default_cap"]:
            return "R3"
        return f"{family} cap {cap:g}"

    fig, axes = plt.subplots(2, 2, figsize=(11, 7.4))
    panels = [
        (axes[0][0], "error_rms", "added error, RMS (pt)", "Added error", True),
        (
            axes[0][1],
            "cap_override",
            "values whose decimals the cap raised (%)",
            "How often the cap overrides the match",
            False,
        ),
        (
            axes[1][0],
            "margin",
            "leaker's margin, relative to the former rule (R0)",
            "Leaker's margin (absolute domain)",
            False,
        ),
        (
            axes[1][1],
            "above_max",
            "operands with more decimals than the original's max (%)",
            "Detectability",
            False,
        ),
    ]
    for ax, field, ylabel, title, log in panels:
        for doc in docs:
            for family, ls in (("R3", "-"), ("D3", ":")):
                if family == "D3" and doc not in PRECISION_HIGHLIGHT:
                    continue
                if field == "cap_override":
                    y = [
                        100
                        * data["documents"][doc]["rules"][name(family, c)][
                            "cap_override"
                        ]
                        for c in caps
                    ]
                elif field == "margin":
                    y = [
                        _precision_ratio(rows, doc, name(family, c), field)
                        for c in caps
                    ]
                else:
                    y = [
                        _precision_mean(rows, doc, name(family, c), field) for c in caps
                    ]
                    if field == "above_max":
                        y = [100 * v for v in y]
                color = PRECISION_HIGHLIGHT.get(doc, MUTED)
                main = doc in PRECISION_HIGHLIGHT
                ax.plot(
                    caps,
                    y,
                    marker="o",
                    ls=ls,
                    color=color,
                    lw=2 if main else 1,
                    markersize=5 if main else 3,
                    label=(f"{doc}" if family == "R3" else f"{doc}, 3 decimals")
                    if main
                    else None,
                    zorder=3 if main else 2,
                )
        if field == "error_rms":
            ax.plot(
                caps,
                [c / 12**0.5 for c in caps],
                color=INK_2,
                ls="--",
                lw=1,
                label="cap / √12",
            )
            ax.axhline(0.1 * sigma, color=INK_2, ls="-.", lw=1, label="10% of σ_w")
        ax.set_xscale("log")
        if log:
            ax.set_yscale("log")
        ax.set_xlabel("coarsest step allowed, the cap (pt)")
        ax.set_ylabel(ylabel)
        ax.set_title(title)
    # The detectability panel's middle is empty for every document
    handles, labels = axes[0][0].get_legend_handles_labels()
    axes[1][1].legend(handles, labels, loc="center right", fontsize=7)
    fig.suptitle(
        "X10. Limits of matching: solid = the document's decimals (R3), dotted = "
        "3 decimals; gray = other documents",
        fontsize=9,
        color=INK_2,
        x=0.01,
        ha="left",
    )
    fig.tight_layout()
    fig.savefig(FIGURES / "x10-limits.png", dpi=160)
    plt.close(fig)


# X12: the tiers of features, from all to the inherent ones only
X12_TIERS = [
    ("all", "all features"),
    ("structure+syntax", "file structure + syntax"),
    ("values", "Signal values"),
    ("values-noncosmetic", "values, cosmetic ones fixed"),
    ("inherent", "inherent values only"),
]


def detectability() -> None:
    """X12: per producer family, the AUC of each tier's detector (matched
    copies; legacy and zeros-exempt copies for comparison), and the value
    tiers' detection rate at 1% false alarms against the Signal's size."""
    import numpy as np

    data = load("X12")
    variants = data["variants"]
    cols = [("matched", t, label) for t, label in X12_TIERS]
    cols += [
        ("legacy", "values", "legacy copies: values"),
        ("exempt", "values-noncosmetic", "zeros exempt: values, cosmetic fixed"),
        ("exempt", "inherent", "zeros exempt: inherent"),
    ]
    families = sorted(
        f for f, n in data["families"].items() if n >= 10
    )  # families with enough files for an AUC
    grid = np.full((len(families) + 1, len(cols)), np.nan)
    for j, (v, t, _) in enumerate(cols):
        tier = variants[v]["tiers"][t]
        for i, f in enumerate(families):
            a = tier["families"].get(f)
            grid[i, j] = np.nan if a is None else a
        grid[-1, j] = tier["auc"]
    rows = [f"{f} ({data['families'][f]})" for f in families] + ["all families"]
    fig, ax = plt.subplots(figsize=(8.6, 0.26 * len(rows) + 2.2))
    ax.imshow(grid, cmap="Blues", vmin=0.5, vmax=1, aspect="auto")
    ax.grid(False)
    for i in range(grid.shape[0]):
        for j in range(grid.shape[1]):
            if not np.isnan(grid[i, j]):
                ax.text(
                    j,
                    i,
                    f"{grid[i, j]:.2f}",
                    ha="center",
                    va="center",
                    fontsize=7,
                    color="white" if grid[i, j] > 0.8 else INK,
                )
    ax.set_xticks(range(len(cols)), [c[2] for c in cols], rotation=30, ha="right")
    ax.set_yticks(range(len(rows)), rows, fontsize=7)
    ax.axhline(len(rows) - 1.5, color=SURFACE, linewidth=3)
    ax.axvline(len(X12_TIERS) - 0.5, color=SURFACE, linewidth=3)
    ax.set_title("X12. Copy vs original of the same producer: AUC (0.5 = chance)")
    fig.tight_layout()
    fig.savefig(FIGURES / "x12-auc.png", dpi=160)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.4, 3.6))
    for color, (tier, label) in zip(SERIES, X12_TIERS[2:]):
        for variant, style in (("matched", "-"), ("exempt", ":")):
            curve = data["prefix"].get(variant, {})
            ms = sorted(curve, key=int)
            ax.plot(
                [int(m) for m in ms],
                [curve[m][tier]["detected_1pct"] for m in ms],
                style,
                color=color,
                marker="o" if style == "-" else None,
                label=label if variant == "matched" else None,
            )
    ax.set_xscale("log")
    ax.set_ylim(0, 1.02)
    ax.set_xlabel("Signal values seen (the first m, in walk order)")
    ax.set_ylabel("copies detected at 1% false alarms")
    ax.set_title("X12. Detection against document size (dotted: zeros exempt)")
    ax.legend(loc="lower right")
    fig.tight_layout()
    fig.savefig(FIGURES / "x12-size.png", dpi=160)
    plt.close(fig)


def main() -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    separation()
    quantization()
    collusion()
    dither()
    if (RESULTS / "X7.json").is_file():  # X7 is not part of the default run
        calibration()
    if (RESULTS / "X8.json").is_file():  # nor is X8
        coalition_bounds()
    if (RESULTS / "X10.json").is_file():  # nor is X10
        precision()
        precision_limits()
    if (RESULTS / "X11.json").is_file():  # nor is X11
        import snapping

        snapping.figures(plt, SERIES, INK_2, MUTED, FIGURES, load("X11"))
    if (RESULTS / "X12.json").is_file():  # nor is X12
        detectability()
    print(f"figures in {FIGURES}")


if __name__ == "__main__":
    main()
