"""Signal/Syntax split: which values are Signal, their units, and round trips."""

import io
import math
import zlib
from decimal import Decimal

import pikepdf
import pymupdf
import pytest

from conftest import (
    glyph_document,
    insert_noop,
    uncompressed,
    make_pdf,
    raw_pdf,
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


def legacy(manifest: dict) -> dict:
    """The manifest as split wrote it before 2026-10-27 (format 1: no
    decimals), as stored documents and payloads of that time carry it."""
    assert not manifest.get("baseline_zeros")  # format 1 has every walk value
    return {"format": 1, "count": manifest["count"], "offsets": manifest["offsets"]}


def test_legacy_manifests_keep_the_fixed_c7_step_in_points():
    """A manifest of the previous format (documents encrypted before C7's
    revision) is written as then: every value rounded to a step in
    [WRITE_STEP, 10 WRITE_STEP) page points, whatever its operand unit k. The
    rounding is the only noise in the linear equations a leaked copy gives in
    the user key, so the step must never fall below MIN_SAFE_STEP (TODO.md,
    "Key leakage")."""
    pdf = make_pdf(
        [
            b"q 0.01 0 0 0.01 0 0 cm BT /F1 1000 Tf 7200 70000 Td (a) Tj ET Q "
            b"BT /F1 10 Tf 72 700 Td (b) Tj ET "
            b"BT /F1 1 Tf 12 0 0 12 100 600 Tm (c) Tj 0 -1.5 Td (d) Tj ET"
        ]
    )
    syntax, manifest, values = signal.split(pdf)
    noisy = [v + 0.123456789123 * (i + 1) for i, v in enumerate(values)]
    marked = signal.inject(syntax, legacy(manifest), noisy)

    written = signal.signal_values(marked)
    assert sorted({v.k for v in written}) == pytest.approx([0.01, 1, 12])
    for v in written:
        assert signal.written_decimals(v.written) <= signal.decimals_for(v.k)
        step = v.k * 10.0 ** -signal.decimals_for(v.k)
        assert signal.WRITE_STEP * (1 - 1e-9) <= step < 10 * signal.WRITE_STEP
    assert signal.WRITE_STEP >= signal.MIN_SAFE_STEP
    assert signal.extract(marked, legacy(manifest)) == pytest.approx(
        noisy, abs=20 * signal.WRITE_STEP
    )
    # The legacy rule has no error feedback: each Td is the rounded
    # difference of the decrypted positions (as before 2026-10-27)
    points = [
        x + float(manifest["offsets"].get(str(i), 0)) for i, x in enumerate(noisy)
    ]
    for v in written:
        p = points[v.index] - (points[v.prev] if v.prev is not None else 0)
        assert v.written == signal.format_operand(p / v.k, signal.decimals_for(v.k))


def test_split_records_the_decimals_of_each_operator_class():
    """C7: the manifest holds, per class (Td and TD together, Tm, cm), the
    most decimals the original writes, trailing zeros included; an integer
    has none. Only the classes present appear."""
    pdf = make_pdf(
        [
            b"q 1 0 0 1 10 20.5 cm BT /F1 10 Tf 1 0 0 1 72.25 700.125 Tm (a) Tj "
            b"0 -11.955 Td (b) Tj 3.10 0 TD (c) Tj ET Q"
        ]
    )
    _, manifest, _ = signal.split(pdf)
    assert signal.MANIFEST_FORMAT == 4
    assert manifest["decimals"] == {"cm": 1, "Tm": 3, "Td": 3}
    assert manifest["decimals"] == signal.class_decimals(signal.signal_values(pdf))
    assert signal.split(make_pdf([b"q 1 0 0 1 1 2 cm Q"]))[1]["decimals"] == {"cm": 0}
    assert signal.split(make_pdf([b"0 0 m 1 1 l S"]))[1]["decimals"] == {}
    assert signal.written_decimals(Decimal("-1.50")) == 2
    assert signal.written_decimals(Decimal("7")) == 0
    assert signal.written_decimals(12) == 0
    assert [signal.operator_class(o) for o in ("Td", "TD", "Tm", "cm")] == [
        "Td",
        "Td",
        "Tm",
        "cm",
    ]


def _noisy_copy(pdf: bytes, sigma: float = 0.05, seed: int = 7):
    """split, then inject the values plus a seeded stand-in watermark."""
    import random

    syntax, manifest, values = signal.split(pdf)
    rng = random.Random(seed)
    noisy = [v + rng.gauss(0, sigma) for v in values]
    points = [
        x + float(manifest["offsets"].get(str(i), 0)) for i, x in enumerate(noisy)
    ]
    return signal.inject(syntax, manifest, noisy), manifest, points


def test_copies_write_the_decimals_of_each_class():
    """A copy writes each value with its class's decimals (at most; trailing
    zeros are dropped), so no class has more decimals than the original's,
    when the step k 10^-D lies within [the C7 step, MAX_WRITE_STEP]."""
    pdf = make_pdf(
        [
            b"q 1 0 0 1 10.125 20.25 cm BT /F1 10 Tf 1 0 0 1 72.125 700.125 Tm "
            + b" ".join(b"(x) Tj 0 -11.955 Td" for _ in range(40))
            + b" ET Q"
        ]
    )
    copy, manifest, _ = _noisy_copy(pdf)
    assert manifest["decimals"] == {"cm": 3, "Tm": 3, "Td": 3}
    written = signal.signal_values(copy)
    assert signal.class_decimals(written) == manifest["decimals"]
    for v in written:
        d = manifest["decimals"][signal.operator_class(v.operator)]
        assert signal.matched_decimals(v.k, d) == d
        assert signal.written_decimals(v.written) <= d


def test_a_whole_number_class_is_written_at_the_coarsest_step():
    """C7's coarsest step: a class the original writes as whole numbers gets
    the fewest decimals with k 10^-d <= MAX_WRITE_STEP = 0.001 pt, i.e. 3 at
    k = 1, 2 at k = 0.1 and 5 at k = 12 (4 would be a 0.0012 pt step)."""
    pdf = make_pdf(
        [
            b"q 1 0 0 1 10 20 cm Q "
            b"q 0.1 0 0 0.1 0 0 cm q 1 0 0 1 300 400 cm Q Q "
            b"BT /F1 1 Tf 12 0 0 12 100 600 Tm (a) Tj 0 -2 Td (b) Tj ET"
        ]
    )
    copy, manifest, _ = _noisy_copy(pdf)
    assert manifest["decimals"] == {"cm": 0, "Tm": 0, "Td": 0}
    expected = {1.0: 3, 0.1: 2, 12.0: 5}
    seen = set()
    for v in signal.signal_values(copy):
        d = expected[round(v.k, 6)]
        assert signal.matched_decimals(v.k, 0) == d
        assert signal.written_decimals(v.written) <= d
        assert v.k * 10.0**-d <= signal.MAX_WRITE_STEP * (1 + 1e-9)
        assert v.k * 10.0 ** -(d - 1) > signal.MAX_WRITE_STEP
        seen.add(round(v.k, 6))
    assert seen == set(expected)
    assert signal.MAX_WRITE_STEP == 1e-3


def test_many_decimals_are_clamped_to_the_c7_step():
    """C7's finest step: a class written with more decimals than the C7 step
    allows (Chromium writes up to 7 at k <= 1) is written with
    decimals_for(k), never finer: the step stays >= WRITE_STEP >=
    MIN_SAFE_STEP."""
    pdf = make_pdf(
        [
            b"BT /F1 10 Tf 72.1234567 700.123456789 Td (a) Tj ET "
            b"q 0.25 0 0 0.25 0 0 cm q 1 0 0 1 1.1234567 2 cm Q Q"
        ]
    )
    copy, manifest, _ = _noisy_copy(pdf)
    assert manifest["decimals"] == {"Td": 9, "cm": 7}
    for v in signal.signal_values(copy):
        assert signal.written_decimals(v.written) <= signal.decimals_for(v.k)
        assert signal.matched_decimals(v.k, 9) == signal.decimals_for(v.k)
        assert v.k * 10.0 ** -signal.decimals_for(v.k) >= signal.WRITE_STEP * (1 - 1e-9)
    assert signal.decimals_for(1) == 6 and signal.decimals_for(0.25) == 5


def test_matched_decimals_sweep():
    """For any unit k and any class decimals D, the step k 10^-d lies in
    [the C7 step, MAX_WRITE_STEP], and d = D whenever k 10^-D does."""
    for exponent in range(-5, 5):
        for mantissa in (1.0, 1.2345, 3.0, 9.99):
            k = mantissa * 10.0**exponent
            c7 = signal.decimals_for(k)
            for D in range(0, 14):
                d = signal.matched_decimals(k, D)
                step = k * 10.0**-d
                assert d <= c7, (k, D)
                assert step >= signal.WRITE_STEP * (1 - 1e-9), (k, D)
                if c7 >= 0 and k * 10.0**-c7 <= signal.MAX_WRITE_STEP:
                    assert step <= signal.MAX_WRITE_STEP * (1 + 1e-9), (k, D)
                in_range = signal.WRITE_STEP * (1 - 1e-9) <= k * 10.0**-D
                in_range &= k * 10.0**-D <= signal.MAX_WRITE_STEP * (1 + 1e-9)
                if in_range and D <= c7:
                    assert d == D, (k, D)


def test_error_feedback_keeps_every_position_within_half_a_step():
    """C7, C8: along a 300-line chain written with 3 decimals, every absolute
    position is within half a step (0.0005 pt) of the decrypted one; each
    Td difference is taken from the previous position as it is read back.
    Rounding the differences independently instead would drift as a random
    walk (deterministic: seeded values)."""
    lines = b" ".join(b"(x) Tj 0 -11.955 Td" for _ in range(300))
    pdf = make_pdf([b"BT /F1 10 Tf 72.125 740.5 Td " + lines + b" ET"])
    copy, manifest, points = _noisy_copy(pdf)
    written = signal.signal_values(copy)
    assert sum(v.prev is None for v in written) == 2  # one chain per axis
    for v in written:
        step = v.k * 10.0 ** -signal.matched_decimals(v.k, 3)
        assert step == pytest.approx(0.001)
        assert abs(v.point - points[v.index]) <= step / 2 + 1e-9
    assert signal.read(copy).positions == pytest.approx(points, abs=5.0001e-4)
    # Without feedback (the differences of the targets, each rounded)
    drift, last = 0.0, {}
    for v in written:
        prev = points[v.prev] if v.prev is not None else 0.0
        x = float(signal.format_operand((points[v.index] - prev) / v.k, 3))
        pos = x * v.k + (last[v.prev] if v.prev is not None else 0.0)
        last[v.index] = pos
        drift = max(drift, abs(pos - points[v.index]))
    assert drift > 0.002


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
    # (the last value: the ty written 0 is a baseline zero, C14)
    assert values[-1] == pytest.approx(1.2e-5)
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
    """Without a manifest, a float is a new operand value in its own unit,
    written with decimals_for(k) decimals (the former C7 step), as inject
    writes a document encrypted before 2026-10-27."""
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


def _content(pdf_bytes: bytes, page: int = 0) -> bytes:
    with pikepdf.open(io.BytesIO(pdf_bytes)) as doc:
        return doc.pages[page].Contents.read_bytes()


def test_only_translations_are_signal():
    """Leading, the quote operators, TJ kerning, path coordinates and a Form
    XObject's /Matrix translation are Syntax and are written back exactly
    (C1); only cm/Tm e, f, Td tx, ty and TD tx are Signal."""
    content = (
        b"BT /F1 10 Tf 14.5 TL 72 700 Td (a) Tj (b) ' 1.5 0.25 (c) \" "
        b"[(d) -120.5 (e)] TJ T* ET 10.25 20.5 m 30 40.75 l 5 6 7 8 re S /X1 Do"
    )
    pdf = make_pdf([content], xobjects={"X1": ([2, 0, 0, 2, 33, 44], TEXT)})
    syntax, _, values = signal.split(pdf)
    # Td (72, 700), then the form's Td (3, 4) at k = 2; the /Matrix's 33, 44
    # move the form but are not Signal
    assert values == pytest.approx([72, 700, 6, 8])
    data = _content(syntax)
    for kept in (
        b"14.5 TL",
        b"(b) '",
        b'1.5 0.25 (c) "',
        b"[ (d) -120.5 (e) ] TJ",
        b"10.25 20.5 m",
        b"30 40.75 l",
        b"5 6 7 8 re",
    ):
        assert kept in data, kept
    with pikepdf.open(io.BytesIO(syntax)) as doc:
        matrix = doc.pages[0].Resources.XObject.X1.Matrix
        assert [float(x) for x in matrix] == [2, 0, 0, 2, 33, 44]


def test_nested_form_xobjects_are_walked():
    """A Form XObject drawn inside another is walked at its first Do, with
    both /Matrix scales in its unit (C5)."""
    pdf = pikepdf.new()
    inner = pdf.make_stream(
        TEXT,
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Form,
        BBox=[0, 0, 100, 100],
        Matrix=[3, 0, 0, 3, 0, 0],
    )
    outer = pdf.make_stream(
        b"q 1 0 0 1 5 6 cm /X2 Do Q",
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Form,
        BBox=[0, 0, 100, 100],
        Matrix=[2, 0, 0, 2, 0, 0],
        Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(X2=inner)),
    )
    page = pikepdf.Dictionary(
        Type=pikepdf.Name.Page,
        MediaBox=[0, 0, 612, 792],
        Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(X1=outer)),
        Contents=pdf.make_stream(b"/X1 Do /X1 Do"),
    )
    pdf.pages.append(pikepdf.Page(page))
    out = io.BytesIO()
    pdf.save(out)
    values = signal.signal_values(out.getvalue())
    # outer cm at k = 2; inner Td at k = 2 * 3
    assert [v.k for v in values] == pytest.approx([2, 2, 6, 6])
    assert [v.point for v in values] == pytest.approx([10, 12, 18, 24])


