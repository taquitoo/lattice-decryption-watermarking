"""Tracer: identify the user(s) behind a leaked PDF (paper §6.1, Eqs 6-8).

The leak is scored in two domains (DECISIONS.md E3; a third for partly
derived leaks, below): the absolute positions
the Signal encodes (C8), and the PDF's own operands, i.e. the differences
along each text-line chain. An attacker who rewrites the operands (rounds
them, say) adds noise that accumulates down every text block in the absolute
domain but stays per-operand in the operand domain, and vice versa for edits
to absolute positions. Each domain gets an equal share of epsilon (half, or a
third with the derived-only domain below), so the probability of accusing
any innocent user stays at most epsilon.

The thresholds are computed for each trace (DECISIONS.md A15): given the
record and the leak, an innocent score is sub-Gaussian with a parameter the
engine computes (trace_deviation), so the bound holds whatever the leakers did
(any coalition, noise, rounding) and for any number of values, provided
OpenFHE's key sampler meets its specification.

Tracing assumes the leak was derived from a recipient's copy (DECISIONS.md
E4). Each value's residual r = leaked - original (page points) is classified
as restored (|r| <= RESTORED_TOLERANCE: rounded or snapped back to the
original), moved far (its operand residual beyond MOVED_THRESHOLD, or an
earlier line of its chain moved far) or shifted (the rest), and the fraction
moved far gives the verdict, a report only: "derived", "partly derived" or "not derived"
(re-typeset, retyped, recognized from an image). Whenever a value moved far,
the leak is also scored in a third domain, the residual masked to the values
within MOVED_THRESHOLD of their original position, so that re-set values cannot drown the watermark the others
still carry; epsilon is then split in thirds (halves without chains).

The tracer recognizes the leaked document by its structural fingerprint
(DECISIONS.md D5): no marker is written into protected PDFs. Several stored
documents can share a fingerprint (the same PDF broadcast twice, or documents
built from one template); the leak is then traced against each of them, and
only the one whose records produce an accusation is reported.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import signal
from .store import Store

# Classification of a leak's values by their residual r = leaked - original,
# in page points (DECISIONS.md E4). The constants are fixed, not tuned per
# document, so the classification (and with it the choice of domains and the
# split of epsilon) depends only on the leak and the original, never on a key.
#
# Restored: |r| <= 1e-5 pt, the largest step C7 writes with (steps lie in
# [WRITE_STEP, 10 * WRITE_STEP) = [1e-6, 1e-5) pt): the value was rounded or
# snapped back to the original. A watermarked value lands there with
# probability ~2e-4 (|w| <= 1e-5 at sigma_w = 0.05).
RESTORED_TOLERANCE = 1e-5  # = 10 * signal.WRITE_STEP
# T = 1 pt: 20 sigma_w, four times the largest watermark of a ciphertext
# (~5 sigma_w = 0.25 pt), and twice the largest error of rounding an operand
# to whole units (0.5 pt). A value is "moved far" if its operand residual
# |(D r)_i| (its chain difference r_i - r_prev(i), E3; r_i itself at a chain
# start) exceeds T, or if an earlier value of its text-line chain did: a line
# placed relative to a moved line has moved with it (DECISIONS.md E4, final
# design of 2026-10-24). Rounding a copy's operands therefore moves nothing,
# although the rounding errors accumulate down a chain to more than 1 pt in
# absolute position; re-typesetting that keeps the leading moves every chain
# start, and with it the whole chain.
MOVED_THRESHOLD = 1.0
# Verdict cut-offs on the fraction of values moved far (as above). Up to 5%:
# a few edited or re-set values in a copy ("derived"). Above 90%: the layout
# was set independently of any copy ("not derived"; a few values still match
# by chance or because the re-typesetting reproduced them). In between:
# "partly derived". The verdict is a report only: the derived-only domain
# runs whenever any value moved far, whatever the verdict.
DERIVED_MAX_MOVED = 0.05
NOT_DERIVED_MIN_MOVED = 0.90

DERIVED = "derived"
PARTLY_DERIVED = "partly derived"
NOT_DERIVED = "not derived"


def moved_far(residual: list[float], prev: list[int | None] | None = None):
    """For each value, whether it moved far: its operand residual (D r)_i
    exceeds MOVED_THRESHOLD, or an earlier value of its chain moved far.
    prev[i] is the chain link (an earlier index, or None at a chain start);
    prev = None means no chains (every value is its own chain start)."""
    if prev is None:
        prev = [None] * len(residual)
    far: list[bool] = []
    for x, q in zip(residual, prev):
        d = x if q is None else x - residual[q]
        far.append(abs(d) > MOVED_THRESHOLD or (q is not None and far[q]))
    return far


def classify(
    residual: list[float], prev: list[int | None] | None = None
) -> tuple[float, float, float]:
    """(restored, shifted, moved) fractions of the residual's values:
    restored |r| <= RESTORED_TOLERANCE, moved far as `moved_far` says, and
    shifted the rest."""
    m = len(residual)
    if not m:
        raise ValueError("no layout values to classify")
    far = moved_far(residual, prev)
    moved = sum(far)
    restored = sum(
        1 for x, f in zip(residual, far) if not f and abs(x) <= RESTORED_TOLERANCE
    )
    return restored / m, (m - restored - moved) / m, moved / m


def derivation(moved_fraction: float) -> str:
    """The verdict for a fraction of values moved far (DECISIONS.md E4)."""
    if moved_fraction <= DERIVED_MAX_MOVED:
        return DERIVED
    if moved_fraction > NOT_DERIVED_MIN_MOVED:
        return NOT_DERIVED
    return PARTLY_DERIVED


def derived_residual(residual: list[float]) -> list[float]:
    """v = r * 1{|r| <= MOVED_THRESHOLD}: the residual on the values whose
    absolute position is still within T of the original, zero elsewhere. The
    mask is absolute on purpose (E4): a value kept by the chain rule of
    `moved_far` can still sit tens of points away (the rest of a chain whose
    operands were rounded), and one such value would outweigh the whole
    watermark of the others."""
    return [x if abs(x) <= MOVED_THRESHOLD else 0.0 for x in residual]


@dataclass
class TraceResult:
    doc_id: str
    scores: dict[str, float]  # user id -> normalized score, ~1 guilty, ~0 innocent
    threshold: float  # per-trace threshold for `scores` (DECISIONS.md A15)
    accused: list[str]  # users above a threshold in either domain, best first
    coordinates: int  # M, the number of layout values compared
    epsilon: float  # bound on the probability of accusing any innocent user
    # Every threshold that ran is at least 1: not even a single leaker
    # (score ~1) can be accused from this leak (too few values, or too much
    # added noise)
    untraceable: bool
    # The same in the operand domain (None when the document has no
    # text-line chains; epsilon is shared by the domains that run)
    operand_scores: dict[str, float] | None = None
    operand_threshold: float | None = None
    # Stored documents whose structure matches the leak (just doc_id when the
    # caller named the document)
    candidates: list[str] = field(default_factory=list)
    # How the leak's values relate to the original (DECISIONS.md E4): the
    # fractions moved far (`moved_far`), restored (|r| <= RESTORED_TOLERANCE
    # among the rest) and shifted (the others), summing to 1, and the verdict
    # on the moved fraction, a report only: DERIVED, PARTLY_DERIVED or
    # NOT_DERIVED
    restored_fraction: float = 0.0
    shifted_fraction: float = 0.0
    moved_fraction: float = 0.0
    derivation: str = DERIVED
    # The derived-only domain: scores and threshold of the residual masked to
    # |r| <= MOVED_THRESHOLD; None unless some value moved far and the
    # masked residual is not zero
    derived_scores: dict[str, float] | None = None
    derived_threshold: float | None = None


@dataclass
class NoAccusation:
    """Several stored documents match the leak's structure and none of them
    produces an accusation. `results` holds the trace against each (each at
    epsilon / len(candidates))."""

    candidates: list[str]
    results: dict[str, TraceResult]
    accused: list[str] = field(default_factory=list)  # always empty
    doc_id: None = None


def find_document(store: Store, leaked_pdf: bytes | signal.Layout) -> list[str]:
    """The stored documents whose structural fingerprint matches the leaked
    PDF's (D5), in id order; at least one, or ValueError."""
    layout = (
        leaked_pdf if isinstance(leaked_pdf, signal.Layout) else signal.read(leaked_pdf)
    )
    matches = [d for d, fp in store.fingerprints().items() if fp == layout.fingerprint]
    if not matches:
        raise ValueError("no stored document matches this file's structure")
    return matches


