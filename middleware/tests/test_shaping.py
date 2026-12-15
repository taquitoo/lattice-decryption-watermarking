"""Perceptual shaping (DECISIONS.md C13): the classes, the maps, a shaped copy
and its trace."""

import hashlib
import io
import json
import math
import warnings
from pathlib import Path

import pikepdf
import pytest

from conftest import drop_pages, make_pdf, text_document
from stat_bounds import CHECK_FAILURE, DECODING_ERROR, leaker_score_band
from ldw import (
    ShapingWithDitherWarning,
    UntraceableDocumentWarning,
    decrypt_document,
    encrypt_document,
    shaping,
    signal,
    trace_document,
)

ROOT = Path(__file__).resolve().parents[2]
CORPUS = json.loads((ROOT / "corpus" / "manifest.json").read_text())["documents"]

# SHA-256 of the comma-joined classes X15 measured (the classes saved in
# build/evaluation/X15 of the run in build/worktrees/perceptual-render, glyph-y from maps 9-10's
# flags, 2026-11-15): shaping.classify must reproduce them exactly, so X15's
# measurements hold for this module. On all 84 X15 documents it did (2026-11-15).
X15_CLASSES = {
    "latex-article": "182d895ba9b60a85c46216c3cc48ef9b62738dc8cdc32dd823a09507af84d4a1",
    "xelatex-cjk": "d54c1c7cedac539c09348d27d3976fb49cbad424f29fcb45494b22e9c7466b88",
    "lualatex-a0": "18609e0630daa2c66b951477e0be62cab0c6c92f9518ccff867c6f59f83d33b7",
    "writer-report": "717b9282939c2e313675f81d30e90ceedd3d18315f1fdf5d8cb30ec9fc3d65c2",
    "chromium-page": "160b827d05a38fbd5e11b0eb5d04ae5e9cf408c5584bbf20495f4cd23921da02",
    "cairo-slides": "4e1b30db9be8479c0d683767734c88216dcc51c93ad98bd7a8984c1d61ddc48b",
    "gs-redistilled": "082c748b17dc8209855e452163f32ed6321680bc3b1961dbb2e1ac6181fffd07",
    "PIC": "d70ccbbeec9b3821b49fcb3764cf209f172f31460185a262d842b1745f56a328",
    "reportlab-integer": "97ed2c74873fe07de1c67fb0b5a4671a0764c8a6baa7f1956bac41ee426d503c",
}


def _pdf(name: str) -> bytes:
    if name == "PIC":
        return (ROOT / "docs" / "PIC.pdf").read_bytes()
    return (ROOT / "corpus" / CORPUS[name]["file"]).read_bytes()


def _classes(pdf: bytes) -> list[str]:
    with pikepdf.open(io.BytesIO(pdf)) as p:
        pages = len(p.pages)
    return shaping.classify(signal.signal_values(pdf), pages)


@pytest.mark.parametrize("name", list(X15_CLASSES))
def test_the_classes_are_x15s_on_the_corpus(name):
    classes = _classes(_pdf(name))
    assert set(classes) <= set(shaping.CLASSES)
    digest = hashlib.sha256(",".join(classes).encode()).hexdigest()
    assert digest == X15_CLASSES[name]


def _line(y: float, step: float, positions: int) -> bytes:
    """A text line at y: a first position, then `positions - 1` steps of
    `step` pt (a glyph-positioned line when step is a glyph's width)."""
    ops = [f"BT /F1 10 Tf 72 {y} Td (a) Tj".encode()]
    ops += [f"{step} 0 Td (a) Tj".encode()] * (positions - 1)
    return b" ".join(ops) + b" ET"


def test_glyph_positioned_lines_and_the_other_classes():
    """On a page with a 12 pt leading, a line positioned glyph by glyph (steps
    of about 6 pt, half a leading) has its baselines in glyph-y; lines
    positioned by word (about 40 pt) keep them in inline-y. Line starts on the
    same x are aligned, the positions after them inline, a cm translation is a
    block. The steps differ slightly per line so no x repeats across lines."""
    lines = [_line(700 - 12 * i, (6 if i % 2 else 40) + 0.01 * i, 5) for i in range(8)]
    pdf = make_pdf([b"\n".join([b"q 1 0 0 1 300 300 cm Q", *lines])])
    classes = shaping.classify(signal.signal_values(pdf), 1)
    assert classes[:2] == ["block", "block"]
    for i in range(8):
        pairs = [(2 + 10 * i + 2 * j, 2 + 10 * i + 2 * j + 1) for j in range(5)]
        assert classes[pairs[0][0]] == "aligned-x"  # every line starts at x = 72
        assert {classes[x] for x, _ in pairs[1:]} == {"inline-x"}
        assert {classes[y] for _, y in pairs} == {"glyph-y" if i % 2 else "inline-y"}