def test_annotation_appearances_are_untouched():
    """Annotation appearance streams are not walked (C5): not Signal, and
    written back as they were."""
    appearance = b"q 1 0 0 1 5 5 cm BT /F1 10 Tf 3 4 Td (x) Tj ET Q"
    base = make_pdf([TEXT])
    with pikepdf.open(io.BytesIO(base)) as doc:
        ap = doc.make_stream(
            appearance,
            Type=pikepdf.Name.XObject,
            Subtype=pikepdf.Name.Form,
            BBox=[0, 0, 50, 50],
        )
        annot = doc.make_indirect(
            pikepdf.Dictionary(
                Type=pikepdf.Name.Annot,
                Subtype=pikepdf.Name.Square,
                Rect=[0, 0, 50, 50],
                AP=pikepdf.Dictionary(N=ap),
            )
        )
        doc.pages[0].obj.Annots = pikepdf.Array([annot])
        out = io.BytesIO()
        doc.save(out)
    pdf = out.getvalue()
    syntax, manifest, values = signal.split(pdf)
    assert values == pytest.approx([3, 4])
    for written in (syntax, signal.inject(syntax, manifest, [3.5, 4.5])):
        with pikepdf.open(io.BytesIO(written)) as doc:
            assert doc.pages[0].Annots[0].AP.N.read_bytes() == appearance


