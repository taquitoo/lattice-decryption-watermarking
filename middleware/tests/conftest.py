"""Shared fixtures: a small engine (N = 2048, calibrated to sigma_w = 0.05 pt
like production, as in the C++ tests) and builders for synthetic PDFs."""

from __future__ import annotations

import io
import random

import pikepdf
import pymupdf
import pytest

from ldw import Payload, Store, decrypt_document, encrypt_document, signal

# Delta = Engine.calibrate_scale(N=2048): the root mean square of 2,000
# calibrations (2026-10-23; one spreads by 2.4%, the mean by 0.05%), so
# sigma_w = 0.05 pt as at production. The former 2^40 gave sigma_w = 0.0825,
# at which a key slot misrounds with probability 9e-7 per slot and the suite
# failed by chance about once in 1,000 runs (DECISIONS.md F9). The same value
# as engine/tests/test_util.hpp's kSmallScale and engine/python/tests.
SMALL_CONFIG = {"N": 2048, "scale": 1.815e12}
USERS = ["alice", "bob", "carol", "dave"]


def make_pdf(
    pages: list,
    xobjects: dict[str, tuple[list, bytes]] | None = None,
    user_unit: float | None = None,
) -> bytes:
    """A PDF with Helvetica as /F1. Each page is a content stream (bytes) or a
    list of streams; xobjects maps a name to (Matrix, content) of a Form
    XObject shared by every page."""
    pdf = pikepdf.new()
    font = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name.Font,
            Subtype=pikepdf.Name.Type1,
            BaseFont=pikepdf.Name.Helvetica,
        )
    )
    resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
    if xobjects:
        xdict = pikepdf.Dictionary()
        for name, (matrix, content) in xobjects.items():
            xdict[f"/{name}"] = pdf.make_stream(
                content,
                Type=pikepdf.Name.XObject,
                Subtype=pikepdf.Name.Form,
                BBox=[0, 0, 612, 792],
                Matrix=matrix,
                Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)),
            )
        resources.XObject = xdict
    for content in pages:
        streams = content if isinstance(content, list) else [content]
        page = pikepdf.Dictionary(
            Type=pikepdf.Name.Page,
            MediaBox=[0, 0, 612, 792],
            Resources=resources,
            Contents=pikepdf.Array([pdf.make_stream(s) for s in streams])
            if len(streams) > 1
            else pdf.make_stream(streams[0]),
        )
        if user_unit is not None:
            page.UserUnit = user_unit
        pdf.pages.append(pikepdf.Page(page))
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue()


def text_document(
    pages: int = 12, lines: int = 50, origin: tuple[int, int] = (72, 740)
) -> bytes:
    """A multi-page text document with plain and scaled text spaces: each line
    contributes two Signal values, M = 2 * pages * (lines + 1). `origin` is
    where each page's text block starts."""
    content = []
    for p in range(pages):
        ops = [b"BT /F1 10 Tf %d %d Td" % origin]
        for i in range(lines - 1):
            ops.append(b"(Page %d line %d of the test document) Tj 0 -13 Td" % (p, i))
        ops.append(b"(last line) Tj ET")
        # A scaled text space: Td units are 12 pt here (DECISIONS.md C2)
        ops.append(b"BT /F1 1 Tf 12 0 0 12 300 60 Tm (scaled) Tj ET")
        content.append(b"\n".join(ops))
    return make_pdf(content)


GLYPH_WIDTH = 5.56  # pt: Helvetica's "a" at 10 pt, the per-glyph step


def glyph_document(pages: int = 4, lines: int = 20, glyphs: int = 12) -> bytes:
    """A pdfium-style document: every glyph placed with its own `dx 0 Td`
    (DECISIONS.md C14), each line started by `-x -13 Td`, plus on every page a
    glyph-positioned line in a scaled text space (k = 12) that starts with
    `0 0 Td` (a baseline zero at a chain's anchor). Per text line: the line
    start's two values and glyphs - 1 x values are the Signal, glyphs - 1 ty
    operands are baseline zeros; the scaled line adds Tm's e, f and glyphs x
    values, and glyphs zeros. M = pages * (lines * (glyphs + 1) + glyphs + 2),
    plus pages * (lines * (glyphs - 1) + glyphs) baseline zeros."""
    content = []
    for p in range(pages):
        ops = [b"BT /F1 10 Tf 72 740 Td"]
        for i in range(lines):
            if i:
                ops.append(b"%.2f -13 Td" % (-GLYPH_WIDTH * (glyphs - 1)))
            ops.append(b"(a) Tj")
            for _ in range(glyphs - 1):
                ops.append(b"%.2f 0 Td (a) Tj" % GLYPH_WIDTH)
        ops.append(b"ET")
        ops.append(b"BT /F1 1 Tf 12 0 0 12 300 60 Tm 0 0 Td (a) Tj")
        for _ in range(glyphs - 1):
            ops.append(b"0.4633 0 Td (a) Tj")
        ops.append(b"ET")
        content.append(b"\n".join(ops))
    return make_pdf(content)


