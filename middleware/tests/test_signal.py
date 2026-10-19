"""Signal/Syntax split: which values are Signal, their units, and round trips."""

import io
from decimal import Decimal

import pikepdf
import pymupdf
import pytest

from conftest import (
    insert_noop,
    make_pdf,
    resave_stripped,
    text_document,
    word_origins,
)
from ldw import signal

TEXT = b"BT /F1 10 Tf 3 4 Td (x) Tj ET"


def assert_round_trip(pdf_bytes):
    """Injecting the original Signal back restores every word position."""
    syntax, manifest, values = signal.split(pdf_bytes)
    assert all(v == 0 for v in signal.extract(syntax, manifest)) or not values
    restored = signal.inject(syntax, manifest, values)
    before, after = word_origins(pdf_bytes), word_origins(restored)
    assert [w[0] for w in before] == [w[0] for w in after]
    for (_, x0, y0), (_, x1, y1) in zip(before, after):
        assert x1 == pytest.approx(x0, abs=1e-4)
        assert y1 == pytest.approx(y0, abs=1e-4)
    assert signal.extract(restored, manifest) == pytest.approx(values, abs=1e-5)
    return values, manifest


def test_pymupdf_document():
    doc = pymupdf.open()
    for p in range(2):
        page = doc.new_page()
        for i in range(5):
            page.insert_text((72, 72 + 20 * i), f"page {p} line {i}", fontsize=11)
    values, _ = assert_round_trip(doc.tobytes())
    assert len(values) == 20


def test_syntax_hides_positions():
    pdf = make_pdf([b"BT /F1 10 Tf 1 0 0 1 200 500 Tm (hello) Tj ET"])
    syntax, _, values = signal.split(pdf)
    assert values == [200, 500]
    ((_, x, _),) = word_origins(syntax)
    assert x == pytest.approx(0, abs=1e-3)


def test_scaled_text_space_is_normalized_to_points():
    pdf = make_pdf([b"BT /F1 1 Tf 12 0 0 12 100 700 Tm (A) Tj 0 -1.5 Td (B) Tj ET"])
    values, _ = assert_round_trip(pdf)
    # Tm e, f in user space (k = 1); Td in 12-pt text space units (k = 12)
    assert values == pytest.approx([100, 700, 0, -18])


def test_text_line_chains_are_absolute():
    pdf = make_pdf(
        [b"BT /F1 10 Tf 72 740 Td (a) Tj 0 -13 Td (b) Tj 5 -13 Td (c) Tj ET"]
    )
    syntax, manifest, values = signal.split(pdf)
    # Each Td is encoded as the line's position since BT, not as the step (C8)
    assert values == pytest.approx([72, 740, 72, 727, 77, 714])
    # Noise on one line's position does not move the lines after it
    moved = signal.inject(syntax, manifest, [72, 740, 72.5, 727, 77, 714])
    xs = [x for _, x, _ in word_origins(moved)]
    assert xs == pytest.approx([72, 72.5, 77], abs=1e-4)


def test_td_leading_stays_in_syntax():
    pdf = make_pdf([b"BT /F1 10 Tf 72 740 Td (a) Tj 0 -13 TD (b) Tj T* (c) Tj ET"])
    syntax, _, values = signal.split(pdf)
    # TD's ty sets the leading T* reuses, so only its tx is Signal
    assert values == pytest.approx([72, 740, 72])
    with pymupdf.open(stream=syntax) as doc:
        assert b"0 -13 TD" in doc[0].read_contents()


def test_nested_cm():
    pdf = make_pdf([b"q 2 0 0 2 10 10 cm q 1 0 0 1 5 5 cm " + TEXT + b" Q Q"])
    values, _ = assert_round_trip(pdf)
    assert values == pytest.approx([10, 10, 10, 10, 6, 8])


def test_rotation_keeps_unit_length():
    pdf = make_pdf([b"q 0 1 -1 0 400 100 cm " + TEXT + b" Q"])
    values, _ = assert_round_trip(pdf)
    assert values == pytest.approx([400, 100, 3, 4])


