"""The per-slot covariance defect of offset components 0 and 1, per run and
per trapdoor width sigma_R (sigma_r_probe.cpp output).

Per run (one trapdoor, U users in batches of b):
- share: R z's share of a slot's variance, as regress_probe.py defines it,
  N c^2 mean_k(ee_k) / (N s^2) (and rr), c = (base + 1) SIGMA.
- Dsq (model-free): mean over slots of ||C_k^{01} - I||_F^2, the squared
  Frobenius deviation of the normalized 2 x 2 covariance of components (0, 1),
  estimated without bias from the cross products of independent batches,
  sum_{a != b} D_a conj(D_b) / (n(n - 1)). Its square root is the RMS defect
  amplitude. Jackknife (leave one batch out) gives its standard error.
  The same for the control block (2, 2) and the (0..1, 2) cross entries.
- pred: the same quantity predicted from the trapdoor alone by the logged
  model (slope 1 on the diagonal, C01 = er - conj(er)).
- slopes: regress_probe.py's fits.
- eig: the largest eigenvalue of the fitted (0, 1) block per slot.

Across runs: per width, the mean of each quantity and its standard error
over the trapdoors; the ratio 4.578 / 3.19 with a 95% interval (delta
method on the log, between-trapdoor standard errors, t with 2(T - 1) df
approximated), compared with (4.578 / 3.19)^2 = 2.0596.

Run: python3 defect.py data   (writes data/defect.json)
"""

import json
import math
import sys
from pathlib import Path

import numpy as np

SIGMA = math.sqrt(math.log(2 * 16384 / 8.27181e-25) / math.pi)
BASE = 1024


