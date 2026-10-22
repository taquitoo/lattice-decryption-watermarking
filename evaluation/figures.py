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


def main() -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    separation()
    quantization()
    collusion()
    dither()
    if (RESULTS / "X7.json").is_file():  # X7 is not part of the default run
        calibration()
    print(f"figures in {FIGURES}")


if __name__ == "__main__":
    main()
