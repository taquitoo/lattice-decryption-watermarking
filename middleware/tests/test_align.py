"""Aligning a partial leak with a stored document by slot shapes (DECISIONS.md
D18): synthetic shapes and corpus PDFs edited with pikepdf. Seeded stand-in
watermarks, so every check is deterministic (F9)."""

from __future__ import annotations

import hashlib
import io
import math
import random
from pathlib import Path

import pikepdf
import pytest

from conftest import drop_last_text_block, drop_pages, insert_pages, random_pages

from ldw import align, signal

CORPUS = Path(__file__).resolve().parents[2] / "corpus" / "pdf"


def _shapes(*streams: list[str]) -> dict:
    """Shapes of the given token streams, hashed as signal.shapes does."""
    return {
        "format": signal.SHAPE_FORMAT,
        "streams": [
            {"hash": hashlib.sha256("\n".join(t).encode()).hexdigest(), "tokens": t}
            for t in streams
        ],
    }


@pytest.fixture(scope="module")
def article():
    """latex-article (12 pages, 1,908 walk values, 1,888 of them Signal
    values and 20 baseline zeros, C14): (original, manifest, values, copy)
    with a seeded 0.05 pt stand-in watermark written as inject does."""
    pdf = (CORPUS / "latex-article.pdf").read_bytes()
    syntax, manifest, values = signal.split(pdf)
    rng = random.Random(11)
    copy = signal.inject(syntax, manifest, [v + rng.gauss(0, 0.05) for v in values])
    return pdf, manifest, values, copy


def _signal(manifest, walk) -> int:
    """How many of these stored walk indices are Signal values (the others
    are baseline zeros, C14, which carry no watermark and score nothing)."""
    kept = set(signal.signal_slots(manifest))
    return sum(i in kept for i in walk)


def _aligned_score(stored_pdf, manifest, values, leak) -> tuple[list, int]:
    pairs = align.align(signal.shapes(stored_pdf), signal.shapes(leak))
    return pairs, align.score(pairs, signal.read(leak).positions, values, manifest)


def _page_slots(pdf_bytes: bytes) -> list[int]:
    return [v.page for v in signal.signal_values(pdf_bytes)]


def test_identical_shapes_align_every_slot(article):
    shapes = _shapes(["cm 4 1 -", "cm 5 1 -"], ["Td 0 1 -", "Td 1 1 -", "Td 0 1 2"])
    assert align.align(shapes, shapes) == [(i, i) for i in range(5)]
    pdf, manifest, values, copy = article
    pairs, score = _aligned_score(pdf, manifest, values, copy)
    walk = signal.count(pdf)
    assert walk == 1908 and len(values) == 1888
    assert pairs == [(i, i) for i in range(walk)]
    assert score == len(values)


def test_last_page_removed_aligns_the_rest(article):
    pdf, manifest, values, copy = article
    leak = drop_pages(copy, [11])
    m = signal.count(leak)
    assert m == sum(p < 11 for p in _page_slots(pdf))
    pairs, score = _aligned_score(pdf, manifest, values, leak)
    assert pairs == [(i, i) for i in range(m)]
    assert score == _signal(manifest, range(m))


def test_last_lines_of_a_stream_removed(article):
    """A stream cut inside: its hash changes, and its surviving slots align
    by the slot pass, those after the cut too."""
    pdf, manifest, values, copy = article
    leak = drop_last_text_block(copy, 4)
    m = signal.count(leak)
    removed = signal.count(pdf) - m
    assert removed > 0
    pairs, score = _aligned_score(pdf, manifest, values, leak)
    assert len(pairs) == m and score == _signal(manifest, [i for i, _ in pairs])
    assert all(i - j in (0, removed) for i, j in pairs)
    # every slot of the other pages is aligned (shifted after page 4)
    pages = _page_slots(pdf)
    stored = {i for i, _ in pairs}
    assert all(i in stored for i, p in enumerate(pages) if p != 4)


