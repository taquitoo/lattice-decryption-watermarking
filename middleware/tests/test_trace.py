"""Tracing a leaked PDF (paper §6; DECISIONS.md A15, D5, E3)."""

import json
import io
import math
import random
import statistics

import pikepdf
import pytest

from conftest import (
    SMALL_CONFIG,
    USERS,
    append_pages,
    delete_page,
    drop_pages,
    glyph_document,
    insert_noop,
    make_pdf,
    redistill,
    resave_stripped,
    retypeset,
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
    Identification,
    NoAccusation,
    Payload,
    Store,
    decrypt_document,
    encrypt_document,
    signal,
    identify,
    trace_document,
)
from ldw import align
from ldw import trace as trace_module
from ldw.trace import (
    TraceResult,
    _trace_aligned,
    tracing_floor,
    rank_candidates,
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
    """Two same-count candidates share (1 - beta) epsilon, beta = 0.1 kept
    for the alignment round (D18): each is traced at 0.9 epsilon / 2."""
    s, docs = twice
    doc_id, copies = docs[0]
    leak = copies["alice"]
    # The shared trace fails if the other candidate's trace accuses anyone:
    # probability at most 0.9 CHECK_FAILURE (A15, F9). The leaker's score is
    # 1, far above both thresholds
    shared = trace_document(s, leak, epsilon=2 * CHECK_FAILURE)
    alone = trace_document(s, leak, doc_id=doc_id, epsilon=0.9 * CHECK_FAILURE)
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


def test_documents_without_a_current_fingerprint_are_traced_as_candidates(
    tmp_path, document
):
    """A document stored without a structural fingerprint (D5), or with one
    of another format, is no error (D16): it is still a candidate, and the
    accusing trace is labelled "values", with or without the opt-in layout
    method, and without a layout fingerprint either."""
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    s.add_user("alice")
    payload = encrypt_document(s, document, "doc.pdf")
    copy = decrypt_document(payload, s.credentials()["alice"])
    d = s.path / "documents" / payload.doc_id.hex
    meta = json.loads((d / "meta.json").read_text())
    assert meta["fingerprint"] == {
        "format": signal.FINGERPRINT_FORMAT,
        "shape": signal.fingerprint(document),
    }
    for broken in (None, {**meta["fingerprint"], "format": 0}):
        changed = {k: v for k, v in meta.items() if k != "fingerprint"}
        if broken is not None:
            changed["fingerprint"] = broken
        (d / "meta.json").write_text(json.dumps(changed))
        # One candidate: traced at all of epsilon; an innocent user would be
        # accused with probability at most CHECK_FAILURE per call (F9)
        result = trace_document(s, copy, epsilon=CHECK_FAILURE)
        assert result.accused == ["alice"]
        assert result.identification.stage == "values"
        assert result.identification.scores == {}
        result = trace_document(s, copy, epsilon=CHECK_FAILURE, method="layout")
        assert result.accused == ["alice"]
        assert result.identification.stage == "values"
    for method in ("layout", "render"):
        (d / f"{method}.json").unlink()
    result = trace_document(s, copy, epsilon=CHECK_FAILURE, method="layout")
    assert result.accused == ["alice"]
    assert result.identification.stage == "values"
    assert result.identification.scores == {}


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
    threshold of D^T D r times the same factor (E3, A15), each domain at
    half the same-count round's share, (1 - beta) epsilon with beta = 0.1
    kept for alignment (D18). Deterministic."""
    from ldw.trace import _operand_residual

    record, original, manifest = store.document(payload.doc_id.hex)
    leak = copies["bob"]
    residual = [a - b for a, b in zip(signal.extract(leak, manifest), original)]
    d, dtd = _operand_residual(residual, signal.chains(leak))
    scale = sum(x * x for x in dtd) / sum(x * x for x in d)
    result = trace_document(store, leak, epsilon=1e-6)
    n, eps = store.user_count(), (1 - 0.1) * 1e-6 / 2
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


def test_accusations_against_several_documents_stop_at_the_first(twice):
    """A leak carrying alice's watermark of the first encryption and bob's of
    the second would accuse in both candidate traces: the first in the
    order (equal differences, so the lower id) is returned and the other is
    not traced (D16: an accusation through either is valid at epsilon / 2;
    stopping only lowers the union bound's sum); the document id traces each
    alone."""
    s, docs = twice
    (first, copies1), (second, copies2) = docs
    _, original, manifest = s.document(first)
    alice = signal.extract(copies1["alice"], manifest)
    bob = signal.extract(copies2["bob"], manifest)
    both = [a + b - o for a, b, o in zip(alice, bob, original)]
    leak = signal.inject(copies1["alice"], manifest, both)
    # The leakers score about 1, far above the thresholds; an innocent user
    # is accused with probability at most epsilon = CHECK_FAILURE (F9)
    result = trace_document(s, leak, epsilon=CHECK_FAILURE)
    expected = {first: ["alice"], second: ["bob"]}
    assert result.identification.traced == [min(first, second)]
    assert result.accused == expected[min(first, second)]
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


def test_a_document_without_chains_uses_one_domain_at_the_full_share(tmp_path):
    """E3: no text-line chains, one domain at the whole of the trace's
    share: (1 - beta) epsilon, beta = 0.1 kept for alignment (D18)."""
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
    assert result.threshold == s.engine.trace_threshold(
        residual, record, 2, (1 - 0.1) * 1e-6
    )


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


def test_a_glyph_positioned_copy_is_identified_by_its_count(store, glyph_payload):
    """C14 with D16: a copy of the glyph document has its document's walk
    count (1,096 Signal values + 928 baseline zeros = 2,024 positions), so it
    is a same-count candidate and traced as an intact copy, labelled
    "structure", not rescued by alignment (D18), which would hide a count
    that leaves the baseline zeros out (the merge's first bug, 2026-12-09)."""
    _, payload, copies = glyph_payload
    doc_id = payload.doc_id.hex
    _, _, manifest = store.document(doc_id)
    assert signal.walk_count(manifest) == 1096 + 928
    assert store.walk_counts()[doc_id] == 1096 + 928
    result = trace_document(store, copies["carol"], epsilon=CHECK_FAILURE)
    assert len(signal.read(copies["carol"]).positions) == 1096 + 928
    assert result.doc_id == doc_id and result.aligned is None
    assert result.identification.stage == "structure"
    assert result.accused == ["carol"]


def test_the_leaker_of_a_glyph_positioned_copy_is_accused(store, glyph_payload):
    """C14: a pdfium-style document is traced on its M = 1,096 Signal values,
    its 928 baseline zeros skipped in both domains (chains through their
    ancestors): each leaker is accused and nobody else (epsilon =
    CHECK_FAILURE), and scores 1 up to the written rounding in both."""
    _, payload, copies = glyph_payload
    _, original, manifest = store.document(payload.doc_id.hex)
    band = leaker_score_band(len(original), signal.MAX_WRITE_STEP)
    for user, pdf in copies.items():
        result = trace_document(store, pdf, epsilon=CHECK_FAILURE)
        assert result.doc_id == payload.doc_id.hex
        assert result.accused == [user]
        assert result.coordinates == len(original) == 1096
        assert result.operand_scores is not None
        assert result.scores[user] == pytest.approx(1, abs=band)
        assert result.operand_scores[user] == pytest.approx(1, abs=band)


# Identification (D16, D17): which stored document a leak is


@pytest.fixture(scope="module")
def several(tmp_path_factory):
    """A store with three documents: "a.pdf" (3 pages of 40 lines), "b.pdf"
    (its template with 30 lines, another Signal count) and "c.pdf" (no text,
    123 cm translations: the same count as a.pdf, another layout), and
    alice's and bob's copies of a.pdf."""
    s = Store.create(tmp_path_factory.mktemp("several") / "s", SMALL_CONFIG)
    for user in ("alice", "bob"):
        s.add_user(user)
    a = text_document(pages=3, lines=40)
    flat = make_pdf(
        [b" ".join(b"q 1 0 0 1 %d %d cm Q" % (i, 2 * i) for i in range(123))]
    )
    assert signal.count(flat) == signal.count(a)
    ids = {}
    for name, pdf in (
        ("a.pdf", a),
        ("b.pdf", text_document(pages=3, lines=30)),
        ("c.pdf", flat),
    ):
        ids[name] = encrypt_document(s, pdf, name)
    blob = ids["a.pdf"].to_bytes()
    copies = {
        u: decrypt_document(Payload.from_bytes(blob), c)
        for u, c in s.credentials().items()
    }
    return s, {n: p.doc_id.hex for n, p in ids.items()}, copies


def test_a_copy_is_identified_by_its_structure(several):
    """c.pdf has the leak's Signal count but another structural
    fingerprint: it stays a candidate (D16, no exclusion), so a.pdf and
    c.pdf share epsilon; a.pdf, whose structure matches, is traced first
    and accuses, with the threshold of a trace named by --doc-id at
    (1 - beta) epsilon / 2 (beta = 0.1 kept for alignment, D18)."""
    s, ids, copies = several
    # Fails only if an innocent user is accused: at most epsilon (A15, F9)
    result = trace_document(s, copies["bob"], epsilon=CHECK_FAILURE)
    assert result.accused == ["bob"] and result.doc_id == ids["a.pdf"]
    assert result.candidates == sorted([ids["a.pdf"], ids["c.pdf"]])
    assert result.epsilon == CHECK_FAILURE
    ident = result.identification
    assert isinstance(ident, Identification)
    assert (ident.stage, ident.document) == ("structure", ids["a.pdf"])
    assert ident.traced == [ids["a.pdf"]] and ident.scores == {}
    alone = trace_document(
        s, copies["bob"], doc_id=ids["a.pdf"], epsilon=(1 - 0.1) * CHECK_FAILURE / 2
    )
    assert result.threshold == pytest.approx(alone.threshold, rel=1e-12)


@pytest.mark.parametrize("method", ["layout", "render"])
@pytest.mark.parametrize(
    "make",
    [
        redistill,
        lambda pdf: retypeset(pdf, seed=2),
        lambda pdf: redistill(resave_stripped(pdf)),
    ],
    ids=["redistilled", "retypeset", "stripped-redistilled"],
)
def test_a_redistilled_leak_is_named_and_traced_on_what_lines_up(
    several, method, make, request
):
    """A re-distilled copy (content streams rewritten, also with its
    metadata stripped) has another structure and count, and too few values
    line up for alignment's floor; with the opt-in method, its layout (or
    rendered pages) names a.pdf, which is then traced (D16) on whatever
    values still line up: PyMuPDF's clean keeps a few, so a.pdf (and any
    other plausible document) is traced and accuses nobody; a retypeset copy keeps none, so a.pdf is reported
    as plausible but not traced ("restructured"). Either way the result
    says so instead of "no stored document matches" (an innocent is
    accused with probability at most CHECK_FAILURE, F9)."""
    s, ids, copies = several
    a = ids["a.pdf"]
    leak = make(copies["alice"])
    result = trace_document(s, leak, method=method, epsilon=CHECK_FAILURE)
    ident = result.identification
    assert (ident.stage, ident.document) == (None, a)
    if "retypeset" in request.node.callspec.id:
        assert isinstance(result, NoAccusation) and result.results == {}
        assert ident.restructured[0] == a and ident.traced == []
    else:
        # Every plausible document is traced (the layout method may find
        # more than a.pdf), a.pdf, the most plausible, first; nobody accused
        traced = (
            result.results
            if isinstance(result, NoAccusation)
            else {result.doc_id: result}
        )
        assert ident.traced[0] == a and sorted(traced) == sorted(ident.traced)
        assert set(ident.traced) <= set(ident.plausible)
        assert 0 < traced[a].aligned and ident.restructured == []
        assert all(r.accused == [] for r in traced.values())
    assert ident.scores[a] >= 0.95
    assert ident.scores[ids["c.pdf"]] < identify.PLAUSIBLE


def test_by_default_a_redistilled_leak_is_rejected_with_a_hint(several, monkeypatch):
    """The default chain (no ranking method, D16) computes no leak
    fingerprint: a re-distilled copy matches nothing, and the error says it
    may have been re-distilled and suggests --identify layout."""
    s, _, copies = several

    def never(*_args, **_kwargs):
        raise AssertionError("the default chain computed a leak fingerprint")

    monkeypatch.setattr(identify, "fingerprint", never)
    with pytest.raises(ValueError, match="no stored document matches") as e:
        trace_document(s, redistill(copies["alice"]))
    assert "re-distilled" in str(e.value) and "--identify layout" in str(e.value)


def test_a_structure_match_below_the_tracing_floor_identifies_nothing(tmp_path):
    """D5: a leak with fewer Signal values than M_min = (1 + 1/l) 2 ln(n /
    epsilon) gives a structure match no weight: the matched document is
    traced first among the candidates, the same-count document with another
    structure is not excluded (both share epsilon), no stage claims the
    document, and the traces are reported untraceable."""
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    s.add_user("alice")
    s.add_user("bob")
    tiny = make_pdf([b"BT /F1 12 Tf 50 700 Td (a) Tj 0 -14 Td (b) Tj ET"])
    other = make_pdf([b"q 1 0 0 1 10 20 cm Q q 1 0 0 1 30 40 cm Q"])
    assert signal.count(tiny) == signal.count(other) == 4
    payload = encrypt_document(s, tiny, "tiny.pdf")
    doc = payload.doc_id.hex
    unrelated = encrypt_document(s, other, "other.pdf").doc_id.hex
    copy = decrypt_document(payload, s.credentials()["alice"])
    floor = tracing_floor(s, 2, CHECK_FAILURE)
    width = s.engine.width
    assert floor == pytest.approx(
        (1 + 1 / width) * 2 * math.log(2 / CHECK_FAILURE), rel=1e-12
    )
    assert 4 < floor
    # Fails only if an innocent user is accused: at most CHECK_FAILURE (F9)
    result = trace_document(s, copy, epsilon=CHECK_FAILURE)
    assert isinstance(result, NoAccusation)
    assert result.candidates == sorted([doc, unrelated])
    ident = result.identification
    assert ident.small_match == [doc] and ident.min_values == floor
    assert ident.stage is None and ident.document is None
    assert ident.traced[0] == doc
    # The matched document's trace: too few values for any accusation
    assert result.results[doc].untraceable


@pytest.mark.parametrize(
    "make",
    [
        lambda pdf: delete_page(pdf, 2),
        lambda pdf: append_pages(
            pdf, make_pdf([b"BT /F1 20 Tf 50 50 Td (extra) Tj ET"])
        ),
    ],
    ids=["deleted", "added"],
)
def test_a_leak_with_a_page_deleted_or_added_is_traced_by_alignment(several, make):
    """D16 with D18: a copy with a page deleted or added matches no stored
    walk count, so it is aligned with the stored documents by their slot
    shapes and traced on the agreeing values: alice is accused against
    a.pdf, labelled "aligned". The opt-in method ran first (its plausible
    documents join the alignment round) and found a.pdf too (an innocent
    user is accused with probability at most CHECK_FAILURE, F9)."""
    s, ids, copies = several
    result = trace_document(
        s, make(copies["alice"]), epsilon=CHECK_FAILURE, method="layout"
    )
    assert isinstance(result, TraceResult) and result.accused == ["alice"]
    assert result.doc_id == ids["a.pdf"] and result.aligned is not None
    ident = result.identification
    assert ident.stage == "aligned" and ident.document == ids["a.pdf"]
    assert ident.scores[ids["a.pdf"]] >= identify.PLAUSIBLE


def test_a_removed_structural_fingerprint_only_fails_to_help(tmp_path):
    """No check is a filter (D16). The same PDF is encrypted twice (doc,
    other) beside c.pdf (the same count, another structure): all three are
    candidates, each at epsilon / 3. With other's stored structural
    fingerprint removed, alice's copy of other ties with doc on the
    difference and loses the structure tie-break, so doc is traced first
    (no accusation), then other, which accuses, labelled "values"; the same
    with the opt-in layout method, and with other's layout and render
    fingerprints removed as well."""
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    s.add_user("alice")
    s.add_user("bob")
    a = text_document(pages=3, lines=40)
    doc = encrypt_document(s, a, "a.pdf").doc_id.hex
    flat = encrypt_document(
        s,
        make_pdf([b" ".join(b"q 1 0 0 1 %d %d cm Q" % (i, 2 * i) for i in range(123))]),
        "c.pdf",
    ).doc_id.hex
    payload = encrypt_document(s, a, "a2.pdf")
    copy = decrypt_document(payload, s.credentials()["alice"])
    other = payload.doc_id.hex
    assert s.walk_counts()[flat] == s.walk_counts()[other]
    d = s.path / "documents" / other
    meta = json.loads((d / "meta.json").read_text())
    del meta["fingerprint"]
    (d / "meta.json").write_text(json.dumps(meta))
    # Each call fails only if an innocent user is accused in one of its
    # traces: at most epsilon = CHECK_FAILURE over all of them (F9)
    for method in (None, "layout", "drop"):
        if method == "drop":
            for kind in ("layout", "render"):
                (d / f"{kind}.json").unlink()
            method = "layout"
        result = trace_document(s, copy, epsilon=CHECK_FAILURE, method=method)
        assert result.doc_id == other and result.accused == ["alice"]
        assert result.candidates == sorted([doc, other, flat])
        assert result.identification.stage == "values"
        assert result.identification.traced == [doc, other]


def test_a_structure_collision_never_drops_the_real_document(several, monkeypatch):
    """D16 (fix (a), 2026-12-07): a document with the leak's Signal count is
    a candidate whatever its structural fingerprint. Here c.pdf's stored
    fingerprint is made to equal the leak's and a.pdf's to differ (a leak
    whose structure changed while its values still line up: X17 has four);
    a.pdf, the real document, is still traced and accuses."""
    s, ids, copies = several
    leak = copies["alice"]
    fake = {ids["c.pdf"]: signal.read(leak).fingerprint, ids["a.pdf"]: "0" * 64}
    monkeypatch.setattr(s, "fingerprints", lambda: fake)
    # At most epsilon = CHECK_FAILURE over its traces (F9)
    result = trace_document(s, leak, epsilon=CHECK_FAILURE)
    assert ids["a.pdf"] in result.candidates
    assert result.doc_id == ids["a.pdf"] and result.accused == ["alice"]


@pytest.fixture(scope="module")
def siblings(tmp_path_factory, document, sibling_pdf):
    """A store with three same-structure, same-count documents (D16's
    ordering): the standard document, sibling_pdf (text moved by 5 pt) and a
    third with its text moved by 10 pt, in that order, and alice's and
    bob's copies of each."""
    s = Store.create(tmp_path_factory.mktemp("siblings") / "s", SMALL_CONFIG)
    for user in ("alice", "bob"):
        s.add_user(user)
    third = text_document(origin=(82, 750))
    docs = []
    for name, pdf in (("a.pdf", document), ("b.pdf", sibling_pdf), ("c.pdf", third)):
        payload = encrypt_document(s, pdf, name)
        blob = payload.to_bytes()
        copies = {
            u: decrypt_document(Payload.from_bytes(blob), c)
            for u, c in s.credentials().items()
        }
        docs.append((payload.doc_id.hex, copies))
    return s, docs


def test_rank_candidates_puts_the_leaked_document_first(siblings):
    """The ranking keys (no user key): the number of values agreeing within
    AGREE_PT, then the median |leak - original|. The leaked document's own
    original agrees on every value (the watermark is under 0.3 pt, C7's
    rounding under 0.0005 pt) at a median of about 0.67 sigma_w (bound 0.3
    pt, 6 sigma_w); its 5 pt sibling agrees only on its 24 scaled-text
    values, which the two share."""
    s, docs = siblings
    (a, _), (b, copies), _ = docs
    layout = signal.read(copies["alice"])
    ranked = rank_candidates(s, layout, [a, b])
    assert [d for d, _, _ in ranked] == [b, a]
    assert ranked[0][1] == len(layout.positions) and ranked[0][2] < 0.3
    assert ranked[1][1] == 24 and ranked[1][2] == pytest.approx(5, abs=0.3)


def test_rank_candidates_separates_near_identical_documents(tmp_path, document):
    """Option A of 2026-12-07: two documents equal but for one page's text
    block (moved by 5 pt) have the same median difference to a leak of
    either, so the median alone ties them; the count of agreeing values
    puts the leaked one first."""
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    s.add_user("alice")
    a = encrypt_document(s, document, "a.pdf").doc_id.hex
    _, original, manifest = s.document(a)
    # The same document with the first page's 102 values moved by 5 pt:
    # an eighth of the values, so the median difference is unchanged
    moved = [v + 5 if i < 102 else v for i, v in enumerate(original)]
    near = signal.inject(document, manifest, moved)
    payload = encrypt_document(s, near, "b.pdf")
    b = payload.doc_id.hex
    layout = signal.read(decrypt_document(payload, s.credentials()["alice"]))
    ranked = rank_candidates(s, layout, sorted([a, b]))
    assert ranked[0][0] == b and ranked[0][1] == len(layout.positions)
    assert ranked[1][1] < ranked[0][1]
    # The medians are both about 0.67 sigma_w: the median alone could not
    # tell the two apart
    assert ranked[0][2] < 0.3 and ranked[1][2] < 0.3


def test_rank_candidates_uses_no_user_key(siblings, monkeypatch):
    """The ranking reads only the leak and the stored originals and
    manifests (D16's epsilon argument): no user key, no signal record."""
    s, docs = siblings
    (a, _), (b, copies), _ = docs

    def forbidden(*_args, **_kwargs):
        raise AssertionError("the ranking loaded a key or record")

    for name in ("iter_users", "user_key", "document"):
        monkeypatch.setattr(Store, name, forbidden)
    monkeypatch.setattr(Store, "master_key", property(forbidden))
    ranked = rank_candidates(s, signal.read(copies["bob"]), [a, b])
    assert [d for d, _, _ in ranked] == [b, a]


def test_rank_candidates_ranks_unreadable_last(tmp_path, document, sibling_pdf):
    """A candidate whose files cannot be read is ranked last with the keys
    (-1, inf), never dropped (D16: nothing is excluded); ties go by id."""
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    s.add_user("alice")
    a = encrypt_document(s, document, "a.pdf").doc_id.hex
    payload = encrypt_document(s, sibling_pdf, "b.pdf")
    b = payload.doc_id.hex
    layout = signal.read(decrypt_document(payload, s.credentials()["alice"]))
    (s.path / "documents" / b / "original.bin").unlink()
    assert rank_candidates(s, layout, [a, b])[-1] == (b, -1, math.inf)
    (s.path / "documents" / a / "manifest.json").write_text("{not json")
    assert rank_candidates(s, layout, [b, a]) == sorted(
        [(a, -1, math.inf), (b, -1, math.inf)]
    )


def test_siblings_are_traced_in_difference_order_and_stop_at_the_first_accusation(
    siblings,
):
    """D16: three candidates of one structure; the leak of the third is
    agrees with its own original on every value (the others only on their
    shared 24 scaled-text values), so it is traced first, accuses, and the
    others are never traced."""
    s, docs = siblings
    third, copies = docs[2]
    # At most epsilon = CHECK_FAILURE over its traces (F9)
    result = trace_document(s, copies["bob"], epsilon=CHECK_FAILURE)
    assert result.doc_id == third and result.accused == ["bob"]
    ident = result.identification
    assert ident.traced == [third]
    assert sorted(ident.agreements) == result.candidates == sorted(d for d, _ in docs)
    assert max(ident.agreements, key=ident.agreements.get) == third


def test_identical_siblings_still_accuse(twice):
    """The same PDF encrypted twice: equal originals, equal ranking keys, so
    both may be traced (id order breaks the tie); the right one accuses and
    nothing errors."""
    s, docs = twice
    second, copies = docs[1]
    # At most epsilon = CHECK_FAILURE over its traces (F9)
    result = trace_document(s, copies["bob"], epsilon=CHECK_FAILURE)
    assert result.doc_id == second and result.accused == ["bob"]
    assert len(result.identification.traced) <= 2
    assert result.identification.traced[-1] == second


def test_epsilon_share_is_fixed_before_ordering(siblings):
    """k = 3 candidates: every trace runs at (1 - beta) epsilon / 3 (per
    domain: half of it; beta = 0.1 kept for alignment, D18), whatever the order and however many are traced. A leak
    with N(0, 1 pt) noise on the first original matches no user's
    watermark, so all three are traced (each check fails only if an
    innocent user is accused: at most epsilon in total, F9). About 68% of
    the first original's values agree within AGREE_PT, the others' only
    their shared 24, so the first is traced first."""
    s, docs = siblings
    first, copies = docs[0]
    _, original, manifest = s.document(first)
    rng = random.Random(11)
    leak = signal.inject(
        copies["alice"], manifest, [v + rng.gauss(0, 1) for v in original]
    )
    result = trace_document(s, leak, epsilon=CHECK_FAILURE)
    assert isinstance(result, NoAccusation)
    assert result.identification.traced[0] == first
    assert sorted(result.results) == sorted(d for d, _ in docs)
    layout = signal.read(leak)
    for d, traced in result.results.items():
        record, original, manifest = s.document(d)
        residual = [a - b for a, b in zip(layout.signal(manifest), original)]
        assert traced.threshold == s.engine.trace_threshold(
            residual, record, 2, (1 - 0.1) * CHECK_FAILURE / 3 / 2
        )


def test_a_leak_equal_to_one_original_does_not_stop_the_others(siblings):
    """A leak whose values equal a candidate's original (no watermark: an
    all-zero residual) ranks that candidate first; its error is kept and
    the other candidates are still traced."""
    s, docs = siblings
    first, copies = docs[0]
    _, original, manifest = s.document(first)
    leak = signal.inject(copies["alice"], manifest, original)
    # Each trace fails only if an innocent user is accused (F9)
    result = trace_document(s, leak, epsilon=CHECK_FAILURE)
    assert isinstance(result, NoAccusation)
    assert result.identification.differences[first] == 0
    assert sorted(result.results) == sorted(d for d, _ in docs[1:])


def test_the_accusing_trace_is_labelled_by_its_structure(several, monkeypatch):
    """D16: the accusing trace is labelled "structure" when the leak has the
    document's structural fingerprint (and at least M_min values), else
    "values" (its structure changed, its values still line up)."""
    s, ids, copies = several
    # Each call: at most epsilon = CHECK_FAILURE over its traces (F9)
    result = trace_document(s, copies["alice"], epsilon=CHECK_FAILURE)
    assert result.identification.stage == "structure"
    monkeypatch.setattr(s, "fingerprints", lambda: {})
    result = trace_document(s, copies["alice"], epsilon=CHECK_FAILURE)
    assert result.doc_id == ids["a.pdf"] and result.accused == ["alice"]
    assert (result.identification.stage, result.identification.document) == (
        "values",
        ids["a.pdf"],
    )


def test_identify_layout_does_not_reorder_candidates(siblings, monkeypatch):
    """The opt-in method only names a document; the traces follow the
    difference order with or without it, even when the method ranks the
    candidates the other way round (and no structure match comes first)."""
    s, docs = siblings
    monkeypatch.setattr(s, "fingerprints", lambda: {})
    first, copies = docs[0]
    _, original, manifest = s.document(first)
    rng = random.Random(12)
    leak = signal.inject(
        copies["alice"], manifest, [v + rng.gauss(0, 1) for v in original]
    )
    reverse = {d: 0.5 + i / 10 for i, (d, _) in enumerate(docs)}
    monkeypatch.setattr(identify, "scores", lambda *_a, **_k: dict(reverse))
    # Each call fails only if an innocent user is accused (F9)
    plain = trace_document(s, leak, epsilon=CHECK_FAILURE)
    ranked = trace_document(s, leak, epsilon=CHECK_FAILURE, method="layout")
    assert ranked.identification.traced == plain.identification.traced
    assert ranked.identification.plausible[0] == docs[2][0]
    assert plain.identification.scores == {}


def test_a_failed_traversal_falls_through_to_the_layout(several, monkeypatch):
    """If the Signal traversal fails on a leak (a foreign file), nothing can
    be traced, and the layout still identifies the document."""
    import pikepdf

    s, ids, copies = several

    def fail(_):
        raise pikepdf.PdfError("unsupported content")

    monkeypatch.setattr(signal, "read", fail)
    result = trace_document(s, copies["alice"], method="layout")
    assert isinstance(result, NoAccusation) and result.results == {}
    assert result.identification.document == ids["a.pdf"]
    assert result.identification.restructured[0] == ids["a.pdf"]


def test_a_file_that_is_not_a_pdf_is_rejected(several):
    s, _, _ = several
    with pytest.raises(ValueError, match="cannot read the leaked file as a PDF"):
        trace_document(s, b"not a pdf")


def test_the_document_can_be_named_by_prefix_or_name(several, twice):
    """doc_id takes the id, a unique prefix or the stored name, and then
    skips identification (all of epsilon); an ambiguous name or prefix is
    an error listing the matches; a re-distilled copy of the named document
    is an error saying tracing it is not implemented."""
    s, ids, copies = several
    full = trace_document(
        s, copies["alice"], doc_id=ids["a.pdf"], epsilon=CHECK_FAILURE
    )
    for ref in (ids["a.pdf"][:8], "a.pdf", ids["a.pdf"].upper()):
        # Fails only if an innocent user is accused (at most CHECK_FAILURE)
        result = trace_document(s, copies["alice"], doc_id=ref, epsilon=CHECK_FAILURE)
        assert result.doc_id == ids["a.pdf"] and result.accused == ["alice"]
        assert result.candidates == [ids["a.pdf"]]
        assert result.identification.stage == "doc-id"
        assert result.threshold == full.threshold
    with pytest.raises(ValueError, match="no stored document has"):
        trace_document(s, copies["alice"], doc_id="z.pdf")
    with pytest.raises(ValueError, match="not implemented yet"):
        trace_document(s, redistill(copies["alice"]), doc_id="a.pdf")
    t, docs = twice
    with pytest.raises(ValueError, match="names 2 stored documents") as e:
        trace_document(t, docs[0][1]["alice"], doc_id="same.pdf")
    assert all(d in str(e.value) for d, _ in docs)


def test_an_unknown_method_is_rejected(several):
    s, _, copies = several
    with pytest.raises(ValueError, match="unknown identification method"):
        trace_document(s, copies["alice"], method="text")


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
        candidate = align.Candidate(doc_id, pairs, len(pairs), 0.0)
        aligned = _trace_aligned(store, layout, candidate, len(USERS), 1e-6, 64)
        assert aligned.scores == result.scores
        assert aligned.operand_scores == result.operand_scores
        assert aligned.threshold == result.threshold
        assert aligned.operand_threshold == result.operand_threshold
        assert aligned.accused == result.accused == [user]
        assert result.aligned is None and aligned.aligned == len(original)


def test_an_aligned_trace_passes_its_chains_through_baseline_zeros(
    store, glyph_payload
):
    """C14 and D18: a glyph-positioned copy (1,096 Signal values, 928
    baseline zeros) traced through the aligned path, every walk slot aligned
    to itself, scores exactly as the ordinary trace: the agreeing pairs are
    the Signal values only, and the operand chains pass through the aligned
    zeros to the same predecessors as Layout.signal_chains (deterministic:
    the same keys, record and residual)."""
    from ldw.trace import _trace, _trace_aligned

    _, payload, copies = glyph_payload
    s = store
    doc_id = payload.doc_id.hex
    _, original, manifest = s.document(doc_id)
    shapes = s.shapes(doc_id)
    for user in ("alice", "dave"):
        layout = signal.read(copies[user])
        walk = [(i, i) for i in range(len(layout.positions))]
        found, _ = align.candidates(
            s, shapes, layout.positions, tracing_floor(s, len(USERS), CHECK_FAILURE)
        )
        (candidate,) = [c for c in found if c.doc_id == doc_id]
        assert candidate.pairs == align.agreeing(
            walk, layout.positions, original, manifest
        )
        assert len(candidate.pairs) == len(original) == 1096
        assert len(candidate.zeros) == 928
        assert align.chains(
            candidate, layout.chains, signal.signal_slots(manifest)
        ) == layout.signal_chains(manifest)
        result = _trace(s, layout, doc_id, len(USERS), 1e-6, 64)
        aligned = _trace_aligned(s, layout, candidate, len(USERS), 1e-6, 64)
        assert aligned.scores == result.scores
        assert aligned.operand_scores == result.operand_scores
        assert aligned.accused == result.accused == [user]


def _own_store(tmp_path) -> Store:
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    for user in USERS:
        s.add_user(user)
    return s


def test_a_small_glyph_copy_is_judged_by_its_signal_values(tmp_path):
    """D5's size floor for a structure match counts the Signal values M, not
    the walk count, which also holds the baseline zeros (C14). One glyph line
    (12 glyphs) and one scaled glyph line: M = 27 Signal values and 23 zeros,
    so the walk count 50 reaches M_min = (1 + 1/l) 2 ln(4 / 1e-7) = 39.4 while
    M does not: the structure match is reported as too small to identify. Its
    own store: added to the shared one, it would change other tests' stores."""
    store = _own_store(tmp_path)
    payload = encrypt_document(
        store, glyph_document(pages=1, lines=1, glyphs=12), "small-glyphs.pdf"
    )
    copy = decrypt_document(payload, store.credentials()["bob"])
    doc_id = payload.doc_id.hex
    _, original, manifest = store.document(doc_id)
    floor = tracing_floor(store, len(USERS), CHECK_FAILURE)
    assert len(original) == 27 and signal.walk_count(manifest) == 50
    assert len(original) < floor <= signal.walk_count(manifest)
    # An innocent is accused with probability at most CHECK_FAILURE (A15, F9)
    result = trace_document(store, copy, epsilon=CHECK_FAILURE)
    assert result.identification.small_match == [doc_id]
    assert result.identification.stage in (None, "values")


def test_an_aligned_copy_of_a_document_with_coarse_offsets_is_traced(tmp_path):
    """C3 with D18: this document's text starts at (1500, 1500), beyond
    1024 pt, so its values carry coarse offsets in the manifest. A copy
    without its last page (306 of 408 values left, as the other cut-copy
    tests: far above M_min = 39.4, so the leaker's score of 1 clears the
    threshold) is aligned and its residual subtracts the stored slot's
    offset: the leaker is accused (an innocent with probability at most
    CHECK_FAILURE, F9). Its own store, so no other document takes part."""
    store = _own_store(tmp_path)
    payload = encrypt_document(
        store, text_document(pages=4, origin=(1500, 1500)), "far.pdf"
    )
    _, _, manifest = store.document(payload.doc_id.hex)
    assert manifest["offsets"]
    copy = decrypt_document(payload, store.credentials()["dave"])
    result = trace_document(store, drop_pages(copy, [3]), epsilon=CHECK_FAILURE)
    assert result.doc_id == payload.doc_id.hex and result.aligned is not None
    assert result.accused == ["dave"]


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
    data alone: every alignment read (Store.original outside the trace's own
    Store.document) happens before the first engine score.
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

    real_original, real_document = s.original, s.document
    loading = []  # inside Store.document, which reads the original to trace

    def original(doc_id):
        if not loading:
            events.append(("original", doc_id))
        return real_original(doc_id)

    def document(doc_id):
        loading.append(doc_id)
        try:
            return real_document(doc_id)
        finally:
            loading.pop()

    monkeypatch.setattr(align, "candidates", candidates)
    monkeypatch.setattr(s, "_engine", Engine(s.engine))
    monkeypatch.setattr(s, "original", original)
    monkeypatch.setattr(s, "document", document)
    a, b = docs["A"][0], docs["B"][0]
    leak = drop_pages(docs["A"][1]["u03"], [5])
    result = trace_document(s, leak, epsilon=CHECK_FAILURE)
    first = next(i for i, e in enumerate(events) if e[0] == "scores")
    assert events[first - 1] == ("candidates", [a, b])
    assert all(e[0] != "original" for e in events[first:])
    # candidates in id order (D16), traced best aligned first
    assert result.doc_id == a and result.candidates == sorted([a, b])
    assert result.identification.traced[0] == a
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


@pytest.mark.slow  # the 20-user store takes about 4 s
def test_aligned_candidates_share_epsilon(aligned_store):
    """D18's union bound: a leak of A without its last page aligns with A and
    B (k = 2), and A's trace uses epsilon / k: its thresholds equal those of
    the same aligned trace at epsilon / 2 (deterministic: same residual and
    record)."""
    s, users, docs = aligned_store
    a, b = docs["A"][0], docs["B"][0]
    leak = drop_pages(docs["A"][1]["u07"], [5])
    layout = signal.read(leak)
    found, _ = align.candidates(
        s,
        signal.shapes(leak),
        layout.positions,
        tracing_floor(s, len(users), CHECK_FAILURE),
    )
    assert [c.doc_id for c in found] == [a, b]
    result = trace_document(s, leak, epsilon=CHECK_FAILURE)
    alone = _trace_aligned(s, layout, found[0], len(users), CHECK_FAILURE / 2, 64)
    assert result.doc_id == a and result.accused == ["u07"]
    assert result.threshold == alone.threshold
    assert result.operand_threshold == alone.operand_threshold


def test_a_glyph_copy_named_by_its_doc_id_is_traced(store, glyph_payload):
    """--doc-id compares the leak's walk count with the named document's
    (M plus its baseline zeros, C14): carol's glyph copy (1,096 + 928
    positions) is traced as an intact copy, not aligned, and carol accused (an innocent with probability at
    most CHECK_FAILURE, F9)."""
    _, payload, copies = glyph_payload
    result = trace_document(
        store, copies["carol"], doc_id=payload.doc_id.hex, epsilon=CHECK_FAILURE
    )
    assert result.doc_id == payload.doc_id.hex and result.accused == ["carol"]
    # The ordinary trace, not alignment (which would hide a count without
    # the baseline zeros, as the merge's first bug did)
    assert result.aligned is None


@pytest.fixture(scope="module")
def cut_to_count(tmp_path_factory):
    """A store with A (4 pages: 408 values) and B (3 pages: 306), and a
    copy of A for each user: A without its last page has B's count."""
    s = Store.create(tmp_path_factory.mktemp("cut") / "s", SMALL_CONFIG)
    for u in USERS:
        s.add_user(u)
    a = encrypt_document(s, text_document(pages=4), "A.pdf")
    b = encrypt_document(s, text_document(pages=3, origin=(80, 700)), "B.pdf")
    blob = a.to_bytes()
    copies = {
        u: decrypt_document(Payload.from_bytes(blob), c)
        for u, c in s.credentials().items()
    }
    return s, a.doc_id.hex, b.doc_id.hex, copies


def test_a_copy_cut_to_another_documents_count_is_aligned_with_its_own(cut_to_count):
    """D18 after D16 (sequential, beta = 0.1): B alone has the cut copy's
    walk count (306), is traced at 0.9 epsilon and accuses nobody; the
    alignment round then traces A, its only aligned candidate, at 0.1
    epsilon, and accuses the leaker (an innocent with probability at most
    CHECK_FAILURE in all, A15, F9)."""
    s, a, b, copies = cut_to_count
    leak = drop_pages(copies["dave"], [3])
    assert len(signal.read(leak).positions) == s.walk_counts()[b] == 306
    result = trace_document(s, leak, epsilon=CHECK_FAILURE)
    assert result.doc_id == a and result.accused == ["dave"]
    ident = result.identification
    assert ident.stage == "aligned" and ident.traced == [b, a]
    assert result.candidates == sorted([a, b])
    layout = signal.read(leak)
    found, _ = align.candidates(
        s, signal.shapes(leak), layout.positions, tracing_floor(s, 4, CHECK_FAILURE)
    )
    assert [c.doc_id for c in found] == [a]
    alone = _trace_aligned(s, layout, found[0], 4, 0.1 * CHECK_FAILURE, 64)
    assert result.threshold == alone.threshold
    assert result.operand_threshold == alone.operand_threshold


def test_identify_names_the_document_after_an_aligned_round(cut_to_count):
    """--identify runs whenever nobody is accused, the alignment round
    included: a cut copy of A carrying no user's watermark (the original's
    values plus seeded 0.05 pt noise) aligns with A, accuses nobody, and the
    layout method names A."""
    s, a, _, copies = cut_to_count
    _, original, manifest = s.document(a)
    rng = random.Random(5)
    stray = signal.inject(
        copies["alice"], manifest, [v + rng.gauss(0, 0.05) for v in original]
    )
    leak = drop_pages(stray, [3])
    # Fails only if an innocent is accused: at most CHECK_FAILURE (A15, F9)
    result = trace_document(s, leak, epsilon=CHECK_FAILURE, method="layout")
    assert not result.accused
    assert a in result.identification.traced
    assert result.identification.scores and result.identification.document == a


def test_a_cut_copy_named_by_its_doc_id_is_aligned_with_it(cut_to_count):
    """--doc-id on a copy whose walk count differs from the named document's
    (A without its last page): the copy is aligned with that document only
    (D18) and traced at all of epsilon; B, which has the copy's count, is
    not traced (an innocent is accused with probability at most
    CHECK_FAILURE, F9)."""
    s, a, _, copies = cut_to_count
    leak = drop_pages(copies["dave"], [3])
    result = trace_document(s, leak, doc_id=a, epsilon=CHECK_FAILURE)
    assert result.doc_id == a and result.accused == ["dave"]
    assert result.candidates == [a] and result.identification.stage == "doc-id"
    layout = signal.read(leak)
    candidate = align.candidate_for(s, a, signal.shapes(leak), layout.positions)
    assert result.aligned == candidate.agreement == 306
    alone = _trace_aligned(s, layout, candidate, 4, CHECK_FAILURE, 64)
    assert result.threshold == alone.threshold


def test_plausible_documents_are_traced_in_the_alignment_round(
    cut_to_count, monkeypatch
):
    """With --identify, every plausible document (score >= PLAUSIBLE) not
    already a candidate is traced in the alignment round on whatever values
    line up with it, even fewer than M_min. The method's scores are fixed
    here (no trace reads them, D16), so the round's set is still fixed
    before any score: A cut to B's count, its values but 10 moved by
    N(0, 20 pt), agrees with A on fewer than M_min values, so only the
    method makes A a candidate; it shares the round's 0.1 epsilon alone."""
    s, a, b, copies = cut_to_count
    monkeypatch.setattr(trace_module, "_rank", lambda *args: {a: 0.9, b: 0.1})
    _, original, manifest = s.document(a)
    rng = random.Random(7)
    moved = [v if i < 10 else v + rng.gauss(0, 20) for i, v in enumerate(original)]
    leak = drop_pages(signal.inject(copies["dave"], manifest, moved), [3])
    layout = signal.read(leak)
    candidate = align.candidate_for(s, a, signal.shapes(leak), layout.positions)
    floor = tracing_floor(s, 4, CHECK_FAILURE)
    assert 10 <= candidate.agreement < floor
    # Fails only if an innocent is accused: at most CHECK_FAILURE (A15, F9)
    result = trace_document(s, leak, epsilon=CHECK_FAILURE, method="layout")
    assert isinstance(result, NoAccusation)
    assert result.identification.traced == [b, a]
    assert result.identification.restructured == []
    traced = result.results[a]
    assert traced.aligned == candidate.agreement
    alone = _trace_aligned(s, layout, candidate, 4, 0.1 * CHECK_FAILURE, 64)
    assert traced.threshold == alone.threshold


def test_identify_runs_only_when_the_same_count_round_accuses_nobody(
    cut_to_count, monkeypatch
):
    """The opt-in method is only needed for the alignment round, so it runs
    after the same-count round and only when that accuses nobody: an
    intact copy of A is caught first and the method never runs; A cut to
    B's count is not caught by B, so it runs once (an innocent is accused
    with probability at most CHECK_FAILURE per trace, F9)."""
    s, a, b, copies = cut_to_count
    calls = []

    def rank(store, pdf, method):
        calls.append(method)
        return {a: 0.9}

    monkeypatch.setattr(trace_module, "_rank", rank)
    caught = trace_document(s, copies["dave"], epsilon=CHECK_FAILURE, method="layout")
    assert caught.accused == ["dave"] and caught.identification.stage == "structure"
    assert calls == []
    cut = drop_pages(copies["dave"], [3])
    aligned = trace_document(s, cut, epsilon=CHECK_FAILURE, method="layout")
    assert aligned.accused == ["dave"] and aligned.identification.stage == "aligned"
    assert calls == ["layout"]


def test_a_malformed_element_is_reported_and_the_rest_traced(store, payload, copies):
    """Traversal audit (2026-12-15): a malformed element in the leak (here a
    Do whose operand is a number, appended to page 1) no longer crashes the
    trace: the walk skips it, the result names it in `skipped`, and the
    rest of the copy is traced (alice accused, nobody else with probability
    at least 1 - CHECK_FAILURE, F9)."""
    with pikepdf.open(io.BytesIO(copies["alice"])) as pdf:
        pdf.pages[0].contents_add(pdf.make_stream(b"5 Do"), prepend=False)
        out = io.BytesIO()
        pdf.save(out)
    result = trace_document(store, out.getvalue(), epsilon=CHECK_FAILURE)
    assert result.accused == ["alice"]
    assert result.skipped == ["page 1: a Do whose operand is not a name (5)"]
