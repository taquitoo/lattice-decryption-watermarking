"""Broadcaster: the grid dither (DECISIONS.md C9) and input checks."""

import statistics

import pytest

from conftest import make_pdf, round_operands
from ldw import (
    decrypt_document,
    encrypt_document,
    signal,
    trace_document,
)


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


def test_a_document_without_coordinates_is_rejected(store):
    with pytest.raises(ValueError, match="no layout coordinates"):
        encrypt_document(store, make_pdf([b"0 0 m 100 100 l S"]))
