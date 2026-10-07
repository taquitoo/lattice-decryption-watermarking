"""Tracing a leaked PDF (paper §6; DECISIONS.md A15, E3)."""

import io

import pikepdf
import pytest

from conftest import USERS, round_operands
from ldw import (
    Store,
    signal,
    trace_document,
)


def test_trace_single_leaker(store, copies):
    for user, pdf in copies.items():
        result = trace_document(store, pdf)
        assert result.accused == [user]
        assert result.scores[user] == pytest.approx(1, abs=0.15)


def test_trace_averaging_coalition(store, payload, copies):
    _, _, manifest = store.document(payload.doc_id.hex)
    a = signal.extract(copies["alice"], manifest)
    b = signal.extract(copies["bob"], manifest)
    forged = signal.inject(
        copies["alice"], manifest, [(x + y) / 2 for x, y in zip(a, b)]
    )
    result = trace_document(store, forged, c_max=2)
    assert sorted(result.accused) == ["alice", "bob"]


def test_trace_without_embedded_id(store, payload, copies):
    with pikepdf.open(io.BytesIO(copies["carol"])) as pdf:
        del pdf.docinfo[signal.DOC_ID_KEY]
        out = io.BytesIO()
        pdf.save(out)
    stripped = out.getvalue()
    assert signal.document_id(stripped) is None
    result = trace_document(store, stripped)
    assert result.doc_id == payload.doc_id.hex
    assert result.accused == ["carol"]


def test_rounding_to_the_original_grid_erases_the_watermark(store, copies):
    """The test document's coordinates are integers: rounding a copy back to
    whole units restores the original layout (C9, the open problem)."""
    rounded = round_operands(copies["alice"])
    try:
        result = trace_document(store, rounded)
    except ValueError as e:
        assert "no watermark" in str(e)
    else:
        assert "alice" not in result.accused


def test_operand_residual_is_the_chain_difference():
    """<D^T D r, w> = <D r, D w> for the chain-difference operator D (E3)."""
    import random

    from ldw.trace import _operand_residual

    rng = random.Random(5)
    prev = [None, 0, 1, None, 3, None]
    r = [rng.gauss(0, 1) for _ in prev]
    w = [rng.gauss(0, 1) for _ in prev]
    d, dtd = _operand_residual(r, prev)
    dw, _ = _operand_residual(w, prev)
    assert d == pytest.approx([r[0], r[1] - r[0], r[2] - r[1], r[3], r[4] - r[3], r[5]])
    lhs = sum(a * b for a, b in zip(dtd, w))
    assert lhs == pytest.approx(sum(a * b for a, b in zip(d, dw)))


def test_operand_count_matches_the_operand_domain_spread():
    """With i.i.d. watermarks, innocent operand-domain scores spread as
    sqrt(1 / M_op), M_op = tr(D^T D)^2 / tr((D^T D)^2) (E3, A15)."""
    import random
    import statistics

    from ldw.trace import _operand_count, _operand_residual

    assert _operand_count([None] * 7) == pytest.approx(7)
    prev = [None if i % 50 == 0 else i - 1 for i in range(1000)]  # 20 chains
    m_op = _operand_count(prev)
    assert m_op == pytest.approx(2 * 1000 / 3, rel=0.02)

    rng = random.Random(6)
    d, _ = _operand_residual([rng.gauss(0, 1) for _ in prev], prev)  # the leak
    norm = sum(x * x for x in d)
    scores = []
    for _ in range(400):  # innocent users
        dw, _ = _operand_residual([rng.gauss(0, 1) for _ in prev], prev)
        scores.append(sum(a * b for a, b in zip(d, dw)) / norm)
    assert statistics.pstdev(scores) * m_op**0.5 == pytest.approx(1, abs=0.15)


def test_trace_is_independent_of_the_batch_size(store, copies):
    leak = copies["carol"]
    results = [trace_document(store, leak, batch_size=b) for b in (1, 2, len(USERS))]
    for r in results[1:]:
        assert r.scores == results[0].scores  # bit-identical
        assert r.threshold == results[0].threshold
        assert r.operand_scores == results[0].operand_scores
        assert r.operand_threshold == results[0].operand_threshold
        assert r.accused == results[0].accused == ["carol"]


def test_trace_holds_one_batch_of_keys_at_a_time(store, copies, monkeypatch):
    """Each batch is released before the next one is loaded."""
    import gc
    import weakref

    class Batch(list):  # a list that can be weakly referenced
        pass

    original = Store.iter_users
    live = []

    def tracking(self, batch_size=64):
        batches = original(self, batch_size)
        while True:
            gc.collect()
            assert all(ref() is None for ref in live), "a previous batch is alive"
            try:
                batch = Batch(next(batches))
            except StopIteration:
                return
            live.append(weakref.ref(batch))
            yield batch
            del batch

    monkeypatch.setattr(Store, "iter_users", tracking)
    result = trace_document(store, copies["dave"], batch_size=1)
    assert result.accused == ["dave"]
    assert len(live) == len(USERS)
