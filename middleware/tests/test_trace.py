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
    leaker_score_band,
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
        # The leaker's residual is its own watermark up to the written
        # rounding (C7: a step of at most 0.001 pt; e_sys / Delta alone gives
        # ~1e-8): the score is 1 within leaker_score_band (1.4e-3 at M = 1,224;
        # false failure below 1e-7)
        band = leaker_score_band(len(signal.read(pdf).positions), signal.MAX_WRITE_STEP)
        assert result.scores[user] == pytest.approx(1, abs=band)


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


# Partial leaks traced by alignment (DECISIONS.md D18)


def test_score_refactor_changes_nothing(store, payload, copies):
    """_trace builds the residual and _score scores it: identical to the
    engine's own scores and thresholds, and a full copy (two users') traced through the
    aligned path with every slot aligned to itself gives the same result
    (deterministic: the same keys, record and residual)."""
    from ldw.trace import _operand_residual, _trace, _trace_aligned

    doc_id = payload.doc_id.hex
    record, original, manifest = store.document(doc_id)
    for user in ("alice", "dave"):
        layout = signal.read(copies[user])
        result = _trace(store, layout, doc_id, len(USERS), 1e-6, 64)
        residual = [a - b for a, b in zip(layout.signal(manifest), original)]
        keys = [store.user_key(u) for u in sorted(USERS)]
        raw = store.engine.trace_scores(residual, record, keys, store.master_key)
        assert [result.scores[u] for u in sorted(USERS)] == raw
        eps = 1e-6 / 2
        assert result.threshold == store.engine.trace_threshold(
            residual, record, len(USERS), eps
        )
        d, dtd = _operand_residual(residual, layout.chains)
        scale = sum(x * x for x in dtd) / sum(x * x for x in d)
        assert result.operand_threshold == pytest.approx(
            store.engine.trace_threshold(dtd, record, len(USERS), eps) * scale,
            rel=1e-15,
        )
        pairs = [(i, i) for i in range(len(original))]
        aligned = _trace_aligned(store, layout, doc_id, pairs, len(USERS), 1e-6, 64)
        assert aligned.scores == result.scores
        assert aligned.operand_scores == result.operand_scores
        assert aligned.threshold == result.threshold
        assert aligned.operand_threshold == result.operand_threshold
        assert aligned.accused == result.accused == [user]
        assert result.aligned is None and aligned.aligned == len(original)


def test_a_copy_with_its_last_page_removed_accuses_the_leaker(store, payload, copies):
    from conftest import drop_pages

    for user, pdf in copies.items():
        leak = drop_pages(pdf, [11])
        result = trace_document(store, leak, epsilon=CHECK_FAILURE)
        assert result.doc_id == payload.doc_id.hex
        assert result.candidates == [payload.doc_id.hex]
        assert result.accused == [user]
        assert result.aligned == 1224 - 102 and result.coordinates == 1224


def test_a_copy_with_its_last_lines_removed_accuses_the_leaker(store, payload, copies):
    from conftest import drop_last_lines

    leak = drop_last_lines(copies["bob"], 4, 20)
    assert signal.count(leak) == 1224 - 40
    result = trace_document(store, leak, epsilon=CHECK_FAILURE)
    assert result.accused == ["bob"] and result.aligned == 1224 - 40


def test_a_copy_with_random_pages_inserted_accuses_the_leaker(store, payload, copies):
    """Three times the document's values in random pages, between its pages
    and at the end: every stored value still aligns."""
    from conftest import insert_pages, random_pages

    junk = random_pages(150, seed=3)
    where = {p: list(range(12 * p, 12 * p + 12)) for p in range(13)}
    where[12] = list(range(144, 150))
    leak = insert_pages(copies["carol"], junk, where)
    assert signal.count(leak) >= 4 * 1224
    result = trace_document(store, leak, epsilon=CHECK_FAILURE)
    assert result.accused == ["carol"] and result.aligned == 1224


@pytest.fixture(scope="module")
def aligned_store(tmp_path_factory):
    """20 users and two documents of related structure: A (6 pages of 50
    lines) and B (4 pages of 30 lines, the same positions as A's first 29
    lines and its last), each with every user's copy."""
    s = Store.create(tmp_path_factory.mktemp("aligned") / "s", SMALL_CONFIG)
    users = [f"u{i:02d}" for i in range(20)]
    for u in users:
        s.add_user(u)
    credentials = s.credentials()
    docs = {}
    for name, pdf in (
        ("A", text_document(pages=6)),
        ("B", text_document(pages=4, lines=30)),
    ):
        payload = encrypt_document(s, pdf, f"{name}.pdf")
        blob = payload.to_bytes()
        docs[name] = (
            payload.doc_id.hex,
            {
                u: decrypt_document(Payload.from_bytes(blob), c)
                for u, c in credentials.items()
            },
        )
    return s, users, docs