def test_the_syntax_keeps_no_signal_value_and_no_metadata():
    """Every Signal operand becomes 0 in the Syntax and no original value
    survives anywhere in it (THREAT_MODEL guarantee 1); split and inject
    write nothing into the metadata (D5)."""
    pdf = make_pdf(
        [
            b"q 1 0 0 1 123.457 654.321 cm BT /F1 10 Tf 1 0 0 1 417.293 538.761 Tm "
            b"(a) Tj 0 -13.913 Td (b) Tj ET Q"
        ]
    )
    syntax, manifest, values = signal.split(pdf)
    plain = uncompressed(syntax)
    for text in (b"123.457", b"654.321", b"417.293", b"538.761", b"13.913"):
        assert text not in plain
    assert b"0 0 0 1 0 0 cm" not in plain and b"1 0 0 1 0 0 cm" in plain
    injected = signal.inject(syntax, manifest, values)
    for out in (syntax, injected):
        with pikepdf.open(io.BytesIO(out)) as doc:
            assert len(doc.docinfo.keys()) == 0 and "/Metadata" not in doc.Root
    assert signal.count(pdf) == len(signal.signal_values(pdf)) == len(values)


def test_units_of_non_uniform_and_degenerate_spaces():
    """k is the row norm of the linear map, so x and y units differ under a
    non-uniform scale (C2); a degenerate space (k = 0) leaves its Td in the
    Syntax."""
    pdf = make_pdf([b"q 2 0 0 3 0 0 cm BT 1 2 Td ET Q q 0 0 0 0 0 0 cm BT 5 5 Td ET Q"])
    values = signal.signal_values(pdf)
    assert [(v.operator, v.k) for v in values] == [
        ("cm", 1),
        ("cm", 1),
        ("Td", 2),
        ("Td", 3),
        ("cm", 1),
        ("cm", 1),
    ]
    assert [v.point for v in values][2:4] == pytest.approx([2, 6])
    syntax, _, _ = signal.split(pdf)
    assert b"5 5 Td" in _content(syntax)


def test_every_chain_reset_operator():
    """A Td chain is broken by BT, Tm, cm, q and Q (C8), and chains() gives
    the same links as signal_values and read()."""
    pdf = make_pdf(
        [
            b"BT 1 2 Td 3 4 Td q 5 6 Td Q 7 8 Td 1 0 0 1 0 0 cm 9 10 Td "
            b"1 0 0 1 0 0 Tm 11 12 Td 13 14 Td ET BT 15 16 Td ET"
        ]
    )
    values = signal.signal_values(pdf)
    xs = [v for v in values if v.operator == "Td" and v.position == 0]
    # Only the second Td (same BT as the first) and the Td after the Tm's
    # first one are linked; q, Q, cm, Tm and BT each start a new chain
    assert [v.prev for v in xs] == [
        None,
        xs[0].index,
        None,
        None,
        None,
        None,
        xs[5].index,
        None,
    ]
    assert [v.prev for v in values] == signal.chains(pdf) == signal.read(pdf).chains


def test_coarse_offsets_leave_at_most_half_a_step():
    pdf = make_pdf([b"q 1 0 0 1 1500 -1600 cm Q q 1 0 0 1 2600 3583 cm Q"])
    _, manifest, values = signal.split(pdf)
    assert set(manifest["offsets"]) == {"0", "1", "2", "3"}
    assert all(abs(v) <= signal.OFFSET_STEP / 2 for v in values)


def test_the_amplitude_cap_keeps_the_key_secrecy_floor():
    """A shaped copy writes kappa times the decrypted value (C13), so the
    decrypted value is known to WRITE_STEP / kappa. The largest kappa,
    MAX_AMPLITUDE / SIGMA_W, must keep that step at least ten times above
    MIN_SAFE_STEP, the floor below which published copies reveal the key
    (C7, A22): raising the cap cannot cross it silently (Fable review 1,
    finding 5)."""
    from ldw import shaping

    kappa_max = shaping.MAX_AMPLITUDE / shaping.SIGMA_W
    assert signal.WRITE_STEP / kappa_max >= 10 * signal.MIN_SAFE_STEP


def test_written_precision_constants_and_sweep():
    """WRITE_STEP = 1e-6 pt and MIN_SAFE_STEP = 1e-9 pt (C7); for any unit k
    the written step k 10^-d lies in [WRITE_STEP, 10 WRITE_STEP)."""
    assert signal.WRITE_STEP == 1e-6 and signal.MIN_SAFE_STEP == 1e-9
    for exponent in range(-5, 5):
        for mantissa in (1.0, 1.2345, 3.0, 9.99):
            k = mantissa * 10.0**exponent
            step = k * 10.0 ** -signal.decimals_for(k)
            assert signal.WRITE_STEP * (1 - 1e-9) <= step < 10 * signal.WRITE_STEP, k
    # Fixed-point text in the file, never an exponent
    assert format(signal.format_operand(1.23e-7, 9), "f") == "0.000000123"