def run_stats(path: Path):
    N, width, U, s = path.joinpath("meta.txt").read_text().split()
    N, width, U, s = int(N), int(width), int(U), float(s)
    meta = dict(
        line.split()
        for line in path.joinpath("meta_probe.txt").read_text().splitlines()
    )
    b, nb = int(meta["batch"]), int(meta["batches"])
    S = N // 2
    var = N * s * s
    raw = np.fromfile(path / "slot_cov.bin", dtype=np.complex128).reshape(
        S, 2, width, width
    )
    C = raw[:, 0] / (U * var)
    Cb = np.fromfile(path / "batches.bin", dtype=np.complex128).reshape(nb, S, 3, 3)
    D = Cb / (b * var) - np.eye(3)  # per-batch deviation from the null
    t = np.fromfile(path / "trapdoor_slots.bin", dtype=np.float64).reshape(-1, 4)
    ee, rr, er = t[:, 0], t[:, 1], t[:, 2] + 1j * t[:, 3]
    scale = (BASE + 1) ** 2 * SIGMA**2 / (s * s)
    Xee, Xrr, Xer = ee * scale, rr * scale, er * scale

    def cross_sq(Dsel):
        # Dsel: (nb, S, m) deviations; unbiased mean_k sum_m |true dev|^2
        X = Dsel.sum(axis=0)
        tot = np.abs(X) ** 2 - np.sum(np.abs(Dsel) ** 2, axis=0)
        full = float(tot.sum(axis=1).mean() / (nb * (nb - 1)))
        # jackknife over batches
        jk = []
        for a in range(nb):
            Xa = X - Dsel[a]
            sa = np.sum(np.abs(Dsel) ** 2, axis=0) - np.abs(Dsel[a]) ** 2
            jk.append(
                float(
                    ((np.abs(Xa) ** 2 - sa).sum(axis=1)).mean() / ((nb - 1) * (nb - 2))
                )
            )
        jk = np.array(jk)
        se = float(np.sqrt((nb - 1) / nb * np.sum((jk - jk.mean()) ** 2)))
        return full, se

    blk = D[:, :, :2, :2].reshape(nb, S, 4)
    Dsq, Dsq_se = cross_sq(blk)
    diag01 = np.stack([D[:, :, 0, 0], D[:, :, 1, 1]], axis=2)
    Ddiag, Ddiag_se = cross_sq(diag01)
    off01 = np.stack([D[:, :, 0, 1], D[:, :, 1, 0]], axis=2)
    Doff, Doff_se = cross_sq(off01)
    ctl22, ctl22_se = cross_sq(D[:, :, 2:3, 2])
    ctlx = np.stack(
        [D[:, :, 0, 2], D[:, :, 1, 2], D[:, :, 2, 0], D[:, :, 2, 1]], axis=2
    )
    ctlx_v, ctlx_se = cross_sq(ctlx)

    # Prediction from the trapdoor (the logged model)
    d00 = Xee - Xee.mean()
    d11 = Xrr - Xrr.mean()
    d01 = Xer - np.conj(Xer)
    pred_diag = float(np.mean(d00**2 + d11**2))
    pred_off = float(np.mean(2 * np.abs(d01) ** 2))
    pred = pred_diag + pred_off

    # regress_probe.py's fits on the full-U covariance
    def slope(y, x):
        xc = x - x.mean()
        sl = float(xc @ (y - y.mean()) / (xc @ xc))
        se = float(np.std(y - sl * xc) / np.sqrt(xc @ xc))
        return sl, se

    s00 = slope(np.real(C[:, 0, 0]) - 1, Xee)
    s11 = slope(np.real(C[:, 1, 1]) - 1, Xrr)
    s22 = slope(np.real(C[:, 2, 2]) - 1, Xee)
    A = np.stack([Xer, np.conj(Xer)], axis=1)
    coef, *_ = np.linalg.lstsq(A, C[:, 0, 1], rcond=None)
    resid = C[:, 0, 1] - A @ coef
    cse = float(np.sqrt(np.mean(np.abs(resid) ** 2) / np.sum(np.abs(Xer) ** 2)))
    # fitted (0, 1) block per slot, its largest eigenvalue
    f00 = 1 + s00[0] * d00
    f11 = 1 + s11[0] * d11
    f01 = A @ coef
    lam = (f00 + f11) / 2 + np.sqrt(((f00 - f11) / 2) ** 2 + np.abs(f01) ** 2)
    return {
        "path": str(path),
        "U": U,
        "batches": nb,
        "share_ee": float(Xee.mean()),
        "share_rr": float(Xrr.mean()),
        "Dsq": Dsq,
        "Dsq_se": Dsq_se,
        "Dsq_diag": Ddiag,
        "Dsq_diag_se": Ddiag_se,
        "Dsq_off": Doff,
        "Dsq_off_se": Doff_se,
        "control22": ctl22,
        "control22_se": ctl22_se,
        "control_x2": ctlx_v,
        "control_x2_se": ctlx_se,
        "pred": pred,
        "pred_diag": pred_diag,
        "pred_off": pred_off,
        "slope00": s00,
        "slope11": s11,
        "slope22": s22,
        "c01_a": [float(coef[0].real), float(coef[0].imag)],
        "c01_b": [float(coef[1].real), float(coef[1].imag)],
        "c01_se": cse,
        "eig_max_mean": float(lam.mean()),
        "eig_max_q99": float(np.quantile(lam, 0.99)),
        "eig_max_max": float(lam.max()),
    }


