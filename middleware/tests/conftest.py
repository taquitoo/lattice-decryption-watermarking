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


def text_document(pages: int = 12, lines: int = 50) -> bytes:
    """A multi-page text document with plain and scaled text spaces: each line
    contributes two Signal values, M = 2 * pages * (lines + 1)."""
    content = []
    for p in range(pages):
        ops = [b"BT /F1 10 Tf 72 740 Td"]
        for i in range(lines - 1):
            ops.append(b"(Page %d line %d of the test document) Tj 0 -13 Td" % (p, i))
        ops.append(b"(last line) Tj ET")
        # A scaled text space: Td units are 12 pt here (DECISIONS.md C2)
        ops.append(b"BT /F1 1 Tf 12 0 0 12 300 60 Tm (scaled) Tj ET")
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


def round_operands(pdf_bytes: bytes, decimals: int = 0) -> bytes:
    """A leaker rewrites every Signal operand with `decimals` decimals."""
    return signal.rewrite_signal(
        pdf_bytes, lambda v: signal.format_operand(v.value, decimals)
    )


def reset_values(
    pdf_bytes: bytes,
    manifest: dict,
    original: list[float],
    fraction: float,
    seed: int,
    contiguous: bool = False,
) -> bytes:
    """A leaker re-sets round(fraction * M) of the copy's Signal values to new
    positions 2 to 30 pt away from the original (in either direction), as
    re-typesetting would; the other values keep the copy's. The values are
    chosen at random, or (contiguous) the first ones, i.e. whole leading
    pages of `text_document` when fraction * M is a multiple of a page's 102
    values. Seeded: the same values move by the same amounts for a seed."""
    rng = random.Random(seed)
    values = signal.extract(pdf_bytes, manifest)
    count = round(fraction * len(values))
    chosen = range(count) if contiguous else rng.sample(range(len(values)), count)
    for i in chosen:
        values[i] = original[i] + rng.choice((-1, 1)) * rng.uniform(2, 30)
    return signal.inject(pdf_bytes, manifest, values)


def retypeset(pdf_bytes: bytes, manifest: dict, original: list[float], seed: int):
    """A re-typeset layout that keeps the leading: every chain start (and
    every value without a chain link) moves 2 to 30 pt from the original, and
    every later line keeps the original's step from the line before, so its
    operand is unchanged and the layout carries no watermark (E4)."""
    rng = random.Random(seed)
    new: list[float] = []
    for i, q in enumerate(signal.chains(pdf_bytes)):
        if q is None:
            new.append(original[i] + rng.choice((-1, 1)) * rng.uniform(2, 30))
        else:
            new.append(new[q] + original[i] - original[q])
    return signal.inject(pdf_bytes, manifest, new)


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
