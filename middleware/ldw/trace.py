"""Tracer: identify the user(s) behind a leaked PDF (paper §6.1, Eqs 6-8).

The leak is scored in two domains (DECISIONS.md E3): the absolute positions
the Signal encodes (C8), and the PDF's own operands, i.e. the differences
along each text-line chain. An attacker who rewrites the operands (rounds
them, say) adds noise that accumulates down every text block in the absolute
domain but stays per-operand in the operand domain, and vice versa for edits
to absolute positions. Each domain gets half of epsilon, so the probability
of accusing any innocent user stays at most epsilon.

The thresholds are computed for each trace (DECISIONS.md A15): given the
record and the leak, an innocent score is sub-Gaussian with a parameter the
engine computes (trace_deviation), so the bound holds whatever the leakers did
(any coalition, noise, rounding) and for any number of values, provided
OpenFHE's key sampler meets its specification.

The tracer recognizes the leaked document by its structural fingerprint
(DECISIONS.md D5): no marker is written into protected PDFs. Several stored
documents can share a fingerprint (the same PDF broadcast twice, or documents
built from one template); the leak is then traced against each of them, and
only the one whose records produce an accusation is reported.

A shaped document (DECISIONS.md C13) carries a public scale kappa per value:
user j's watermark there is kappa W_j, so a score is <r, kappa W_j>/<r, r>
(about 1 for the leaker): the engine's score of v = kappa r times <v, v>/<r, r>,
and the per-trace threshold of v takes the same factor (trace_deviation holds
for any v, A15); likewise in the operand domain with v = kappa D^T D r.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import align, shaping, signal
from .store import Store


@dataclass
class TraceResult:
    doc_id: str
    scores: dict[str, float]  # user id -> normalized score, ~1 guilty, ~0 innocent
    threshold: float  # per-trace threshold for `scores` (DECISIONS.md A15)
    accused: list[str]  # users above a threshold in either domain, best first
    coordinates: int  # M, the number of layout values compared
    epsilon: float  # bound on the probability of accusing any innocent user
    # Every threshold is at least 1: not even a single leaker (score ~1) can be
    # accused from this leak (too few values, or too much added noise)
    untraceable: bool
    # The same in the operand domain (None when the document has no
    # text-line chains, and then `scores` uses all of epsilon)
    operand_scores: dict[str, float] | None = None
    operand_threshold: float | None = None
    # Stored documents whose structure matches the leak (just doc_id when the
    # caller named the document)
    candidates: list[str] = field(default_factory=list)
    # The document's shaping map (DECISIONS.md C13), None when it is not shaped
    shaping: str | None = None
    # Traced by alignment (DECISIONS.md D18; no stored fingerprint matched the
    # leak): the stored values aligned with the leak's; None otherwise
    aligned: int | None = None


class NoMatchingDocument(ValueError):
    """No stored document has the leaked PDF's structural fingerprint (D5)."""


@dataclass
class NoAccusation:
    """Several stored documents match the leak's structure (or align with it,
    D18) and none of them produces an accusation. `results` holds the trace
    against each (each at epsilon / len(candidates)); a candidate whose
    layout equals its original is left out."""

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
        raise NoMatchingDocument("no stored document matches this file's structure")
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


def _weighted(
    x: list[float], kappas: list[float] | None, norm: float
) -> tuple[list[float], float]:
    """(v, <v, v>/norm), v = kappa x (C13): the engine scores <v, W_j>/<v, v>,
    so times <v, v>/norm the score is <x, kappa W_j>/norm, and the threshold
    takes the same factor. Without shaping v = x."""
    v = x if kappas is None else [k * a for k, a in zip(kappas, x)]
    return v, sum(a * a for a in v) / norm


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
    the two domains. User keys are loaded and scored
    batch_size at a time (a key is about 2 MB at production parameters, and
    peak memory is about 100 MB + 6 MB x batch_size: EVALUATION.md, "Scale");
    the scores do not depend on the batching.

    Without doc_id, the document is found by its structural fingerprint
    (D5). If several stored documents match, the leak is traced against each:
    the one that produces an accusation is returned, NoAccusation if none
    does, and ValueError (pass doc_id) if more than one does. Each of k
    candidate traces uses epsilon / k, so the bound still holds over all of
    them (union bound). When no fingerprint matches (part of the document is
    missing or changed), the leak is aligned with the stored documents by
    their slot shapes and traced on the aligned values (D18).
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

    try:
        candidates = find_document(store, layout)
    except NoMatchingDocument as e:  # a partial or edited copy: align it (D18)
        return _trace_by_alignment(store, leaked_pdf, layout, n, epsilon, batch_size, e)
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
    return _score(
        store, doc_id, record, manifest, residual, layout.chains, n, epsilon, batch_size
    )


