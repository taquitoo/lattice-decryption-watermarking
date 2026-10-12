"""Shared setup for the evaluation experiments (paper §6; DECISIONS.md G1).

Everything runs at production parameters (N = 2^15) through the `ldw_engine`
Python API. Lattice randomness comes from OpenFHE and is not seeded; attack
randomness (grid offsets, noise) is seeded per experiment.
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

from ldw_engine import Engine, MasterKey, PublicKey, SignalRecord, UserKey

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "build" / "evaluation"
FIGURES = ROOT / "docs" / "evaluation"
CORPUS = ROOT / "corpus"  # the test corpus (DECISIONS.md F7)

EPSILON = 1e-6  # false-accusation bound used throughout
SIGMA_W = 0.05  # target watermark standard deviation (pt), DECISIONS.md A11


def log(*args) -> None:
    print(time.strftime("%H:%M:%S"), *args, file=sys.stderr, flush=True)


class Population:
    """A broadcaster with a growing set of users, generated on demand."""

    def __init__(self, engine: Engine):
        self.engine = engine
        self.public_key: PublicKey
        self.master_key: MasterKey
        self.public_key, self.master_key = engine.setup()
        self.users: list[UserKey] = []

    def ensure(self, count: int) -> list[UserKey]:
        if len(self.users) < count:
            log(f"generating {count - len(self.users)} user keys")
            start = time.time()
            while len(self.users) < count:
                self.users.append(
                    self.engine.user_keygen(self.public_key, self.master_key)
                )
            log(f"  done in {time.time() - start:.0f} s")
        return self.users[:count]


def residual(leaked: list[float], original: list[float]) -> list[float]:
    """Eq 6: w_leak = leaked - original."""
    return [a - b for a, b in zip(leaked, original)]


def trace(
    pop: Population,
    w_leak: list[float],
    record: SignalRecord,
    users: list[UserKey],
    c_max: int = 1,
    epsilon: float = EPSILON,
) -> dict:
    """Scores and the accusation threshold (A15) for one leak, with coalitions
    of up to c_max users assumed."""
    engine = pop.engine
    scores = engine.trace_scores(w_leak, record, users, pop.master_key)
    return {
        "scores": scores,
        "threshold": engine.accusation_threshold(
            len(w_leak), len(users), epsilon, c_max
        ),
    }


def z_squared(n: int, epsilon: float = EPSILON) -> float:
    """z^2 of AccusationThreshold's union bound over n users (A15)."""
    return 2 * math.log(2 * n / epsilon)


def innocent_std(M: int, width: int, c: int = 1, noise_var: float = 0.0) -> float:
    """Measured model of an innocent score's standard deviation, for a leak
    that averages c copies and adds independent noise of variance noise_var
    (pt^2): sigma * sqrt((sigma^2 (1 + 1/l) / c + v) / M) / (sigma^2 / c + v).
    AccusationThreshold assumes sqrt(c / M), the case v = 0 without 1 + 1/l."""
    s2 = SIGMA_W**2 / c
    return (
        SIGMA_W * math.sqrt(((1 + 1 / width) * s2 + noise_var) / M) / (s2 + noise_var)
    )


def innocent_tail(threshold: float, std: float) -> float:
    """P(an innocent score > threshold) for a centered Gaussian of std `std`."""
    return 0.5 * math.erfc(threshold / (std * math.sqrt(2)))


def guilty_mean(c: int = 1, noise_var: float = 0.0) -> float:
    """Expected score of a coalition member: (sigma^2/c) / (sigma^2/c + v)."""
    s2 = SIGMA_W**2 / c
    return s2 / (s2 + noise_var)


def delta_paper(M: int) -> float:
    """Eq 9 as published: delta >~ sigma_w sqrt(12 M)."""
    return SIGMA_W * math.sqrt(12 * M)


def delta_corrected(M: int, n: int, epsilon: float = EPSILON) -> float:
    """The quantization step where the leaker's expected score
    sigma_w^2 / (sigma_w^2 + delta^2 / 12) meets the threshold
    tau = z / sqrt(M) (c_max = 1): delta = sigma_w sqrt(12 (1/tau - 1))."""
    tau = math.sqrt(z_squared(n, epsilon) / M)
    return SIGMA_W * math.sqrt(12 * max(1 / tau - 1, 0))


def c_star(M: int, n: int, epsilon: float = EPSILON) -> float:
    """The coalition size where members' expected score (1) meets the
    threshold for c_max = c, z sqrt(c / M): c = M / z^2, about half the
    members caught. Eq 27 with A15's constant C_B = sqrt(2) and without its
    margin factor 4 (which asks for every member)."""
    return M / z_squared(n, epsilon)


def corpus_pdf(name: str) -> bytes:
    """A PDF of the test corpus, e.g. "latex-article" (corpus/manifest.json)."""
    return (CORPUS / "pdf" / f"{name}.pdf").read_bytes()


def corpus_values(name: str) -> list[float]:
    """The Signal of a corpus PDF."""
    from ldw import signal

    return signal.split(corpus_pdf(name))[2]


def save(name: str, data: dict) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{name}.json"
    path.write_text(json.dumps(data, indent=1))
    log(f"wrote {path.relative_to(ROOT)}")
    return path


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text())
