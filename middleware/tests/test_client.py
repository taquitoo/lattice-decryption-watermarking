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
    Store,
    decrypt_document,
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
            dx.append(x1 - x0)
            dy.append(y1 - y0)
        # Absolute positions move by sigma_w ~ 0.08 pt (N = 2048, Delta = 2^40)
        # in both axes: relative Td chains do not accumulate noise (C8)
        for shifts in (dx, dy):
            # sigma_w = 0.0835 at these parameters (CalibrateScale); a sample
            # std over n shifts varies by rel_std_of_std (~2.5%), so the
            # window is more than 10 of those wide (F9)
            sigma = statistics.pstdev(shifts)
            spread = Z * rel_std_of_std(len(shifts), slot_kurtosis())
            assert 0.05 < sigma < 0.12
            # The per-slot variance is a scale mixture (a chi-square with 2l
            # degrees of freedom given e1), so the largest shift has heavy
            # tails (0.50 pt seen 1 run in ~70): bound it for 8 such checks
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
