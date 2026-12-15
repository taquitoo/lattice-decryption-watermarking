"""The test corpus (DECISIONS.md F7): real PDFs from real producers, checked
against corpus/manifest.json and run through the whole pipeline."""

from __future__ import annotations

import importlib.util
import json
import re
import statistics
from pathlib import Path

import pymupdf
import pytest

from ldw import decrypt_document, encrypt_document, signal, trace_document
from stat_bounds import CHECK_FAILURE, leaker_score_band

CORPUS = Path(__file__).resolve().parents[2] / "corpus"
MANIFEST = json.loads((CORPUS / "manifest.json").read_text())
DOCUMENTS = MANIFEST["documents"]
# Documents with enough layout values to trace (the scan has only 2)
WATERMARKED = [n for n, d in DOCUMENTS.items() if d["signal_count"] > 50]
# Documents with a class whose decimals the clamps of C7 change: whole
# numbers get at least a 0.001 pt step (ReportLab, the scan, XeTeX's and
# Ghostscript's cm), Chromium's 7 decimals at most the C7 step
CLAMPED = {
    "reportlab-integer",
    "scan",
    "gs-redistilled",
    "chromium-page",
    "xelatex-cjk",
}
# Documents of several ciphertext blocks take seconds each: slow tier (F8)
SLOW = {n for n, d in DOCUMENTS.items() if d["blocks"] > 1}


def _tiered(names: list[str]) -> list:
    return [pytest.param(n, marks=pytest.mark.slow) if n in SLOW else n for n in names]