def summarize(runs, key):
    v = np.array([r[key] for r in runs])
    return float(v.mean()), float(v.std(ddof=1) / np.sqrt(len(v))), v


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "data")
    widths = {}
    for p in sorted(root.iterdir()):
        if not (p / "meta_probe.txt").exists():
            continue
        sg = p.name.split("_")[0][2:]
        widths.setdefault(sg, []).append(run_stats(p))
    out = {"runs": widths, "summary": {}}
    for sg, runs in widths.items():
        print(f"\n=== sigma_R = {sg}: {len(runs)} trapdoors ===")
        for r in runs:
            print(
                f"{Path(r['path']).name}: share ee {r['share_ee']:.4f} rr {r['share_rr']:.4f}"
                f" | Dsq {r['Dsq']:.3e} +- {r['Dsq_se']:.1e} (diag {r['Dsq_diag']:.2e}, "
                f"off {r['Dsq_off']:.2e}) pred {r['pred']:.3e} ratio {r['Dsq'] / r['pred']:.3f}"
                f" | ctl22 {r['control22']:+.1e} +- {r['control22_se']:.0e}, "
                f"ctlx {r['control_x2']:+.1e} +- {r['control_x2_se']:.0e}"
            )
            print(
                f"   slopes 00 {r['slope00'][0]:.3f}+-{r['slope00'][1]:.3f} "
                f"11 {r['slope11'][0]:.3f}+-{r['slope11'][1]:.3f} "
                f"22 {r['slope22'][0]:+.3f}+-{r['slope22'][1]:.3f} | C01 a {r['c01_a'][0]:.3f} "
                f"b {r['c01_b'][0]:.3f} (se {r['c01_se']:.3f}) | eig max mean "
                f"{r['eig_max_mean']:.4f} q99 {r['eig_max_q99']:.4f} max {r['eig_max_max']:.4f}"
            )
        summ = {}
        for key in (
            "share_ee",
            "share_rr",
            "Dsq",
            "Dsq_diag",
            "Dsq_off",
            "pred",
            "eig_max_mean",
            "eig_max_q99",
            "eig_max_max",
        ):
            m, se, _ = summarize(runs, key)
            summ[key] = [m, se]
        summ["Dsq_over_pred"] = list(
            summarize([{"x": r["Dsq"] / r["pred"]} for r in runs], "x")[:2]
        )
        # user-sampling-only SE of the pooled Dsq
        summ["Dsq_se_users"] = float(
            np.sqrt(sum(r["Dsq_se"] ** 2 for r in runs)) / len(runs)
        )
        out["summary"][sg] = summ
        print(
            "mean +- se over trapdoors:",
            {
                k: [f"{x:.4g}" for x in v] if isinstance(v, list) else f"{v:.3g}"
                for k, v in summ.items()
            },
        )

    if {"3.19", "4.578"} <= widths.keys():
        lo, hi = out["summary"]["3.19"], out["summary"]["4.578"]
        T = len(widths["3.19"]) + len(widths["4.578"])
        tq = {6: 2.447, 4: 2.776, 2: 4.303}.get(T - 2, 1.96)
        theory = (4.578 / 3.19) ** 2
        res = {"theory_amplitude": theory, "theory_sq": theory**2, "t": tq}
        print(
            f"\n=== ratios 4.578 / 3.19 (theory: amplitude {theory:.4f}, squared {theory**2:.4f}) ==="
        )
        for key in ("share_ee", "share_rr", "Dsq", "Dsq_diag", "Dsq_off", "pred"):
            (m1, s1), (m2, s2) = lo[key], hi[key]
            r = m2 / m1
            sl = math.sqrt((s1 / m1) ** 2 + (s2 / m2) ** 2)
            ci = (r * math.exp(-tq * sl), r * math.exp(tq * sl))
            amp = (math.sqrt(r), math.sqrt(ci[0]), math.sqrt(ci[1]))
            res[key] = {"ratio": r, "ci95": ci, "sqrt_ratio": amp}
            print(
                f"{key:9s}: ratio {r:.4f} [{ci[0]:.4f}, {ci[1]:.4f}]  "
                f"sqrt {amp[0]:.4f} [{amp[1]:.4f}, {amp[2]:.4f}]"
            )
        # excess eigenvalue
        e1, e2 = lo["eig_max_mean"][0] - 1, hi["eig_max_mean"][0] - 1
        res["eig_excess_ratio"] = e2 / e1
        print(
            f"eig_max_mean - 1: {e1:.4f} -> {e2:.4f}, ratio {e2 / e1:.3f}; "
            f"max - 1: {lo['eig_max_max'][0] - 1:.4f} -> {hi['eig_max_max'][0] - 1:.4f}"
        )
        out["ratios"] = res
    root.joinpath("defect.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