def word_origins(pdf_bytes: bytes) -> list[tuple[str, float, float]]:
    """(text, x0, y1) of every word, in reading order, via PyMuPDF."""
    out = []
    with pymupdf.open(stream=pdf_bytes) as doc:
        for page in doc:
            for w in page.get_text("words", sort=False):
                out.append((w[4], w[0], w[3]))
    return out


@pytest.fixture(scope="module")
def store(tmp_path_factory) -> Store:
    s = Store.create(tmp_path_factory.mktemp("store") / "s", SMALL_CONFIG)
    for user in USERS:
        s.add_user(user)
    return s


@pytest.fixture(scope="module")
def document() -> bytes:
    """The standard test document (integer coordinates, 1,224 Signal values)."""
    return text_document()


@pytest.fixture(scope="module")
def sibling_pdf() -> bytes:
    """The standard test document with each page's text block moved by 5 pt
    in x and y: the same structure and Signal count, and all but its 24
    scaled-text values 5 pt from the standard document's."""
    return text_document(origin=(77, 745))


@pytest.fixture(scope="module")
def payload(store, document):
    return encrypt_document(store, document, "test.pdf")


@pytest.fixture(scope="module")
def copies(store, payload) -> dict[str, bytes]:
    """Each user's decrypted copy, decrypted from the serialized payload."""
    blob = payload.to_bytes()
    credentials = store.credentials()
    return {
        u: decrypt_document(Payload.from_bytes(blob), credentials[u]) for u in USERS
    }


@pytest.fixture(scope="module")
def glyph_payload(store) -> tuple[bytes, Payload, dict[str, bytes]]:
    """glyph_document() encrypted (DECISIONS.md C14: M = 1,096 Signal values,
    928 baseline zeros), its payload and each user's copy."""
    pdf = glyph_document()
    payload = encrypt_document(store, pdf, "glyphs.pdf")
    credentials = store.credentials()
    return pdf, payload, {u: decrypt_document(payload, credentials[u]) for u in USERS}


def raw_pdf(
    content: bytes,
    header: bytes = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n",
    *,
    compress=None,
    ids: tuple[bytes, bytes] | None = None,
    extra: dict[int, bytes] | None = None,
    update: bytes | None = None,
) -> bytes:
    """A one-page PDF written byte by byte, as another producer would: the
    given header lines, the page content stream compressed by `compress`
    (a function of the bytes, or None for no filter), the trailer /ID, extra
    objects {number: body} that nothing references, and, with `update`, an
    incremental update that replaces the content stream by that one."""

    def stream(data: bytes) -> bytes:
        if compress is None:
            return b"<< /Length %d >>\nstream\n%s\nendstream" % (len(data), data)
        z = compress(data)
        return b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream" % (
            len(z),
            z,
        )

    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        4: stream(content),
        5: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        **(extra or {}),
    }
    size = max(objects) + 1
    id_entry = b""
    if ids is not None:
        id_entry = b" /ID [<%s><%s>]" % (ids[0].hex().encode(), ids[1].hex().encode())
    out = bytearray(header)
    offsets = {}
    for n in sorted(objects):
        offsets[n] = len(out)
        out += b"%d 0 obj\n%s\nendobj\n" % (n, objects[n])
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size
    for n in range(1, size):
        out += (
            b"%010d 00000 n \n" % offsets[n]
            if n in offsets
            else b"0000000000 65535 f \n"
        )
    out += b"trailer\n<< /Size %d /Root 1 0 R%s >>\nstartxref\n%d\n%%%%EOF\n" % (
        size,
        id_entry,
        xref,
    )
    if update is not None:
        offset = len(out)
        out += b"4 0 obj\n%s\nendobj\n" % stream(update)
        second = len(out)
        out += b"xref\n4 1\n%010d 00000 n \n" % offset
        out += b"trailer\n<< /Size %d /Root 1 0 R /Prev %d%s >>\n" % (
            size,
            xref,
            id_entry,
        )
        out += b"startxref\n%d\n%%%%EOF\n" % second
    return bytes(out)


