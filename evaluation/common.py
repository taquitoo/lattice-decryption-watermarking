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
    """Scores and the per-trace accusation threshold (A15) for one leak.

    "threshold" is what accuses: the engine's per-trace bound, which needs no
    coalition size. "estimate" is the a-priori AccusationThreshold for
    coalitions of up to c_max users, kept to compare with the predictions."""
    engine = pop.engine
    n = len(users)
    scores = engine.trace_scores(w_leak, record, users, pop.master_key)
    deviation = engine.trace_deviation(w_leak, record)
    return {
        "scores": scores,
        "deviation": deviation,
        "threshold": deviation * math.sqrt(z_squared(n, epsilon)),
        "estimate": engine.accusation_threshold(len(w_leak), n, epsilon, c_max),
    }


def z_squared(n: int, epsilon: float = EPSILON) -> float:
    """z^2 of the one-sided union bound over n users (A15): 2 ln(n / epsilon)."""
    return 2 * math.log(n / epsilon)


def innocent_std(M: int, width: int, c: int = 1, noise_var: float = 0.0) -> float:
    """Measured model of an innocent score's standard deviation, for a leak
    that averages c copies and adds independent noise of variance noise_var
    (pt^2): sigma * sqrt((sigma^2 (1 + 1/l) / c + v) / M) / (sigma^2 / c + v).
    It is also the expected per-trace TraceDeviation of such a leak (A15), so
    the per-trace threshold is about z times it; AccusationThreshold is the
    case v = 0."""
    s2 = SIGMA_W**2 / c
    return (
        SIGMA_W * math.sqrt(((1 + 1 / width) * s2 + noise_var) / M) / (s2 + noise_var)
    )


def guilty_mean(c: int = 1, noise_var: float = 0.0) -> float:
    """Expected score of a coalition member: (sigma^2/c) / (sigma^2/c + v)."""
    s2 = SIGMA_W**2 / c
    return s2 / (s2 + noise_var)


def delta_paper(M: int) -> float:
    """Eq 9 as published: delta >~ sigma_w sqrt(12 M)."""
    return SIGMA_W * math.sqrt(12 * M)


def delta_per_trace(M: int, n: int, width: int, epsilon: float = EPSILON) -> float:
    """The quantization step where the leaker's expected score
    sigma_w^2 / (sigma_w^2 + v), v = delta^2 / 12, meets the per-trace
    threshold z * innocent_std(M, width, 1, v), which narrows with the noise:
    delta = sigma_w sqrt(12 (M / z^2 - (1 + 1/l)))."""
    excess = M / z_squared(n, epsilon) - (1 + 1 / width)
    return SIGMA_W * math.sqrt(12 * max(excess, 0))


def delta_fixed(M: int, n: int, width: int, epsilon: float = EPSILON) -> float:
    """The same step against a threshold fixed before the leak (the a-priori
    AccusationThreshold, tau = z sqrt((1 + 1/l) / M)), which does not narrow
    with the noise: delta = sigma_w sqrt(12 (1/tau - 1)). What tracing gave
    before A15 was revised (2026-10-22), for comparison."""
    tau = math.sqrt(z_squared(n, epsilon) * (1 + 1 / width) / M)
    return SIGMA_W * math.sqrt(12 * max(1 / tau - 1, 0))


def c_star(M: int, n: int, width: int, epsilon: float = EPSILON) -> float:
    """The coalition size where members' expected score (1) meets the
    threshold for a c-copy average, z sqrt((1 + 1/l) c / M) (per trace and
    a priori alike): c = M / (z^2 (1 + 1/l)), about half the members caught.
    Eq 27 with C_B = sqrt(2 (1 + 1/l)) and without its margin factor 4
    (which asks for every member)."""
    return M / (z_squared(n, epsilon) * (1 + 1 / width))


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
