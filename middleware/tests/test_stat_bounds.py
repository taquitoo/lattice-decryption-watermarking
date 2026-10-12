"""The helpers behind every statistical assertion (DECISIONS.md F9),
checked against seeded simulations (deterministic)."""

import math
import random
import statistics

import pytest

from stat_bounds import (
    Z,
    binomial_bound,
    max_abs_bound,
    rel_std_of_std,
    slot_tail,
    two_sided_z,
)


def test_z_for_the_check_failure_probability():
    assert Z == pytest.approx(5.33, abs=0.01)
    assert math.erfc(two_sided_z(0.05) / math.sqrt(2)) == pytest.approx(0.05)


def test_binomial_bound_is_the_exact_tail():
    # Binomial(10, 1/2): P(X > 9) = 1/1024, P(X > 8) = 11/1024
    assert binomial_bound(10, 0.5, 0.9 / 1024) == 10
    assert binomial_bound(10, 0.5, 1.1 / 1024) == 9
    assert binomial_bound(10, 0.5, 10.9 / 1024) == 9
    assert binomial_bound(10, 0.5, 11.1 / 1024) == 8


@pytest.mark.slow
def test_rel_std_of_std_matches_a_simulation():
    rng = random.Random(1)
    for kurtosis, draw in (
        (3.0, lambda: rng.gauss(0, 1)),
        (1.8, lambda: rng.uniform(-1, 1)),
    ):
        stds = [statistics.pstdev([draw() for _ in range(500)]) for _ in range(800)]
        measured = statistics.pstdev(stds) / statistics.fmean(stds)
        assert measured == pytest.approx(rel_std_of_std(500, kurtosis), rel=0.1)


@pytest.mark.slow
def test_slot_tail_matches_a_simulation():
    rng = random.Random(2)
    k = 8
    draws = [
        rng.gauss(0, math.sqrt(rng.gammavariate(k, 1 / k))) for _ in range(400_000)
    ]
    for t in (2.0, 3.0):
        measured = sum(abs(x) > t for x in draws) / len(draws)
        assert measured == pytest.approx(slot_tail(t, 1.0), rel=0.1)
    assert slot_tail(max_abs_bound(1.0, 1000), 1.0) * 1000 <= 1e-7 * 1.001
