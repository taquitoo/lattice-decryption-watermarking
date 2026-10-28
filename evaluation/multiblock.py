"""X13: the a-priori estimate on documents of several blocks (A14, A15).

A document of M > N/2 values is encrypted in B = M/(N/2) blocks, each
decrypted with the same user offset g. A leaker's watermark at slot k is then
correlated across blocks, and an innocent score's variance gains a positive
cross term: the factor f = 1 + sum_k B_k (B_k - 1) / (2 (l + 1) M), with B_k
the blocks covering slot k (derivation: docs/dev-logs/apriori-multiblock-
2026-10-28/). The per-trace threshold (TraceDeviation) includes it exactly;
the a-priori AccusationThreshold and evaluation/common.py's closed forms
assumed f = 1.

This experiment measures, at production parameters, for documents of B = 1
(control), 1.5, 2, 3 and 5 blocks:
- clean leaks (one rotating leaker): the per-trace deviation D against the
  closed form with and without f, the estimate's ratio to the per-trace
  threshold, and the innocent scores' S/D spread (1 by A15);
- noisy leaks: Gaussian noise of variance 4 sigma_w^2, and rounding to a 1 pt
  grid (f multiplies only the watermark's part, so the gap shrinks with the
  noise);
- averaging coalitions of `coalition` users: D, the innocent S/D spread, and
  the members' spread around 1 against A14's model and the corrected one.

Every user's expected watermark is computed once per record and the scores are
<w, w_exp,j> / <w, w> as numpy dot products (the formula TraceScores applies;
X8's shortcut, with the same safeguard against the engine path on the first
record of each B).

Run: uv run python evaluation/run.py --only X13 (about 25 min).
"""

from __future__ import annotations

import math
import random
import statistics
import time

import numpy as np

from common import (
    EPSILON,
    SIGMA_W,
    Population,
    cross_factor,
    innocent_std,
    log,
    member_std,
    trace,
    z_squared,
)


def _layout(M: int, rng: random.Random) -> list[float]:
    """Page coordinates with 3 decimals, as real layouts are written; the
    rounding attack needs originals that are not on its grid."""
    return [round(rng.uniform(0, 792), 3) for _ in range(M)]


def _std_ratio(zs: list[float]) -> dict:
    """The std of S/D over innocent scores, with the half-width of its 5.33
    sigma window under kurtosis 3 (the scores are Gaussian given the leak:
    rel. std of a sample std = sqrt((k - 1) / (4 n)))."""
    n = len(zs)
    return {
        "std": statistics.pstdev(zs) if n else math.nan,
        "count": n,
        "window": 5.33 * math.sqrt(2 / (4 * n)) if n else math.nan,
    }