def _load_describe():
    spec = importlib.util.spec_from_file_location(
        "corpus_manifest", CORPUS / "manifest.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.describe


def _pdf(name: str) -> bytes:
    return (CORPUS / DOCUMENTS[name]["file"]).read_bytes()


def _decoded_streams(pdf_bytes: bytes) -> list[bytes]:
    """Every stream's decoded data, in object order."""
    import io

    import pikepdf

    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        return [
            obj.read_bytes() for obj in pdf.objects if isinstance(obj, pikepdf.Stream)
        ]


def _text(pdf_bytes: bytes) -> str:
    """All text without whitespace: a 0.05 pt shift can move PyMuPDF's space
    heuristic next to superscripts, but never the glyphs (CLAUDE.md)."""
    with pymupdf.open(stream=pdf_bytes) as doc:
        return re.sub(r"\s+", "", "".join(page.get_text() for page in doc))


def test_the_corpus_covers_what_it_should():
    assert MANIFEST["fingerprint_format"] == signal.FINGERPRINT_FORMAT
    features = {f for d in DOCUMENTS.values() for f in d["features"]}
    for needed in ("two columns", "tables", "reused Form XObject", "CJK text"):
        assert needed in features
    assert any(d["offsets"] for d in DOCUMENTS.values())  # beyond +-1024 pt
    assert any(d["blocks"] > 1 for d in DOCUMENTS.values())  # several blocks
    assert any(DOCUMENTS[n]["integer_fraction"] == 1 for n in WATERMARKED)
    # Large operand units (font size in Tm): written with up to 7 decimals (C7)
    assert any(DOCUMENTS[n]["k"]["max"] >= 30 for n in WATERMARKED)
    fingerprints = [DOCUMENTS[n]["fingerprint"] for n in WATERMARKED]
    assert len(set(fingerprints)) == len(fingerprints)


@pytest.mark.parametrize("name", _tiered(list(DOCUMENTS)))
def test_each_pdf_matches_the_manifest(name):
    """What the traversal finds in a real document (count, units, offsets,
    chains, fingerprint) is pinned: a change shows up here first."""
    import hashlib

    entry = DOCUMENTS[name]
    data = _pdf(name)
    assert hashlib.sha256(data).hexdigest() == entry["sha256"]
    describe = _load_describe()
    found = describe(data)
    for key, value in found.items():
        assert value == entry[key], key


@pytest.mark.parametrize("name", _tiered(list(DOCUMENTS)))
def test_the_read_only_walk_reads_what_the_full_walk_does(name):
    """signal.read and signal.shapes walk each content stream in place and keeps only the
    slots (memory bounded by the largest stream, not the document): its
    fingerprint, positions and chains equal those of the full walk that
    split and signal_values use, value for value."""
    data = _pdf(name)
    layout = signal.read(data)
    values = signal.signal_values(data)
    assert layout.positions == [v.point for v in values]
    assert layout.chains == [v.prev for v in values]
    assert (
        layout.fingerprint == signal.fingerprint(data) == DOCUMENTS[name]["fingerprint"]
    )
    # The slot shapes (D18), from the read-only walk, are the full walk's
    # slots: operator, operand, k and the chain link as a distance back
    tokens = [t for s in signal.shapes(data)["streams"] for t in s["tokens"]]
    assert tokens == [
        f"{v.operator} {v.position} {v.k:.9g} "
        + ("-" if v.prev is None else str(v.index - v.prev))
        for v in values
    ]


@pytest.mark.parametrize("name", _tiered(WATERMARKED))
def test_split_and_inject_restore_the_syntax(name):
    data = _pdf(name)
    syntax, manifest, values = signal.split(data)
    restored = signal.inject(syntax, manifest, values)
    # Same content, not the same bytes: pikepdf may reorder a rewritten
    # stream's dictionary keys (seen with Chromium's output)
    assert _decoded_streams(signal.split(restored)[0]) == _decoded_streams(syntax)
    assert signal.extract(restored, manifest) == pytest.approx(
        values, abs=20 * signal.WRITE_STEP
    )
    assert _text(restored) == _text(data)


@pytest.mark.parametrize("name", _tiered(list(DOCUMENTS)))
def test_copies_follow_the_originals_decimals_per_class(name):
    """C7 on real producers: per operator class, a copy writes no more
    decimals than the original, except where the clamps act: a class the
    original writes too coarsely for a 0.001 pt step (ReportLab's and the
    scan's whole numbers, Ghostscript's whole-number cm at k < 1) gets just
    enough decimals for that step, and one written finer than the C7 step
    (Chromium's 7 decimals) gets the C7 step. Every position is within half
    its step of the decrypted one (error feedback). A seeded stand-in
    watermark of sigma_w = 0.05 pt replaces the engine (deterministic)."""
    import random

    data = _pdf(name)
    syntax, manifest, values = signal.split(data)
    original = signal.class_decimals(signal.signal_values(data))
    assert manifest["decimals"] == original == DOCUMENTS[name]["decimals"]
    rng = random.Random(3)
    noisy = [v + rng.gauss(0, 0.05) for v in values]
    copy = signal.inject(syntax, manifest, noisy)
    written = signal.signal_values(copy)
    # the targets by walk index; a baseline zero (C14) is written 0
    points = {
        w: x + float(manifest["offsets"].get(str(i), 0))
        for i, (w, x) in enumerate(zip(signal.signal_slots(manifest), noisy))
    }
    clamped = set()
    for v in written:
        c = signal.operator_class(v.operator)
        d = signal.matched_decimals(v.k, original[c])
        assert signal.written_decimals(v.written) <= d
        if v.index not in points:
            assert v.written == 0
            continue
        assert abs(v.point - points[v.index]) <= v.k * 10.0**-d / 2 + 1e-9
        if d != original[c]:
            clamped.add(c)
            # Only a clamp moves the decimals away from the original's
            step = v.k * 10.0 ** -original[c]
            assert step > signal.MAX_WRITE_STEP or d == signal.decimals_for(v.k)
    copied = signal.class_decimals(written)
    for c, d in copied.items():
        if c not in clamped:
            assert d <= original[c], c
    assert bool(clamped) == (name in CLAMPED), clamped


@pytest.mark.parametrize("name", _tiered(WATERMARKED))
def test_a_leaked_copy_is_traced_to_its_user(store, name):
    data = _pdf(name)
    payload = encrypt_document(store, data, f"{name}.pdf")
    copy = decrypt_document(payload, store.credentials()["bob"])
    assert _text(copy) == _text(data)
    # An innocent user is accused with probability at most epsilon (A15, F9).
    # The leaker scores 1 + delta, where delta comes from the written
    # rounding (C7): every step is at most MAX_WRITE_STEP, and |delta| <
    # band = leaker_score_band(M, MAX_WRITE_STEP) fails with probability below
    # 1e-7 (stat_bounds; measured: |delta| up to 1.7e-3 on xelatex-cjk, M =
    # 82, inside its band of 4.9e-3). Bob is then accused exactly when a
    # threshold is below 1, which is checked outside the guard band around 1:
    # a threshold landing in the band (tau's density near 1 is about 1 for
    # lualatex-a0, M = 56, so ~1% of runs there, far less for larger M) is
    # simply not checked, and the identity can no longer fail by chance.
    # Every document with at least 200 values must be traceable (there tau is
    # about 6.1 sqrt(1.125 / M) < 0.46, and D's relative std, about
    # sqrt(3.3 / M) < 13%, keeps it below 1 by more than 5 std)
    result = trace_document(store, copy, epsilon=CHECK_FAILURE)
    assert result.doc_id == payload.doc_id.hex
    assert set(result.accused) <= {"bob"}
    band = leaker_score_band(DOCUMENTS[name]["signal_count"], signal.MAX_WRITE_STEP)
    assert abs(result.scores["bob"] - 1) < band
    thresholds = [result.threshold]
    if result.operand_threshold is not None:
        assert abs(result.operand_scores["bob"] - 1) < band
        thresholds.append(result.operand_threshold)
    if min(thresholds) < 1 - band:
        assert "bob" in result.accused
    elif min(thresholds) > 1 + band:
        assert "bob" not in result.accused
    if DOCUMENTS[name]["signal_count"] >= 200:
        assert result.accused == ["bob"]


def test_large_operand_units_shift_by_points_not_units(store):
    """cairo-slides sets the font size in Tm, so its Td operands are in units
    of 8-40 pt. Normalized by k (C2), they move by sigma_w in points like the
    values in unscaled spaces, not k times more, and each is written with
    at most the C7 decimals of its unit."""
    data = _pdf("cairo-slides")
    payload = encrypt_document(store, data, "cairo-slides.pdf")
    copy = decrypt_document(payload, store.credentials()["carol"])
    shifts = [
        p1 - p0
        for p0, p1 in zip(signal.read(data).positions, signal.read(copy).positions)
    ]
    values = signal.signal_values(copy)
    for v in values:
        assert -v.written.as_tuple().exponent <= signal.decimals_for(v.k)
    large = [s for s, v in zip(shifts, values) if v.k > 5]
    unit = [s for s, v in zip(shifts, values) if v.k == 1]
    assert len(large) > 250 and len(unit) > 40
    # sigma_w = 0.050 pt at the test parameters (calibrated; measured 0.0501,
    # test_client).
    # The sample variance of n slots with kurtosis 3(1 + 1/l) is about
    # chi-square with nu = 2n/(kurtosis - 1) degrees of freedom over nu
    # (nu = 37 for the 44 k = 1 values): sigma / sigma_w falls below 0.4 with
    # probability 1.1e-9 and above 2 with 3e-15 (a single slot cannot carry
    # it either: P(v z^2 > 132) ~ e^-46), less for larger groups (F9).
    # Unnormalized shifts would be 8-40 times larger
    for group in (large, unit):
        sigma = statistics.pstdev(group)
        assert 0.4 * 0.05 < sigma < 2 * 0.05


def test_the_same_form_xobject_is_drawn_more_than_once():
    """latex-article reuses one Form XObject: the traversal visits it once
    (DECISIONS.md C5), however many times it is drawn."""
    import io

    import pikepdf

    draws: dict[str, int] = {}
    with pikepdf.open(io.BytesIO(_pdf("latex-article"))) as pdf:
        for page in pdf.pages:
            forms = {
                str(name)
                for name, x in page.Resources.get("/XObject", {}).items()
                if x.get("/Subtype") == "/Form"
            }
            for operands, operator in pikepdf.parse_content_stream(page):
                if str(operator) == "Do" and str(operands[0]) in forms:
                    key = str(operands[0])
                    draws[key] = draws.get(key, 0) + 1
    assert draws and max(draws.values()) > 1


def test_an_image_only_scan_has_nothing_to_trace(store):
    """A scanned page carries only the image's placement (2 values): it can be
    encrypted, but the threshold is far above 1, so the leaker (score ~1) can
    never be accused, and the trace says so. The per-trace threshold holds
    for any number of values (A15), so an innocent user is accused with
    probability at most epsilon = CHECK_FAILURE (F9). (With the a-priori
    Gaussian threshold, an innocent score crossed it about 1.5% of the time
    here.)"""
    data = _pdf("scan")
    assert DOCUMENTS["scan"]["signal_count"] == 2
    payload = encrypt_document(store, data, "scan.pdf")
    copy = decrypt_document(payload, store.credentials()["bob"])
    result = trace_document(store, copy, epsilon=CHECK_FAILURE)
    assert result.threshold > 1 and result.untraceable
    assert result.accused == []