def test_linear_parts_stay_in_syntax():
    pdf = make_pdf([b"q 2 0 0 3 10 20 cm Q"])
    syntax, _, _ = signal.split(pdf)
    with pymupdf.open(stream=syntax) as doc:
        assert b"2 0 0 3 0 0 cm" in doc[0].read_contents()


def test_form_xobject_processed_once():
    pdf = make_pdf(
        [b"q 1 0 0 1 50 50 cm /X1 Do Q /X1 Do", b"/X1 Do"],
        xobjects={"X1": ([2, 0, 0, 2, 0, 0], TEXT)},
    )
    values, _ = assert_round_trip(pdf)
    # page 1: cm (50, 50), then X1's Td scaled by its /Matrix (k = 2); later
    # uses of X1 add nothing
    assert values == pytest.approx([50, 50, 6, 8])


def test_multiple_content_streams():
    pdf = make_pdf([[b"BT /F1 10 Tf 72 700 Td (one) Tj ET", b"q 1 0 0 1 5 5 cm Q"]])
    values, _ = assert_round_trip(pdf)
    assert values == pytest.approx([72, 700, 5, 5])


def test_user_unit():
    pdf = make_pdf([TEXT], user_unit=2.0)
    syntax, _, values = signal.split(pdf)
    assert values == pytest.approx([6, 8])


def test_out_of_range_values_get_coarse_offsets():
    pdf = make_pdf([b"q 1 0 0 1 3000 -2500 cm Q q 1 0 0 1 1000 -1024 cm Q"])
    syntax, manifest, values = signal.split(pdf)
    assert manifest["offsets"] == {"0": 3072.0, "1": -2048.0}
    assert values == pytest.approx([-72, -452, 1000, -1024])
    assert all(abs(v) <= signal.OFFSET_STEP for v in values)
    restored = signal.inject(syntax, manifest, values)
    with pymupdf.open(stream=restored) as doc:
        contents = doc[0].read_contents()
    assert b"1 0 0 1 3000 -2500 cm" in contents


def test_count_and_fingerprint_of_split():
    pdf = text_document(pages=2, lines=3)
    syntax, manifest, values = signal.split(pdf)
    assert signal.count(syntax) == manifest["count"] == len(values) == 16
    fp = signal.fingerprint(pdf)
    assert len(fp) == 64 and int(fp, 16) >= 0
    assert signal.fingerprint(syntax) == fp
    assert signal.read(syntax).fingerprint == fp


def test_same_count_different_documents_have_different_fingerprints():
    # Same number of Signal values, different operator / unit k / chain links
    pairs = [
        (make_pdf([b"q 1 0 0 1 10 20 cm Q"]), make_pdf([b"BT 10 20 Td ET"])),
        (
            make_pdf([b"BT 12 0 0 12 0 0 Tm 1 2 Td ET"]),
            make_pdf([b"BT 10 0 0 10 0 0 Tm 1 2 Td ET"]),
        ),
        (make_pdf([b"BT 1 2 Td 3 4 Td ET"]), make_pdf([b"BT 1 2 Td ET BT 3 4 Td ET"])),
        (text_document(pages=2, lines=3), make_pdf([b"BT 1 2 Td ET"] * 8)),
    ]
    for a, b in pairs:
        assert signal.count(a) == signal.count(b)
        assert signal.fingerprint(a) != signal.fingerprint(b)


def test_fingerprint_survives_resaving_without_metadata():
    syntax, _, _ = signal.split(text_document(pages=3, lines=5))
    with pikepdf.open(io.BytesIO(syntax)) as pdf:
        pdf.docinfo["/Title"] = "a title"
        out = io.BytesIO()
        pdf.save(out)
    titled = out.getvalue()
    resaved = resave_stripped(titled)
    assert resaved != titled
    assert signal.fingerprint(resaved) == signal.fingerprint(syntax)