def test_middle_page_deleted(article):
    pdf, manifest, values, copy = article
    leak = drop_pages(copy, [5])
    pages = _page_slots(pdf)
    kept = [i for i, p in enumerate(pages) if p != 5]
    pairs, score = _aligned_score(pdf, manifest, values, leak)
    assert [i for i, _ in pairs] == kept
    assert [j for _, j in pairs] == list(range(len(kept)))
    assert score == _signal(manifest, kept)


def test_foreign_page_inserted(article):
    pdf, manifest, values, copy = article
    donor = (CORPUS / "writer-report.pdf").read_bytes()
    leak = insert_pages(copy, donor, {6: [0]})
    walk = signal.count(pdf)
    foreign = signal.count(leak) - walk
    assert foreign > 0
    pairs, score = _aligned_score(pdf, manifest, values, leak)
    assert [i for i, _ in pairs] == list(range(walk))
    first = sum(p < 6 for p in _page_slots(pdf))
    leak_side = {j for _, j in pairs}
    assert leak_side.isdisjoint(range(first, first + foreign))
    assert score == len(values)


def test_many_random_pages_inserted(article):
    """3x the document's values in inserted random pages, spread between its
    pages: every stored slot still aligns and the score is unchanged."""
    pdf, manifest, values, copy = article
    rng = random.Random(5)
    junk = random_pages(3 * len(values) // 40, seed=9)
    k = len(pikepdf.open(io.BytesIO(junk)).pages)
    where: dict[int, list[int]] = {}
    for page in range(k):
        where.setdefault(rng.randint(0, 12), []).append(page)
    leak = insert_pages(copy, junk, where)
    walk = signal.count(pdf)
    assert signal.count(leak) - walk >= 3 * walk
    pairs, score = _aligned_score(pdf, manifest, values, leak)
    assert [i for i, _ in pairs] == list(range(walk))
    assert score == len(values)


def test_unrelated_documents_score_below_the_floor():
    """Two corpus documents from other producers: their aligned slots whose
    values agree stay below M_min, the tracing floor (A15's a-priori single
    leaker at epsilon / 2 per domain), here for 4 users at 1e-6."""
    floor = align.floor(4, 1e-6, 8)
    assert floor == pytest.approx(2 * (1 + 1 / 8) * math.log(4 / 0.5e-6))
    names = ["latex-article", "writer-report", "cairo-slides", "chromium-page"]
    pdfs = {n: (CORPUS / f"{n}.pdf").read_bytes() for n in names}
    for a in names:
        _, manifest, values = signal.split(pdfs[a])
        for b in names:
            if a != b:
                _, score = _aligned_score(pdfs[a], manifest, values, pdfs[b])
                assert score < floor, (a, b, score)


def test_identical_pages_pair_in_place():
    """Twelve streams with one shape, the fifth cut short: every stream is
    paired with the one at its own place (a longest-contiguous-run match
    paired the last seven with the first seven), the cut one by the slot
    pass."""
    page = [f"Td {k % 2} 1 {'-' if k < 2 else 2}" for k in range(10)]
    stored = _shapes(*[page] * 12)
    leak = _shapes(*[page] * 4, page[:6], *[page] * 7)
    pairs = align.align(stored, leak)
    assert len(pairs) == 11 * 10 + 6
    # the cut stream holds 6 tokens, so the streams after it shift by 4
    assert all(i - j == (4 if i >= 50 else 0) for i, j in pairs)
    assert [(i, j) for i, j in pairs if i // 10 == 4] == [
        (40 + t, 40 + t) for t in range(6)
    ]


def test_long_changed_streams_pair_only_their_ends(monkeypatch):
    """Above MAX_TOKEN_MATCH a changed stream pair keeps only its common
    prefix and suffix (no quadratic token match); below it, the middle is
    matched too."""
    page = [f"Tm {4 + k % 2} 1 -" for k in range(40)]
    edited = page[:10] + ["cm 4 1 -"] + page[12:30] + ["cm 5 1 -"] + page[30:]
    stored, leak = _shapes(page), _shapes(edited)
    full = align.align(stored, leak)
    monkeypatch.setattr(align, "MAX_TOKEN_MATCH", 10)
    ends = align.align(stored, leak)
    assert ends == [(i, i) for i in range(10)] + [(i, i) for i in range(30, 40)]
    assert set(ends) < set(full) and len(full) == 38
