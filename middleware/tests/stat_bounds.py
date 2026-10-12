"""Bounds for statistical assertions (DECISIONS.md F9).

OpenFHE's randomness cannot be seeded, so a statistical check can fail by
chance. Every bound in a test is derived for a stated false-failure
probability: at most CHECK_FAILURE per assertion (a test run has fewer than
ten such assertions, so a run fails by chance less than once in 10^6).
"""

from __future__ import annotations

import math

CHECK_FAILURE = 1e-7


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
    given e1, w ~ N(0, sigma^2 v) with v ~ Gamma(l, 1/l) (mean 1)."""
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