def test_fingerprint_ignores_an_inserted_noop():
    """The shape covers only what extraction depends on: an invisible "q Q"
    shifts every instruction index but changes no slot (D5)."""
    pdf = text_document(pages=2, lines=3)
    edited = insert_noop(pdf)
    assert signal.fingerprint(edited) == signal.fingerprint(pdf)
    assert signal.extract(edited, signal.split(pdf)[1]) == pytest.approx(
        signal.split(pdf)[2]
    )


def test_structure_mismatch_is_rejected():
    _, manifest, _ = signal.split(text_document(pages=1, lines=3))
    other = text_document(pages=2, lines=3)
    with pytest.raises(ValueError, match="structure"):
        signal.extract(other, manifest)
    syntax, manifest2, values = signal.split(other)
    with pytest.raises(ValueError):
        signal.inject(syntax, manifest2, values[:-1])


def test_written_precision_is_a_fixed_step_in_points():
    """Every written value is rounded to a step in [WRITE_STEP, 10 WRITE_STEP)
    page points, whatever its operand unit k (C7). The rounding is the only
    noise in the linear equations a leaked copy gives in the user key, so the
    step must never fall below MIN_SAFE_STEP (TODO.md, "Key leakage")."""
    pdf = make_pdf(
        [
            b"q 0.01 0 0 0.01 0 0 cm BT /F1 1000 Tf 7200 70000 Td (a) Tj ET Q "
            b"BT /F1 10 Tf 72 700 Td (b) Tj ET "
            b"BT /F1 1 Tf 12 0 0 12 100 600 Tm (c) Tj 0 -1.5 Td (d) Tj ET"
        ]
    )
    syntax, manifest, values = signal.split(pdf)
    noisy = [v + 0.123456789123 * (i + 1) for i, v in enumerate(values)]
    marked = signal.inject(syntax, manifest, noisy)

    written = signal.signal_values(marked)
    assert sorted({v.k for v in written}) == pytest.approx([0.01, 1, 12])
    for v in written:
        assert -v.written.as_tuple().exponent <= signal.decimals_for(v.k)
        step = v.k * 10.0 ** -signal.decimals_for(v.k)
        assert signal.WRITE_STEP * (1 - 1e-9) <= step < 10 * signal.WRITE_STEP
    assert signal.WRITE_STEP >= signal.MIN_SAFE_STEP
    assert signal.extract(marked, manifest) == pytest.approx(
        noisy, abs=20 * signal.WRITE_STEP
    )


def test_format_keeps_integer_digits():
    cases = {
        (720.0, 0): "720",
        (-0.4, 0): "0",
        (-0.0000001, 3): "0",
        (12.5, 3): "12.5",
        (100.0, 2): "100",
        (-3.25, 1): "-3.2",
    }
    for (x, decimals), text in cases.items():
        assert str(signal.format_operand(x, decimals)) == text


def test_unreadable_instructions_are_skipped():
    """Operators the traversal cannot read stay in the Syntax untouched: an
    unmatched Q, a cm or Td with the wrong operands, a space too small for
    WRITE_STEP (C7), and an inline image, which is written back as it was."""
    content = (
        b"Q q 1 0 0 1 10 20 cm Q "
        b"q 0.0000001 0 0 0.0000001 0 0 cm BT 5 5 Td ET Q "
        b"q 1 0 0 1 cm Q "
        b"BT /F1 10 Tf /Name 3 Td 7 8 Td ET "
        b"q 10 0 0 10 0 0 cm BI /W 1 /H 1 /CS /G /BPC 8 ID \x80 EI Q "
        b"q 1 0 0 1 30 40 cm Q"
    )
    pdf = make_pdf([content])
    syntax, manifest, values = signal.split(pdf)
    # cm (10, 20); the tiny cm's own e, f (k = 1), but not its Td (k = 1e-7);
    # the second Td; the cm around the image; the last cm
    assert values == pytest.approx([10, 20, 0, 0, 7, 8, 0, 0, 30, 40])
    restored = signal.inject(syntax, manifest, values)
    assert signal.extract(restored, manifest) == pytest.approx(values)
    with pikepdf.open(io.BytesIO(restored)) as doc:
        items = pikepdf.parse_content_stream(doc.pages[0])
        images = [i for i in items if isinstance(i, pikepdf.ContentStreamInlineImage)]
        assert len(images) == 1
        assert b"\x80 EI" in doc.pages[0].Contents.read_bytes()
        assert str(items[0].operator) == "Q"