def test_inject_writes_the_matched_rounding_of_each_value():
    """The written operand is format_operand of the chain difference from
    the previous position as read back, with matched_decimals(k, D) for its
    class (C7), never the raw double. LAYOUT's classes write cm 1, Tm 0 and
    Td 2 decimals; clamped at 0.001 pt they become 3 (k = 1), 4 (k = 2) and
    5 (k = 24)."""
    pdf = make_pdf([LAYOUT])
    syntax, manifest, values = signal.split(pdf)
    assert manifest["decimals"] == {"cm": 1, "Tm": 0, "Td": 2}
    noisy = [v + 0.0123456789 * (i + 1) for i, v in enumerate(values)]
    points = [
        x + float(manifest["offsets"].get(str(i), 0)) for i, x in enumerate(noisy)
    ]
    written = signal.signal_values(signal.inject(syntax, manifest, noisy))
    decimals = {1: 3, 2: 4, 24: 5}
    for v in written:
        d = decimals[round(v.k)]
        assert d == signal.matched_decimals(
            v.k, manifest["decimals"][signal.operator_class(v.operator)]
        )
        base = written[v.prev].point if v.prev is not None else 0
        assert v.written == signal.format_operand((points[v.index] - base) / v.k, d)
        assert abs(v.point - points[v.index]) <= v.k * 10.0**-d / 2 + 1e-12


def test_signal_values_are_immutable():
    import dataclasses

    v = signal.signal_values(make_pdf([LAYOUT]))[0]
    with pytest.raises(dataclasses.FrozenInstanceError):
        v.value = 1.0


def test_rewrite_signal_writes_like_inject():
    """Rewriting a decrypted copy with its own values gives the same content
    streams (C10: one write path)."""
    pdf = make_pdf([LAYOUT])
    syntax, manifest, values = signal.split(pdf)
    marked = signal.inject(syntax, manifest, [v + 0.0567 for v in values])
    for fn in (lambda v: None, lambda v: v.value):
        assert _content(signal.rewrite_signal(marked, fn)) == _content(marked)


def test_rewrite_signal_with_a_manifest_writes_like_inject():
    """With the document's manifest, rewrite_signal writes a float as inject
    writes a decrypted value (C7, C10): the class's matched decimals, with
    error feedback, so every position is within half a step of the position
    the returned operands describe. Rewriting a copy with its own values
    changes nothing."""
    pdf = make_pdf([LAYOUT])
    copy, manifest, _ = _noisy_copy(pdf)
    for fn in (lambda v: None, lambda v: v.value):
        assert _content(signal.rewrite_signal(copy, fn, manifest)) == _content(copy)
    before = signal.signal_values(copy)
    shift = 0.0123456789
    edited = signal.rewrite_signal(copy, lambda v: v.value + shift, manifest)
    after = signal.signal_values(edited)
    intended: list[float] = []
    for v, w in zip(before, after):
        base = intended[v.prev] if v.prev is not None else 0.0
        intended.append((v.value + shift) * v.k + base)
        d = signal.matched_decimals(
            v.k, manifest["decimals"][signal.operator_class(v.operator)]
        )
        assert signal.written_decimals(w.written) <= d
        assert abs(w.point - intended[-1]) <= v.k * 10.0**-d / 2 + 1e-9
    # A legacy manifest writes as without one: decimals_for(k), no feedback
    for m in (None, legacy(manifest)):
        old = signal.rewrite_signal(copy, lambda v: v.value + shift, m)
        assert [w.written for w in signal.signal_values(old)] == [
            signal.format_operand(v.value + shift, signal.decimals_for(v.k))
            for v in before
        ]


def test_rewrite_signal_checks_the_manifest():
    pdf = make_pdf([LAYOUT])
    _, manifest, _ = signal.split(pdf)
    with pytest.raises(ValueError, match="structure"):
        signal.rewrite_signal(pdf, lambda v: None, {**manifest, "count": 3})
    with pytest.raises(ValueError, match="malformed Signal manifest"):
        signal.rewrite_signal(pdf, lambda v: None, {**manifest, "decimals": {}})


@pytest.mark.parametrize(
    "decimals",
    [
        None,
        [3],
        {"Td": -1, "Tm": 0, "cm": 1},
        {"Td": 2.0, "Tm": 0, "cm": 1},
        {"Td": "2", "Tm": 0, "cm": 1},
        {"Td": True, "Tm": 0, "cm": 1},
        {"Td": 2, "Tm": 0},  # a class of the document is missing
        {"Td": 2, "Tm": 0, "cm": 1, "TJ": 3},
    ],
)
def test_malformed_decimals_raise_value_error(decimals):
    """C7: the manifest's decimals map each class present to a non-negative
    integer; anything else (or a missing class) is a malformed manifest for
    inject and rewrite_signal, never a silent fallback to another rule."""
    pdf = make_pdf([LAYOUT])
    syntax, manifest, values = signal.split(pdf)
    bad = {**manifest, "decimals": decimals}
    if decimals is None:
        del bad["decimals"]
    with pytest.raises(ValueError, match="malformed Signal manifest"):
        signal.inject(syntax, bad, values)
    with pytest.raises(ValueError, match="malformed Signal manifest"):
        signal.rewrite_signal(pdf, lambda v: v.value, bad)


def test_every_manifest_format_is_read_and_others_rejected():
    """Tracing a document stored before C7's revision reads its format 1
    manifest (only count and offsets matter for reading), and a shaped
    document's format 3 (C13) reads like format 2: every walk value. Format 4
    (C14) reads the walk without its baseline zeros; unknown formats are
    refused."""
    pdf = make_pdf([LAYOUT.replace(b"ET Q", b"2 0 Td (e) Tj ET Q")])
    _, manifest, values = signal.split(pdf, baseline_zeros=False)
    assert manifest["format"] == signal.PRE_C14_MANIFEST_FORMAT == 2
    assert set(manifest) == {"format", "count", "offsets", "decimals"}
    assert signal.extract(pdf, manifest) == values
    assert len(values) == len(signal.signal_values(pdf)) == 11
    assert signal.extract(pdf, legacy(manifest)) == signal.extract(pdf, manifest)
    shaped = {**manifest, "format": signal.SHAPED_MANIFEST_FORMAT}
    assert signal.extract(pdf, shaped) == signal.extract(pdf, manifest)
    _, current, kept = signal.split(pdf)
    assert current["format"] == signal.MANIFEST_FORMAT == 4
    assert current["baseline_zeros"] == [10]  # the ty of "2 0 Td"
    assert signal.extract(pdf, current) == kept == values[:10]
    assert signal.MANIFEST_FORMATS == (1, 2, 3, 4)
    for fmt in (0, 5, None, "2", True):
        with pytest.raises(ValueError, match="unsupported Signal manifest format"):
            signal.extract(pdf, {**manifest, "format": fmt})


