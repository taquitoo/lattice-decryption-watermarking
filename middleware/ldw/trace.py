"""Tracer: identify the user(s) behind a leaked PDF (paper §6.1, Eqs 6-8).

The leak is scored in two domains (DECISIONS.md E3): the absolute positions
the Signal encodes (C8), and the PDF's own operands, i.e. the differences
along each text-line chain. An attacker who rewrites the operands (rounds
them, say) adds noise that accumulates down every text block in the absolute
domain but stays per-operand in the operand domain, and vice versa for edits
to absolute positions. Each domain gets half of epsilon, so the probability
of accusing any innocent user stays at most epsilon (for coalitions of up to
c_max users, A15).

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


@dataclass
class TraceResult:
    doc_id: str
    scores: dict[str, float]  # user id -> normalized score, ~1 guilty, ~0 innocent
    threshold: float  # AccusationThreshold for `scores` (DECISIONS.md A15)
    accused: list[str]  # users above a threshold in either domain, best first
    coordinates: int  # M, the number of layout values compared
    epsilon: float  # bound on the probability of accusing any innocent user
    c_max: int  # the coalition size the thresholds assume (A15)
    # The same in the operand domain (None when the document has no
    # text-line chains, and then `scores` uses all of epsilon)
    operand_scores: dict[str, float] | None = None
    operand_threshold: float | None = None
    # Stored documents whose structure matches the leak (just doc_id when the
    # caller named the document)
    candidates: list[str] = field(default_factory=list)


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


def _operand_count(prev: list[int | None]) -> float:
    """The number of independent values the operand domain is worth to
    AccusationThreshold: M_op = tr(D^T D)^2 / tr((D^T D)^2).

    For i.i.d. watermark values (A15's model) and a leak that averages c
    copies, an innocent operand-domain score <D r, D w_j> / <D r, D r>
    spreads as sqrt(c / M_op), as an absolute-domain score does with M
    (D = I gives M_op = M). Long chains give M_op ~ 2M/3: using M would
    underestimate the spread by ~sqrt(1.5) and break epsilon."""
    dtd: dict[tuple[int, int], float] = {}
    for i, q in enumerate(prev):
        row = {i: 1.0} if q is None else {i: 1.0, q: -1.0}
        for a, x in row.items():
            for b, y in row.items():
                dtd[a, b] = dtd.get((a, b), 0.0) + x * y
    trace = sum(v for (a, b), v in dtd.items() if a == b)
    frobenius = sum(v * v for v in dtd.values())  # tr((D^T D)^2), symmetric
    return trace * trace / frobenius


def trace_document(
    store: Store,
    leaked_pdf: bytes,
    doc_id: str | None = None,
    epsilon: float = 1e-6,
    c_max: int = 1,
    batch_size: int = 64,
) -> TraceResult | NoAccusation:
    """Score every user against a leaked copy.

    epsilon bounds the probability of accusing any innocent user, for
    coalitions of up to c_max users that averaged their copies (A15); it is
    split evenly between the two domains. User keys are loaded and scored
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
    layout = signal.read(leaked_pdf)
    n = store.user_count()
    if not n:
        raise ValueError("the store has no users")
    if doc_id is not None:
        result = _trace(store, layout, doc_id, n, epsilon, c_max, batch_size)
        result.candidates = [doc_id]
        return result

    candidates = find_document(store, layout)
    if len(candidates) == 1:
        result = _trace(store, layout, candidates[0], n, epsilon, c_max, batch_size)
        result.candidates = candidates
        return result
    results, errors = {}, []
    for d in candidates:
        try:
            results[d] = _trace(
                store, layout, d, n, epsilon / len(candidates), c_max, batch_size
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
    c_max: int,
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
    eps = epsilon / 2 if has_chains else epsilon

    # The thresholds depend on the number of users and the document's
    # structure, not on the keys
    threshold = engine.accusation_threshold(len(residual), n, eps, c_max)
    operand_threshold = operand_scores = None
    if has_chains:
        d, dtd = _operand_residual(residual, prev)
        # Rescale to <D r, D w_j> / <D r, D r>: ~1 for a leaker, as in A14
        scale = sum(x * x for x in dtd) / sum(x * x for x in d)
        m_op = int(_operand_count(prev))  # rounded down: a larger threshold
        operand_threshold = engine.accusation_threshold(m_op, n, eps, c_max)
        operand_scores = {}

    by_user: dict[str, float] = {}
    for batch in store.iter_users(batch_size):
        ids, keys = [u for u, _ in batch], [k for _, k in batch]
        by_user.update(zip(ids, engine.trace_scores(residual, record, keys, msk)))
        if has_chains:
            raw = engine.trace_scores(dtd, record, keys, msk)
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
        c_max,
        operand_scores,
        operand_threshold,
    )
