"""Tracing a leaked PDF (paper §6; DECISIONS.md A15, D5, E3)."""

import json
import random
import statistics
from decimal import Decimal

import pytest

from conftest import (
    SMALL_CONFIG,
    USERS,
    insert_noop,
    resave_stripped,
    reset_values,
    retypeset,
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
        # The leaker's residual is its own watermark up to the C7 write step
        # (1e-6 pt; e_sys / Delta alone gives ~1e-8): the score is 1 to within
        # ~1e-6 (std 5e-7 over 150 runs), not a statistic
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
    # The shared trace raises if the other candidate's trace accuses anyone:
    # probability at most epsilon / 2 = CHECK_FAILURE (A15, F9). The leaker's
    # score is 1, far above both thresholds
    shared = trace_document(s, leak, epsilon=2 * CHECK_FAILURE)
    alone = trace_document(s, leak, doc_id=doc_id, epsilon=CHECK_FAILURE)
    assert shared.doc_id == doc_id and shared.epsilon == 2 * CHECK_FAILURE
    assert shared.threshold == pytest.approx(alone.threshold, rel=1e-12)
    assert shared.threshold > trace_document(s, leak, doc_id=doc_id).threshold


def test_no_accusation_lists_the_candidates_tried(twice):
    s, docs = twice
    doc_id, copies = docs[0]
    _, original, manifest = s.document(doc_id)
    rng = random.Random(3)
    noise = [v + rng.gauss(0, 1) for v in original]
    unrelated = signal.inject(copies["alice"], manifest, noise)
    # Each check fails only if an innocent user is accused: probability at
    # most epsilon = CHECK_FAILURE per trace (A15, F9). The bound does not
    # rely on the noise: the per-trace threshold scales with the residual
    result = trace_document(s, unrelated, epsilon=CHECK_FAILURE)
    assert isinstance(result, NoAccusation)
    assert result.accused == []
    assert result.candidates == sorted(d for d, _ in docs)
    assert sorted(result.results) == result.candidates
    # Naming the document still traces against it alone
    named = trace_document(s, unrelated, doc_id=doc_id, epsilon=CHECK_FAILURE)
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
    # A few operands may be off by one unit: at sigma_w = 0.0825 that happened
    # in 21 of 300 runs (2026-10-12), at the calibrated sigma_w = 0.05 in none
    # of 300 (2026-10-23). They are counted in the operand domain: one such
    # operand moves every later value of its chain (up to 49 here). An
    # operand's watermark w_i - w_prev exceeds 0.5 only if |w_i| or |w_prev|
    # exceeds 0.25, and each slot enters at most two operands, so the count is
    # at most 2X with X ~ Binomial(M, slot_tail(0.25, sigma)). (The 1,224
    # values are two blocks at N = 2048: 200 of them share a slot index across
    # the blocks and are correlated, about 0.25, which changes this bound
    # negligibly, ~1e-10.) sigma is bounded above from alice's own watermark; that bound
    # and the binomial one each fail with probability CHECK_FAILURE / 2 (F9).
    # The limit is about 8-12 of the 1,224 operands.
    m = len(watermark)
    z = two_sided_z(CHECK_FAILURE / 2)
    sigma = statistics.pstdev(watermark) * (1 + z * rel_std_of_std(m, slot_kurtosis()))
    limit = 2 * binomial_bound(m, slot_tail(0.25, sigma), CHECK_FAILURE / 2)
    assert sum(1 for x in operand_res if x) <= limit
    if not any(operand_res):
        with pytest.raises(ValueError, match="no watermark"):
            trace_document(store, rounded, payload.doc_id.hex)
    # A residual concentrated on a few operands (as left by unlucky rounding,
    # or by an edit of three of them, done here so that the case is traced on
    # every run): the per-trace threshold covers it (A15), so an innocent
    # user is accused with probability at most epsilon = CHECK_FAILURE (F9),
    # whether or not alice is
    edited = signal.rewrite_signal(
        rounded,
        lambda v: v.written + 1 if v.index in (10, 500, 900) else None,
    )
    result = trace_document(store, edited, payload.doc_id.hex, epsilon=CHECK_FAILURE)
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
    """Each batch's keys are released before the next batch is loaded: the
    UserKey objects themselves (pybind11 objects support weak references),
    so a copy of the keys kept by the tracer is caught, not only the list."""
    import gc
    import weakref

    original = Store.iter_users
    live = []  # weak references to every key handed out so far

    def tracking(self, batch_size=64):
        batches = original(self, batch_size)
        while True:
            gc.collect()
            assert all(ref() is None for ref in live), "a previous key is alive"
            try:
                batch = next(batches)
            except StopIteration:
                return
            live.extend(weakref.ref(key) for _, key in batch)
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


def test_trace_result_fields(store, payload, copies):
    result = trace_document(store, copies["bob"], epsilon=CHECK_FAILURE)
    assert result.doc_id == payload.doc_id.hex
    assert result.candidates == [payload.doc_id.hex]
    assert result.coordinates == 1224 and result.epsilon == CHECK_FAILURE
    assert sorted(result.scores) == sorted(USERS)
    assert sorted(result.operand_scores) == sorted(USERS)
    assert 0 < result.threshold < 1 and 0 < result.operand_threshold < 1
    assert result.untraceable is False and result.accused == ["bob"]
    # An unattacked copy is derived (E4): no value moves by 1 pt (20 sigma_w);
    # a value lands within the 1e-5 pt "restored" band with probability
    # ~1.6e-4 (|w| <= 1e-5 at sigma_w = 0.05), so more than 12 of the 1,224
    # do with probability below 1e-18 (binomial, F9)
    assert result.derivation == "derived" and result.moved_fraction == 0
    assert result.shifted_fraction > 0.99
    assert result.restored_fraction + result.shifted_fraction == pytest.approx(1)
    assert result.derived_scores is None and result.derived_threshold is None


def test_operand_scores_are_the_rescaled_engine_scores(store, payload, copies):
    """E3: operand scores = engine scores of D^T D r times ||D^T D r||^2 /
    ||D r||^2 (deterministic)."""
    from ldw.trace import _operand_residual

    record, original, manifest = store.document(payload.doc_id.hex)
    leak = copies["carol"]
    residual = [a - b for a, b in zip(signal.extract(leak, manifest), original)]
    d, dtd = _operand_residual(residual, signal.chains(leak))
    scale = sum(x * x for x in dtd) / sum(x * x for x in d)
    keys = [store.user_key(u) for u in sorted(USERS)]
    raw = store.engine.trace_scores(dtd, record, keys, store.master_key)
    result = trace_document(store, leak)
    for user, score in zip(sorted(USERS), raw):
        assert result.operand_scores[user] == pytest.approx(score * scale, rel=1e-12)


def test_a_document_without_chains_uses_all_of_epsilon(tmp_path):
    """E3: no text-line chains, one domain at the full epsilon."""
    from conftest import make_pdf

    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    credential = s.add_user("ann")
    s.add_user("ben")
    flat = make_pdf(
        [b" ".join(b"q 1 0 0 1 %d %d cm Q" % (i, 2 * i) for i in range(300))]
    )
    payload = encrypt_document(s, flat, "flat.pdf")
    copy = decrypt_document(payload, credential)
    record, original, manifest = s.document(payload.doc_id.hex)
    residual = [a - b for a, b in zip(signal.extract(copy, manifest), original)]
    result = trace_document(s, copy, epsilon=1e-6)
    assert result.operand_scores is None and result.operand_threshold is None
    assert result.threshold == s.engine.trace_threshold(residual, record, 2, 1e-6)


def test_accused_users_are_listed_best_first(store, payload, copies):
    """trace_document lists the accused by their margin over the threshold,
    best first (the larger of the two domains' ratios)."""
    _, _, manifest = store.document(payload.doc_id.hex)
    parts = {u: signal.extract(copies[u], manifest) for u in ("alice", "bob", "carol")}
    # Unequal weights make the order deterministic: alice > bob > carol
    weights = {"alice": 0.5, "bob": 0.3, "carol": 0.2}
    mixed = [
        sum(weights[u] * parts[u][i] for u in parts) for i in range(len(parts["alice"]))
    ]
    leak = signal.inject(copies["alice"], manifest, mixed)
    result = trace_document(store, leak, epsilon=CHECK_FAILURE)

    def margin(u):
        return max(
            result.scores[u] / result.threshold,
            result.operand_scores[u] / result.operand_threshold,
        )

    assert result.accused == sorted(result.accused, key=lambda u: -margin(u))
    assert set(result.accused) <= {"alice", "bob", "carol"}
    # Alice (score ~1.34) is above bob (~0.75) and bob above his thresholds
    # (~0.30 absolute, ~0.37 operands) by about 8-9 standard deviations of a
    # score (D = tau / sqrt(2 ln(n / epsilon)) ~ 0.05), so both are accused in
    # this order on every run (F9). Carol (~0.5) is only ~4 std above: not
    # required. Innocent users are accused with probability <= epsilon.
    assert result.accused[:2] == ["alice", "bob"]


def test_accusation_order_takes_the_larger_domain_margin(
    store, payload, copies, monkeypatch
):
    """The order is by the larger of the two ratios score / threshold, not by
    either domain alone nor by their sum: the engine's scores are replaced by
    values for which those four orders all differ (deterministic)."""
    margins = {  # user: (absolute ratio, operand ratio)
        "alice": (3.0, 0.0),
        "bob": (2.5, 2.4),
        "carol": (0.5, 4.0),
        "dave": (0.0, 1.5),
    }
    real = store.engine
    ids = store.user_ids()
    calls = []

    class Stub:
        def __getattr__(self, name):
            return getattr(real, name)

        def trace_threshold(self, residual, record, n, epsilon):
            return 1.0  # absolute threshold 1; operand threshold = the scale

        def trace_scores(self, residual, record, keys, msk):
            # batch_size = 1: per user, the absolute call, then the operand
            # call (whose scores _trace multiplies by the same scale)
            user, domain = ids[len(calls) // 2], len(calls) % 2
            calls.append(user)
            return [margins.get(user, (0.0, 0.0))[domain]] * len(keys)

    monkeypatch.setattr(store, "_engine", Stub())
    result = trace_document(store, copies["alice"], payload.doc_id.hex, batch_size=1)
    assert len(calls) == 2 * len(ids)
    assert result.accused == ["carol", "alice", "bob", "dave"]


def test_rounding_operands_to_one_decimal_is_traced(store, copies):
    """E3, X4: rounding every operand of the integer-coordinate document to
    0.1 (noise of variance 0.1^2 / 12 per operand) keeps the leaker's operand
    score at 0.853 +- 0.010, against an operand threshold of 0.201 +- 0.005
    at epsilon = 1e-7 (measured over 100 runs at sigma_w = 0.05, 2026-10-23;
    ratio at least 3.99): a margin of over 60 std; innocent users are accused
    with probability at most epsilon (F9)."""
    result = trace_document(
        store, round_operands(copies["dave"], 1), epsilon=CHECK_FAILURE
    )
    assert result.accused == ["dave"]


@pytest.mark.parametrize("epsilon", [0.0, 1.0, 1.5, -1e-3, float("nan")])
def test_epsilon_outside_the_unit_interval_is_rejected(store, copies, epsilon):
    """epsilon bounds a probability: 0, 1 and anything outside are refused.
    Each domain and candidate gets a share of it, so 1.5 used to reach the
    engine as 0.75 per domain and accuse innocent users (fixed in c031353)."""
    with pytest.raises(ValueError, match=r"epsilon must be in \(0, 1\).*innocent user"):
        trace_document(store, copies["bob"], epsilon=epsilon)


# Leaks not derived from a watermarked copy (DECISIONS.md E4)


def test_classify_counts_each_value_by_its_residual():
    """Without chains: restored |r| <= 1e-5 pt, moved far |r| > T = 1 pt,
    shifted in between; the boundaries belong to the lower class. The mask of
    the derived-only domain is the absolute rule |r| <= T (exact)."""
    from ldw.trace import (
        MOVED_THRESHOLD,
        RESTORED_TOLERANCE,
        classify,
        derived_residual,
        moved_far,
    )

    assert RESTORED_TOLERANCE == 1e-5 == pytest.approx(10 * signal.WRITE_STEP)
    assert MOVED_THRESHOLD == 1.0
    residual = [0.0, 1e-5, -1e-5, 1.1e-5, 0.05, -0.3, 1.0, -1.0]
    residual += [1.0000001, -2.0, 25.0, 1e6]
    assert classify(residual) == (3 / 12, 5 / 12, 4 / 12)
    assert classify(residual, [None] * 12) == classify(residual)
    assert classify([0.0] * 4) == (1.0, 0.0, 0.0)
    assert classify([3.0, -0.2]) == (0.0, 0.5, 0.5)
    assert derived_residual(residual) == residual[:8] + [0.0] * 4
    assert moved_far([]) == []
    with pytest.raises(ValueError, match="no layout values"):
        classify([])


def test_moved_far_follows_operands_and_propagates_down_chains():
    """A value moves far when its operand residual (D r)_i (r_i at a chain
    start) exceeds T, or an earlier value of its chain did; restored and
    shifted are judged on the absolute residual among the rest (exact)."""
    from ldw.trace import classify, derived_residual, moved_far

    chain = [None, 0, 1, 2, 3]
    # Rounding-like: each operand off by 0.4, the positions drift to 2 pt
    drift = [0.4, 0.8, 1.2, 1.6, 2.0]
    assert moved_far(drift, chain) == [False] * 5
    assert classify(drift, chain) == (0.0, 1.0, 0.0)
    assert derived_residual(drift) == [0.4, 0.8, 0.0, 0.0, 0.0]  # absolute mask
    # A jump in the middle moves the rest of the chain, even a value back at
    # its original position (its own operand moved too)
    jump = [0.01, 0.02, 5.0, 5.01, 0.0]
    assert moved_far(jump, chain) == [False, False, True, True, True]
    assert classify(jump, chain) == (0.0, 0.4, 0.6)
    # A moved chain start moves its whole chain (re-typesetting that keeps the
    # leading: every operand unchanged), and nothing beyond it
    starts = [3.0, 3.0, 3.0, 0.0, 1e-6]
    two = [None, 0, 1, None, 3]
    assert moved_far(starts, two) == [True, True, True, False, False]
    assert classify(starts, two) == (0.4, 0.0, 0.6)


def test_the_verdict_follows_the_fraction_moved_far():
    """Up to 5% moved far: derived; above 90%: not derived; partly derived in
    between (exact, at and next to each cut-off)."""
    from ldw.trace import (
        DERIVED_MAX_MOVED,
        NOT_DERIVED_MIN_MOVED,
        classify,
        derivation,
    )

    assert (DERIVED_MAX_MOVED, NOT_DERIVED_MIN_MOVED) == (0.05, 0.90)
    cases = {
        0.0: "derived",
        0.05: "derived",
        0.0500001: "partly derived",
        0.5: "partly derived",
        0.9: "partly derived",
        0.9000001: "not derived",
        1.0: "not derived",
    }
    for moved, verdict in cases.items():
        assert derivation(moved) == verdict
    # Through classify, with 100 values: 5 and 90 moved are the last counts
    # of their class
    for moved, verdict in {
        5: "derived",
        6: "partly derived",
        90: "partly derived",
        91: "not derived",
    }.items():
        fraction = classify([5.0] * moved + [0.05] * (100 - moved))[2]
        assert derivation(fraction) == verdict


def _residual(store, doc_id, leak):
    _, original, manifest = store.document(doc_id)
    return [a - b for a, b in zip(signal.extract(leak, manifest), original)]


def test_a_fully_reset_leak_is_reported_as_not_derived(store, payload, copies):
    """Every value re-set 2-30 pt away: every chain start moved, so every
    value is moved far; the leak carries no watermark, the verdict says so,
    the masked residual is zero (no derived-only domain), and nobody is
    accused. alice's key never shaped the residual, so she is as innocent as
    the others here: anyone is accused with probability at most epsilon =
    CHECK_FAILURE (A15, F9)."""
    record, original, manifest = store.document(payload.doc_id.hex)
    leak = reset_values(copies["alice"], manifest, original, 1.0, seed=11)
    result = trace_document(store, leak, epsilon=CHECK_FAILURE)
    assert result.derivation == "not derived"
    assert (result.restored_fraction, result.shifted_fraction) == (0, 0)
    assert result.moved_fraction == 1
    assert result.derived_scores is None and result.derived_threshold is None
    assert result.accused == []
    # The extra domain does not run: absolute and operands at epsilon / 2
    residual = _residual(store, payload.doc_id.hex, leak)
    assert result.threshold == store.engine.trace_threshold(
        residual, record, store.user_count(), CHECK_FAILURE / 2
    )


def test_a_retypeset_layout_keeping_the_leading_is_not_derived(store, payload, copies):
    """Re-typesetting that keeps the leading moves every chain start and
    leaves every other operand as in the original: the whole layout is moved
    far (an operand-only rule would call the chains' lines shifted), nothing
    of any watermark is left, and nobody is accused (probability at most
    epsilon = CHECK_FAILURE, A15, F9)."""
    from ldw.trace import _operand_residual

    _, original, manifest = store.document(payload.doc_id.hex)
    leak = retypeset(copies["alice"], manifest, original, seed=4)
    residual = _residual(store, payload.doc_id.hex, leak)
    d, _ = _operand_residual(residual, signal.chains(leak))
    prev = signal.chains(leak)
    # Every operand after a chain start is the original's, up to the write
    # step (1e-6 pt per value, accumulated over at most 50 lines)
    assert all(abs(x) < 1e-4 for x, q in zip(d, prev) if q is not None)
    assert all(abs(x) >= 2 for x in residual)
    result = trace_document(store, leak, epsilon=CHECK_FAILURE)
    assert result.derivation == "not derived" and result.moved_fraction == 1
    assert result.derived_scores is None and result.accused == []


def test_a_partly_reset_leak_is_traced_on_the_derived_values(store, payload, copies):
    """The first six of twelve pages re-set 2-30 pt away, the rest alice's
    copy: exactly half the values moved far, and their residual drowns the
    watermark in the absolute and operand domains, but the derived-only
    domain (the residual masked to |r| <= 1 pt) accuses alice, and nobody
    else.

    Measured over 160 fresh records at the test parameters (2026-10-24, with
    epsilon = 1e-7): alice's derived score / threshold 3.82 +- 0.11 (min
    3.53). Her derived score is 1 up to the write step (the masked residual
    is her watermark), and the threshold z D, 0.262 +- 0.008, would have to
    grow by over 90 of its standard deviations to reach 1. Her absolute and
    operand ratios, 0.026 +- 0.165 and 0.020 +- 0.162 (max 0.45), are those
    of an innocent user (std 1/z): her watermark on the re-set values is
    unrelated to their positions, so her score there is sub-Gaussian like an
    innocent one, plus a deterministic part ||w_kept||^2 / ||r||^2 ~ 1e-5 of
    the threshold; it crosses with probability about epsilon / n per domain.
    Innocent users are accused with probability at most epsilon (F9)."""
    _, original, manifest = store.document(payload.doc_id.hex)
    leak = reset_values(copies["alice"], manifest, original, 0.5, 7, contiguous=True)
    result = trace_document(store, leak, epsilon=CHECK_FAILURE)
    assert result.derivation == "partly derived"
    assert result.moved_fraction == 0.5 and result.restored_fraction == 0
    assert result.shifted_fraction == 0.5
    assert result.accused == ["alice"]
    assert result.derived_scores["alice"] == pytest.approx(1, abs=1e-3)
    assert result.derived_scores["alice"] > result.derived_threshold
    assert result.scores["alice"] < result.threshold
    assert result.operand_scores["alice"] < result.operand_threshold
    assert not result.untraceable


@pytest.mark.parametrize("fraction", [0.01, 0.05])
def test_a_few_reset_values_are_traced_on_the_derived_values(
    store, payload, copies, fraction
):
    """1% or 5% of the values re-set at random 2-30 pt away: the derived-only
    domain runs as soon as one value moved far, whatever the verdict, and
    accuses alice (E4: the gap of the first design). With the chains, every
    later line of a re-set one moves with it, so 23% and 65% of the values
    are moved far here (partly derived).

    Measured over 160 fresh records each (2026-10-24, epsilon = 1e-7):
    derived score / threshold 5.37 +- 0.11 (min 5.11) at 1%, 5.22 +- 0.10
    (min 4.98) at 5%; the score is 1 up to the write step, and the threshold
    (0.186 +- 0.004, 0.192 +- 0.004) would need over 150 standard deviations
    to reach 1. Innocent users are accused with probability at most epsilon
    (F9); alice may also cross in the absolute or operand domain (her
    watermark is there too), which changes nothing here."""
    _, original, manifest = store.document(payload.doc_id.hex)
    leak = reset_values(copies["alice"], manifest, original, fraction, seed=1)
    result = trace_document(store, leak, epsilon=CHECK_FAILURE)
    assert 0 < result.moved_fraction
    assert result.derived_scores is not None
    assert result.derived_scores["alice"] > result.derived_threshold
    assert result.accused == ["alice"]


def test_the_derived_domain_uses_the_per_trace_bound_and_a_third_of_epsilon(
    store, payload, copies
):
    """With three domains each gets epsilon / 3; the derived-only threshold
    and scores are the engine's for the masked residual (deterministic)."""
    from ldw.trace import _operand_residual, derived_residual

    record, original, manifest = store.document(payload.doc_id.hex)
    leak = reset_values(copies["bob"], manifest, original, 0.3, seed=3)
    residual = _residual(store, payload.doc_id.hex, leak)
    masked = derived_residual(residual)
    d, dtd = _operand_residual(residual, signal.chains(leak))
    scale = sum(x * x for x in dtd) / sum(x * x for x in d)
    result = trace_document(store, leak, epsilon=1e-6)
    engine, n, eps = store.engine, store.user_count(), 1e-6 / 3
    assert result.derived_scores is not None
    assert result.threshold == engine.trace_threshold(residual, record, n, eps)
    assert result.operand_threshold == pytest.approx(
        engine.trace_threshold(dtd, record, n, eps) * scale, rel=1e-12
    )
    assert result.derived_threshold == engine.trace_threshold(masked, record, n, eps)
    keys = [store.user_key(u) for u in sorted(USERS)]
    raw = engine.trace_scores(masked, record, keys, store.master_key)
    assert [result.derived_scores[u] for u in sorted(USERS)] == raw


def test_a_partly_derived_document_without_chains_splits_epsilon_in_halves(tmp_path):
    """No text-line chains: the absolute and derived-only domains get epsilon
    / 2 each (deterministic)."""
    from conftest import make_pdf
    from ldw.trace import derived_residual

    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    credential = s.add_user("ann")
    s.add_user("ben")
    flat = make_pdf(
        [b" ".join(b"q 1 0 0 1 %d %d cm Q" % (i, 2 * i) for i in range(300))]
    )
    payload = encrypt_document(s, flat, "flat.pdf")
    copy = decrypt_document(payload, credential)
    record, original, manifest = s.document(payload.doc_id.hex)
    leak = reset_values(copy, manifest, original, 0.4, seed=5)
    residual = _residual(s, payload.doc_id.hex, leak)
    result = trace_document(s, leak, epsilon=1e-6)
    assert result.derivation == "partly derived" and result.operand_scores is None
    assert result.moved_fraction == 0.4
    assert result.threshold == s.engine.trace_threshold(residual, record, 2, 5e-7)
    assert result.derived_threshold == s.engine.trace_threshold(
        derived_residual(residual), record, 2, 5e-7
    )


def test_a_copy_rounded_back_to_its_grid_reports_restored_values(
    store, payload, copies
):
    """The test document's coordinates are integers: rounding a copy's
    operands to whole units restores every value exactly (the sums of
    integers are exact), and three operands moved by half a unit afterwards
    shift the rest of their chains. The leak is still "derived": no operand
    moved by more than 1 pt, and most values are reported restored."""
    _, original, manifest = store.document(payload.doc_id.hex)
    rounded = round_operands(copies["alice"])
    edited = signal.rewrite_signal(
        rounded,
        lambda v: v.written + Decimal("0.5") if v.index in (10, 500, 900) else None,
    )
    residual = _residual(store, payload.doc_id.hex, edited)
    result = trace_document(store, edited, payload.doc_id.hex, epsilon=CHECK_FAILURE)
    restored = sum(1 for x in residual if abs(x) <= 1e-5) / len(residual)
    assert result.restored_fraction == restored > 0.85
    assert result.moved_fraction == 0 and result.derivation == "derived"
    assert result.derived_scores is None
    # The rounding itself can leave an operand off by one unit (never seen at
    # sigma_w = 0.05; bounded in test_rounding_to_the_original_grid_...), so
    # the restored count is not asserted exactly; an innocent user is accused
    # with probability at most epsilon (F9)
    assert set(result.accused) <= {"alice"}


def test_operands_rounded_to_whole_units_are_still_derived(tmp_path):
    """Non-integer originals (lines 12.4 pt apart): rounding a copy's
    operands to whole units shifts every line step by about 0.4 pt, which
    accumulates to many points down each chain, but no operand moves by more
    than 1 pt, so nothing is moved far, the copy is "derived" and the
    derived-only domain does not run (E4).

    An operand -12.4 + d (d its watermark difference) is written as -12
    unless d < -0.1 (then -13, residual -0.6) or d > 0.6 (-11, residual 1.6,
    moved): that needs |w| > 0.3 = 6 sigma_w in one of its two lines, and a
    tx operand 0 + d moves only if |d| > 1.5. With slot_tail(0.3, 0.05) ~
    1.1e-6 per slot, some operand of the 400 moves with probability ~9e-4,
    too much for F9, so the check allows the bound below instead of zero.
    Most y residuals exceed 1 pt, which an absolute rule would have called
    moved."""
    from conftest import make_pdf
    from stat_bounds import binomial_bound

    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    credential = s.add_user("ann")
    s.add_user("ben")
    pages = []
    for p in range(4):
        ops = [b"BT /F1 10 Tf 72.3 740.6 Td"]
        ops += [b"(line %d) Tj 0 -12.4 Td" % i for i in range(48)]
        ops.append(b"(last) Tj ET")
        pages.append(b"\n".join(ops))
    doc = make_pdf(pages)
    payload = encrypt_document(s, doc, "real.pdf")
    copy = decrypt_document(payload, credential)
    leak = round_operands(copy)
    residual = _residual(s, payload.doc_id.hex, leak)
    result = trace_document(s, leak, epsilon=CHECK_FAILURE)
    m = len(residual)
    # Each slot enters at most two operands; a moved operand moves at most the
    # 49 later values of its chain (binomial bound, F9)
    limit = 49 * 2 * binomial_bound(m, slot_tail(0.3, 0.05), CHECK_FAILURE)
    assert result.moved_fraction * m <= limit
    # The y residuals (half the values) pass 1 pt from about the fourth line
    # of a page on (+0.4 per line with probability ~0.92, -0.6 otherwise:
    # 185 of 196 measured); the x residuals stay at the start's -0.3
    assert sum(1 for x in residual if abs(x) > 1) > m / 3
    if result.moved_fraction == 0:
        assert result.derivation == "derived" and result.derived_scores is None


def test_candidate_traces_report_the_derivation(twice):
    """Candidate traces (D5) at epsilon / k: a partly re-set leak is traced
    to its document and user through the derived-only domain, with the
    thresholds at epsilon / 2 / 3; a fully re-set one gives NoAccusation whose
    per-candidate results carry the verdict."""
    from ldw.trace import derived_residual

    s, docs = twice
    doc_id, copies = docs[0]
    record, original, manifest = s.document(doc_id)
    leak = reset_values(copies["alice"], manifest, original, 0.5, 7, contiguous=True)
    # The other candidate's trace accuses nobody, and nobody innocent is
    # accused in this one, with probability at most epsilon (A15, F9); alice's
    # derived-only margin is about 3.8 (test above, n = 4 there, 2 here)
    result = trace_document(s, leak, epsilon=CHECK_FAILURE)
    assert result.doc_id == doc_id and result.accused == ["alice"]
    assert result.derivation == "partly derived"
    residual = _residual(s, doc_id, leak)
    assert result.derived_threshold == s.engine.trace_threshold(
        derived_residual(residual), record, 2, CHECK_FAILURE / 2 / 3
    )

    gone = reset_values(copies["alice"], manifest, original, 1.0, seed=11)
    none = trace_document(s, gone, epsilon=CHECK_FAILURE)  # P[accusation] <= eps
    assert isinstance(none, NoAccusation)
    for r in none.results.values():
        assert r.derivation == "not derived" and r.moved_fraction == 1
        assert r.derived_scores is None and r.derived_threshold is None


def test_accusation_order_includes_the_derived_domain(
    store, payload, copies, monkeypatch
):
    """With three domains, the order is by the largest of the three ratios
    score / threshold; untraceable needs every threshold that ran >= 1
    (deterministic, stubbed engine)."""
    _, original, manifest = store.document(payload.doc_id.hex)
    leak = reset_values(copies["alice"], manifest, original, 0.5, 7, contiguous=True)
    margins = {  # user: (absolute, operand, derived) ratios
        "alice": (2.0, 0.0, 0.0),
        "bob": (0.0, 0.0, 3.0),
        "carol": (0.0, 2.5, 0.5),
        "dave": (0.5, 0.5, 0.5),
    }
    real = store.engine
    ids = store.user_ids()
    calls = []

    class Stub:
        def __getattr__(self, name):
            return getattr(real, name)

        def trace_threshold(self, residual, record, n, epsilon):
            return 1.0  # every threshold 1 (operands: the scale)

        def trace_scores(self, residual, record, keys, msk):
            user, domain = ids[len(calls) // 3], len(calls) % 3
            calls.append(user)
            return [margins[user][domain]] * len(keys)

    monkeypatch.setattr(store, "_engine", Stub())
    result = trace_document(store, leak, payload.doc_id.hex, batch_size=1)
    assert len(calls) == 3 * len(ids)
    assert result.derivation == "partly derived"
    assert result.accused == ["bob", "carol", "alice"]
    assert result.derived_threshold == 1.0
    assert result.untraceable  # every threshold that ran is 1
