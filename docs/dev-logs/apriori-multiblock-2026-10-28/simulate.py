"""Seeded slot-domain simulation of multi-block tracing (step 1 of the
a-priori multi-block correction; see README.md next to this file).

Model: per block b, component c and slot k, e1's slot value e[b, c, k] and an
offset's slot value y[c, k] are independent circular complex Gaussians (exact
for Gaussian coefficients: the slots are a scaled unitary transform of them).
The watermark is w[b, k] = -Re(sum_c e[b, c, k] y[c, k]); Delta and the
variances cancel in every score, so they are 1. Every block shares y: that is
the cross-block correlation.

Run: uv run python docs/dev-logs/apriori-multiblock-2026-10-28/simulate.py
"""

import math

import numpy as np

WIDTH = 8  # l, OpenFHE's MP12 width at production


def blocks_per_slot(M: int, slots: int) -> np.ndarray:
    full, rest = divmod(M, slots)
    B = np.full(slots, full)
    B[:rest] += 1
    return B[B > 0]


def cross_factor(M: int, slots: int, width: int = WIDTH) -> float:
    """f = 1 + sum_k B_k (B_k - 1) / (2 (l + 1) M)."""
    B = blocks_per_slot(M, slots)
    return 1 + float(np.sum(B * (B - 1))) / (2 * (width + 1) * M)


def cgauss(rng, shape):
    """Circular complex Gaussian, E|z|^2 = 1."""
    return (rng.standard_normal(shape) + 1j * rng.standard_normal(shape)) / math.sqrt(2)


def layout(M: int, slots: int):
    """(block, slot) of each value, as the engine splits a signal."""
    idx = np.arange(M)
    return idx // slots, idx % slots


def watermark(e, y, blk, slot):
    """w[i] = -Re(sum_c e[blk, c, slot] y[c, slot]) for each value i."""
    return -np.real(np.einsum("ic,ic->i", e[blk, :, slot], y[:, slot].T))


def deviation(e, w, blk, slot, slots):
    """TraceDeviation's closed form: sqrt(1/2 sum_{c,k} |sum_b e w|^2) / <w, w>
    (the innocent score's std given e and the leak)."""
    A = np.zeros((e.shape[1], slots), complex)
    for c in range(e.shape[1]):
        np.add.at(A[c], slot, e[blk, c, slot] * w)
    return math.sqrt(0.5 * float(np.sum(np.abs(A) ** 2))) / float(w @ w)


def run(M, slots, c=1, noise=0.0, trials=200, innocents=20, seed=0):
    """Average c copies, add Gaussian noise of variance noise * sigma_w^2;
    return the mean D, the innocent S/D std, and the member score std."""
    rng = np.random.default_rng(seed)
    blk, slot = layout(M, slots)
    nblk = int(blk.max()) + 1
    sigma_w2 = WIDTH / 2  # E w^2 with unit variances
    Ds, zs, members = [], [], []
    for _ in range(trials):
        e = cgauss(rng, (nblk, WIDTH, slots))
        ws = [watermark(e, cgauss(rng, (WIDTH, slots)), blk, slot) for _ in range(c)]
        w = np.mean(ws, axis=0)
        w = w + rng.standard_normal(M) * math.sqrt(noise * sigma_w2)
        D = deviation(e, w, blk, slot, slots)
        Ds.append(D)
        ww = float(w @ w)
        for _ in range(innocents):
            zs.append(
                float(w @ watermark(e, cgauss(rng, (WIDTH, slots)), blk, slot)) / ww / D
            )
        if c > 1:
            members += [float(w @ x) / ww for x in ws]
    return np.mean(Ds), np.std(zs), (np.std(members) if members else 0.0)


def predicted_D(M, slots, c=1, noise=0.0, f=None):
    """evaluation/common.py's innocent_std in units of sigma_w, with f on the
    watermark part: sqrt(((1 + 1/l) f / c + v) / M) / (1/c + v)."""
    f = cross_factor(M, slots) if f is None else f
    return math.sqrt(((1 + 1 / WIDTH) * f / c + noise) / M) / (1 / c + noise)


def predicted_member_std(M, slots, c):
    """Member std around 1 for an exact average (derivation in README.md):
    (1 + 1/l)/M [(c - 3 + 2/c) f + (1 - 1/c)(k_n + 2 (f - 1))],
    k_n = (2 + 3/l)/(1 + 1/l) (the norms' fluctuation)."""
    f = cross_factor(M, slots)
    a = 1 + 1 / WIDTH
    kn = (2 + 3 / WIDTH) / a
    return math.sqrt(a / M * ((c - 3 + 2 / c) * f + (1 - 1 / c) * (kn + 2 * (f - 1))))


def main():
    print("# 1. Reviewer's probes (N = 2048, 1,024 slots): estimate/tau = E[D0]/D")
    slots = 1024
    for M in (1024, 2048, 2348, 5120):
        D, z, _ = run(M, slots, trials=150, innocents=10, seed=M)
        f = cross_factor(M, slots)
        print(
            f"M={M:6d} B={M / slots:4.2f} f={f:.4f}  "
            f"est/tau sim={predicted_D(M, slots, f=1) / D:.4f} "
            f"pred={f ** -0.5:.4f}  S/D std={z:.3f}"
        )
    print("\n# 2. Production slots (16,384): clean leak, coalitions, noise")
    slots = 16384
    for B in (1, 1.5, 2, 3, 5):
        M = int(B * slots)
        f = cross_factor(M, slots)
        for c, v in ((1, 0.0), (8, 0.0), (1, 4.0)):
            D, z, m = run(
                M, slots, c=c, noise=v, trials=12, innocents=10, seed=int(10 * B) + c
            )
            line = (
                f"B={B:3} M={M:6d} f={f:.4f} c={c} v={v}: D/pred={D / predicted_D(M, slots, c, v):.4f} "
                f"(single-block pred off by {predicted_D(M, slots, c, v, f=1) / D:.4f})  S/D std={z:.3f}"
            )
            if c > 1:
                line += f"  member std/pred={m / predicted_member_std(M, slots, c):.3f}"
            print(line)
    print("\n# 3. Member spread at 2,048 slots-equivalent, c = 2..32 (N = 2048)")
    slots = 1024
    for M in (1024, 3072):
        for c in (2, 4, 16, 32):
            _, _, m = run(M, slots, c=c, trials=150, innocents=1, seed=100 + c)
            print(
                f"M={M} c={c:2d}: member std sim={m:.4f} pred={predicted_member_std(M, slots, c):.4f} "
                f"A14={math.sqrt((1 + 1 / WIDTH) * (c - 1) / M):.4f}"
            )


if __name__ == "__main__":
    main()
