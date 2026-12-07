"""Identifying the stored document a leak was made from without its
structure (`ldw.identify`; DECISIONS.md D16, D17): the layout fingerprint,
the rendered-page hash, their scores and naming a document. No store: the
leaks carry a seeded stand-in watermark (conftest's stand_in_copy)."""

import io
import math
import shutil
import subprocess

import pikepdf
import pytest

from conftest import (
    append_pages,
    delete_page,
    make_pdf,
    redistill,
    resave_stripped,
    retypeset,
    stand_in_copy,
    text_document,
)
from ldw import identify, signal


def report(paragraphs: list[int], pages: int = 3, indent: int = 18) -> bytes:
    """A document of one template (the same font, margins and leading as
    text_document), whose pages differ only in their paragraph structure:
    paragraphs[i] lines each, the first indented, a blank line between."""
    content = []
    for p in range(pages):
        ops = [b"BT /F1 10 Tf 72 740 Td"]
        for n in paragraphs:
            ops.append(b"%d 0 Td" % indent)
            for i in range(n):
                ops.append(b"(Paragraph text of page %d, line %d) Tj" % (p, i))
                ops.append(b"%d -13 Td" % (-indent if i == 0 else 0))
            ops.append(b"0 -13 Td")
        ops.append(b"ET")
        content.append(b"\n".join(ops))
    return make_pdf(content)


# Stored documents: two from text_document's template (40 and 30 lines a
# page), two reports of one template that differ in their paragraphs, and a
# layout of another kind
DOCUMENTS = {
    "lines40": text_document(pages=3, lines=40),
    "lines30": text_document(pages=3, lines=30),
    "report-a": report([5, 8, 3, 9, 6]),
    "report-b": report([7, 4, 6, 5, 9]),
    "slides": make_pdf(
        [
            b"BT /F1 24 Tf 1 0 0 1 60 700 Tm (Title %d) Tj ET "
            b"BT /F1 14 Tf 1 0 0 1 90 600 Tm (point) Tj ET" % i
            for i in range(3)
        ]
    ),
}


@pytest.fixture(scope="module")
def stored() -> dict[str, dict[str, dict]]:
    """Each method's stored fingerprint of every document."""
    return {
        m: {d: identify.fingerprint(m, pdf) for d, pdf in DOCUMENTS.items()}
        for m in identify.METHODS
    }


def ranking(stored, method: str, leak: bytes) -> list[tuple[str, float]]:
    fp = identify.fingerprint(method, leak, leak=True)
    scores = identify.scores(method, stored[method], fp)
    return sorted(scores.items(), key=lambda x: (-x[1], x[0]))


LEAKS = {
    "copy": lambda pdf: stand_in_copy(pdf, seed=1),
    "redistilled": lambda pdf: redistill(stand_in_copy(pdf, seed=2)),
    "retypeset": lambda pdf: retypeset(stand_in_copy(pdf, seed=3), seed=3),
    "stripped-redistilled": lambda pdf: redistill(
        resave_stripped(stand_in_copy(pdf, seed=4))
    ),
}


# The rendered-page hash cannot tell the two reports apart (their 64-bit
# hashes differ by 4 bits, as much as a copy's: test_render_hashes_miss_
# paragraph_variants); every other pair it separates
RENDER_TIES = {"report-a": {"report-b"}, "report-b": {"report-a"}}


@pytest.mark.parametrize("method", identify.METHODS)
@pytest.mark.parametrize("leak", sorted(LEAKS))
def test_the_right_document_ranks_first(stored, method, leak):
    """Every document's leak, as a copy, re-distilled (MuPDF rewrites the
    content streams), retypeset glyph by glyph in random order, or stripped
    of its metadata and re-distilled: its own document scores at least
    0.95 and above every other, documents of the same template included
    (by render: except RENDER_TIES, which tie with it). Deterministic
    (seeded stand-in watermarks)."""
    for name, pdf in DOCUMENTS.items():
        made = LEAKS[leak](pdf)
        if leak != "copy":  # the structure no longer matches (D5)
            assert signal.count(made) != signal.count(pdf) or (
                signal.fingerprint(made) != signal.fingerprint(pdf)
            )
        scores = dict(ranking(stored, method, made))
        ties = RENDER_TIES.get(name, set()) if method == "render" else set()
        assert scores[name] >= 0.95, (leak, method, scores)
        assert all(
            s < scores[name] for d, s in scores.items() if d != name and d not in ties
        )