def test_operands_are_written_exactly():
    """Every operand is written back with the digits it was read with, also
    below 10^-6 and beyond 15 significant digits, where pikepdf's own
    encoding of a Decimal rounds (1E-7 became 0, a degenerate cm), and every
    watermarked value with the digits format_operand gave it (C7)."""
    content = (
        b"q 0.0000001 0 0 -0.0000009 0 0 cm Q "
        b"q 1 0 0 1 0 0 cm 1234567890123.4567 w Q "
        b"BT /F1 1 Tf 40 0 0 40 0 0 Tm 0.0000003 0 Td ET"
    )
    pdf = make_pdf([content])
    syntax, manifest, values = signal.split(pdf)
    with pikepdf.open(io.BytesIO(syntax)) as doc:
        data = doc.pages[0].Contents.read_bytes()
    assert b"0.0000001 0 0 -0.0000009 0 0 cm" in data
    assert b"1234567890123.4567 w" in data
    # k = 40 gives 7 decimals: a step of 4e-6 pt (C7), here a value of 1.2e-5 pt
    assert values[-2] == pytest.approx(1.2e-5)
    marked = signal.inject(syntax, manifest, values)
    with pikepdf.open(io.BytesIO(marked)) as doc:
        assert b"0.0000003 0 Td" in doc.pages[0].Contents.read_bytes()


def test_resources_inherited_from_the_page_tree():
    """A page without /Resources uses its parent's, Form XObjects included."""
    pdf = make_pdf([b"/X1 Do"], xobjects={"X1": ([1, 0, 0, 1, 0, 0], TEXT)})
    with pikepdf.open(io.BytesIO(pdf)) as doc:
        doc.Root.Pages.Resources = doc.pages[0].obj.Resources
        del doc.pages[0].obj["/Resources"]
        out = io.BytesIO()
        doc.save(out)
    _, _, values = signal.split(out.getvalue())
    assert values == pytest.approx([3, 4])


def test_form_xobject_drawn_at_several_scales_takes_its_first_unit():
    """A Form XObject is walked once, at its first Do, so its values get the
    unit k of that use (C5): drawn first at scale 2 and then at scale 1, its
    Td is normalized with k = 2, and the second use moves half as far in
    points (TODO.md, "Middleware coverage gaps")."""
    pdf = make_pdf(
        [b"q 2 0 0 2 0 0 cm /X1 Do Q /X1 Do"],
        xobjects={"X1": ([1, 0, 0, 1, 0, 0], TEXT)},
    )
    assert [v.k for v in signal.signal_values(pdf)] == pytest.approx([1, 1, 2, 2])
    syntax, manifest, values = signal.split(pdf)
    assert values == pytest.approx([0, 0, 6, 8])
    moved = signal.inject(syntax, manifest, [0, 0, 6.2, 8])
    xs = sorted(x for _, x, _ in word_origins(moved))
    assert xs == pytest.approx([3.1, 6.2], abs=1e-4)


def test_malformed_manifests_are_rejected():
    for data in (b"\xff", b"not json", b"[1, 2]"):
        with pytest.raises(ValueError, match="malformed Signal manifest"):
            signal.load_manifest(data)
    pdf = make_pdf([TEXT])
    _, manifest, _ = signal.split(pdf)
    with pytest.raises(ValueError, match="unsupported Signal manifest format"):
        signal.extract(pdf, {**manifest, "format": 0})


# A scaled CTM, a Tm and a chain of two Td and a TD: units 1, 2 and 24; -1.50
# has a trailing zero, which Decimal equality would not see
LAYOUT = (
    b"q 2 0 0 2 10 20.5 cm BT /F1 1 Tf 12 0 0 12 100 600 Tm (a) Tj "
    b"0 -1.50 Td (b) Tj 3 -1.25 Td (c) Tj 0 -2 TD (d) Tj ET Q"
)


