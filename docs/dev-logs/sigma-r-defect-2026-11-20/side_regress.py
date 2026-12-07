"""Side check: what besides ee_k (rr_k) moves C00 (C11)? Multiple regression
of the per-slot variance deviation on R's per-slot energies, per run."""

import math
import sys
from pathlib import Path
import numpy as np

SIGMA = math.sqrt(math.log(2 * 16384 / 8.27181e-25) / math.pi)
for p in sorted(Path(sys.argv[1]).iterdir()):
    if not (p / "meta_probe.txt").exists():
        continue
    N, w, U, s = p.joinpath("meta.txt").read_text().split()
    N, w, U, s = int(N), int(w), int(U), float(s)
    C = np.fromfile(p / "slot_cov.bin", dtype=np.complex128).reshape(N // 2, 2, w, w)[
        :, 0
    ] / (U * N * s * s)
    t = np.fromfile(p / "trapdoor_slots.bin").reshape(-1, 4)
    sc = 1025**2 * SIGMA**2 / s**2
    ee, rr, er = t[:, 0] * sc, t[:, 1] * sc, (t[:, 2] + 1j * t[:, 3]) * sc
    names = ["ee", "rr", "|er|^2", "Re er^2"]
    X = np.stack([ee, rr, np.abs(er) ** 2, np.real(er**2)], 1)
    X = X - X.mean(0)
    for lab, y in (("C00", np.real(C[:, 0, 0]) - 1), ("C11", np.real(C[:, 1, 1]) - 1)):
        y = y - y.mean()
        b, *_ = np.linalg.lstsq(X, y, rcond=None)
        r = y - X @ b
        se = np.sqrt(np.diag(np.linalg.inv(X.T @ X)) * r.var())
        print(
            p.name,
            lab,
            " ".join(f"{n} {bi:+.3f}+-{si:.3f}" for n, bi, si in zip(names, b, se)),
        )