def _score(
    store: Store,
    doc_id: str,
    record,
    manifest: dict,
    residual: list[float],
    prev: list[int | None],
    n: int,
    epsilon: float,
    batch_size: int,
) -> TraceResult:
    """Score the store's n users against a residual over a stored document's
    values (prev: its text-line chain links), in both domains (E3)."""
    engine, msk = store.engine, store.master_key
    kappas = shaping.kappa_of(manifest)  # None: not shaped
    has_chains = any(q is not None for q in prev)
    eps = epsilon / 2 if has_chains else epsilon

    # Shaped: the engine scores v = kappa r, rescaled by <v, v>/<r, r>; without
    # shaping v = r and the factor is 1, so an unshaped trace is unchanged
    v, factor = _weighted(residual, kappas, sum(x * x for x in residual))
    # The thresholds depend on the leak, the record and the number of users,
    # not on the keys (A15)
    threshold = engine.trace_threshold(v, record, n, eps) * factor
    operand_threshold = operand_scores = None
    if has_chains:
        d, dtd = _operand_residual(residual, prev)
        # Rescale to <D r, D w_j> / <D r, D r>: ~1 for a leaker, as in A14.
        # The engine scores D^T D r (kappa D^T D r when shaped), and the
        # deviation of those scores scales with them, so the threshold takes
        # the same factor
        dv, scale = _weighted(dtd, kappas, sum(x * x for x in d))
        operand_threshold = engine.trace_threshold(dv, record, n, eps) * scale
        operand_scores = {}

    by_user: dict[str, float] = {}
    for batch in store.iter_users(batch_size):
        ids, keys = [u for u, _ in batch], [k for _, k in batch]
        raw = engine.trace_scores(v, record, keys, msk)
        by_user.update((u, s * factor) for u, s in zip(ids, raw))
        if has_chains:
            raw = engine.trace_scores(dv, record, keys, msk)
            operand_scores.update((u, s * scale) for u, s in zip(ids, raw))
        del batch, keys  # release these keys before the next batch is loaded

    accused = {u for u, s in by_user.items() if s > threshold}
    if has_chains:
        accused |= {u for u, s in operand_scores.items() if s > operand_threshold}

    def margin(u: str) -> float:
        best = by_user[u] / threshold
        if operand_scores is not None:
            best = max(best, operand_scores[u] / operand_threshold)
        return best

    return TraceResult(
        doc_id,
        by_user,
        threshold,
        sorted(accused, key=lambda u: -margin(u)),
        len(residual),
        epsilon,
        threshold >= 1 and (operand_threshold is None or operand_threshold >= 1),
        operand_scores,
        operand_threshold,
        shaping=manifest["shaping"]["map"] if kappas is not None else None,
    )


def _trace_aligned(
    store: Store,
    layout: signal.Layout,
    doc_id: str,
    pairs: list[tuple[int, int]],
    n: int,
    epsilon: float,
    batch_size: int,
) -> TraceResult:
    """Trace a partial leak against one stored document on its aligned values
    (D18): the residual is the leak value (decoded with the stored slot's
    coarse offset, C3) minus the original on the aligned stored slots and 0
    elsewhere; text-line chains link only aligned neighbours. A15's threshold
    holds for any residual vector, so the scoring is _trace's."""
    record, original, manifest = store.document(doc_id)
    offsets = signal.manifest_offsets(manifest)
    residual = [0.0] * len(original)
    for i, j in pairs:
        residual[i] = layout.positions[j] - offsets[i] - original[i]
    if not any(residual):
        raise ValueError(
            "the leaked copy carries no watermark on its aligned values: they "
            "equal the original's"
        )
    prev = align.chains(pairs, layout.chains, len(original))
    result = _score(
        store, doc_id, record, manifest, residual, prev, n, epsilon, batch_size
    )
    result.aligned = len(pairs)
    return result


def _trace_by_alignment(
    store: Store,
    leaked_pdf: bytes,
    layout: signal.Layout,
    n: int,
    epsilon: float,
    batch_size: int,
    no_match: NoMatchingDocument,
) -> TraceResult | NoAccusation:
    """No stored fingerprint matches the leak (D18): the k stored documents
    whose alignment score reaches the floor are its candidates, fixed from
    the leak and the store before any score, and traced best first at
    epsilon / k each (union bound), stopping at the first accusation."""
    found, without = align.candidates(
        store, signal.shapes(leaked_pdf), layout.positions, n, epsilon
    )
    if not found:
        message = str(no_match)
        if without:
            message += (
                f", and {len(without)} stored document(s) have no slot shapes to "
                f"align a partial copy with (encrypted before DECISIONS.md D18; "
                f"re-encrypt them): {', '.join(without)}"
            )
        raise NoMatchingDocument(message)
    ids = [c.doc_id for c in found]
    eps = epsilon / len(found)
    results, errors = {}, []
    for c in found:
        try:
            result = _trace_aligned(
                store, layout, c.doc_id, c.pairs, n, eps, batch_size
            )
        except ValueError as e:  # the aligned values equal this original
            errors.append(e)
            continue
        result.candidates = ids
        result.epsilon = epsilon  # the bound over all candidate traces
        results[c.doc_id] = result
        if result.accused:
            return result
    if not results:
        raise errors[0]
    if len(ids) == 1:
        return results[ids[0]]
    return NoAccusation(ids, results)