def _operand_residual(residual: list[float], prev: list[int | None]):
    """(D r, D^T D r) for the chain-difference operator D, (D r)_i = r_i -
    r_prev(i). Scoring D^T D r with the engine scores D r against D w_j:
    <D^T D r, w_j> = <D r, D w_j>."""
    d = [x - (residual[q] if q is not None else 0.0) for x, q in zip(residual, prev)]
    dtd = list(d)
    for i, q in enumerate(prev):
        if q is not None:
            dtd[q] -= d[i]
    return d, dtd


def trace_document(
    store: Store,
    leaked_pdf: bytes,
    doc_id: str | None = None,
    epsilon: float = 1e-6,
    batch_size: int = 64,
) -> TraceResult | NoAccusation:
    """Score every user against a leaked copy.

    epsilon bounds the probability of accusing any innocent user, whatever
    the leakers did to their copies (A15: the thresholds are computed for
    this leak, so no coalition size is needed); it is split evenly between
    the domains that run (absolute; operands, when the document has
    text-line chains; derived-only, when some value moved far, E4).
    User keys are loaded and scored
    batch_size at a time (a key is about 2 MB at production parameters, and
    peak memory is about 100 MB + 6 MB x batch_size: EVALUATION.md, "Scale");
    the scores do not depend on the batching.

    Without doc_id, the document is found by its structural fingerprint
    (D5). If several stored documents match, the leak is traced against each:
    the one that produces an accusation is returned, NoAccusation if none
    does, and ValueError (pass doc_id) if more than one does. Each of k
    candidate traces uses epsilon / k, so the bound still holds over all of
    them (union bound).
    """
    if not 0 < epsilon < 1:
        # Each domain and candidate gets a share of epsilon, so a value >= 1
        # could reach the engine as a valid-looking bound (1.5 -> 0.75 per
        # domain) and accuse innocent users
        raise ValueError(
            f"epsilon must be in (0, 1), got {epsilon}: it is the largest "
            "probability of accusing any innocent user, so 0 would accuse "
            "nobody ever and 1 or more would bound nothing"
        )
    layout = signal.read(leaked_pdf)
    n = store.user_count()
    if not n:
        raise ValueError("the store has no users")
    if doc_id is not None:
        result = _trace(store, layout, doc_id, n, epsilon, batch_size)
        result.candidates = [doc_id]
        return result

    candidates = find_document(store, layout)
    if len(candidates) == 1:
        result = _trace(store, layout, candidates[0], n, epsilon, batch_size)
        result.candidates = candidates
        return result
    results, errors = {}, []
    for d in candidates:
        try:
            results[d] = _trace(
                store, layout, d, n, epsilon / len(candidates), batch_size
            )
        except ValueError as e:  # the leak equals this candidate's original
            errors.append(e)
    if not results:
        raise errors[0]
    for result in results.values():
        result.candidates = candidates
        result.epsilon = epsilon  # the bound over all candidate traces
    accusing = [d for d, r in results.items() if r.accused]
    if len(accusing) == 1:
        return results[accusing[0]]
    if not accusing:
        return NoAccusation(candidates, results)
    raise ValueError(
        f"the leak produces accusations against {len(accusing)} stored "
        f"documents with the same structure; pass the document id "
        f"({', '.join(accusing)})"
    )


