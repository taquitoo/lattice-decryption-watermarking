"""Tracer: identify the user(s) behind a leaked PDF (paper §6.1, Eqs 6-8).

The leak is scored in two domains (DECISIONS.md E3): the absolute positions
the Signal encodes (C8), and the PDF's own operands, i.e. the differences
along each text-line chain. An attacker who rewrites the operands (rounds
them, say) adds noise that accumulates down every text block in the absolute
domain but stays per-operand in the operand domain, and vice versa for edits
to absolute positions. Each domain gets half of epsilon, so the probability
of accusing any innocent user stays at most epsilon (for coalitions of up to
c_max users, A15).
"""

from __future__ import annotations

from dataclasses import dataclass

from . import signal
from .store import Store


@dataclass
class TraceResult:
    doc_id: str
    scores: dict[str, float]  # user id -> normalized score, ~1 guilty, ~0 innocent
    threshold: float  # AccusationThreshold for `scores` (DECISIONS.md A15)
    accused: list[str]  # users above a threshold in either domain, best first
    coordinates: int  # M, the number of layout values compared
    # The same in the operand domain (None when the document has no
    # text-line chains, and then `scores` uses all of epsilon)
    operand_scores: dict[str, float] | None = None
    operand_threshold: float | None = None


def find_document(store: Store, leaked_pdf: bytes) -> str:
    """The stored document a leaked PDF comes from: its embedded id if it is
    still there, else the unique stored document with the same Signal length."""
    embedded = signal.document_id(leaked_pdf)
    documents = store.documents()
    if embedded in documents:
        return embedded
    count = signal.count(leaked_pdf)
    matches = [d for d, meta in documents.items() if meta["count"] == count]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise ValueError(f"no stored document has {count} layout values")
    raise ValueError(
        f"{len(matches)} stored documents have {count} layout values; "
        f"pass the document id ({', '.join(matches)})"
    )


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
) -> TraceResult:
    """Score every user against a leaked copy.

    epsilon bounds the probability of accusing any innocent user, for
    coalitions of up to c_max users that averaged their copies (A15); it is
    split evenly between the two domains. User keys are loaded and scored
    batch_size at a time (about 2 MB each at production parameters); the
    scores do not depend on the batching.
    """
    if doc_id is None:
        doc_id = find_document(store, leaked_pdf)
    record, original, manifest = store.document(doc_id)
    leaked = signal.extract(leaked_pdf, manifest)
    residual = [a - b for a, b in zip(leaked, original)]  # Eq 6
    if not any(residual):
        raise ValueError(
            "the leaked copy carries no watermark: its layout equals the "
            "original (e.g. rounded back to round original coordinates; "
            "see DECISIONS.md C9)"
        )

    n = store.user_count()
    if not n:
        raise ValueError("the store has no users")
    engine, msk = store.engine, store.master_key
    prev = signal.chains(leaked_pdf)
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
        operand_scores,
        operand_threshold,
    )