def test_render_hashes_miss_paragraph_variants(stored):
    """A finding of the comparison (D17): pages of one template that differ
    only in their paragraph breaks have 64-bit hashes 4 bits apart, within
    the distance a copy's render moves (up to 4 bits here), so render
    scores both reports alike; the layout fingerprint separates them."""
    a, b = (stored["render"][d]["pages"] for d in ("report-a", "report-b"))
    for p, q in zip(a, b):
        assert bin(int(p["hash"], 16) ^ int(q["hash"], 16)).count("1") <= 4
    leak = redistill(stand_in_copy(DOCUMENTS["report-a"], seed=7))
    render = dict(ranking(stored, "render", leak))
    layout = dict(ranking(stored, "layout", leak))
    assert render["report-b"] >= 0.95 and render["report-a"] >= 0.95
    assert layout["report-a"] == 1 and layout["report-b"] < 0.95


def test_same_template_documents_score_lower_by_layout(stored):
    """Two documents of one template share their line starts; their text
    rows differ, so the other one scores clearly lower (but may stay
    plausible: ranking, not exclusion)."""
    for a, b in (("lines40", "lines30"), ("report-a", "report-b")):
        scores = dict(ranking(stored, "layout", redistill(DOCUMENTS[a])))
        assert scores[a] == pytest.approx(1)
        assert scores[b] < 0.95


@pytest.mark.parametrize("method", identify.METHODS)
def test_deleted_and_added_pages_keep_the_document_first(stored, method):
    """A leak with a page deleted (re-distilled or not), or unknown pages
    appended, still ranks its document first and plausible: page count and
    sizes only lower a score, never exclude. (By render the other report
    ties, RENDER_TIES.)"""
    pdf = stand_in_copy(DOCUMENTS["lines30"], seed=5)
    unknown = make_pdf([b"BT /F1 30 Tf 1 0 0 1 100 400 Tm (Appendix) Tj ET"] * 2)
    for made in (
        delete_page(pdf, 1),
        append_pages(pdf, unknown),
        redistill(delete_page(pdf, 0)),
    ):
        (best, score), (_, second) = ranking(stored, method, made)[:2]
        assert best == "lines30" and score >= identify.PLAUSIBLE
        assert second < score
    # A leak holding two stored documents' pages scores both
    both = dict(ranking(stored, method, append_pages(pdf, DOCUMENTS["slides"])))
    assert min(both["lines30"], both["slides"]) >= identify.PLAUSIBLE


def test_another_page_size_lowers_but_does_not_exclude(stored):
    """The same content on A4 instead of Letter (e.g. a print to PDF on
    another paper size that keeps the positions) halves each page's
    similarity: still first, still plausible."""
    with pikepdf.open(io.BytesIO(DOCUMENTS["lines40"])) as pdf:
        for page in pdf.pages:
            page.obj.MediaBox = [0, 0, 595.28, 841.89]
        out = io.BytesIO()
        pdf.save(out)
    ranked = ranking(stored, "layout", out.getvalue())
    assert ranked[0] == ("lines40", pytest.approx(0.5))


def test_unrelated_documents_are_not_plausible(stored):
    other = make_pdf([b"BT /F1 9 Tf 300 100 Td (elsewhere) Tj ET"] * 2)
    for method in identify.METHODS:
        assert all(s < identify.PLAUSIBLE for _, s in ranking(stored, method, other))


def test_layout_fingerprint_definition():
    """The positions of the first show after each move, in default user
    space (cm, Tm, Td, TD, T*, TL, ', " and a Form XObject at every Do),
    rounded to 1 pt; a show after a show is skipped (its position depends
    on glyph widths); invisible text (Tr 3, 7) is skipped."""
    content = (
        b"BT /F1 10 Tf 100 700 Td (a) Tj (skipped) Tj 0 -12 Td (b) Tj "
        b"14 TL T* (c) Tj (d) ' 5 0 (e) \" 20 -10 TD (f) Tj T* (g) Tj "
        b"3 Tr 0 -30 Td (invisible) Tj 0 Tr ET "
        b"q 2 0 0 2 10 20 cm BT 1 0 0 1 30.4 40.6 Tm (h) Tj ET Q "
        b"q 1 0 0 1 200 0 cm /X Do Q /X Do"
    )
    pdf = make_pdf(
        [content], xobjects={"X": ([1, 0, 0, 1, 0, 100], b"BT 5 5 Td (x) Tj ET")}
    )
    (page,) = identify.layout_fingerprint(pdf)["pages"]
    assert page["size"] == [612, 792]
    points = list(zip(page["points"][0::2], page["points"][1::2]))
    expected = {
        (100, 700),  # a
        (100, 688),  # b
        (100, 674),  # c: T* with TL 14
        (100, 660),  # d: ' moves first
        (100, 646),  # e: " moves first
        (120, 636),  # f: TD sets TL = 10
        (120, 626),  # g
        (71, 101),  # h: 2 * (30.4, 40.6) + (10, 20) = (70.8, 101.2)
        (205, 105),  # the Form drawn inside cm (200, 0): (5, 5) + (0, 100)
        (5, 105),  # the same Form drawn again
    }
    assert set(points) == expected and len(points) == len(expected)
    assert points == sorted(points)