def _trace(
    store: Store,
    layout: signal.Layout,
    doc_id: str,
    n: int,
    epsilon: float,
    batch_size: int,
) -> TraceResult:
    """Trace a leak (already walked) against one stored document, scoring the
    store's n users batch_size at a time."""
    record, original, manifest = store.document(doc_id)
    leaked = layout.signal(manifest)
    residual = [a - b for a, b in zip(leaked, original)]  # Eq 6
    if not any(residual):
        raise ValueError(
            "the leaked copy carries no watermark: its layout equals the "
            "original (e.g. rounded back to round original coordinates; "
            "see DECISIONS.md C9)"
        )

    engine, msk = store.engine, store.master_key
    prev = layout.chains
    has_chains = any(q is not None for q in prev)

    # Was the leak derived from a copy (E4)? The verdict is a report; the
    # derived-only domain runs whenever any value moved far (user's decision,
    # 2026-10-24) and the masked residual is not zero. Both depend only on the
    # leak and the original
    restored, shifted, moved = classify(residual, prev)
    verdict = derivation(moved)
    masked = derived_residual(residual) if moved else None
    has_derived = masked is not None and any(masked)
    # epsilon is split evenly between the domains that run: the union bound
    # keeps P[any innocent user accused in any domain] <= epsilon
    eps = epsilon / (1 + has_chains + has_derived)

    # The thresholds depend on the leak, the record and the number of users,
    # not on the keys (A15)
    threshold = engine.trace_threshold(residual, record, n, eps)
    operand_threshold = operand_scores = None
    if has_chains:
        d, dtd = _operand_residual(residual, prev)
        # Rescale to <D r, D w_j> / <D r, D r>: ~1 for a leaker, as in A14.
        # The engine scores D^T D r, and the deviation of those scores scales
        # with them, so the threshold takes the same factor
        scale = sum(x * x for x in dtd) / sum(x * x for x in d)
        operand_threshold = engine.trace_threshold(dtd, record, n, eps) * scale
        operand_scores = {}
    derived_threshold = derived_scores = None
    if has_derived:
        # The mask selects values by the leak alone (|r| <= T), never by an
        # innocent user's key, so the masked residual is just another vector
        # v fixed before that user's offset is drawn: TraceDeviation(v) is
        # the sub-Gaussian parameter of TraceScores(v) for any v (A15), and
        # the per-trace bound holds for this domain as for the others. The
        # scores are already normalized by <v, v>: ~1 for the leaker
        derived_threshold = engine.trace_threshold(masked, record, n, eps)
        derived_scores = {}

    by_user: dict[str, float] = {}
    for batch in store.iter_users(batch_size):
        ids, keys = [u for u, _ in batch], [k for _, k in batch]
        by_user.update(zip(ids, engine.trace_scores(residual, record, keys, msk)))
        if has_chains:
            raw = engine.trace_scores(dtd, record, keys, msk)
            operand_scores.update((u, s * scale) for u, s in zip(ids, raw))
        if has_derived:
            derived_scores.update(
                zip(ids, engine.trace_scores(masked, record, keys, msk))
            )
        del batch, keys  # release these keys before the next batch is loaded

    domains = [(by_user, threshold)]
    if has_chains:
        domains.append((operand_scores, operand_threshold))
    if has_derived:
        domains.append((derived_scores, derived_threshold))
    accused = {u for scores, t in domains for u, s in scores.items() if s > t}

    def margin(u: str) -> float:
        return max(scores[u] / t for scores, t in domains)

    return TraceResult(
        doc_id,
        by_user,
        threshold,
        sorted(accused, key=lambda u: -margin(u)),
        len(residual),
        epsilon,
        all(t >= 1 for _, t in domains),
        operand_scores,
        operand_threshold,
        restored_fraction=restored,
        shifted_fraction=shifted,
        moved_fraction=moved,
        derivation=verdict,
        derived_scores=derived_scores,
        derived_threshold=derived_threshold,
    )