def test_no_private_signal_name_is_used_outside_signal_py():
    """C10: callers use the public API only."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    # Attribute access, imports of a private name (absolute or relative) and
    # getattr: the probes below
    pattern = re.compile(
        r"\bsignal\._[A-Za-z]"
        r"|from\s+(ldw)?\.?signal\s+import\s+[^\n]*\b_[A-Za-z]"
        r"|getattr\(\s*signal\s*,\s*[\"']_"
    )
    u = "_"  # kept apart so that this file itself passes the scan
    for probe in (
        f"signal.{u}walk(x)",
        f"from ldw.signal import {u}walk",
        f"from .signal import split, {u}offsets",
        f"getattr(signal, '{u}walk')",
    ):
        assert pattern.search(probe), probe
    assert not pattern.search("from ldw.signal import split, inject")
    for directory in ("middleware", "evaluation", "corpus", "scripts"):
        for path in (root / directory).rglob("*.py"):
            if path.name != "signal.py":
                assert not pattern.search(path.read_text()), path


def test_fingerprint_definition():
    """D5: FINGERPRINT_FORMAT 1 hashes, per slot, the stream index, operator,
    operand index, k as %.9g and the chain link."""
    import hashlib

    pdf = make_pdf([b"q 2 0 0 2 1 2 cm BT 3 4 Td 5 6 Td ET Q"])
    lines = "0 cm 4 1 -\n0 cm 5 1 -\n0 Td 0 2 -\n0 Td 1 2 -\n0 Td 0 2 2\n0 Td 1 2 3\n"
    assert signal.FINGERPRINT_FORMAT == 1
    assert signal.fingerprint(pdf) == hashlib.sha256(lines.encode()).hexdigest()


def test_layout_and_manifest_round_trip():
    pdf = make_pdf([LAYOUT])
    syntax, manifest, values = signal.split(pdf)
    assert signal.MANIFEST_FORMAT == 4 and manifest["format"] == 4
    assert set(manifest) == {
        "format",
        "count",
        "offsets",
        "decimals",
        "baseline_zeros",
    }
    assert signal.load_manifest(signal.dump_manifest(manifest)) == manifest
    layout = signal.read(pdf)
    assert layout.signal(manifest) == signal.extract(pdf, manifest)
    assert layout.fingerprint == signal.fingerprint(pdf)


@pytest.mark.parametrize(
    "offsets",
    [
        [1.0],
        {"99999": 1.0},
        {"-1": 1.0},
        {"x": 1.0},
        {"0": "big"},
        {"0": "nan"},
        {"0": "inf"},
        {"0": "1e400"},
        {"0": "1024"},
        {"0": True},
        {"0": None},
        {"0": float("nan")},
        {"0": float("-inf")},
        {"0": 10**400},
        signal.load_manifest(b'{"0": 1e400}'),  # json reads it as infinity
    ],
)
def test_malformed_offsets_raise_value_error(offsets):
    """A manifest whose offsets are not a mapping of in-range indices to
    finite JSON numbers is a ValueError naming the manifest, not an
    AttributeError or IndexError (fixed in c031353), and not a NaN or
    infinite value (C3). Both readers (extract) and inject check it."""
    pdf = make_pdf([TEXT])
    syntax, manifest, values = signal.split(pdf)
    bad = {**manifest, "offsets": offsets}
    with pytest.raises(ValueError, match="malformed Signal manifest"):
        signal.extract(pdf, bad)
    with pytest.raises(ValueError, match="malformed Signal manifest"):
        signal.inject(syntax, bad, values)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_inject_refuses_non_finite_values(bad):
    """A non-finite value would be written as an unreadable operand and drop
    out of the Signal silently, as rewrite_signal refuses too (C10)."""
    syntax, manifest, values = signal.split(make_pdf([TEXT]))
    values[1] = bad
    with pytest.raises(ValueError, match="Signal value 1: .* is not finite"):
        signal.inject(syntax, manifest, values)


# File-level properties a copy keeps (C11)

CHAIN = b"BT /F1 10 Tf 72.25 700.5 Td (a) Tj 0 -12 Td (b) Tj ET"


def copy_of(original: bytes) -> tuple[bytes, bytes]:
    """(Syntax PDF, a copy with noisy values), as the client writes it."""
    syntax, manifest, values = signal.split(original)
    noisy = [v + 0.05 * (-1) ** n for n, v in enumerate(values)]
    return syntax, signal.inject(syntax, manifest, noisy)


def content_raw(pdf_bytes: bytes) -> tuple[bytes, bytes]:
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        stream = pdf.pages[0].obj.Contents
        return stream.read_raw_bytes(), stream.read_bytes()


@pytest.mark.parametrize(
    "header",
    [
        b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n",  # the common form, qpdf's length
        b"%PDF-1.7\r%\xe2\xe3\xcf\xd3\r\n",  # longer: padded in the version
        b"%PDF-1.3\n%\xc7\xec\x8f\xa2\x00binary\n",
        b"%PDF-1.4 Sharp Scanned ImagePDF\n",  # text on the header line only
    ],
)
def test_copies_keep_the_header_lines_and_version(header):
    """The Syntax PDF and every copy start with the original's header and
    comment lines, byte for byte, and keep its version; qpdf's own comment
    line (%\\xbf\\xf7\\xa2\\xfe) is a tell of a copy (X12)."""
    original = raw_pdf(CHAIN, header)
    for out in copy_of(original):
        assert out.startswith(header)
        assert out[len(header) : len(header) + 1] in (b"1", b"2", b"3", b"4", b"5")
        with pikepdf.open(io.BytesIO(out)) as pdf:
            assert pdf.pdf_version == header[5:8].decode()
            assert pdf.get_warnings() == []


@pytest.mark.parametrize(
    "header",
    [
        b"%PDF-1.3\n",  # shorter than qpdf's lines
        b"%PDF-1.4 1 0 obj\n",  # could run into an object
    ],
)
def test_headers_that_cannot_be_kept_keep_the_version(header):
    """A header shorter than qpdf's two lines cannot be written in place:
    the copy keeps qpdf's comment line, with the original's version."""
    for out in copy_of(raw_pdf(CHAIN, header)):
        assert out.startswith(header[:8] + b"\n%\xbf\xf7\xa2\xfe\n")


def test_copies_keep_both_id_strings():
    """The trailer /ID is the original's, both halves (qpdf keeps the first
    and writes its own second); every recipient's copy has the same /ID, so
    it tells nothing about the recipient."""
    ids = (bytes(range(16)), bytes(range(100, 116)))
    for out in copy_of(raw_pdf(CHAIN, ids=ids)):
        with pikepdf.open(io.BytesIO(out)) as pdf:
            assert tuple(bytes(x) for x in pdf.trailer.ID) == ids
    # Without an original /ID, a content hash (time-independent)
    a, b = copy_of(raw_pdf(CHAIN))[1], copy_of(raw_pdf(CHAIN))[1]
    assert a == b


def test_copies_of_a_linearized_original_are_linearized():
    with pikepdf.open(io.BytesIO(text_document(pages=3))) as pdf:
        out = io.BytesIO()
        pdf.save(out, linearize=True)
    original = out.getvalue()
    for out in copy_of(original):
        with pikepdf.open(io.BytesIO(out)) as pdf:
            assert pdf.is_linearized
            assert pdf.check_linearization()
            assert tuple(bytes(x) for x in pdf.trailer.ID) == tuple(
                bytes(x) for x in pikepdf.open(io.BytesIO(original)).trailer.ID
            )
    for out in copy_of(text_document(pages=3)):
        assert not pikepdf.open(io.BytesIO(out)).is_linearized


@pytest.mark.parametrize("level", [1, 6, 9])
def test_rewritten_content_streams_keep_the_zlib_level(level):
    """A rewritten content stream is compressed at the level that reproduces
    the original's exactly."""
    original = raw_pdf(CHAIN, compress=lambda d: zlib.compress(d, level))
    for out in copy_of(original):
        raw, data = content_raw(out)
        assert raw == zlib.compress(data, level)


