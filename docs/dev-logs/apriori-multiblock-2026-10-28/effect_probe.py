"""What the measured slot covariance of offset components 0 and 1 does to an
innocent score's variance, relative to the s^2 I that TraceDeviation assumes.

Model (fitted by regress_probe.py at production, slopes 1.0 within 2%): at
slot k, relative to s^2 N, Var y0 = 1 + ee_k - mean(ee), Var y1 = 1 + rr_k -
mean(rr), E[y0 conj(y1)] = er_k - conj(er_k), components 2..width-1 exact (all in
units of R z's covariance share). For a leak with weights A_{c,k} =
sigma(e1_c)_k w_k (one block), the true variance over the assumed one is
sum_k A_k^H Sigma_k A_k / sum_k |A_k|^2. Seeded e1 and leaks.

Run: uv run python effect_probe.py ../../../build/offset-probe2
"""

import math
import sys
from pathlib import Path

import numpy as np

SIGMA = math.sqrt(math.log(2 * 16384 / 8.27181e-25) / math.pi)


def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "build/offset-probe2")
    N, width, _, s = path.joinpath("meta.txt").read_text().split()
    N, width, s = int(N), int(width), float(s)
    t = np.fromfile(path / "trapdoor_slots.bin", dtype=np.float64).reshape(-1, 4)
    scale = (1024 + 1) ** 2 * SIGMA**2 / (s * s)
    ee, rr, er = t[:, 0] * scale, t[:, 1] * scale, (t[:, 2] + 1j * t[:, 3]) * scale
    d0, d1, c01 = ee - ee.mean(), rr - rr.mean(), er - np.conj(er)
    S = len(ee)
    # the per-slot largest eigenvalue of the (0, 1) block
    lam = 1 + (d0 + d1) / 2 + np.sqrt(((d0 - d1) / 2) ** 2 + np.abs(c01) ** 2)
    print(
        f"slot 2x2 block largest eigenvalue: mean {lam.mean():.4f}, "
        f"p99 {np.quantile(lam, 0.99):.4f}, max {lam.max():.4f}"
    )
    rng = np.random.default_rng(5)

    def ratio(slots, trials):
        out = []
        for _ in range(trials):
            e1 = (
                rng.standard_normal((width, len(slots)))
                + 1j * rng.standard_normal((width, len(slots)))
            ) / math.sqrt(2)
            w = rng.standard_normal(len(slots))
            A = e1 * w
            base = np.sum(np.abs(A) ** 2)
            extra = np.sum(
                d0[slots] * np.abs(A[0]) ** 2
                + d1[slots] * np.abs(A[1]) ** 2
                + 2 * np.real(np.conj(A[0]) * c01[slots] * A[1])
            )
            out.append(1 + extra / base)
        return np.array(out)

    for m in (1, 4, 16, 256, 4096, S):
        r = ratio(rng.choice(S, m, replace=False), 2000 if m < S else 200)
        print(
            f"leak on {m:5d} random slots: variance ratio mean {r.mean():.5f}, "
            f"max {r.max():.4f}, sd {r.std():.5f}"
        )
    # the adversarial case: every slot the leak uses is the worst one for it,
    # and its weight sits in the top eigenvector (a white-box upper bound)
    print(
        f"white-box worst single slot: variance ratio {lam.max():.4f} "
        f"(D {math.sqrt(lam.max()):.4f}x)"
    )


if __name__ == "__main__":
    main()