def test_named_and_custom_maps():
    name, amp = shaping.amplitudes("map9")
    assert name == "map9" == shaping.DEFAULT_MAP
    assert set(amp) == set(shaping.CLASSES)
    assert amp["leading-y"] == 0.1 and amp["glyph-y"] == 0.05
    assert {a for c, a in amp.items() if c not in ("leading-y", "glyph-y")} == {0.15}
    assert shaping.amplitudes("map9")[1] is not shaping.MAPS["map9"]  # a copy
    name, amp = shaping.amplitudes({"block": 0.3, "aligned-x": 1})
    assert name == "custom" and amp["block"] == 0.3 and amp["aligned-x"] == 1.0
    assert amp["leading-y"] == shaping.SIGMA_W  # the others keep the plain watermark
    for bad, match in [
        ("nope", "unknown shaping map"),
        ({}, "non-empty mapping"),
        ([0.1], "non-empty mapping"),
        ({"page": 0.1}, "unknown class"),
        ({"block": 0.04}, "must be a number"),  # below the plain watermark
        ({"block": 1.01}, "must be a number"),
        ({"block": True}, "must be a number"),
        ({"block": "0.1"}, "must be a number"),
        ({"block": math.nan}, "must be a number"),
    ]:
        with pytest.raises(ValueError, match=match):
            shaping.amplitudes(bad)


def test_kappa_and_the_effective_count():
    assert shaping.kappa(["block", "leading-y"], shaping.MAPS["map9"]) == [
        pytest.approx(3.0),
        pytest.approx(2.0),
    ]
    assert shaping.effective_count([3.0] * 10) == pytest.approx(10)
    # (sum k^2)^2 / sum k^4 for 5 values at kappa 1 and 5 at kappa 3: 2500 / 410
    assert shaping.effective_count([1.0] * 5 + [3.0] * 5) == pytest.approx(2500 / 410)
    assert shaping.effective_count([]) == 0.0


def test_a_manifests_scales_are_checked():
    base = {"format": 2, "count": 2}
    assert shaping.kappa_of(base) is None
    shaped = shaping.shape(base, "custom", {"block": 0.1}, [1.0, 2.0])
    assert shaped["format"] == signal.SHAPED_MANIFEST_FORMAT == 3
    assert shaping.kappa_of(shaped) == [1.0, 2.0]
    with pytest.raises(ValueError, match="shaping in an unshaped format"):
        shaping.kappa_of({**base, "shaping": shaped["shaping"]})
    for entry in (None, {}, {"kappa": [1.0]}, {"kappa": "12"}):
        with pytest.raises(ValueError, match="one kappa per value"):
            shaping.kappa_of({**shaped, "shaping": entry})
    for x in (0.5, 20.5, math.nan, math.inf, True, "2"):
        with pytest.raises(ValueError, match="kappa 1 is"):
            shaping.kappa_of({**shaped, "shaping": {"kappa": [1.0, x]}})
    # C14: format 4 is shaped when it carries "shaping", and stays format 4
    current = {"format": 4, "count": 2, "baseline_zeros": [1]}
    assert shaping.kappa_of(current) is None
    shaped = shaping.shape(current, "custom", {"block": 0.1}, [1.0, 2.0])
    assert shaped["format"] == signal.MANIFEST_FORMAT == 4
    assert shaping.kappa_of(shaped) == [1.0, 2.0]
    with pytest.raises(ValueError, match="one kappa per value"):
        shaping.kappa_of({**shaped, "shaping": {"kappa": [1.0, 2.0, 3.0]}})
    for fmt in (1, 3):
        with pytest.raises(ValueError, match="cannot shape"):
            shaping.shape({"format": fmt, "count": 2}, "custom", {}, [1.0, 1.0])


