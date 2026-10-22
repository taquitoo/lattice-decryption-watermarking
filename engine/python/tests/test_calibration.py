"""Calibration of the accusation threshold over ~10^4 innocent scores (slow
tier, DECISIONS.md F8, G3, A15): the innocent spread is sqrt((1 + 1/l) c/M),
the model behind the a-priori AccusationThreshold; divided by its trace's
TraceDeviation an innocent score has standard deviation 1; and the per-trace
threshold's false accusations stay within what that predicts. Every bound has
a false-failure probability <= 1e-7 (F9)."""

import math
import random
import statistics

import pytest

from ldw_engine import Engine

pytestmark = pytest.mark.slow

Z = 5.33  # P(|N(0, 1)| > Z) = 1e-7 (middleware/tests/stat_bounds.py)
USERS, RECORDS, M = 200, 50, 1024
EPSILON = 1e-2


def _gaussian_tail(x: float) -> float:
    return 0.5 * math.erfc(x / math.sqrt(2))


def _poisson_upper(mean: float, p: float = 1e-7) -> int:
    """The smallest k with P(Poisson(mean) > k) <= p."""
    k, term, cdf = 0, math.exp(-mean), math.exp(-mean)
    while 1 - cdf > p:
        k += 1
        term *= mean / k
        cdf += term
    return k


@pytest.fixture(scope="module")
def population():
    engine = Engine(N=2048, scale=2.0**40)
    pk, msk = engine.setup()
    users = [engine.user_keygen(pk, msk) for _ in range(USERS)]
    return engine, pk, msk, users


def _innocent_scores(population, c: int, records: int):
    engine, pk, msk, users = population
    rng = random.Random(3)
    out = []
    for r in range(records):
        values = [rng.uniform(0, 800) for _ in range(M)]
        ct, record = engine.encrypt_signal(pk, values)
        members = [(r * c + k) % USERS for k in range(c)]
        copies = [engine.decrypt_signal(users[m], ct) for m in members]
        leak = [sum(col) / c - v for col, v in zip(zip(*copies), values)]
        scores = engine.trace_scores(leak, record, users, msk)
        deviation = engine.trace_deviation(leak, record)
        out.extend((s, deviation) for j, s in enumerate(scores) if j not in members)
    return out


@pytest.mark.parametrize("c, records", [(1, RECORDS), (4, RECORDS // 2)])
def test_innocent_spread_and_false_accusations(population, c, records):
    engine = population[0]
    pairs = _innocent_scores(population, c, records)
    innocent = [s for s, _ in pairs]
    z = [s / d for s, d in pairs]
    n = len(innocent)

    # The spread: given e1 a slot's variance is a chi-square with 2l degrees
    # of freedom, which inflates the innocent variance by 1 + 1/l (A15, the
    # a-priori estimate). The sample std of n scores whose variance also
    # varies a little per record: kurtosis <= 4, so a relative spread of
    # sqrt(3 / (4n)) is a safe upper bound
    model = math.sqrt((1 + 1 / engine.width) * c / M)
    tolerance = Z * math.sqrt(3 / (4 * n))
    assert statistics.pstdev(innocent) / model == pytest.approx(1, abs=tolerance)

    # Per trace (A15): z = S / TraceDeviation is Gaussian with std 1 given the
    # record (kurtosis 3, relative spread sqrt(2 / (4n)))
    assert statistics.pstdev(z) == pytest.approx(1, abs=Z * math.sqrt(2 / (4 * n)))

    # False accusations of the per-trace threshold at a large epsilon, where
    # some would be observable: tau = D sqrt(2 ln(n / epsilon)), so a z above
    # sqrt(2 ln(USERS / EPSILON)) is accused. The expected count for Gaussian
    # z, and a Poisson upper bound; the sub-Gaussian bound itself allows up to
    # EPSILON / USERS per score, which is larger
    z_tau = math.sqrt(2 * math.log(USERS / EPSILON))
    expected = n * _gaussian_tail(z_tau)
    assert expected <= n * EPSILON / USERS
    accused = sum(v > z_tau for v in z)
    assert accused <= _poisson_upper(expected)
