"""Tracing a leaked PDF (paper §6; DECISIONS.md A15, D5, E3)."""

import json
import random
import statistics

import pytest

from conftest import (
    SMALL_CONFIG,
    USERS,
    insert_noop,
    resave_stripped,
    round_operands,
    text_document,
)
from stat_bounds import (
    CHECK_FAILURE,
    binomial_bound,
    rel_std_of_std,
    slot_kurtosis,
    slot_tail,
    two_sided_z,
)

from ldw import (
    NoAccusation,
    Payload,
    Store,
    decrypt_document,
    encrypt_document,
    signal,
    trace_document,
)


# Every check that "only the leaker is accused" passes epsilon = CHECK_FAILURE:
# with the per-trace threshold (A15) an innocent user is accused with
# probability at most epsilon, so that is the check's false-failure
# probability (F9). The leaker scores 1, far above the threshold.


def test_trace_single_leaker(store, copies):
    for user, pdf in copies.items():
        result = trace_document(store, pdf, epsilon=CHECK_FAILURE)
        assert result.accused == [user]
        assert not result.untraceable
        # The leaker's residual is its own watermark up to e_sys/Delta: the
        # score is 1 to within ~1e-6 (std 5e-7 over 150 runs), not a statistic
        assert result.scores[user] == pytest.approx(1, abs=1e-3)


def test_trace_averaging_coalition(store, payload, copies):
    _, _, manifest = store.document(payload.doc_id.hex)
    a = signal.extract(copies["alice"], manifest)
    b = signal.extract(copies["bob"], manifest)
    forged = signal.inject(
        copies["alice"], manifest, [(x + y) / 2 for x, y in zip(a, b)]
    )
    # No coalition size is passed: the per-trace threshold follows the leak
    # (A15). An innocent user is accused with probability at most epsilon (F9)
    result = trace_document(store, forged, epsilon=CHECK_FAILURE)
    assert sorted(result.accused) == ["alice", "bob"]


def test_every_copy_has_the_documents_fingerprint(store, payload, document, copies):
    stored = store.fingerprints()[payload.doc_id.hex]
    assert stored == signal.fingerprint(document)
    for pdf in copies.values():
        assert signal.fingerprint(pdf) == stored


def test_trace_after_stripping_metadata_and_resaving(store, payload, copies):
    result = trace_document(
        store, resave_stripped(copies["carol"]), epsilon=CHECK_FAILURE
    )
    assert result.doc_id == payload.doc_id.hex
    assert result.candidates == [payload.doc_id.hex]
    assert result.accused == ["carol"]


def test_trace_after_an_inserted_noop(store, payload, copies):
    edited = insert_noop(copies["dave"])
    assert signal.fingerprint(edited) == signal.fingerprint(copies["dave"])
    result = trace_document(store, edited, epsilon=CHECK_FAILURE)
    assert result.doc_id == payload.doc_id.hex
    assert result.accused == ["dave"]


def test_a_file_with_no_matching_structure_is_rejected(store):
    with pytest.raises(ValueError, match="no stored document matches"):
        trace_document(store, text_document(pages=1, lines=4))


@pytest.fixture(scope="module")
def twice(tmp_path_factory, document):
    """A store holding the same PDF encrypted twice, and alice's and bob's
    copies of each."""
    s = Store.create(tmp_path_factory.mktemp("twice") / "s", SMALL_CONFIG)
    for user in ("alice", "bob"):
        s.add_user(user)
    credentials = s.credentials()
    docs = []
    for _ in range(2):
        payload = encrypt_document(s, document, "same.pdf")
        blob = payload.to_bytes()
        copies = {
            u: decrypt_document(Payload.from_bytes(blob), c)
            for u, c in credentials.items()
        }
        docs.append((payload.doc_id.hex, copies))
    return s, docs