def round_operands(pdf_bytes: bytes, decimals: int = 0) -> bytes:
    """A leaker rewrites every Signal operand with `decimals` decimals."""
    return signal.rewrite_signal(
        pdf_bytes, lambda v: signal.format_operand(v.value, decimals)
    )


def resave_stripped(pdf_bytes: bytes) -> bytes:
    """Delete the metadata and re-save linearized with object streams."""
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        if "/Info" in pdf.trailer:
            del pdf.trailer.Info
        if "/Metadata" in pdf.Root:
            del pdf.Root.Metadata
        out = io.BytesIO()
        pdf.save(
            out,
            linearize=True,
            object_stream_mode=pikepdf.ObjectStreamMode.generate,
        )
        return out.getvalue()


def insert_noop(pdf_bytes: bytes) -> bytes:
    """Prepend an invisible "q Q" to the first page's content stream."""
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        page = pdf.pages[0]
        instructions = list(pikepdf.parse_content_stream(page))
        noop = [
            pikepdf.ContentStreamInstruction([], pikepdf.Operator("q")),
            pikepdf.ContentStreamInstruction([], pikepdf.Operator("Q")),
        ]
        data = pikepdf.unparse_content_stream(noop + instructions)
        page.obj.Contents = pdf.make_stream(data)
        out = io.BytesIO()
        pdf.save(out)
        return out.getvalue()


def uncompressed(pdf_bytes: bytes) -> bytes:
    """The PDF with every stream and object written in plain text."""
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        out = io.BytesIO()
        pdf.save(
            out,
            compress_streams=False,
            stream_decode_level=pikepdf.StreamDecodeLevel.all,
            object_stream_mode=pikepdf.ObjectStreamMode.disable,
        )
        return out.getvalue()


def redistill(pdf_bytes: bytes) -> bytes:
    """A re-distilled copy as MuPDF writes it (`mutool clean -s`, garbage
    collected): content streams rewritten, so the Signal traversal (D5) no
    longer matches, while every page and position stays."""
    with pymupdf.open(stream=pdf_bytes) as doc:
        return doc.tobytes(clean=True, garbage=3)


def retypeset(pdf_bytes: bytes, seed: int = 0) -> bytes:
    """A foreign copy of the same pages: every glyph that PyMuPDF finds is
    drawn alone at its absolute origin (BT, Tm, one-character Tj), the
    glyphs of each page in a seeded random order, by pikepdf, without the
    original's structure or metadata."""
    rng = random.Random(seed)
    out = pikepdf.new()
    font = out.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name.Font,
            Subtype=pikepdf.Name.Type1,
            BaseFont=pikepdf.Name.Helvetica,
        )
    )
    with pymupdf.open(stream=pdf_bytes) as doc:
        for page in doc:
            height = page.rect.height
            glyphs = []
            for block in page.get_text("rawdict")["blocks"]:
                for line in block.get("lines", []):
                    for span in line["spans"]:
                        for ch in span["chars"]:
                            if ch["c"].strip() and ch["c"].isascii():
                                x, y = ch["origin"]
                                glyphs.append((x, height - y, ch["c"], span["size"]))
            rng.shuffle(glyphs)
            ops = []
            for x, y, c, size in glyphs:
                text = c.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                ops.append(
                    f"BT /F1 {size:g} Tf 1 0 0 1 {x:.3f} {y:.3f} Tm ({text}) Tj ET"
                )
            out.pages.append(
                pikepdf.Page(
                    pikepdf.Dictionary(
                        Type=pikepdf.Name.Page,
                        MediaBox=[0, 0, page.rect.width, height],
                        Resources=pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font)),
                        Contents=out.make_stream("\n".join(ops).encode()),
                    )
                )
            )
    data = io.BytesIO()
    out.save(data)
    return data.getvalue()


