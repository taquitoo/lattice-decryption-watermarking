"""Prototype: per-block keys against the collusion ceiling (TODO.md,
"Collusion ceiling of long documents"; experiment, not product code).

Today every block of a document is decrypted with the same user offset, so
the innocent spread carries the cross-block factor f = 1 + sum_k B_k (B_k - 1)
/ (2 (l + 1) M) and c* levels off. The proposed fix: K public keys (K
trapdoors), block b encrypted under key b mod K, each user holding one offset
per key. Blocks under different keys share nothing, so only blocks under the
same key add cross terms.

This prototype needs no engine change. It runs K independent broadcasters
(Setup K times), splits the signal into its blocks, encrypts block b as its
own one-block signal under key b mod K, and decrypts it with the leaker's
key for that public key. The innocent score's variance is the sum over keys
of independent terms, so the per-trace deviation of the whole leak is
  D = sqrt(sum_key (D_key ||w_key||^2)^2) / ||w||^2,
with D_key = TraceDeviation of the key's blocks (concatenated into one
record by encrypting them together as one signal). A clean leak's D is all
that is needed: it is the innocent spread, and c* follows as 1/(z^2 D^2) for
c = 1 scaled by c (D^2 grows linearly with c for an exact average).

Measured per (B, K): D against the closed form with f_K, the factor counting
only same-key pairs, and the c* it implies relative to K = 1.

Run: uv run python evaluation/perblock.py [--records R]
"""

from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import RESULTS, cross_factor, innocent_std, log, save  # noqa: E402
from ldw_engine import Engine  # noqa: E402


def same_key_factor(M: int, slots: int, K: int, width: int) -> float:
    """f counting only pairs of blocks under the same key: key j holds the
    blocks j, j + K, j + 2K, ..., which as one signal is cross_factor of their
    total length; the variance terms add over keys weighted by length."""
    blocks = math.ceil(M / slots)
    total = 0.0
    for j in range(K):
        lengths = [min(slots, M - b * slots) for b in range(j, blocks, K)]
        m = sum(lengths)
        if m == 0:
            continue
        # the key's blocks are full except possibly the document's last one
        total += m * cross_factor(m, slots, width)
    return total / M


def run(Bs: list[int], Ks: list[int], records: int) -> dict:
    engine = Engine()
    slots, width = engine.slot_count, engine.width
    keys = []  # (pk, msk, leaker's user key) per public key
    for _ in range(max(Ks)):
        pk, msk = engine.setup()
        keys.append((pk, msk, engine.user_keygen(pk, msk)))
    rng = random.Random(14)
    rows = []
    for B in Bs:
        M = B * slots
        for K in Ks:
            ratios = []
            start = time.time()
            for _ in range(records):
                values = [round(rng.uniform(0, 792), 3) for _ in range(M)]
                num = 0.0
                ww = 0.0
                for j in range(K):
                    idx = [
                        i
                        for b in range(j, B, K)
                        for i in range(b * slots, min(M, (b + 1) * slots))
                    ]
                    if not idx:
                        continue
                    part = [values[i] for i in idx]
                    pk, msk, usk = keys[j]
                    ct, record = engine.encrypt_signal(pk, part)
                    copy = engine.decrypt_signal(usk, ct)
                    w = [a - b for a, b in zip(copy, part)]
                    wk = sum(x * x for x in w)
                    Dk = engine.trace_deviation(w, record)
                    num += (Dk * wk) ** 2
                    ww += wk
                D = math.sqrt(num) / ww
                f = same_key_factor(M, slots, K, width)
                ratios.append(D / innocent_std(M, width, 1, 0.0, f=f))
                last_D = D
            f = same_key_factor(M, slots, K, width)
            row = {
                "B": B,
                "M": M,
                "K": K,
                "f_K": f,
                "f_1": cross_factor(M, slots, width),
                "D_over_pred_mean": statistics.fmean(ratios),
                "D_over_pred_sd": statistics.stdev(ratios) if len(ratios) > 1 else 0.0,
                "c_star_gain_vs_K1": cross_factor(M, slots, width) / f,
                "records": records,
            }
            rows.append(row)
            log(
                f"perblock B={B} K={K}: f_K={f:.4f} (f_1={row['f_1']:.4f}), "
                f"D/pred {row['D_over_pred_mean']:.4f} ± {row['D_over_pred_sd']:.4f}, "
                f"c* gain {row['c_star_gain_vs_K1']:.2f}x, last D {last_D:.6f}, "
                f"{time.time() - start:.0f} s"
            )
    return {"slots": slots, "width": width, "rows": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--records", type=int, default=5)
    parser.add_argument("--blocks", type=int, nargs="+", default=[2, 5, 18, 36])
    parser.add_argument("--keys", type=int, nargs="+", default=[1, 2, 4, 8])
    args = parser.parse_args()
    save("perblock", run(args.blocks, args.keys, args.records))
    print(
        json.dumps(json.loads((RESULTS / "perblock.json").read_text()), indent=1)[:2000]
    )


if __name__ == "__main__":
    main()
