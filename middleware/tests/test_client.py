"""Client decryption: exact Syntax, a small watermark, per-user copies, wrong
keys rejected (paper §5.2)."""

import io
import statistics

import pikepdf
import pymupdf
import pytest

from conftest import SMALL_CONFIG, USERS, uncompressed, word_origins
from stat_bounds import Z, max_abs_bound, rel_std_of_std, slot_kurtosis
from ldw import (
    Credential,
    Payload,
    Store,
    decrypt_document,
    signal,
)


def test_syntax_is_recovered_exactly(document, copies):
    with pymupdf.open(stream=document) as original:
        text = [p.get_text() for p in original]
        fonts = [[f[1:] for f in p.get_fonts()] for p in original]  # without xref
    for pdf in copies.values():
        with pymupdf.open(stream=pdf) as copy:
            assert [p.get_text() for p in copy] == text
            assert [[f[1:] for f in p.get_fonts()] for p in copy] == fonts


def test_copies_carry_no_document_id(document, payload, copies):
    """No marker in protected PDFs: the tracer recognizes the document by its
    structure (DECISIONS.md D5)."""
    with pikepdf.open(io.BytesIO(document)) as pdf:
        info = {str(k) for k in pdf.docinfo.keys()}
    doc_id = payload.doc_id
    for pdf_bytes in copies.values():
        with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
            assert {str(k) for k in pdf.docinfo.keys()} == info
            assert "/Metadata" not in pdf.Root
        plain = uncompressed(pdf_bytes)
        assert b"LDW" not in plain
        for form in (doc_id.hex, str(doc_id), doc_id.hex.upper()):
            assert form.encode() not in plain
        assert doc_id.bytes not in plain


def test_layout_carries_a_small_watermark(document, copies):
    original = word_origins(document)
    for pdf in copies.values():
        dx, dy = [], []
        for (w0, x0, y0), (w1, x1, y1) in zip(original, word_origins(pdf)):
            assert w0 == w1
            # The words of a line share its Td's watermark: keep one per line
            # (its first word), the 12 * 51 = 612 values per axis. (The 1,224
            # values are two blocks at N = 2048: those sharing a slot index
            # across the blocks are correlated, about 0.25, which adds ~2% to
            # the variance of the sample variance: negligible here.)
            if w0 in ("Page", "last", "scaled"):
                dx.append(x1 - x0)
                dy.append(y1 - y0)
        assert len(dx) == 612
        # Absolute positions move by sigma_w in both axes: relative Td chains
        # do not accumulate noise (C8)
        for shifts in (dx, dy):
            # sigma_w = 0.0501 pt at SMALL_CONFIG (measured 2026-10-23 over
            # 204,800 slots: 10 setups x 20 records; the calibrated target is
            # 0.05). The sample variance of n slots with kurtosis 3(1 + 1/l)
            # is about chi-square with nu = 2n/(kurtosis - 1) = 515 degrees of
            # freedom over nu, so sigma < 0.03 or > 0.0725 (ratios 0.6 and
            # 1.45) have probability 8e-45 and 1.4e-42; the 1e-7 quantiles
            # are 0.84 and 1.17 (F9)
            sigma = statistics.pstdev(shifts)
            spread = Z * rel_std_of_std(len(shifts), slot_kurtosis())
            assert 0.03 < sigma < 0.0725
            # The per-slot variance is a scale mixture (a chi-square with 2l
            # degrees of freedom given e1), so the largest shift has heavy
            # tails (0.5 pt is 10 sigma: about 1e-8 over the 8 * 612 slots,
            # but far more likely than for a Gaussian): bound it over the
            # 8 * 612 slots of the 8 checks, with sigma inflated by Z sample-std
            # deviations so that an underestimate costs at most another 1e-7
            limit = max_abs_bound(sigma * (1 + spread), 8 * len(shifts))
            assert max(abs(s) for s in shifts) < limit


def test_users_get_different_copies(copies):
    assert len({pdf for pdf in copies.values()}) == len(USERS)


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