def test_an_unknown_compressor_keeps_its_zlib_header_level():
    """A stream no zlib level reproduces (another implementation or other
    settings) is recompressed at a level of the same FLEVEL class, so the
    zlib header bytes stay the original's."""
    words = b" ".join(
        b"(w%d) Tj 0 -%d.%d Td" % (n, n % 13, n * 7 % 10) for n in range(300)
    )
    content = b"BT /F1 10 Tf 72.25 700.5 Td " + words + b" ET"

    def other(data: bytes) -> bytes:
        c = zlib.compressobj(9, zlib.DEFLATED, 15, 1)  # memLevel 1
        return c.compress(data) + c.flush()

    assert all(zlib.compress(content, n) != other(content) for n in range(10))
    for out in copy_of(raw_pdf(content, compress=other)):
        assert content_raw(out)[0][:2] == other(content)[:2]


def test_no_earlier_revision_or_orphan_reaches_the_syntax_or_a_copy():
    """Security invariant (C11): an incremental update's earlier revision
    and an unreferenced object can hold the original content stream with its
    clean coordinates. Only the latest, reachable objects are written, so
    neither the Syntax PDF nor a copy contains them."""
    old = b"BT /F1 10 Tf 123.456 654.321 Td (a) Tj ET"
    orphan = b"BT /F1 10 Tf 987.654 456.789 Td (b) Tj ET"
    original = raw_pdf(
        old,
        extra={6: b"<< /Length %d >>\nstream\n%s\nendstream" % (len(orphan), orphan)},
        update=CHAIN,
    )
    assert old in original and orphan in original
    for out in (*copy_of(original), uncompressed(copy_of(original)[1])):
        for marker in (b"123.456", b"654.321", b"987.654", b"456.789"):
            assert marker not in out
        with pikepdf.open(io.BytesIO(out)) as pdf:
            for obj in pdf.objects:
                if isinstance(obj, pikepdf.Stream):
                    assert b"123.456" not in obj.read_bytes()
                    assert b"987.654" not in obj.read_bytes()


# --- Baseline zeros (DECISIONS.md C14) -------------------------------------


def _zeros_of(values) -> list[int]:
    """The Td ty operands written as exactly 0 (what split detects, C14)."""
    return [
        v.index
        for v in values
        if v.operator == "Td" and v.position == 1 and v.written == 0
    ]


def test_baseline_zeros_leave_the_signal():
    """C14: split lists every Td ty written as exactly 0 (any spelling) in the
    manifest (format 4) and leaves it out of the Signal: M = walk values -
    zeros. Horizontal zeros, TD (whose ty is no walk value) and a ty that is
    small but not 0 stay. The walk, the fingerprint and the Syntax are the
    same as without C14, and the Signal's chains skip the zeros."""
    pdf = make_pdf(
        [b"BT 1 0 0 1 10 10 Tm 0 5 Td 3 0 TD 2 0.0 Td 2 -0 Td 2 0.001 Td ET"]
    )
    syntax, manifest, values = signal.split(pdf)
    assert manifest["baseline_zeros"] == [6, 8]
    assert signal.signal_slots(manifest) == [0, 1, 2, 3, 4, 5, 7, 9, 10]
    walk = signal.signal_values(pdf)
    assert values == [walk[i].point for i in signal.signal_slots(manifest)]
    assert manifest["count"] == len(values) == 9

    pdf = glyph_document(pages=2, lines=3, glyphs=5)
    walk = signal.signal_values(pdf)
    syntax, manifest, values = signal.split(pdf)
    old_syntax, old, every = signal.split(pdf, baseline_zeros=False)
    zeros = _zeros_of(walk)
    assert manifest["format"] == 4 and manifest["baseline_zeros"] == zeros
    assert len(zeros) == 2 * (3 * 4 + 5) == 34
    assert manifest["count"] == len(values) == len(walk) - len(zeros) == 50
    assert old["format"] == 2 and old["count"] == len(every) == len(walk)
    assert values == [every[i] for i in signal.signal_slots(manifest)]
    assert syntax == old_syntax
    assert all(v.written == 0 for v in signal.signal_values(syntax))
    assert signal.fingerprint(syntax) == signal.fingerprint(pdf)
    assert signal.extract(pdf, manifest) == values
    # A line start chains to the previous line start, through the zeros
    layout = signal.read(pdf)
    slots = signal.signal_slots(manifest)
    for j, q in enumerate(layout.signal_chains(manifest)):
        a = walk[slots[j]].prev
        while a is not None and a in zeros:
            a = walk[a].prev
        assert q == (slots.index(a) if a is not None else None)
    assert layout.signal_chains(old) == layout.chains