def test_positions_are_in_the_displayed_page():
    """A page with an offset crop box and /Rotate 90 gives the same points
    as the page a re-distiller writes with the box at the origin and the
    rotation in the content."""
    text = b"BT /F1 10 Tf 172 840 Td (corner) Tj 0 -100 Td (lower) Tj ET"
    with pikepdf.open(io.BytesIO(make_pdf([text]))) as pdf:
        page = pdf.pages[0].obj
        page.MediaBox = [100, 100, 712, 892]
        page.Rotate = 90
        out = io.BytesIO()
        pdf.save(out)
    # Displayed: 792 x 612; (u, v) relative to the box goes to (v, 612 - u)
    baked = make_pdf([b"0 -1 1 0 0 612 cm 1 0 0 1 -100 -100 cm " + text])
    with pikepdf.open(io.BytesIO(baked)) as pdf:
        pdf.pages[0].obj.MediaBox = [0, 0, 792, 612]
        flat = io.BytesIO()
        pdf.save(flat)
    a = identify.layout_fingerprint(out.getvalue())["pages"][0]
    b = identify.layout_fingerprint(flat.getvalue())["pages"][0]
    assert a == b and a["size"] == [792, 612]
    assert a["points"] == [640, 540, 740, 540]
    # pdfium renders both alike: the rotated size, and nearly the same hash
    ra = identify.render_fingerprint(out.getvalue())["pages"][0]
    rb = identify.render_fingerprint(flat.getvalue())["pages"][0]
    assert ra["size"] == rb["size"] == [792, 612]
    assert bin(int(ra["hash"], 16) ^ int(rb["hash"], 16)).count("1") <= 2


def test_matching_tolerates_crossing_a_rounding_boundary():
    """A position moved by 0.45 pt from x.49 crosses the 1 pt rounding
    boundary and still matches (the neighbouring cells count); one moved by
    3 pt does not."""

    def doc(x: float) -> bytes:
        return make_pdf(
            [
                b"BT /F1 10 Tf %.2f %d Td (line) Tj ET" % (x, y)
                for y in range(100, 700, 20)
            ]
        )

    stored = {"d": identify.layout_fingerprint(doc(72.49))}
    near = identify.layout_fingerprint(doc(72.94), None)
    far = identify.layout_fingerprint(doc(75.49), None)
    assert near["pages"][0]["points"][0] != stored["d"]["pages"][0]["points"][0]
    assert identify.scores("layout", stored, near)["d"] == 1
    assert identify.scores("layout", stored, far)["d"] < identify.PLAUSIBLE


def test_stored_points_are_capped_by_an_even_subsample():
    content = (
        b"BT /F1 2 Tf "
        + b" ".join(
            b"1 0 0 1 %d %d Tm (.) Tj" % (x, y)
            for x in range(10, 600, 10)
            for y in range(10, 400, 10)
        )
        + b" ET"
    )
    pdf = make_pdf([content])
    full = identify.layout_fingerprint(pdf, None)["pages"][0]["points"]
    capped = identify.layout_fingerprint(pdf)["pages"][0]["points"]
    assert len(full) // 2 == 59 * 39 > identify.MAX_POINTS
    assert len(capped) // 2 == identify.MAX_POINTS
    cells = set(zip(full[0::2], full[1::2]))
    assert set(zip(capped[0::2], capped[1::2])) <= cells
    # The subsample still finds its document
    leak = identify.layout_fingerprint(pdf, None)
    assert (
        identify.scores(
            "layout",
            {"d": {"format": 1, "pages": [{"size": [612, 792], "points": capped}]}},
            leak,
        )["d"]
        == 1
    )


def test_a_page_whose_content_cannot_be_parsed_has_no_points():
    pdf = make_pdf([b"BT /F1 10 Tf 72 700 Td (fine) Tj ET", b"BT (unterminated"])
    pages = identify.layout_fingerprint(pdf)["pages"]
    assert pages[0]["points"] == [72, 700] and len(pages) == 2
    with pytest.raises(ValueError, match="cannot read"):
        identify.layout_fingerprint(b"not a pdf")
    with pytest.raises(ValueError, match="cannot render"):
        identify.render_fingerprint(b"not a pdf")


