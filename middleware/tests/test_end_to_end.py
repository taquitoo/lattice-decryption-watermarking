"""Broadcast, client decryption and tracing (paper §5, §6, §8)."""

import io
import os
import statistics

import pikepdf
import pymupdf
import pytest

from conftest import SMALL_CONFIG, USERS, text_document, word_origins
from ldw import (
    Credential,
    Payload,
    Store,
    decrypt_document,
    encrypt_document,
    signal,
    trace_document,
)
from ldw.cli import main
from ldw.payload import KEY_BYTES, open_syntax, seal_syntax


@pytest.fixture(scope="module")
def document():
    return text_document()


@pytest.fixture(scope="module")
def payload(store, document):
    return encrypt_document(store, document, "test.pdf")


@pytest.fixture(scope="module")
def copies(store, payload):
    """Each user's decrypted copy, decrypted from the serialized payload."""
    blob = payload.to_bytes()
    credentials = store.credentials()
    return {
        u: decrypt_document(Payload.from_bytes(blob), credentials[u]) for u in USERS
    }


def test_payload_round_trip(payload):
    again = Payload.from_bytes(payload.to_bytes())
    assert again == payload
    with pytest.raises(ValueError):
        Payload.from_bytes(payload.to_bytes()[:-1])
    with pytest.raises(ValueError):
        Payload.from_bytes(b"%PDF-1.7")


def test_syntax_is_recovered_exactly(document, copies):
    with pymupdf.open(stream=document) as original:
        text = [p.get_text() for p in original]
        fonts = [[f[1:] for f in p.get_fonts()] for p in original]  # without xref
    for pdf in copies.values():
        with pymupdf.open(stream=pdf) as copy:
            assert [p.get_text() for p in copy] == text
            assert [[f[1:] for f in p.get_fonts()] for p in copy] == fonts


def test_layout_carries_a_small_watermark(document, copies):
    original = word_origins(document)
    for pdf in copies.values():
        dx, dy = [], []
        for (w0, x0, y0), (w1, x1, y1) in zip(original, word_origins(pdf)):
            assert w0 == w1
            dx.append(x1 - x0)
            dy.append(y1 - y0)
        # Absolute positions move by sigma_w ~ 0.08 pt (N = 2048, Delta = 2^40)
        # in both axes: relative Td chains do not accumulate noise (C8)
        for shifts in (dx, dy):
            assert 0.05 < statistics.pstdev(shifts) < 0.12
            # The per-slot variance is a scale mixture (a chi-square with 2l
            # degrees of freedom given e1), so the largest of ~2,400 shifts
            # reaches 6 sigma_w now and then (0.50 pt seen 1 run in ~70)
            assert max(abs(s) for s in shifts) < 0.7


def test_users_get_different_copies(copies):
    assert len({pdf for pdf in copies.values()}) == len(USERS)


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


def test_wrong_key_is_rejected(store, tmp_path, payload):
    other = Store.create(tmp_path / "other", SMALL_CONFIG)
    # A key from another broadcaster: the signature check fails first
    with pytest.raises(ValueError, match="signature"):
        decrypt_document(payload, other.add_user("mallory"))
    # The right broadcaster key with another store's user key: K is garbage
    foreign = Credential(
        store.broadcaster_key, Credential.from_bytes(other.add_user("eve")).user_key
    )  # same ring, different master key
    with pytest.raises(ValueError, match="key decryption failed"):
        decrypt_document(payload, foreign.to_bytes())


def test_credential_from_another_store_is_rejected(tmp_path, store, payload):
    """A user key made with other engine parameters (here the gadget base,
    which keeps the same width) fails with a clear message, not garbage."""
    other = Store.create(tmp_path / "other", {**SMALL_CONFIG, "base": 2048})
    credential = Credential.from_bytes(other.add_user("mallory"))
    # Pretend it was issued by this payload's broadcaster, so the signature
    # check passes and the parameter check is what stops it
    signed = Credential(store.broadcaster_key, credential.user_key).to_bytes()
    with pytest.raises(
        ValueError, match="another store.*base 2048, this engine uses 1024"
    ):
        decrypt_document(payload, signed)


def test_recipient_cannot_forge_a_payload(store, payload):
    """A recipient knows K and can re-tag C_syn around a crafted c_sig, which
    passes AES-GCM; only the broadcaster's signature stops it (D8)."""
    engine = store.engine
    alice = store.user_key("alice")
    c_key = engine.load_ciphertext(payload.c_key)
    key = bytes(engine.decrypt_key(alice, c_key)[:KEY_BYTES])
    crafted, _ = engine.encrypt_signal(store.public_key, [1.0] * 10)
    forged = Payload(
        payload.config,
        payload.doc_id,
        payload.c_key,
        crafted.to_bytes(),
        payload.nonce,
        b"",
        payload.signature,
    )
    manifest, syntax = open_syntax(key, payload)
    forged.c_syn = seal_syntax(
        key, forged.nonce, manifest, syntax, forged.associated_data()
    )
    open_syntax(key, forged)  # the GCM tag alone accepts the forgery
    with pytest.raises(ValueError, match="signature"):
        decrypt_document(forged, store.credentials()["bob"])
    # Signing with any key but the broadcaster's does not help
    forged.sign(os.urandom(32))
    with pytest.raises(ValueError, match="signature"):
        decrypt_document(forged, store.credentials()["bob"])