@pytest.fixture(scope="module")
def shaped(store):
    """The standard-sized document encrypted with map9, and bob's copy."""
    document = text_document()
    payload = encrypt_document(store, document, "shaped.pdf", shape="map9")
    copy = decrypt_document(payload, store.credentials()["bob"])
    return document, payload, copy


def test_a_shaped_copy_carries_kappa_times_the_watermark(store, shaped):
    """Dividing by kappa and multiplying back distorts nothing (TODO.md): each
    written position is the original plus kappa times bob's watermark, up to
    the written rounding (C7: half a step of 0.001 pt for these whole-number
    originals, each position within half a step with error feedback) and the
    scheme's decoding error (stat_bounds.DECODING_ERROR, times kappa <= 3)."""
    document, payload, copy = shaped
    doc_id = payload.doc_id.hex
    record, original, manifest = store.document(doc_id)
    kappas = shaping.kappa_of(manifest)
    assert manifest["shaping"]["map"] == "map9"
    assert kappas == shaping.kappa(_classes(document), shaping.MAPS["map9"])
    assert sorted({round(k, 9) for k in kappas}) == [2.0, 3.0]
    w = store.engine.expected_watermark(record, store.user_key("bob"), store.master_key)
    leaked = signal.extract(copy, manifest)
    for p, m, k, x in zip(leaked, original, kappas, w):
        assert abs(p - m - k * x) <= 0.0005 + k * DECODING_ERROR
    # The same layout as the unshaped writer gives for m + kappa w
    unshaped = {k: v for k, v in manifest.items() if k != "shaping"}
    plain = signal.inject(
        signal.split(document)[0],
        {**unshaped, "format": signal.MANIFEST_FORMAT},
        [m + k * x for m, k, x in zip(original, kappas, w)],
    )
    again = signal.extract(plain, unshaped | {"format": signal.MANIFEST_FORMAT})
    assert max(abs(a - b) for a, b in zip(again, leaked)) <= 0.001 + 1e-8


def test_values_at_the_edges_survive_shaping(store):
    """The largest kappa (20, 1 pt RMS) on values at the no-wrap edge of the
    coarse offsets (C3: |p - o| up to 1024), beyond them, and near 0."""
    xs = [1023.999, -1023.999, 1024.5, 5000.25, 0.0, 0.001]
    content = b" ".join(f"q 1 0 0 1 {x} {-x} cm Q".encode() for x in xs)
    pdf = make_pdf([content])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UntraceableDocumentWarning)  # 12 values
        payload = encrypt_document(store, pdf, "edges.pdf", shape={"block": 1.0})
    copy = decrypt_document(payload, store.credentials()["alice"])
    record, original, manifest = store.document(payload.doc_id.hex)
    assert shaping.kappa_of(manifest) == [20.0] * 12
    w = store.engine.expected_watermark(
        record, store.user_key("alice"), store.master_key
    )
    leaked = signal.extract(copy, manifest)
    for p, m, x in zip(leaked, original, w):
        assert abs(p - m - 20 * x) <= 0.0005 + 20 * DECODING_ERROR


def test_the_leaker_of_a_shaped_copy_is_accused(store, shaped):
    _, payload, copy = shaped
    result = trace_document(store, copy)
    assert result.doc_id == payload.doc_id.hex
    assert result.shaping == "map9"
    assert result.accused == ["bob"]
    # A leaker's score is 1 up to the rounding (C7: 0.001 pt steps); sigma_w =
    # 0.05, the smallest amplitude, gives the widest band
    band = leaker_score_band(result.coordinates, 0.001)
    assert abs(result.scores["bob"] - 1) <= band
    assert abs(result.operand_scores["bob"] - 1) <= band
    for user, score in result.scores.items():
        if user != "bob":
            assert score < result.threshold
            assert result.operand_scores[user] < result.operand_threshold


def test_the_leaker_of_an_aligned_shaped_copy_scores_one(store, shaped):
    """C13 with D18: a shaped copy without its last page is aligned, and its
    trace uses each stored value's own kappa: bob's score is 1 up to the
    rounding (C7) in both domains, as for a whole shaped copy."""
    _, payload, copy = shaped
    leak = drop_pages(copy, [11])
    result = trace_document(store, leak, epsilon=CHECK_FAILURE)
    assert result.doc_id == payload.doc_id.hex and result.aligned is not None
    assert result.shaping == "map9" and result.accused == ["bob"]
    band = leaker_score_band(result.aligned, 0.001)
    assert abs(result.scores["bob"] - 1) <= band
    assert abs(result.operand_scores["bob"] - 1) <= band