def test_the_same_pdf_twice_is_traced_through_candidates(twice):
    s, docs = twice
    ids = sorted(d for d, _ in docs)
    assert len(set(s.fingerprints().values())) == 1
    for doc_id, copies in docs:
        for user, pdf in copies.items():
            result = trace_document(s, pdf, epsilon=CHECK_FAILURE)
            assert result.doc_id == doc_id
            assert result.candidates == ids
            assert result.accused == [user]


def test_candidate_traces_share_epsilon(twice):
    """Two candidate traces at epsilon / 2 each keep the overall bound."""
    s, docs = twice
    doc_id, copies = docs[0]
    leak = copies["alice"]
    shared = trace_document(s, leak, epsilon=1e-6)
    alone = trace_document(s, leak, doc_id=doc_id, epsilon=5e-7)
    assert shared.doc_id == doc_id and shared.epsilon == 1e-6
    assert shared.threshold == pytest.approx(alone.threshold, rel=1e-12)
    assert shared.threshold > trace_document(s, leak, doc_id=doc_id).threshold


def test_no_accusation_lists_the_candidates_tried(twice):
    s, docs = twice
    doc_id, copies = docs[0]
    _, original, manifest = s.document(doc_id)
    rng = random.Random(3)
    noise = [v + rng.gauss(0, 1) for v in original]
    unrelated = signal.inject(copies["alice"], manifest, noise)
    result = trace_document(s, unrelated)
    assert isinstance(result, NoAccusation)
    assert result.accused == []
    assert result.candidates == sorted(d for d, _ in docs)
    assert sorted(result.results) == result.candidates
    # Naming the document still traces against it alone
    named = trace_document(s, unrelated, doc_id=doc_id)
    assert named.candidates == [doc_id] and named.accused == []


def test_stored_documents_need_a_current_fingerprint(tmp_path, document):
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    s.add_user("alice")
    payload = encrypt_document(s, document, "doc.pdf")
    copy = decrypt_document(payload, s.credentials()["alice"])
    meta_path = s.path / "documents" / payload.doc_id.hex / "meta.json"
    meta = json.loads(meta_path.read_text())
    assert meta["fingerprint"] == {
        "format": signal.FINGERPRINT_FORMAT,
        "shape": signal.fingerprint(document),
    }
    for broken in (None, {**meta["fingerprint"], "format": 0}):
        changed = {k: v for k, v in meta.items() if k != "fingerprint"}
        if broken is not None:
            changed["fingerprint"] = broken
        meta_path.write_text(json.dumps(changed))
        with pytest.raises(ValueError, match="re-encrypt"):
            trace_document(s, copy)


def test_rounding_to_the_original_grid_erases_the_watermark(store, payload, copies):
    """The test document's coordinates are integers: rounding a copy back to
    whole units restores the original layout (C9, the open problem), except
    the few operands whose watermark exceeds half a unit."""
    from ldw.trace import _operand_residual

    _, original, manifest = store.document(payload.doc_id.hex)
    prev = signal.chains(copies["alice"])
    watermark = [
        a - b for a, b in zip(signal.extract(copies["alice"], manifest), original)
    ]
    rounded = round_operands(copies["alice"])
    residual = [a - b for a, b in zip(signal.extract(rounded, manifest), original)]
    # The PDF's operands are the chain differences D w (C8), and each original
    # operand is an integer, so rounding leaves exactly round(D w) in each
    # (deterministic: a tie at .5 has probability 0)
    operand_wm, _ = _operand_residual(watermark, prev)
    operand_res, _ = _operand_residual(residual, prev)
    assert operand_res == [float(round(x)) for x in operand_wm]
    if not any(operand_res):
        with pytest.raises(ValueError, match="no watermark"):
            trace_document(store, rounded, payload.doc_id.hex)
        return
    # Otherwise a few operands are off by one unit (21 of 300 runs, 2026-10-12:
    # 20 with one, 1 with two). They are counted in the operand domain: one
    # such operand moves every later value of its chain (up to 49 here). An
    # operand's watermark w_i - w_prev exceeds 0.5 only if |w_i| or |w_prev|
    # exceeds 0.25, and each slot enters at most two operands, so the count is
    # at most 2X with X ~ Binomial(M, slot_tail(0.25, sigma)) (independent
    # slots). sigma is bounded above from alice's own watermark; that bound
    # and the binomial one each fail with probability CHECK_FAILURE / 2 (F9).
    # The limit is about 74 of the 1,224 operands (6%).
    m = len(watermark)
    z = two_sided_z(CHECK_FAILURE / 2)
    sigma = statistics.pstdev(watermark) * (1 + z * rel_std_of_std(m, slot_kurtosis()))
    limit = 2 * binomial_bound(m, slot_tail(0.25, sigma), CHECK_FAILURE / 2)
    assert sum(1 for x in operand_res if x) <= limit
    # The residual is concentrated on a few values. The per-trace threshold
    # covers that (A15): an innocent user is accused with probability at most
    # epsilon = CHECK_FAILURE (F9), whether or not alice is
    result = trace_document(store, rounded, payload.doc_id.hex, epsilon=CHECK_FAILURE)
    assert set(result.accused) <= {"alice"}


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