def test_unsigned_payload_versions_are_rejected(payload):
    blob = bytearray(payload.to_bytes())
    blob[4:6] = (1).to_bytes(2, "little")
    with pytest.raises(ValueError, match="version"):
        Payload.from_bytes(bytes(blob))


def test_credential_round_trip(store):
    blob = store.credentials()["alice"]
    cred = Credential.from_bytes(blob)
    assert cred.broadcaster_key == store.broadcaster_key
    assert cred.user_key == store.user_key("alice").to_bytes()
    assert cred.to_bytes() == blob
    for bad in (blob[:-1], blob + b"x", b"LDWP" + blob[4:], cred.user_key):
        with pytest.raises(ValueError):
            Credential.from_bytes(bad)


@pytest.mark.parametrize("where", ["header", "c_sig", "c_syn", "signature"])
def test_tampering_is_detected(store, payload, where):
    blob = bytearray(payload.to_bytes())
    index = {
        "header": 30,
        "c_sig": len(blob) // 2,
        "c_syn": len(blob) - 100,
        "signature": len(blob) - 5,
    }[where]
    blob[index] ^= 0x01
    with pytest.raises(ValueError):
        decrypt_document(Payload.from_bytes(bytes(blob)), store.credentials()["alice"])


def test_cli(tmp_path, capsys):
    source = tmp_path / "doc.pdf"
    source.write_bytes(text_document(pages=8))
    store = str(tmp_path / "store")
    assert main(["init", store, "--n", "2048"]) == 0
    for user in ("ann", "ben"):
        assert main(["add-user", store, user, "-o", str(tmp_path / f"{user}.key")]) == 0
    assert main(["encrypt", store, str(source), "-o", str(tmp_path / "doc.ldw")]) == 0
    out = str(tmp_path / "ben.pdf")
    args = ["decrypt", str(tmp_path / "doc.ldw"), "--key", str(tmp_path / "ben.key")]
    assert main([*args, "-o", out]) == 0
    capsys.readouterr()
    assert main(["trace", store, out]) == 0
    report = capsys.readouterr().out
    assert "ben" in report and "ACCUSED" in report
    assert [line for line in report.splitlines() if "ACCUSED" in line][0].split()[
        0
    ] == "ben"
    assert main(["decrypt", str(source), "--key", out, "-o", out]) == 1


def test_users_are_listed_without_loading_keys(store):
    assert store.user_ids() == sorted(USERS)
    assert store.user_count() == len(USERS)
    batches = list(store.iter_users(batch_size=3))
    assert [len(b) for b in batches] == [3, len(USERS) - 3]
    assert [u for b in batches for u, _ in b] == sorted(USERS)
    assert batches[0][0][1].to_bytes() == store.user_key(sorted(USERS)[0]).to_bytes()
    with pytest.raises(ValueError):
        next(store.iter_users(batch_size=0))
    with pytest.raises(ValueError, match="unknown user"):
        store.user_key("nobody")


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


def round_operands(pdf_bytes: bytes, decimals: int = 0) -> bytes:
    """The leaker rewrites every Signal operand with `decimals` decimals."""
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        streams, slots = signal._walk(pdf)
        for slot in slots:
            ops = signal._operands(streams, slot)
            ops[slot.operand] = signal._format(float(ops[slot.operand]), decimals)
        signal._write_back(pdf, streams)
        return signal._save(pdf)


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


def test_dither_survives_rounding_to_the_original_grid(store, document):
    payload = encrypt_document(store, document, "dithered.pdf", dither=1.0)
    meta = store.documents()[payload.doc_id.hex]
    assert meta["dither"] == 1.0
    copy = decrypt_document(payload, store.credentials()["bob"])
    # The layout moves by the dither (|d| <= 0.5 pt) plus the watermark
    _, original, _ = store.document(payload.doc_id.hex)
    _, _, clean = signal.split(document)
    shifts = [a - b for a, b in zip(original, clean)]
    assert max(abs(s) for s in shifts) <= 0.5
    assert statistics.pstdev(shifts) == pytest.approx(1 / 12**0.5, rel=0.1)
    # Rounding back to whole units no longer recovers the clean layout: the
    # leaker's watermark survives in the operand domain (~0.14 here, innocent
    # users within ~0.02), but below AccusationThreshold (~0.20), which does
    # not narrow with the rounding noise (DECISIONS.md C9, EVALUATION.md X5)
    result = trace_document(store, round_operands(copy), doc_id=payload.doc_id.hex)
    others = [s for u, s in result.operand_scores.items() if u != "bob"]
    assert result.operand_scores["bob"] > 0.1
    assert max(abs(s) for s in others) < 0.05
    assert result.accused == []


def test_dither_is_validated(store, document):
    for bad in (-0.1, 11.0):
        with pytest.raises(ValueError):
            encrypt_document(store, document, dither=bad)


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