@pytest.mark.slow  # the 20-user store takes about 4 s
def test_aligned_candidates_are_fixed_before_any_score(aligned_store, monkeypatch):
    """The candidates (and so k) come from the leak and the store's tracing
    data alone: every alignment read happens before the first engine score.
    A leak of A with its last page removed also aligns with B; A, from which
    it mostly comes, is traced first and accuses its leaker."""
    from conftest import drop_pages

    from ldw import align

    s, users, docs = aligned_store
    events = []
    real_candidates = align.candidates

    def candidates(*args, **kwargs):
        out = real_candidates(*args, **kwargs)
        events.append(("candidates", [c.doc_id for c in out[0]]))
        return out

    class Engine:
        def __init__(self, engine):
            self._engine = engine

        def __getattr__(self, name):
            return getattr(self._engine, name)

        def trace_scores(self, *args):
            events.append(("scores", None))
            return self._engine.trace_scores(*args)

    real_original = s.original

    def original(doc_id):
        events.append(("original", doc_id))
        return real_original(doc_id)

    monkeypatch.setattr(align, "candidates", candidates)
    monkeypatch.setattr(s, "_engine", Engine(s.engine))
    monkeypatch.setattr(s, "original", original)
    a, b = docs["A"][0], docs["B"][0]
    leak = drop_pages(docs["A"][1]["u03"], [5])
    result = trace_document(s, leak, epsilon=CHECK_FAILURE)
    first = next(i for i, e in enumerate(events) if e[0] == "scores")
    assert events[first - 1] == ("candidates", [a, b])
    assert all(e[0] != "original" for e in events[first:])
    assert result.doc_id == a and result.candidates == [a, b]
    assert result.accused == ["u03"]


@pytest.mark.slow  # the 20-user store takes about 4 s
def test_aligned_traces_accuse_no_innocent(aligned_store):
    """20 users; partial leaks of A and B. An innocent's score over the
    per-trace deviation D is sub-Gaussian with parameter 1 (A15), so the
    largest |S / D| of 19 innocents in two domains exceeds
    sqrt(2 ln(2 * 38 / 1e-7)) with probability at most 1e-7 (F9)."""
    import math

    from conftest import drop_last_lines, drop_pages

    s, users, docs = aligned_store
    bound = math.sqrt(2 * math.log(2 * 38 / CHECK_FAILURE))
    leaks = [
        ("A", "u07", drop_pages(docs["A"][1]["u07"], [5])),
        ("B", "u11", drop_last_lines(docs["B"][1]["u11"], 2, 10)),
    ]
    for name, leaker, leak in leaks:
        result = trace_document(s, leak, epsilon=CHECK_FAILURE)
        assert result.doc_id == docs[name][0] and result.accused == [leaker]
        # threshold = D sqrt(2 ln(n / eps')) with eps' = eps / k / 2
        eps = CHECK_FAILURE / len(result.candidates) / 2
        z = math.sqrt(2 * math.log(len(users) / eps))
        for scores, threshold in (
            (result.scores, result.threshold),
            (result.operand_scores, result.operand_threshold),
        ):
            worst = max(abs(x) for u, x in scores.items() if u != leaker)
            assert worst / threshold * z <= bound


def test_old_document_without_shapes_is_named_in_the_error(tmp_path):
    """A document stored before D18 (no shape.json) cannot be aligned with: a
    partial copy of it is not traced, and the error names it."""
    from conftest import drop_pages

    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    credential = s.add_user("ann")
    s.add_user("ben")
    payload = encrypt_document(s, text_document(pages=3), "old.pdf")
    doc_id = payload.doc_id.hex
    (s.path / "documents" / doc_id / "shape.json").unlink()
    leak = drop_pages(decrypt_document(payload, credential), [2])
    with pytest.raises(ValueError, match="no stored document matches") as e:
        trace_document(s, leak)
    assert doc_id in str(e.value) and "re-encrypt" in str(e.value)