def test_operand_threshold_is_the_per_trace_bound_of_the_rescaled_scores(
    store, payload, copies
):
    """The operand-domain scores are the engine's scores of D^T D r times
    ||D^T D r||^2 / ||D r||^2; their threshold is the engine's per-trace
    threshold of D^T D r times the same factor (E3, A15). Deterministic."""
    from ldw.trace import _operand_residual

    record, original, manifest = store.document(payload.doc_id.hex)
    leak = copies["bob"]
    residual = [a - b for a, b in zip(signal.extract(leak, manifest), original)]
    d, dtd = _operand_residual(residual, signal.chains(leak))
    scale = sum(x * x for x in dtd) / sum(x * x for x in d)
    result = trace_document(store, leak, epsilon=1e-6)
    n, eps = store.user_count(), 1e-6 / 2
    engine = store.engine
    assert result.threshold == engine.trace_threshold(residual, record, n, eps)
    assert result.operand_threshold == pytest.approx(
        engine.trace_threshold(dtd, record, n, eps) * scale, rel=1e-12
    )


def test_trace_is_independent_of_the_batch_size(store, copies):
    leak = copies["carol"]
    results = [
        trace_document(store, leak, batch_size=b, epsilon=CHECK_FAILURE)
        for b in (1, 2, len(USERS))
    ]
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
    result = trace_document(store, copies["dave"], batch_size=1, epsilon=CHECK_FAILURE)
    assert result.accused == ["dave"]
    assert len(live) == len(USERS)


def test_an_unwatermarked_layout_fails_against_every_candidate(twice, document):
    """The original PDF itself matches both candidates' structure and equals
    both originals: every candidate trace finds no watermark, and so does the
    whole trace."""
    s, _ = twice
    with pytest.raises(ValueError, match="carries no watermark"):
        trace_document(s, document)


def test_accusations_against_several_documents_need_a_document_id(twice):
    """A leak carrying alice's watermark of the first encryption and bob's of
    the second accuses in both candidate traces: the tracer cannot choose and
    asks for the document id, which then traces each alone."""
    s, docs = twice
    (first, copies1), (second, copies2) = docs
    _, original, manifest = s.document(first)
    alice = signal.extract(copies1["alice"], manifest)
    bob = signal.extract(copies2["bob"], manifest)
    both = [a + b - o for a, b, o in zip(alice, bob, original)]
    leak = signal.inject(copies1["alice"], manifest, both)
    with pytest.raises(ValueError, match="against 2 stored documents"):
        trace_document(s, leak)
    assert trace_document(s, leak, doc_id=first, epsilon=CHECK_FAILURE).accused == [
        "alice"
    ]
    assert trace_document(s, leak, doc_id=second, epsilon=CHECK_FAILURE).accused == [
        "bob"
    ]


def test_a_store_without_users_cannot_trace(tmp_path, document):
    s = Store.create(tmp_path / "empty", SMALL_CONFIG)
    with pytest.raises(ValueError, match="no users"):
        trace_document(s, document)
