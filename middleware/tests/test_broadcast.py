"""Broadcaster: input checks, the untraceable-document warning (DECISIONS.md
D14) and the Signal it encrypts (C14)."""

import warnings

import pytest

from conftest import SMALL_CONFIG, glyph_document, make_pdf
from ldw import (
    Store,
    UntraceableDocumentWarning,
    decrypt_document,
    encrypt_document,
    signal,
)


def test_a_document_without_coordinates_is_rejected(store):
    with pytest.raises(
        ValueError, match="no layout coordinates to watermark.*cannot carry a watermark"
    ):
        encrypt_document(store, make_pdf([b"0 0 m 100 100 l S"]))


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
