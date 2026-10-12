"""Tracer: identify the user(s) behind a leaked PDF (paper §6.1, Eqs 6-8)."""

from __future__ import annotations

from dataclasses import dataclass

from . import signal
from .store import Store


@dataclass
class TraceResult:
    doc_id: str
    scores: dict[str, float]  # user id -> normalized score, ~1 guilty, ~0 innocent
    threshold: float
    accused: list[str]  # users with score > threshold, highest score first
    coordinates: int  # M, the number of layout values compared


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
    coalitions of up to c_max users that averaged their copies. User keys
    are loaded and scored batch_size at a time (about 2 MB each at
    production parameters); the scores do not depend on the batching.
    """
    if doc_id is None:
        doc_id = find_document(store, leaked_pdf)
    record, original, manifest = store.document(doc_id)
    leaked = signal.extract(leaked_pdf, manifest)
    residual = [a - b for a, b in zip(leaked, original)]  # Eq 6

    n = store.user_count()
    if not n:
        raise ValueError("the store has no users")
    # The threshold depends on the number of users, not on their keys
    threshold = store.engine.accusation_threshold(len(residual), n, epsilon, c_max)
    engine, msk = store.engine, store.master_key
    by_user: dict[str, float] = {}
    for batch in store.iter_users(batch_size):
        scores = engine.trace_scores(residual, record, [k for _, k in batch], msk)
        by_user.update(zip((u for u, _ in batch), scores))
        del batch  # release these keys before the next batch is loaded
    accused = sorted(
        (u for u, s in by_user.items() if s > threshold),
        key=lambda u: -by_user[u],
    )
    return TraceResult(doc_id, by_user, threshold, accused, len(residual))