def test_a_copy_writes_baseline_zeros_as_0_and_glyphs_share_their_baseline():
    """C14 on a pdfium-style document: a copy writes every baseline zero as
    exactly `0`, the original's text, and every glyph of a line lands on the
    same baseline (each line shifted as one), seen by PyMuPDF too."""
    import random
    import re
    from collections import Counter

    pdf = glyph_document(pages=1, lines=5, glyphs=8)
    syntax, manifest, values = signal.split(pdf)
    rng = random.Random(11)
    copy = signal.inject(syntax, manifest, [v + rng.gauss(0, 0.05) for v in values])

    def operands(data: bytes) -> list[tuple[bytes, bytes]]:
        with pikepdf.open(io.BytesIO(data)) as doc:
            stream = doc.pages[0].Contents.read_bytes()
        return re.findall(rb"(\S+) (\S+) Td", stream)

    before, after = operands(pdf), operands(copy)
    assert [ty == b"0" for _, ty in before] == [ty == b"0" for _, ty in after]
    assert sum(ty == b"0" for _, ty in after) == 5 * 7 + 8
    assert [tx for tx, _ in after] != [tx for tx, _ in before]  # watermarked

    def baselines(data: bytes) -> Counter:
        with pymupdf.open(stream=data) as doc:
            raw = doc[0].get_text("rawdict")
        return Counter(
            round(ch["origin"][1], 6)
            for block in raw["blocks"]
            for line in block.get("lines", [])
            for span in line["spans"]
            for ch in span["chars"]
        )

    assert sorted(baselines(pdf).values()) == [8] * 6
    moved = baselines(copy)
    assert sorted(moved.values()) == [8] * 6  # 6 lines of 8 glyphs, as one
    assert set(moved) != set(baselines(pdf))
    # The walk's view: every zero sits exactly at its predecessor's position
    written = signal.signal_values(copy)
    for i in manifest["baseline_zeros"]:
        v = written[i]
        assert v.written == 0
        assert v.point == (written[v.prev].point if v.prev is not None else 0.0)


def test_chains_through_baseline_zeros_keep_error_feedback():
    """C7, C8, C14: along long chains interleaving kept values and baseline
    zeros, in a scaled text space (k = 0.75) and with a zero anchoring the y
    chain, every Signal position is within half a step of its target at any
    depth: the zeros pass the carried rounding on (deterministic: seeded)."""
    import random

    lines = b" ".join(
        b"(x) Tj 1.3337 0 Td (y) Tj 0 0 Td 0 -1.10717 Td" for _ in range(200)
    )
    pdf = make_pdf(
        [b"BT /F1 1 Tf 0.75 0 0 0.75 100.5 700.25 Tm 0 0 Td " + lines + b" ET"]
    )
    syntax, manifest, values = signal.split(pdf)
    assert len(manifest["baseline_zeros"]) == 401
    rng = random.Random(5)
    noisy = [v + rng.gauss(0, 0.05) for v in values]
    copy = signal.inject(syntax, manifest, noisy)
    written = signal.signal_values(copy)
    positions = signal.read(copy).positions
    slots = signal.signal_slots(manifest)
    assert signal.extract(copy, manifest) == [positions[w] for w in slots]
    decimals = manifest["decimals"]
    deepest = 0
    for j, w in enumerate(slots):
        v = written[w]
        d = signal.matched_decimals(v.k, decimals[signal.operator_class(v.operator)])
        assert abs(positions[w] - noisy[j]) <= v.k * 10.0**-d / 2 + 1e-9
        depth, q = 0, v.prev
        while q is not None:
            depth, q = depth + 1, written[q].prev
        deepest = max(deepest, depth)
    assert deepest > 500
    for i in manifest["baseline_zeros"]:
        v = written[i]
        assert v.written == 0
        assert v.point == (positions[v.prev] if v.prev is not None else 0.0)


def test_baseline_zeros_come_from_the_manifest_only():
    """C14: the set is the original's, read from the manifest, never
    re-detected on a copy: an attacker who writes a kept value as 0 and a
    zero as something else changes what a re-detection would find, not the
    Signal read with the manifest. rewrite_signal visits every walk value,
    and the edited zero moves the rest of its chain (positions are read as
    rendered)."""
    pdf = glyph_document(pages=1, lines=2, glyphs=4)
    syntax, manifest, values = signal.split(pdf)
    copy = signal.inject(syntax, manifest, [v + 0.01 for v in values])
    zeros = manifest["baseline_zeros"]
    walk = signal.signal_values(copy)
    # the second line start's ty, the first kept ty after a zero
    kept_y = next(
        v.index
        for v in walk
        if v.operator == "Td" and v.position == 1 and v.index not in zeros and v.prev
    )
    edited = max(i for i in zeros if i < kept_y)

    def attack(v):
        return {edited: Decimal("0.5"), kept_y: Decimal("0")}.get(v.index)

    calls = []
    attacked = signal.rewrite_signal(
        copy, lambda v: calls.append(v) or attack(v), manifest
    )
    assert len(calls) == len(walk) == len(values) + len(zeros)
    assert signal.split(attacked)[1]["baseline_zeros"] != zeros
    got = signal.extract(attacked, manifest)
    slots = signal.signal_slots(manifest)
    assert len(got) == len(values) == manifest["count"]
    assert got == [signal.signal_values(attacked)[w].point for w in slots]
    j = slots.index(kept_y)
    # the line start's ty: 0 written, the zero's 0.5 (k = 1) carried
    assert got[j] == pytest.approx(walk[edited].point + 0.5)


@pytest.mark.parametrize(
    "zeros",
    [None, "1", [1.0], [True], [3, 1], [1, 1], [-1], [10**6], [0]],
)
def test_malformed_baseline_zeros_raise_value_error(zeros):
    """C14: a format-4 manifest lists ascending walk indices of Td ty
    operands; anything else is malformed for extract (which does not see
    operators: index 0, a Td tx, only fails the writers), inject and
    rewrite_signal. The key in an older format is refused too."""
    pdf = glyph_document(pages=1, lines=1, glyphs=3)
    syntax, manifest, values = signal.split(pdf)
    bad = {**manifest, "baseline_zeros": zeros}
    if zeros is None:
        del bad["baseline_zeros"]
    pattern = "malformed Signal manifest|document structure does not match"
    if zeros != [0]:
        with pytest.raises(ValueError, match=pattern):
            signal.extract(pdf, bad)
    with pytest.raises(ValueError, match=pattern):
        signal.inject(syntax, bad, values)
    with pytest.raises(ValueError, match=pattern):
        signal.rewrite_signal(pdf, lambda v: None, bad)
    old = {**signal.split(pdf, baseline_zeros=False)[1], "baseline_zeros": []}
    with pytest.raises(ValueError, match="baseline_zeros in a format before 4"):
        signal.extract(pdf, old)