def test_unshaped_documents_are_unchanged(store, payload, copies):
    _, _, manifest = store.document(payload.doc_id.hex)
    assert manifest["format"] == signal.MANIFEST_FORMAT and "shaping" not in manifest
    assert shaping.kappa_of(manifest) is None
    assert trace_document(store, copies["carol"]).shaping is None


def test_shaping_with_the_dither_warns_and_encrypts(store):
    with pytest.warns(ShapingWithDitherWarning, match="not advised"):
        payload = encrypt_document(
            store, text_document(pages=2), "both.pdf", dither=1.0, shape="map9"
        )
    _, _, manifest = store.document(payload.doc_id.hex)
    assert manifest["format"] == signal.MANIFEST_FORMAT and "shaping" in manifest
    with warnings.catch_warnings():
        warnings.simplefilter("error", ShapingWithDitherWarning)
        encrypt_document(store, text_document(pages=2), "dither.pdf", dither=1.0)
        encrypt_document(store, text_document(pages=2), "shape.pdf", shape="map9")


def test_the_untraceable_warning_counts_what_a_shaped_document_is_worth(store):
    """An uneven map is worth M_eff < M values (D14 uses it): 40 values at
    kappa 1 and 4 at 20 are worth (40 + 1600)^2 / (40 + 640000) = 4.2, so the
    estimate warns (about 2.8 with 4 users) where the plain 44 values do not
    (0.88)."""
    lines = b"\n".join(_line(700 - 12 * i, 40, 1) for i in range(20))
    blocks = b" ".join(b"q 1 0 0 1 10 10 cm Q" for _ in range(2))
    pdf = make_pdf([lines + b"\n" + blocks])
    with pytest.warns(UntraceableDocumentWarning, match=r"44 layout values \(worth 4 "):
        encrypt_document(store, pdf, "small.pdf", shape={"block": 1.0})
    with warnings.catch_warnings():
        warnings.simplefilter("error", UntraceableDocumentWarning)
        encrypt_document(store, pdf, "plain.pdf")


def test_a_bad_map_is_refused_before_anything_is_stored(store):
    before = len(store.documents())
    with pytest.raises(ValueError, match="unknown class"):
        encrypt_document(store, text_document(pages=1), "x.pdf", shape={"x": 0.1})
    assert len(store.documents()) == before


def test_a_shaped_document_with_baseline_zeros(store):
    """C13 with C14: the classes are computed over the whole walk (the
    baseline zeros shape the lines the classifier sees), a kappa is kept for
    each Signal value only, the manifest is format 4 with "shaping", every
    copy writes the zeros as 0 and carries kappa times the watermark, and the
    leaker is accused (epsilon = CHECK_FAILURE)."""
    from conftest import glyph_document
    from stat_bounds import CHECK_FAILURE

    pdf = glyph_document()
    payload = encrypt_document(store, pdf, "glyphs-shaped.pdf", shape="map9")
    record, original, manifest = store.document(payload.doc_id.hex)
    assert manifest["format"] == signal.MANIFEST_FORMAT
    assert manifest["shaping"]["map"] == "map9"
    kappas = shaping.kappa_of(manifest)
    walk = shaping.kappa(_classes(pdf), shaping.MAPS["map9"])
    assert kappas == [walk[i] for i in signal.signal_slots(manifest)]
    assert len(kappas) == len(original) == 1096
    copy = decrypt_document(payload, store.credentials()["carol"])
    written = signal.signal_values(copy)
    assert all(written[i].written == 0 for i in manifest["baseline_zeros"])
    w = store.engine.expected_watermark(
        record, store.user_key("carol"), store.master_key
    )
    leaked = signal.extract(copy, manifest)
    for p, m, k, x in zip(leaked, original, kappas, w):
        assert abs(p - m - k * x) <= 0.0005 + k * DECODING_ERROR
    result = trace_document(store, copy, epsilon=CHECK_FAILURE)
    assert result.accused == ["carol"] and result.shaping == "map9"
    band = leaker_score_band(result.coordinates, 0.001)
    assert abs(result.scores["carol"] - 1) <= band
