# Rough primal-uSVP estimate (2016 estimate) for k pooled differences:
# kernel lattice {x in Z^{WN}: D x = 0}, rank d = (W-k)N, det^(1/d) ~ X^(k/(W-k)),
# X = sigma_g*sqrt(W N) (row norm of D); target e1 of norm sigma*sqrt(W N).
import math


def delta(b):
    return ((b / (2 * math.pi * math.e)) * (math.pi * b) ** (1 / b)) ** (
        1 / (2 * (b - 1))
    )


def sg(N, base, k):  # OpenFHE SPECTRAL_BOUND, SIGMA for N_MAX 16384
    S = math.sqrt(math.log(2 * 16384 / 2**-80) / math.pi)
    return 1.8 * (base + 1) * S * S * (math.sqrt(N * k) + math.sqrt(2 * N) + 4.7)


def beta_needed(N, W, k, sgv, sig=3.19):
    d = (W - k) * N
    lX = math.log2(sgv * math.sqrt(W * N))
    ldet = lX * k / (W - k)
    for b in range(40, 20000):
        if (
            math.log2(sig * math.sqrt(b))
            <= (2 * b - d - 1) * math.log2(delta(b)) + ldet
        ):
            return b
    return None


for N, base, kd in [(2048, 1024, 6), (4096, 1024, 6), (32768, 1024, 6)]:
    W = kd + 2
    s = sg(N, base, kd)
    print(
        f"N={N} W={W} sigma_g={s:.3g}:",
        ", ".join(f"c={k+1}: beta={beta_needed(N,W,k,s)}" for k in range(1, W)),
    )
# widened keys at production: base 2^5 (k=12, W=14), 2^2 (k=29, W=31)
for base, kd in [(32, 12), (4, 29)]:
    N = 32768
    W = kd + 2
    s = sg(N, base, kd)
    safe = [k + 1 for k in range(1, W) if (beta_needed(N, W, k, s) or 99999) >= 440]
    print(
        f"N={N} base={base} W={W}: largest coalition with beta>=440 (~128 bit core-SVP): {max(safe) if safe else None}"
    )
# averaging + noise of sigma_w: members caught while sqrt(M)/(c sqrt((1+1/l)(1+1/c))) > z
z = math.sqrt(2 * math.log(1000 / 1e-3))
for M in (500, 2000, 4000, 16000):
    c = max(
        c
        for c in range(1, 10000)
        if math.sqrt(M) / (c * math.sqrt((1 + 1 / 8) * (1 + 1 / c))) > z
    )
    print(
        f"M={M}: averaging+noise(sigma_w) ceiling ~ {c} (z={z:.2f}, n=1000, eps=1e-3)"
    )
