"""Compare offset_probe.cpp's per-slot covariances with the null hypothesis:
the l (width) slot values of an offset are independent circular complex Gaussians of
variance N s^2 at every slot (what A15's per-trace bound assumes).

Run: uv run python docs/dev-logs/apriori-multiblock-2026-10-28/analyze_probe.py \
    build/offset-probe
"""

import sys
from pathlib import Path

import numpy as np


def load(path: Path):
    N, width, U, s = path.joinpath("meta.txt").read_text().split()
    N, width, U, s = int(N), int(width), int(U), float(s)
    raw = np.fromfile(path / "slot_cov.bin", dtype=np.complex128)
    raw = raw.reshape(N // 2, 2, width, width)
    var = N * s * s  # E|y|^2 under the null
    return raw[:, 0] / (U * var), raw[:, 1] / (U * var), U, width


def statistics(C, P):
    """Per-slot excess: T = mean_k ||C_k - I||_F^2, Q = mean_k ||P_k||_F^2,
    the per-component variance ratios, the pooled correlation and the
    distribution of each slot's largest eigenvalue."""
    width = C.shape[1]
    eye = np.eye(width)
    T = float(np.mean(np.sum(np.abs(C - eye) ** 2, axis=(1, 2))))
    Q = float(np.mean(np.sum(np.abs(P) ** 2, axis=(1, 2))))
    diag = np.real(np.einsum("kcc->kc", C)).mean(axis=0)
    pooled = C.mean(axis=0)
    d = np.sqrt(np.real(np.diag(pooled)))
    rho = pooled / np.outer(d, d)
    off = np.abs(rho[~np.eye(width, dtype=bool)])
    eig = np.linalg.eigvalsh(C)[:, -1]
    return {
        "T": T,
        "Q": Q,
        "var_ratio": diag,
        "rho_max": float(off.max()),
        "eig_max_mean": float(eig.mean()),
        "eig_max_q999": float(np.quantile(eig, 0.999)),
        "eig_max_max": float(eig.max()),
    }


def null(U: int, width: int, slots: int, seed: int = 0):
    """The same statistics for independent circular Gaussians (seeded)."""
    rng = np.random.default_rng(seed)
    y = (
        rng.standard_normal((slots, U, width))
        + 1j * rng.standard_normal((slots, U, width))
    ) / np.sqrt(2)
    C = np.einsum("kuc,kud->kcd", y, y.conj()) / U
    P = np.einsum("kuc,kud->kcd", y, y) / U
    return statistics(C, P)


def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "build/offset-probe")
    C, P, U, width = load(path)
    S = C.shape[0]
    got = statistics(C, P)
    ref = null(U, width, 2048)
    print(f"U = {U} users, width = {width}, {S} slots")
    print("variance per component / (N s^2):", np.round(got["var_ratio"], 4))
    print(
        f"pooled max |rho| = {got['rho_max']:.2e} "
        f"(null std of one entry ~ {1 / np.sqrt(U * S):.1e}; "
        f"expected max of {width * (width - 1) // 2} ~ {3.2 / np.sqrt(U * S):.1e})"
    )
    for key, theory in (("T", width * width / U), ("Q", width * (width + 1) / U)):
        print(
            f"{key}: probe {got[key]:.4f}, null sim {ref[key]:.4f}, "
            f"theory {theory:.4f}, probe/null {got[key] / ref[key]:.4f}"
        )
    excess = max(got["T"] - ref["T"], 0.0)
    print(
        "RMS per-slot cross-component correlation bound from T: "
        f"{np.sqrt(excess / (width * (width - 1))):.4f} (0 if T <= null)"
    )
    for key in ("eig_max_mean", "eig_max_q999", "eig_max_max"):
        print(f"{key}: probe {got[key]:.4f}, null {ref[key]:.4f}")


if __name__ == "__main__":
    main()
