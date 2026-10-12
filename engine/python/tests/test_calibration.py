"""Calibration of AccusationThreshold over ~10^4 innocent scores (slow tier,
DECISIONS.md F8, G3): the innocent spread is sqrt((1 + 1/l) c/M), not the
sqrt(c/M) the threshold assumes, and false accusations stay within what that
spread predicts. Every bound has a false-failure probability <= 1e-7 (F9)."""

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
        out.extend(s for j, s in enumerate(scores) if j not in members)
    return out


@pytest.mark.parametrize("c, records", [(1, RECORDS), (4, RECORDS // 2)])
def test_innocent_spread_and_false_accusations(population, c, records):
    engine = population[0]
    innocent = _innocent_scores(population, c, records)
    n = len(innocent)

    # The spread: given e1 a slot's variance is a chi-square with 2l degrees
    # of freedom, which inflates the innocent variance by 1 + 1/l (TODO.md,
    # "Rigorous accusation threshold"). The sample std of n scores whose
    # variance also varies a little per record: kurtosis <= 4, so a relative
    # spread of sqrt(3 / (4n)) is a safe upper bound
    model = math.sqrt((1 + 1 / engine.width) * c / M)
    tolerance = Z * math.sqrt(3 / (4 * n))
    assert statistics.pstdev(innocent) / model == pytest.approx(1, abs=tolerance)

    # False accusations at a large epsilon, where some would be observable:
    # the expected count with the measured spread, and a Poisson upper bound
    tau = engine.accusation_threshold(M, USERS, EPSILON, c)
    expected = n * _gaussian_tail(tau / model)
    accused = sum(s > tau for s in innocent)
    assert accused <= _poisson_upper(expected)
