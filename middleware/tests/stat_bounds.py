"""Bounds for statistical assertions (DECISIONS.md F9).

OpenFHE's randomness cannot be seeded, so a statistical check can fail by
chance. Every bound in a test is derived for a stated false-failure
probability: at most CHECK_FAILURE per assertion. A run's chance failure
probability is at most CHECK_FAILURE times its number of such assertions
(dozens in the fast tier, so well below 10^-5).
"""

from __future__ import annotations

import math

CHECK_FAILURE = 1e-7

# Bound (pt) on a decrypted value's distance from original + expected watermark
# at SMALL_CONFIG: the baseline error e_sys / Delta (A16), which expected_watermark
# leaves out. Measured 2026-12-07: about Gaussian with std 2.45e-8 pt (6 encryptions
# of 1,100-1,200 values, every std within 2%; largest of 44,000 values 1.2e-7, 4.9 std).
# 1e-6 pt is 40 std, so no value of any test exceeds it with probability above 1e-300.
# Times kappa for a shaped value. A copy's position is that, plus at most half its step.
DECODING_ERROR = 1e-6


def two_sided_z(p: float = CHECK_FAILURE) -> float:
    """z with P(|Z| > z) = p for a standard normal Z."""
    lo, hi = 0.0, 40.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if math.erfc(mid / math.sqrt(2)) > p:
            lo = mid
        else:
            hi = mid
    return hi


Z = two_sided_z()  # 5.33


def rel_std_of_std(n: int, kurtosis: float = 3.0) -> float:
    """Relative standard deviation of a sample standard deviation over n
    independent values with kurtosis E[x^4]/E[x^2]^2: sqrt((kurtosis - 1)/(4n))
    (delta method). 3 for Gaussian values, 1.8 for uniform ones, and
    3 (1 + 1/l) for watermark slots, whose variance is a chi-square with 2l
    degrees of freedom given e1."""
    return math.sqrt((kurtosis - 1) / (4 * n))


def slot_kurtosis(width: int = 8) -> float:
    return 3 * (1 + 1 / width)


def slot_tail(t: float, sigma: float, width: int = 8) -> float:
    """P(|w| > t) for one watermark slot of overall standard deviation sigma:
    given e1, w ~ N(0, sigma^2 v) with v ~ Gamma(l, 1/l) (mean 1).

    A midpoint sum over v in (0, 10]. Valid for t <= 20 sigma (relative error
    below 1e-7 against a 100,000-step integral to v = 100, test_stat_bounds):
    the integrand peaks at v ~ t / (2 sigma sqrt(2 l)), so deeper tails are
    underestimated (2e-245 instead of 5e-162 at t = 100 sigma). The callers
    stay below 11 sigma (max_abs_bound: 8-11 sigma; test_trace: 5 sigma)."""
    k, steps, vmax = width, 1500, 10.0
    total = 0.0
    for i in range(1, steps):
        v = vmax * i / steps
        log_pdf = k * math.log(k) + (k - 1) * math.log(v) - k * v - math.lgamma(k)
        total += math.exp(log_pdf) * math.erfc(t / (sigma * math.sqrt(2 * v)))
    return total * vmax / steps


def max_abs_bound(
    sigma: float, count: int, p: float = CHECK_FAILURE, width: int = 8
) -> float:
    """The t such that the largest of `count` watermark slots exceeds it with
    probability at most p (union bound over slot_tail)."""
    lo, hi = 0.0, 50 * sigma
    for _ in range(40):
        mid = (lo + hi) / 2
        if count * slot_tail(mid, sigma, width) > p:
            lo = mid
        else:
            hi = mid
    return hi


def leaker_score_band(
    M: int, step: float, sigma_w: float = 0.05, p: float = CHECK_FAILURE
) -> float:
    """How far a leaker's score can sit from 1 because of the written
    rounding (C7) alone, with probability at most p (beyond it, e_sys/Delta
    adds about 1e-8; 1e-4 covers it).

    A copy writes each of the M values with a step of at most `step` pt, so
    its rounding error r is about uniform, std s_r <= step / sqrt(12), and
    nearly uncorrelated with the watermark w when sigma_w >> step. The score
    <w + r, w> / |w + r|^2 is then 1 - <r, w> / |w|^2 - O(s_r^2 / sigma_w^2),
    with std about (s_r / sigma_w) / sqrt(M). A factor sqrt(2) covers the
    operand domain (differences along chains: the error and the watermark
    both double their variance, but neighbouring differences correlate) and
    the spread of |w|^2 in small documents; test_stat_bounds checks the
    model against a seeded simulation."""
    s_r = step / math.sqrt(12)
    return two_sided_z(p) * (s_r / sigma_w) * math.sqrt(2 / M) + 1e-4


def binomial_bound(n: int, p: float, prob: float = CHECK_FAILURE) -> int:
    """The smallest k with P(X > k) <= prob for X ~ Binomial(n, p): how many
    of n independent events of probability p can occur (exact tail sum)."""
    log_pmf = [
        math.lgamma(n + 1)
        - math.lgamma(i + 1)
        - math.lgamma(n - i + 1)
        + i * math.log(p)
        + (n - i) * math.log1p(-p)
        for i in range(n + 1)
    ]
    tail = 0.0  # P(X > k), accumulated from k = n down
    for k in range(n, -1, -1):
        if tail + math.exp(log_pmf[k]) > prob:
            return k
        tail += math.exp(log_pmf[k])
    return 0