def test_signal_values_describe_each_value():
    pdf = make_pdf([LAYOUT])
    values = signal.signal_values(pdf)
    assert [v.index for v in values] == list(range(9))
    assert [(v.operator, v.position) for v in values] == [
        ("cm", 4),
        ("cm", 5),
        ("Tm", 4),
        ("Tm", 5),
        ("Td", 0),
        ("Td", 1),
        ("Td", 0),
        ("Td", 1),
        ("TD", 0),
    ]
    assert [v.k for v in values] == pytest.approx([1, 1, 2, 2] + [24] * 5)
    assert [v.prev for v in values] == [None] * 6 + [4, 5, 6]
    # Integers are normalized to Decimal too
    assert [v.written for v in values] == [
        Decimal(x)
        for x in ("10", "20.5", "100", "600", "0", "-1.50", "3", "-1.25", "0")
    ]
    assert all(isinstance(v.written, Decimal) for v in values)
    assert [v.value for v in values] == [float(v.written) for v in values]
    assert [v.point for v in values] == signal.read(pdf).positions
    assert [v.point for v in values] == pytest.approx(
        [10, 20.5, 200, 1200, 0, -36, 72, -66, 72]
    )


def test_rewrite_signal_with_none_keeps_the_signal():
    pdf = make_pdf([LAYOUT])
    copy = signal.rewrite_signal(pdf, lambda v: None)
    before, after = signal.signal_values(pdf), signal.signal_values(copy)
    assert after == before
    # Every operand keeps its exact text, trailing zeros included
    assert [str(v.written) for v in after] == [str(v.written) for v in before]
    assert str(after[5].written) == "-1.50"
    assert signal.fingerprint(copy) == signal.fingerprint(pdf)


def test_rewrite_signal_writes_a_float_with_the_c7_step():
    """A float is a new operand value in its own unit, written with
    decimals_for(k) decimals, as inject writes a decrypted value."""
    pdf = make_pdf([LAYOUT])
    copy = signal.rewrite_signal(pdf, lambda v: v.value + 0.123456789123)
    before, after = signal.signal_values(pdf), signal.signal_values(copy)
    assert signal.fingerprint(copy) == signal.fingerprint(pdf)
    for v, w in zip(before, after):
        decimals = signal.decimals_for(v.k)
        assert -w.written.as_tuple().exponent == decimals
        assert w.written == signal.format_operand(v.value + 0.123456789123, decimals)


def test_rewrite_signal_writes_a_decimal_exactly():
    """A Decimal is written as given, even beyond the C7 step."""
    pdf = make_pdf([LAYOUT])
    exact = Decimal("1.234567890123")
    copy = signal.rewrite_signal(pdf, lambda v: exact)
    assert [w.written for w in signal.signal_values(copy)] == [exact] * 9


def test_rewrite_signal_changes_only_the_values_fn_replaces():
    """fn sees the original values, and a value it keeps stays as written; a
    changed chain link moves the later points of its chain (C8)."""
    pdf = make_pdf([LAYOUT])
    seen = []

    def fn(v):
        seen.append(v)
        return Decimal("5") if v.index == 6 else None

    copy = signal.rewrite_signal(pdf, fn)
    before, after = signal.signal_values(pdf), signal.signal_values(copy)
    assert seen == before
    assert [w.index for v, w in zip(before, after) if v.written != w.written] == [6]
    assert after[6].written == Decimal("5")
    moved = [w.index for v, w in zip(before, after) if v.point != w.point]
    assert moved == [6, 8]
    assert after[8].point == pytest.approx(before[8].point + 2 * 24)


def test_rewrite_signal_rejects_values_that_are_not_finite():
    """A NaN or infinity would make the instruction unreadable, so its values
    would silently drop out of the Signal and shift every later index."""
    pdf = make_pdf([LAYOUT])
    for bad in (float("nan"), float("inf"), Decimal("NaN"), Decimal("-Infinity")):
        with pytest.raises(ValueError, match="Signal value 3: "):
            signal.rewrite_signal(pdf, lambda v: bad if v.index == 3 else None)
