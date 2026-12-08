"""Broadcaster: the grid dither (DECISIONS.md C9) and input checks."""

import statistics
import warnings

import pytest

from conftest import (
    SMALL_CONFIG,
    glyph_document,
    make_pdf,
    round_operands,
    text_document,
)
from stat_bounds import CHECK_FAILURE, Z, rel_std_of_std
from ldw import (
    Store,
    UntraceableDocumentWarning,
    decrypt_document,
    encrypt_document,
    signal,
    trace_document,
)


def test_dither_survives_rounding_to_the_original_grid(store):
    # Three times the standard document (M = 3,672 values): at sigma_w = 0.05
    # the standard one (M = 1,224) leaves the leaker only 1.34 +- 0.16 times
    # its operand threshold (150 runs, min 0.97, 1 miss; DECISIONS.md A15,
    # C9), under 3 std, and the margin grows as sqrt(M)
    document = text_document(pages=36)
    payload = encrypt_document(store, document, "dithered.pdf", dither=1.0)
    meta = store.documents()[payload.doc_id.hex]
    assert meta["dither"] == 1.0
    copy = decrypt_document(payload, store.credentials()["bob"])
    # The layout moves by the dither (|d| <= 0.5 pt) plus the watermark
    _, original, _ = store.document(payload.doc_id.hex)
    _, _, clean = signal.split(document)
    shifts = [a - b for a, b in zip(original, clean)]
    assert max(abs(s) for s in shifts) <= 0.5
    # Uniform values (kurtosis 1.8): the sample std's relative spread is ~0.7%
    tolerance = Z * rel_std_of_std(len(shifts), kurtosis=1.8)
    assert statistics.pstdev(shifts) == pytest.approx(1 / 12**0.5, rel=tolerance)
    # Rounding back to whole units no longer recovers the clean layout: the
    # leaker's watermark survives in the operand domain, and the per-trace
    # threshold narrows with the rounding noise (A15), so the leaker is
    # accused (DECISIONS.md C9, EVALUATION.md X5). Measured over 200 runs
    # (2026-10-23, sigma_w = 0.05, epsilon = CHECK_FAILURE, 4 stores): the
    # leaker's operand score has mean 0.056 and std 0.004, its ratio to the
    # operand threshold mean 2.32 and std 0.165 (min 1.93), so it stays above
    # 1 by 8.0 std; even if the std estimated from 200 runs is Z standard
    # errors (Z * rel_std_of_std(200) = 27%) too low, by 1.32 / (0.165 * 1.27)
    # = 6.3 std > Z (F9). (The absolute domain does not accuse: ratio 0.35 +- 0.18.)
    # Innocent users are accused with probability at most epsilon (F9)
    result = trace_document(
        store, round_operands(copy), doc_id=payload.doc_id.hex, epsilon=CHECK_FAILURE
    )
    assert result.accused == ["bob"]


def test_dither_is_validated(store, document):
    for bad in (-0.1, 11.0):
        with pytest.raises(ValueError):
            encrypt_document(store, document, dither=bad)


def test_a_document_without_coordinates_is_rejected(store):
    with pytest.raises(
        ValueError, match="no layout coordinates to watermark.*cannot carry a watermark"
    ):
        encrypt_document(store, make_pdf([b"0 0 m 100 100 l S"]))


def test_dither_is_off_by_default(store, document):
    """C9: without a dither the stored original is the Signal itself."""
    payload = encrypt_document(store, document, "plain.pdf")
    assert store.documents()[payload.doc_id.hex]["dither"] == 0
    _, original, _ = store.document(payload.doc_id.hex)
    assert original == signal.split(document)[2]