def test_signature_is_checked_before_any_lattice_decryption(
    store, payload, monkeypatch
):
    """With a bad signature the client raises before it builds an engine or
    loads, let alone decrypts, anything (D8)."""
    import ldw.client

    calls = []

    class Recording:
        def __init__(self, *args, **kwargs):
            calls.append("Engine")

        def __getattr__(self, name):
            calls.append(name)
            raise AssertionError(f"engine used: {name}")

    monkeypatch.setattr(ldw.client, "Engine", Recording)
    forged = Payload.from_bytes(payload.to_bytes())
    forged.signature = bytes(64)
    with pytest.raises(ValueError, match="signature"):
        decrypt_document(forged, store.credentials()["alice"])
    assert calls == []


def test_the_same_user_gets_the_same_layout_again(store, payload, copies):
    """Decryption is deterministic: decrypting again gives the same bytes,
    trailer /ID included (content-derived since c031353; qpdf's default /ID
    mixed in the time and so revealed when a copy was decrypted)."""
    again = decrypt_document(payload, store.credentials()["alice"])
    assert again == copies["alice"]
    with pikepdf.open(io.BytesIO(again)) as pdf:
        assert len(pdf.trailer.ID) == 2
    # Distinct users differ in the Signal itself, not only in the file
    layouts = {
        tuple(v.written for v in signal.signal_values(c)) for c in copies.values()
    }
    assert len(layouts) == len(USERS)


@pytest.mark.slow
def test_the_pdf_id_does_not_depend_on_the_time(store, payload):
    """Two decryptions more than a second apart (qpdf's clock resolution)
    give byte-identical PDFs, so a copy carries no decryption time."""
    import time

    credential = store.credentials()["alice"]
    first = decrypt_document(payload, credential)
    time.sleep(1.1)
    assert decrypt_document(payload, credential) == first


def test_a_signed_payload_with_a_corrupt_syntax_fails_authentication(store, payload):
    """A payload the broadcaster signed whose C_syn is corrupt passes the
    signature and K checks and is then refused by AES-GCM (client
    docstring)."""
    corrupt = Payload.from_bytes(payload.to_bytes())
    syn = bytearray(corrupt.c_syn)
    syn[10] ^= 0x01
    corrupt.c_syn = bytes(syn)
    corrupt.sign(store.signing_key)
    with pytest.raises(ValueError, match="Syntax authentication failed"):
        decrypt_document(corrupt, store.credentials()["alice"])


def test_documents_encrypted_before_the_precision_change_keep_the_c7_rule(
    tmp_path, document, monkeypatch
):
    """Backward compatibility (C7): a payload and stored document whose
    Signal manifest has the previous format (1, without decimals) still
    decrypt, written as then (every value with decimals_for(k), the C7
    step, no error feedback), and the leaked copy is traced to its user. The
    old broadcaster is simulated by a split that writes the old manifest."""
    from ldw import encrypt_document, trace_document

    split = signal.split

    def old_split(pdf_bytes):
        syntax, manifest, values = split(pdf_bytes)
        del manifest["decimals"]
        return syntax, {**manifest, "format": 1}, values

    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    for user in ("alice", "bob"):
        s.add_user(user)
    with monkeypatch.context() as m:
        m.setattr(signal, "split", old_split)
        payload = encrypt_document(s, document, "old.pdf")
    _, _, manifest = s.document(payload.doc_id.hex)
    assert manifest["format"] == 1 and "decimals" not in manifest
    copy = decrypt_document(payload, s.credentials()["bob"])
    written = signal.signal_values(copy)
    # Whole-number originals: today's rule would write 3 decimals at k = 1
    assert {signal.written_decimals(v.written) for v in written if v.k == 1} >= {6}
    assert all(
        signal.written_decimals(v.written) <= signal.decimals_for(v.k) for v in written
    )
    result = trace_document(s, copy, epsilon=1e-7)
    assert result.accused == ["bob"]
    assert result.scores["bob"] == pytest.approx(1, abs=1e-4)