def multiblock(
    pop: Population,
    blocks: list[float],
    users: int,
    records: int,
    coalition: int,
    noise_var: float = 4 * SIGMA_W**2,
    grid: float = 1.0,
) -> dict:
    """X13 (see the module docstring). `blocks` are document lengths in
    blocks (M = round(B · N/2)); each record encrypts a fresh layout and
    traces a clean leak, the two noisy leaks and one coalition."""
    engine = pop.engine
    width = engine.width
    slots = engine.slot_count
    pool = pop.ensure(users)
    n = len(pool)
    z = math.sqrt(z_squared(n))
    rng = random.Random(13)
    nrng = np.random.default_rng(13)
    out = []
    for B in blocks:
        M = round(B * slots)
        f = cross_factor(M, slots, width)
        assert abs(engine.cross_block_factor(M) / f - 1) < 1e-12
        cases: dict[str, dict] = {
            "clean": {"D": [], "z": []},
            "noise": {"D": [], "z": []},
            "grid": {"D": [], "z": []},
            "coalition": {"D": [], "z": [], "members": []},
        }
        estimate_ratio = []  # the corrected estimate over tau (1 expected)
        start = time.time()
        for r in range(records):
            values = _layout(M, rng)
            ct, record = engine.encrypt_signal(pop.public_key, values)
            expected = np.array(
                [engine.expected_watermark(record, u, pop.master_key) for u in pool]
            )
            original = np.array(values)
            leaker = r % n
            copy = np.array(engine.decrypt_signal(pool[leaker], ct))
            order = list(range(n))
            rng.shuffle(order)
            members = order[:coalition]
            average = np.mean(
                [np.array(engine.decrypt_signal(pool[j], ct)) for j in members],
                axis=0,
            )
            leaks = {
                "clean": (copy - original, [leaker]),
                "noise": (
                    copy - original + nrng.normal(0, math.sqrt(noise_var), M),
                    [leaker],
                ),
                "grid": (np.round(copy / grid) * grid - original, [leaker]),
                "coalition": (average - original, members),
            }
            for name, (w, guilty) in leaks.items():
                wl = w.tolist()
                D = engine.trace_deviation(wl, record)
                scores = expected @ w / float(w @ w)
                if r == 0 and name in ("clean", "coalition"):
                    check = trace(pop, wl, record, pool, c_max=len(guilty))
                    assert abs(check["deviation"] - D) <= 1e-12 * D
                    assert np.allclose(check["scores"], scores, rtol=0, atol=1e-9)
                case = cases[name]
                case["D"].append(D)
                case["z"] += [float(scores[j]) / D for j in range(n) if j not in guilty]
                if name == "coalition":
                    case["members"] += [float(scores[j]) for j in guilty]
                if name == "clean":
                    estimate = engine.accusation_threshold(M, n, EPSILON, 1)
                    estimate_ratio.append(estimate / (z * D))
            log(
                f"X13 B={B} M={M} r={r}: D clean {cases['clean']['D'][-1]:.5f}, "
                f"{time.time() - start:.0f} s"
            )
        noise = {"clean": 0.0, "noise": noise_var, "grid": grid**2 / 12}
        row = {
            "B": B,
            "M": M,
            "f": f,
            "records": records,
            "users": n,
            "estimate_over_tau": {
                "mean": statistics.fmean(estimate_ratio),
                "sd": statistics.stdev(estimate_ratio),
                "pred": 1.0,
                # the estimate before the correction (f = 1) is this mean
                # times f^(-1/2)
                "single_block_mean": statistics.fmean(estimate_ratio) * f**-0.5,
                "single_block_pred": f**-0.5,
            },
        }
        for name, case in cases.items():
            c = coalition if name == "coalition" else 1
            v = noise.get(name, 0.0)
            pred = innocent_std(M, width, c, v, f=f)
            pred1 = innocent_std(M, width, c, v, f=1.0)
            entry = {
                "c": c,
                "noise_var": v,
                "D_mean": statistics.fmean(case["D"]),
                "D_sd": statistics.stdev(case["D"]),
                "D_pred": pred,
                "D_pred_single_block": pred1,
                "D_over_pred": statistics.fmean(case["D"]) / pred,
                "D_over_pred_single_block": statistics.fmean(case["D"]) / pred1,
                "innocent_z": _std_ratio(case["z"]),
            }
            if name == "coalition":
                ms = case["members"]
                entry["members"] = {
                    # around their mean, exactly 1 per record (sum c), so
                    # without Bessel's correction (as X8)
                    "std": math.sqrt(statistics.fmean((s - 1) ** 2 for s in ms)),
                    "count": len(ms),
                    "pred": member_std(M, width, c, f=f),
                    "pred_a14": member_std(M, width, c, f=1.0),
                }
            row[name] = entry
        log(
            f"X13 B={B}: f={f:.4f}, clean D/pred {row['clean']['D_over_pred']:.4f} "
            f"(single-block {row['clean']['D_over_pred_single_block']:.4f}), "
            f"estimate/tau {row['estimate_over_tau']['mean']:.4f} (single-block "
            f"{row['estimate_over_tau']['single_block_mean']:.4f}, pred {f**-0.5:.4f})"
        )
        out.append(row)
    return {
        "users": users,
        "coalition": coalition,
        "records": records,
        "epsilon": EPSILON,
        "width": engine.width,
        "slots": slots,
        "rows": out,
    }
