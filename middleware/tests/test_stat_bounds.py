"""The helpers behind every statistical assertion (DECISIONS.md F9),
checked against seeded simulations (deterministic)."""

import math
import random
import statistics

import pytest

from stat_bounds import (
    Z,
    binomial_bound,
    leaker_score_band,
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


def _reference_tail(t: float, width: int = 8) -> float:
    """P(|w| > t) for sigma = 1 by a finer, wider sum than slot_tail's
    (100,000 steps over v in (0, 100]), independent of its grid."""
    steps, vmax = 100_000, 100.0
    total = 0.0
    for i in range(1, steps):
        v = vmax * i / steps
        log_pdf = (
            width * math.log(width)
            + (width - 1) * math.log(v)
            - width * v
            - math.lgamma(width)
        )
        total += math.exp(log_pdf) * math.erfc(t / math.sqrt(2 * v))
    return total * vmax / steps


def test_slot_tail_in_the_deep_tail():
    # max_abs_bound works at 8-11 sigma, beyond the simulation's reach
    for t in (8.0, 10.0):
        assert slot_tail(t, 1.0) == pytest.approx(_reference_tail(t), rel=1e-6)
    # and the max of 1,000 slots exceeds its bound (~8.9 sigma) with exactly
    # the requested probability by the reference, not by slot_tail itself
    bound = max_abs_bound(1.0, 1000)
    assert 1000 * _reference_tail(bound) == pytest.approx(1e-7, rel=1e-4)


def test_leaker_score_band_covers_a_rounded_copy():
    """A seeded simulation of leaker_score_band's model: originals on a
    0.001 pt grid, a copy rounded back to it, the score of its residual.
    The band's std (band / Z, without the 1e-4) exceeds the simulated
    spread by about sqrt(2), in both domains (positions, and differences
    along one long chain)."""
    rng = random.Random(11)
    step = 0.001
    for M in (56, 300):
        absolute, operand = [], []
        for _ in range(400):
            w = [rng.gauss(0, 0.05) for _ in range(M)]
            r = [round(x / step) * step - x for x in w]  # originals at 0
            leak = [a + b for a, b in zip(w, r)]
            absolute.append(
                sum(a * b for a, b in zip(leak, w)) / sum(a * a for a in leak)
            )
            dl = [b - a for a, b in zip(leak, leak[1:])]
            dw = [b - a for a, b in zip(w, w[1:])]
            operand.append(sum(a * b for a, b in zip(dl, dw)) / sum(a * a for a in dl))
        std = (leaker_score_band(M, step) - 1e-4) / Z
        for scores in (absolute, operand):
            spread = statistics.pstdev(scores)
            assert spread < std < 2 * spread, (M, spread, std)
            assert max(abs(s - 1) for s in scores) < leaker_score_band(M, step)