def test_dither_offsets_are_fresh_and_not_stored(store, document, monkeypatch):
    """Two dithered encryptions use different offsets (CSPRNG), and the
    offsets d themselves are in no stored file (only m + d is, C9).

    The exact d is recorded from the generator: recomputing it as
    (m + d) - m loses its low bits to rounding, so a store that kept d would
    not contain those bytes."""
    import random
    import struct

    drawn: list[float] = []

    class Recording(random.SystemRandom):
        def uniform(self, a, b):
            drawn.append(super().uniform(a, b))
            return drawn[-1]

    monkeypatch.setattr(random, "SystemRandom", Recording)
    count = len(signal.split(document)[2])
    payloads = []
    for _ in range(2):
        payloads.append(encrypt_document(store, document, "d.pdf", dither=1.0))
        assert len(drawn) == count * len(payloads)
    originals = [store.document(p.doc_id.hex)[1] for p in payloads]
    assert originals[0] != originals[1]
    for i, payload in enumerate(payloads):
        # The first 16 offsets, as binary doubles (either byte order) and as
        # text: a random 8-byte or 17-digit pattern turns up by chance in a
        # few hundred KB with probability ~1e-13 or less
        offsets = drawn[i * count : i * count + 16]
        patterns = [struct.pack(f, d) for d in offsets for f in ("<d", ">d")]
        patterns += [repr(d).encode() for d in offsets]
        folder = store.path / "documents" / payload.doc_id.hex
        for path in folder.iterdir():
            data = path.read_bytes()
            for pattern in patterns:
                assert pattern not in data, path.name


def test_dither_limits(store, document):
    """A in [0, 10] pt: NaN and infinity are rejected, 10 is accepted."""
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ValueError):
            encrypt_document(store, document, dither=bad)
    payload = encrypt_document(store, document, "ten.pdf", dither=10.0)
    assert store.documents()[payload.doc_id.hex]["dither"] == 10.0


TINY = b"BT /F1 12 Tf 72 700 Td (x) Tj ET"  # two Signal values, as the corpus scan


def test_tiny_document_warns_and_still_round_trips(store):
    # A-priori threshold for M = 2, n = 4, epsilon = 1e-6: sqrt(2 ln(4e6)) *
    # sqrt((1 + 1/8) / 2) = 4.1 >= 1, so no leak of it could accuse anyone (D14)
    with pytest.warns(UntraceableDocumentWarning, match="could never accuse"):
        payload = encrypt_document(store, make_pdf([TINY]))
    copy = decrypt_document(payload, store.credential("bob"))
    assert signal.count(copy) == 2


def test_ordinary_document_does_not_warn(store, document):
    # M = 1,224: estimate 0.17
    with warnings.catch_warnings():
        warnings.simplefilter("error", UntraceableDocumentWarning)
        encrypt_document(store, document)


def test_warning_counts_at_least_one_user(tmp_path):
    # A store with no users yet: the estimate uses n = 1 instead of failing
    empty = Store.create(tmp_path / "s", SMALL_CONFIG)
    with pytest.warns(UntraceableDocumentWarning, match=r"with 1 user\(s\)"):
        encrypt_document(empty, make_pdf([TINY]))


def test_baseline_zeros_are_not_encrypted(store):
    """C14: the broadcaster encrypts, stores and counts only the Signal: the
    record, the stored original and the manifest have M = walk values -
    baseline zeros, and the D14 warning counts M. A one-line glyph document
    (a line of 3 glyphs and the scaled line: 9 Signal values, 5 zeros) warns
    with M = 9 (estimate 1.9 for 4 users)."""
    pdf = glyph_document(pages=1, lines=1, glyphs=3)
    with pytest.warns(UntraceableDocumentWarning, match="only 9 layout values"):
        payload = encrypt_document(store, pdf, "glyphs.pdf")
    record, original, manifest = store.document(payload.doc_id.hex)
    _, split_manifest, values = signal.split(pdf)
    assert manifest == split_manifest
    assert manifest["format"] == signal.MANIFEST_FORMAT == 4
    assert original == values
    assert record.length == manifest["count"] == len(values) == 9
    assert len(manifest["baseline_zeros"]) == 5
    assert signal.count(pdf) == 14
