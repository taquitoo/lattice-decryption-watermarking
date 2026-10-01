"""Shared fixtures: a small engine (N = 2048, Delta = 2^40, sigma_w ~ 0.08 pt,
as in the C++ test) and builders for synthetic PDFs."""

from __future__ import annotations

import io

import pikepdf
import pymupdf
import pytest

from ldw import Store

SMALL_CONFIG = {"N": 2048, "scale": 2.0**40}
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