def stand_in_copy(pdf_bytes: bytes, seed: int = 0, sigma: float = 0.05) -> bytes:
    """The PDF with a seeded stand-in watermark: every Signal value moved by
    N(0, sigma^2) pt, as a decrypted copy's are (no store needed)."""
    rng = random.Random(seed)
    return signal.rewrite_signal(
        pdf_bytes, lambda v: v.value + rng.gauss(0, sigma) / v.k
    )


def delete_page(pdf_bytes: bytes, index: int) -> bytes:
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        del pdf.pages[index]
        out = io.BytesIO()
        pdf.save(out)
        return out.getvalue()


def append_pages(pdf_bytes: bytes, other: bytes) -> bytes:
    """The PDF with every page of `other` appended."""
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf, pikepdf.open(
        io.BytesIO(other)
    ) as extra:
        pdf.pages.extend(extra.pages)
        out = io.BytesIO()
        pdf.save(out)
        return out.getvalue()


# Partial leaks (DECISIONS.md D18): copies edited with pikepdf


def _edit(pdf_bytes: bytes, fn) -> bytes:
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        fn(pdf)
        out = io.BytesIO()
        pdf.save(out)
        return out.getvalue()


def drop_pages(pdf_bytes: bytes, indices) -> bytes:
    """The PDF without the given pages (0-based)."""

    def fn(pdf):
        for i in sorted(indices, reverse=True):
            del pdf.pages[i]

    return _edit(pdf_bytes, fn)


def drop_last_text_block(pdf_bytes: bytes, page: int) -> bytes:
    """The page's last BT ... ET block removed (its last lines of text)."""

    def fn(pdf):
        p = pdf.pages[page]
        ins = list(pikepdf.parse_content_stream(p))
        ops = [str(i.operator) for i in ins]
        end = len(ops) - 1 - ops[::-1].index("ET")
        start = end - ops[end::-1].index("BT")
        p.obj.Contents = pdf.make_stream(
            pikepdf.unparse_content_stream(ins[:start] + ins[end + 1 :])
        )

    return _edit(pdf_bytes, fn)


def drop_last_lines(pdf_bytes: bytes, page: int, lines: int) -> bytes:
    """The page's first text block loses its last `lines` lines: the
    instructions from its lines-th last Td up to its ET."""

    def fn(pdf):
        p = pdf.pages[page]
        ins = list(pikepdf.parse_content_stream(p))
        ops = [str(i.operator) for i in ins]
        end = ops.index("ET")
        tds = [i for i in range(end) if ops[i] in ("Td", "TD")]
        start = tds[-lines]
        p.obj.Contents = pdf.make_stream(
            pikepdf.unparse_content_stream(ins[:start] + ins[end:])
        )

    return _edit(pdf_bytes, fn)


def insert_pages(pdf_bytes: bytes, donor: bytes, where: dict[int, list[int]]) -> bytes:
    """Before page p of pdf_bytes (p = its page count: at the end), the
    donor's pages where[p], in order."""
    with (
        pikepdf.open(io.BytesIO(pdf_bytes)) as pdf,
        pikepdf.open(io.BytesIO(donor)) as d,
    ):
        n = len(pdf.pages)
        for p in sorted(where, reverse=True):
            for k in reversed(where[p]):
                if p >= n:
                    pdf.pages.append(d.pages[k])
                else:
                    pdf.pages.insert(p, d.pages[k])
        out = io.BytesIO()
        pdf.save(out)
        return out.getvalue()


def random_pages(count: int, seed: int) -> bytes:
    """`count` pages of random text lines and cm translations (seeded)."""
    import random

    rng = random.Random(seed)
    pages = []
    for _ in range(count):
        ops = []
        for _ in range(rng.randint(5, 15)):
            ops.append(
                b"q 1 0 0 1 %.2f %.2f cm BT /F1 %d Tf %.3f %.3f Td (r) Tj "
                b"0 %.3f Td (s) Tj ET Q"
                % (
                    rng.uniform(0, 600),
                    rng.uniform(0, 800),
                    rng.choice([8, 10, 12]),
                    rng.uniform(0, 100),
                    rng.uniform(0, 100),
                    rng.uniform(-20, 0),
                )
            )
        pages.append(b"\n".join(ops))
    return make_pdf(pages)
