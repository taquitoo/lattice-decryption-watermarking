"""Does a slot's offset covariance follow the trapdoor R = [e; r]?

offset_probe.cpp writes, per slot k, the users' summed y y^H and the
trapdoor's energies sum_j |e_jk|^2, sum_j |r_jk|^2 and sum_j e_jk conj(r_jk).
GaussSamp's perturbation should cancel R z's covariance c^2 R_k R_k^H exactly
(c = (base + 1) SIGMA), leaving s^2 N I. This regresses the measured
deviation of components 0 and 1 on those energies, scaled as
N c^2 x / (N s^2), the size R z's covariance would have.

Run: uv run python docs/dev-logs/apriori-multiblock-2026-10-28/regress_probe.py \
    build/offset-probe2
"""

import math
import sys
from pathlib import Path

import numpy as np

from analyze_probe import load

SIGMA = math.sqrt(math.log(2 * 16384 / 8.27181e-25) / math.pi)  # OpenFHE's SIGMA


def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "build/offset-probe2")
    C, _, U, width = load(path)
    N, _, _, s = path.joinpath("meta.txt").read_text().split()
    N, s = int(N), float(s)
    t = np.fromfile(path / "trapdoor_slots.bin", dtype=np.float64).reshape(-1, 4)
    ee, rr, er = t[:, 0], t[:, 1], t[:, 2] + 1j * t[:, 3]
    c2 = (1024 + 1) ** 2 * SIGMA**2
    scale = N * c2 / (N * s * s)  # R z's per-slot covariance over s^2 N
    X = {"ee": ee * scale, "rr": rr * scale, "er": er * scale}
    print(
        f"U = {U}; R z's share of a slot's variance: ee mean {X['ee'].mean():.4f}, "
        f"rr mean {X['rr'].mean():.4f}, |er| rms {np.sqrt(np.mean(np.abs(X['er'])**2)):.4f}"
    )
    for name, y, x in (
        ("C00 - 1 vs ee", np.real(C[:, 0, 0]) - 1, X["ee"]),
        ("C11 - 1 vs rr", np.real(C[:, 1, 1]) - 1, X["rr"]),
        ("C22 - 1 vs ee (control)", np.real(C[:, 2, 2]) - 1, X["ee"]),
    ):
        xc = x - x.mean()
        slope = float(xc @ (y - y.mean()) / (xc @ xc))
        se = float(np.std(y - slope * xc) / np.sqrt(xc @ xc))
        print(f"{name}: slope {slope:+.3f} +- {se:.3f}, intercept {y.mean():+.4f}")
    # The cross term: C01 = E[y0 conj(y1)]; fit a e conj(r) + b conj(e conj(r))
    y = C[:, 0, 1]
    A = np.stack([X["er"], np.conj(X["er"])], axis=1)
    coef, *_ = np.linalg.lstsq(A, y, rcond=None)
    resid = y - A @ coef
    se = np.sqrt(np.mean(np.abs(resid) ** 2) / np.sum(np.abs(X["er"]) ** 2))
    print(
        f"C01 = a e conj(r) + b conj(e conj(r)): a = {coef[0]:.3f}, "
        f"b = {coef[1]:.3f} (se {se:.3f})"
    )
    print(
        "RMS of the fitted C01 over slots: "
        f"{np.sqrt(np.mean(np.abs(A @ coef) ** 2)):.4f}; max {np.abs(A @ coef).max():.4f}"
    )
    # The fitted per-slot 2x2 covariance's largest eigenvalue, the factor by
    # which a leak concentrated on the worst slot would see its variance
    fit00 = 1 + 0 * ee
    fit11 = 1 + 0 * rr
    lam = (fit00 + fit11) / 2 + np.sqrt(
        ((fit00 - fit11) / 2) ** 2 + np.abs(A @ coef) ** 2
    )
    print(
        f"largest eigenvalue of the fitted (0, 1) block: mean {lam.mean():.4f}, "
        f"max {lam.max():.4f}"
    )


if __name__ == "__main__":
    main()