def test_phash_definition():
    """_phash is imagehash's pHash: the 8 x 8 lowest frequencies of the
    32 x 32 DCT-II, each bit set when above the median (checked against a
    direct evaluation of the DCT sum)."""
    image = [
        [(x * 7 + y * 13) % 31 + (x > 15) * 40 for x in range(32)] for y in range(32)
    ]

    def coefficient(u, v):
        return sum(
            image[y][x]
            * math.cos(math.pi * (2 * x + 1) * u / 64)
            * math.cos(math.pi * (2 * y + 1) * v / 64)
            for y in range(32)
            for x in range(32)
        )

    coeffs = [coefficient(u, v) for v in range(8) for u in range(8)]
    ordered = sorted(coeffs)
    median = (ordered[31] + ordered[32]) / 2
    bits = "".join("1" if c > median else "0" for c in coeffs)
    assert identify._phash(image) == f"{int(bits, 2):016x}"


def test_render_fingerprint_shape():
    fp = identify.render_fingerprint(DOCUMENTS["lines40"])
    assert fp["format"] == identify.RENDER_FORMAT and len(fp["pages"]) == 3
    assert all(p["size"] == [612, 792] and len(p["hash"]) == 16 for p in fp["pages"])
    assert identify.valid("render", fp)


def test_malformed_stored_fingerprints_are_invalid(stored):
    layout = stored["layout"]["lines40"]
    render = stored["render"]["lines40"]
    assert identify.valid("layout", layout) and identify.valid("render", render)
    page = layout["pages"][0]
    for bad in (
        None,
        [],
        {**layout, "format": 0},
        {**layout, "pages": "x"},
        {**layout, "pages": [{**page, "points": page["points"][:-1]}]},
        {**layout, "pages": [{**page, "points": [1.5, 2]}]},
        {**layout, "pages": [{**page, "size": [1]}]},
        {**layout, "pages": [{**page, "points": [True, 2]}]},
    ):
        assert not identify.valid("layout", bad)
    for bad in (
        {**render, "pages": [{"size": [1, 2], "hash": "xyz"}]},
        {**render, "pages": [{"size": [1, 2], "hash": "g" * 16}]},
        layout,
    ):
        assert not identify.valid("render", bad)
    with pytest.raises(ValueError, match="unknown identification method"):
        identify.fingerprint("text", DOCUMENTS["lines40"])
    with pytest.raises(ValueError, match="unknown identification method"):
        identify.scores("text", {}, {})


def test_resolve_document():
    docs = {
        "0a1b2c3d4e5f60718293a4b5c6d7e8f9": {"name": "report.pdf"},
        "0a1b99999e5f60718293a4b5c6d7e8f9": {"name": "slides.pdf"},
        "ffff2c3d4e5f60718293a4b5c6d7e8f9": {"name": "0a1b"},
        "eeee2c3d4e5f60718293a4b5c6d7e8f9": {"name": "slides.pdf"},
    }
    first = "0a1b2c3d4e5f60718293a4b5c6d7e8f9"
    assert identify.resolve_document(docs, first) == first
    assert (
        identify.resolve_document(docs, "0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9") == first
    )
    assert identify.resolve_document(docs, "0a1b2") == first
    assert identify.resolve_document(docs, "report.pdf") == first
    assert identify.resolve_document(docs, "ffff") == "ffff2c3d4e5f60718293a4b5c6d7e8f9"
    # "0a1b" is a prefix of two ids and the name of a third
    with pytest.raises(ValueError, match="names 3 stored documents") as e:
        identify.resolve_document(docs, "0a1b")
    assert "report.pdf" in str(e.value) and "ffff2c3d" in str(e.value)
    with pytest.raises(ValueError, match="names 2 stored documents"):
        identify.resolve_document(docs, "slides.pdf")
    for unknown in ("", "abc0", "nothing.pdf"):
        with pytest.raises(ValueError, match="no stored document"):
            identify.resolve_document(docs, unknown)


TOOLS = {
    "pdftocairo": ["pdftocairo", "-pdf", "{src}", "{dst}"],
    "mutool-convert": ["mutool", "convert", "-o", "{dst}", "{src}"],
}


@pytest.mark.parametrize("tool", sorted(TOOLS))
def test_real_redistillers(stored, tool, tmp_path):
    """Real re-distillers (skipped where the tool is missing): the copy is
    identified by both methods, and its structure no longer matches."""
    command = TOOLS[tool]
    if shutil.which(command[0]) is None:
        pytest.skip(f"{command[0]} is not installed")
    src, dst = tmp_path / "in.pdf", tmp_path / "out.pdf"
    src.write_bytes(stand_in_copy(DOCUMENTS["lines30"], seed=6))
    subprocess.run(
        [c.format(src=src, dst=dst) for c in command], check=True, capture_output=True
    )
    made = dst.read_bytes()
    assert signal.fingerprint(made) != signal.fingerprint(DOCUMENTS["lines30"])
    for method in identify.METHODS:
        (best, score), (_, second) = ranking(stored, method, made)[:2]
        assert best == "lines30" and score >= 0.9 and second < score