# Slot shapes (DECISIONS.md D18): the per-stream tokens the tracer aligns a
# partial leak with


def _pic() -> bytes:
    from pathlib import Path

    return (Path(__file__).resolve().parents[2] / "docs" / "PIC.pdf").read_bytes()


def test_shapes_equal_for_original_syntax_and_copy():
    original = make_pdf(
        [b"q 1 0 0 1 10 20 cm /X Do Q BT 72 700 Td (a) Tj 0 -12 Td (b) Tj ET"] * 2,
        xobjects={"X": ([1, 0, 0, 1, 0, 0], b"BT 5 5 Td (x) Tj 0 -9 Td (y) Tj ET")},
    )
    syntax, _, _ = signal.split(original)
    copy, _, _ = _noisy_copy(original)
    shapes = signal.shapes(original)
    assert shapes["format"] == signal.SHAPE_FORMAT
    assert signal.shapes(syntax) == shapes
    assert signal.shapes(copy) == shapes


def test_shapes_join_to_the_fingerprint_order():
    """Concatenated, the streams' tokens are the walk's slots in order: one
    per value, with its operator, operand, unit and the distance back to its
    chain predecessor ("-" for none); each hash covers its stream's tokens."""
    import hashlib

    for pdf in (text_document(pages=2, lines=4), _pic()):
        shapes = signal.shapes(pdf)
        tokens = [t for s in shapes["streams"] for t in s["tokens"]]
        values = signal.signal_values(pdf)
        assert len(tokens) == signal.count(pdf) == len(values)
        for t, v in zip(tokens, values):
            link = "-" if v.prev is None else str(v.index - v.prev)
            assert t == f"{v.operator} {v.position} {v.k:.9g} {link}"
        for s in shapes["streams"]:
            assert s["tokens"]
            expected = hashlib.sha256("\n".join(s["tokens"]).encode()).hexdigest()
            assert s["hash"] == expected


def test_shapes_size():
    """PIC.pdf's shape.json stays small next to the 2.4 MB record."""
    assert len(signal.dump_shapes(signal.shapes(_pic()))) < 100_000


def test_shapes_use_the_read_only_walk():
    """A leak's shapes are read stream by stream and released, like
    signal.read: a leak whose text became outlines holds millions of path
    operators, which the full walk keeps (8 X17 leaks crashed or ran out of
    memory in alignment before this, 2026-12-09). On 12 pages of 1,500 path
    operators each, shapes' Python peak stays below a quarter of the full
    walk's (signal_values): deterministic, the same file each run."""
    import tracemalloc

    paths = b" ".join(b"%d 1 m %d 2 l S" % (i, i) for i in range(1500))
    pdf = make_pdf([paths + b" BT 72 700 Td (x) Tj ET"] * 12)

    def peak(f):
        tracemalloc.start()
        f(pdf)
        top = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        return top

    assert peak(signal.shapes) < peak(signal.signal_values) / 4


def _with_page_resources(pdf_bytes: bytes, fn) -> bytes:
    """A copy whose first page's /Resources is changed by fn(pdf, resources)."""
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        fn(pdf, pdf.pages[0].obj)
        out = io.BytesIO()
        pdf.save(out)
        return out.getvalue()


@pytest.mark.parametrize(
    "malformed, note",
    [
        ("resources", "resources that are not a dictionary"),
        ("xobject", "an /XObject entry that is not a dictionary"),
        ("operand", "a Do whose operand is not a name"),
        ("matrix", "has a /Matrix that is not an array"),
    ],
)
def test_malformed_graphics_are_skipped_and_named(malformed, note):
    """Traversal audit (2026-12-15): resources (here a Form's) or an /XObject
    entry that is not a dictionary, a Do operand that is not a name and a Form /Matrix
    that is not an array crashed the walk (AttributeError, TypeError). The
    walk now skips them as viewers do and names them: read() in
    Layout.skipped (the tracer reports it), split() as a
    SkippedElementWarning. The text drawn outside the Form is still read."""
    body = b"BT /F1 12 Tf 72 700 Td (a) Tj 0 -14 Td (b) Tj ET q /Fx Do Q"
    if malformed == "operand":
        body = body.replace(b"/Fx Do", b"5 Do")
    form = b"BT /F1 9 Tf 1 0 0 1 72 600 Tm (c) Tj ET /Fx Do"
    pdf_bytes = make_pdf([body], xobjects={"Fx": ([1, 0, 0, 1, 0, 0], form)})

    def corrupt(pdf, page):
        if malformed == "resources":
            # on the Form: qpdf repairs a page's on saving
            page.Resources.XObject.Fx.Resources = 5
        elif malformed == "xobject":
            page.Resources.XObject = 5
        elif malformed == "matrix":
            page.Resources.XObject.Fx.Matrix = 5

    pdf_bytes = _with_page_resources(pdf_bytes, corrupt)
    layout = signal.read(pdf_bytes)
    assert len(layout.skipped) == 1 and note in layout.skipped[0]
    assert layout.skipped[0].startswith("page 1: ")
    # the page's two Td (and the Form's Tm when the Form itself is read)
    assert layout.positions[:4] == [72.0, 700.0, 72.0, 686.0]
    with pytest.warns(signal.SkippedElementWarning, match=note):
        signal.split(pdf_bytes)


def test_values_too_large_to_represent_are_left_unwatermarked():
    """Traversal audit finding 7 (2026-12-15): a cm whose scale is a real
    that overflows a double (valid PDF syntax) made split raise
    OverflowError. Such an operand or scale is now no Signal value, on every
    side alike: split warns and leaves it in the Syntax, read() skips it the
    same way (same walk count) and names it, and the Td chain under a sane
    space is still read."""
    huge = b"1" + b"0" * 400 + b".5"
    body = (
        b"q " + huge + b" 0 0 1 10 20 cm BT /F1 12 Tf 72 700 Td (a) Tj ET Q "
        b"BT /F1 12 Tf 72 650 Td (b) Tj 0 -14 Td (c) Tj ET"
    )
    pdf_bytes = make_pdf([body])
    with pytest.warns(signal.SkippedElementWarning, match="too large to represent"):
        syntax, manifest, values = signal.split(pdf_bytes)
    layout = signal.read(pdf_bytes)
    assert all(math.isfinite(p) for p in layout.positions)
    assert len(layout.positions) == len(values)
    assert any("too large to represent" in s for s in layout.skipped)
    assert values[-4:] == [72.0, 650.0, 72.0, 636.0]
    copy = signal.inject(syntax, manifest, values)
    assert signal.read(copy).positions == layout.positions
