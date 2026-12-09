"""Independent check of the W+1 coalition attack: exact modular arithmetic.
Uses only: 9 user keys, the public key, the ciphertext. The true e1 and
coords are read only to grade the result."""

import sys
import numpy as np


def isprime(n):
    if n < 2:
        return False
    for a in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % a == 0:
            return n == a
    d, s = n - 1, 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def primes(N, count, below=2**30, avoid=()):
    out, k = [], (below - 1) // (2 * N)
    while len(out) < count:
        p = 2 * N * k + 1
        if isprime(p) and p not in avoid:
            out.append(p)
        k -= 1
    return out


def root2N(p, N):
    for g in range(2, p):
        r = pow(g, (p - 1) // (2 * N), p)
        if pow(r, N, p) == p - 1:
            return r


class NTT:  # negacyclic NTT mod p (p < 2^31, so products fit in int64)
    def __init__(s, N, p):
        s.N, s.p = N, p
        psi = root2N(p, N)
        s.psi = np.array([pow(psi, j, p) for j in range(N)], dtype=np.int64)
        ipsi = pow(psi, p - 2, p)
        s.ipsi = np.array([pow(ipsi, j, p) for j in range(N)], dtype=np.int64)
        s.w = psi * psi % p
        s.iw = pow(s.w, p - 2, p)
        s.iN = pow(N, p - 2, p)
        s.rev = np.array(
            [int(bin(i)[2:].zfill(N.bit_length() - 1)[::-1], 2) for i in range(N)]
        )

    def _dft(s, x, w):
        p, N = s.p, s.N
        x = x[..., s.rev].copy()
        m = 2
        while m <= N:
            wm = pow(w, N // m, p)
            tw = np.array([pow(wm, j, p) for j in range(m // 2)], dtype=np.int64)
            x = x.reshape(x.shape[:-1] + (N // m, m))
            a, b = x[..., : m // 2], x[..., m // 2 :] * tw % p
            x = np.concatenate([(a + b) % p, (a - b) % p], axis=-1).reshape(
                x.shape[:-2] + (N,)
            )
            m *= 2
        return x

    def fwd(s, x):
        return s._dft(np.mod(x, s.p) * s.psi % s.p, s.w)

    def inv(s, X):
        return s._dft(X, s.iw) * s.iN % s.p * s.ipsi % s.p


def center(v, m):
    v = np.mod(v, m)
    return np.where(v > m // 2, v - m, v)


def ring_mul_exact(A, B, N, bound_bits):
    """sum_j A[j]*B[j] in Z[X]/(X^N+1), exactly, for centered int arrays A, B
    (python ints via CRT). Returns object array of python ints."""
    ps = primes(N, (bound_bits + 1) // 29 + 1)
    res, M = [], 1
    for p in ps:
        T = NTT(N, p)
        acc = np.zeros(N, dtype=np.int64)
        for a, b in zip(A, B):
            acc = (
                acc
                + T.fwd(np.mod(a, p).astype(np.int64))
                * T.fwd(np.mod(b, p).astype(np.int64))
            ) % p
        res.append(T.inv(acc))
        M *= p
    out = np.zeros(N, dtype=object)
    for r, p in zip(res, ps):
        Mi = M // p
        out += r.astype(object) * (Mi * pow(Mi, -1, p))
    out = out % M
    return np.where(out > M // 2, out - M, out)


def modinv_vec(x, p):
    r, e, b = np.ones_like(x), p - 2, x % p
    while e:
        if e & 1:
            r = r * b % p
        b = b * b % p
        e >>= 1
    return r


def solve_mod(D, Y, N, W, p):
    """D[m][j], Y[m]: centered integer polys. Solve D e = Y over Z_p[X]/(X^N+1)."""
    T = NTT(N, p)
    A = np.stack(
        [
            np.stack([T.fwd(np.mod(D[m][j], p).astype(np.int64)) for j in range(W)], -1)
            for m in range(W)
        ],
        -2,
    )  # (N,W,W)
    b = np.stack(
        [T.fwd(np.mod(Y[m], p).astype(np.int64)) for m in range(W)], -1
    )  # (N,W)
    idx = np.arange(N)
    for c in range(W):
        nz = A[:, c:, c] != 0
        if not nz.any(1).all():
            raise RuntimeError(f"singular slot mod {p}")
        piv = c + nz.argmax(1)
        rc, rp = A[idx, c].copy(), A[idx, piv].copy()
        A[idx, c], A[idx, piv] = rp, rc
        bc, bp = b[idx, c].copy(), b[idx, piv].copy()
        b[idx, c], b[idx, piv] = bp, bc
        inv = modinv_vec(A[:, c, c], p)
        A[:, c] = A[:, c] * inv[:, None] % p
        b[:, c] = b[:, c] * inv % p
        for r in range(W):
            if r == c:
                continue
            f = A[:, r, c].copy()
            A[:, r] = (A[:, r] - f[:, None] * A[:, c]) % p
            b[:, r] = (b[:, r] - f * b[:, c]) % p
    return [center(T.inv(b[:, j]), p) for j in range(W)]


def decode(w, N, delta):  # slots at zeta^(2k+1), zeta = exp(i pi/N)
    z = np.exp(1j * np.pi * np.arange(N) / N)
    E = np.fft.ifft(w.astype(np.float64) * z) * N
    return np.sort(E.real / delta)[::2], np.abs(E.imag).max() / delta


f = open(sys.argv[1], "rb")
q, N, W, U, ns = np.frombuffer(f.read(40), dtype=np.uint64).astype(object)
N, W, U, ns = int(N), int(W), int(U), int(ns)
q = int(q)
delta = np.frombuffer(f.read(8))[0]


def rd():
    return center(np.frombuffer(f.read(8 * N), dtype=np.uint64).astype(object), q)


S = [[rd() for _ in range(W)] for _ in range(U)]
c0 = [rd() for _ in range(W)]
c1 = rd()
a = [rd() for _ in range(W)]
bpk = rd()
e1_true = [rd() for _ in range(W)]
coords = np.frombuffer(f.read(8 * ns))
copy0 = np.frombuffer(f.read(8 * ns))
print(f"N={N} W={W} users={U} q={q} (2^{q.bit_length()-1}..) Delta={delta:.4g}")

# Coalition step 1: key differences and y_m = centered(<c0, delta_m> mod q)
Dl = [[S[m + 1][j] - S[0][j] for j in range(W)] for m in range(W)]
print("max |delta coef| =", max(int(abs(x).max()) for r in Dl for x in r))
print("a_0 == 1 ?", a[0][0] == 1 and all(a[0][1:] == 0))
Y = []
for m in range(W):
    exact = ring_mul_exact(c0, Dl[m], N, 57 + 32 + 4 + N.bit_length())
    Y.append(center(exact, q))
    # grade: y_m equals <e1, delta_m> exactly over Z (the identity at the core)
    truth = ring_mul_exact(e1_true, Dl[m], N, 6 + 32 + 4 + N.bit_length())
    assert (Y[m] == truth).all(), f"identity fails for m={m}"
print(
    "identity centered(<c0,d> mod q) == <e1,d> over Z: holds for all",
    W,
    "differences; max |y| =",
    f"{max(float(abs(y).max()) for y in Y):.3g}",
    f"vs q/2 = {q/2:.3g}",
)
# sanity: the system is singular mod q (D a = 0 mod q), so it is solved mod other primes
for m in range(1):
    t = ring_mul_exact(a, Dl[m], N, 57 + 32 + 4 + N.bit_length())
    print(
        "<a, delta_0> mod q all zero:",
        (np.mod(t, q) == 0).all(),
        "; over Z nonzero:",
        (t != 0).any(),
    )

# Step 2: solve D e1 = y mod two primes != q, compare
ps = primes(N, 2, below=2**30, avoid=(q,))
sols = [solve_mod(Dl, [y.astype(object) for y in Y], N, W, p) for p in ps]
agree = all((sols[0][j] == sols[1][j]).all() for j in range(W))
wrong = sum(int((sols[0][j] != e1_true[j]).sum()) for j in range(W))
print(
    f"e1 solved mod {ps}: two primes agree: {agree}; coefficients != true e1: {wrong} of {W*N}"
)
e1 = sols[0]

# Step 3: u = c0_0 - e1_0 (a_0 = 1), clean = c1 - u*b
u = center(c0[0] - e1[0], q)
print("recovered u: max |coef| =", int(abs(u).max()), "(small => consistent)")
ub = ring_mul_exact([u], [bpk], N, 57 + 8 + N.bit_length())
w = center(c1 - ub, q)
clean, im = decode(w, N, delta)
cs = np.sort(coords)
print(
    f"clean plaintext: max |m' - m| = {np.abs(clean - cs).max():.3g} pt (imag/Delta {im:.2g})"
)
# my decoder, applied to user 0's own decryption, vs the engine's copy
d0 = ring_mul_exact(c0, S[0], N, 57 + 32 + 4 + N.bit_length())
mine0, _ = decode(center(c1 - d0, q), N, delta)
print(
    f"decoder check vs engine copy: {np.abs(mine0 - np.sort(copy0)).max():.3g} pt;",
    f"user 0 copy watermark: max |copy - m| = {np.abs(copy0 - coords).max():.3g} pt",
)
