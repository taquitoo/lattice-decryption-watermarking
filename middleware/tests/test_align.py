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


def _aligned_agreement(stored_pdf, manifest, values, leak) -> tuple[list, int]:
    pairs = align.align(signal.shapes(stored_pdf), signal.shapes(leak))
    return pairs, align.agreement(pairs, signal.read(leak).positions, values, manifest)


def _page_slots(pdf_bytes: bytes) -> list[int]:
    return [v.page for v in signal.signal_values(pdf_bytes)]


def test_identical_shapes_align_every_slot(article):
    shapes = _shapes(["cm 4 1 -", "cm 5 1 -"], ["Td 0 1 -", "Td 1 1 -", "Td 0 1 2"])
    assert align.align(shapes, shapes) == [(i, i) for i in range(5)]
    pdf, manifest, values, copy = article
    pairs, score = _aligned_agreement(pdf, manifest, values, copy)
    walk = signal.count(pdf)
    assert walk == 1908 and len(values) == 1888
    assert pairs == [(i, i) for i in range(walk)]
    assert score == len(values)


def test_last_page_removed_aligns_the_rest(article):
    pdf, manifest, values, copy = article
    leak = drop_pages(copy, [11])
    m = signal.count(leak)
    assert m == sum(p < 11 for p in _page_slots(pdf))
    pairs, score = _aligned_agreement(pdf, manifest, values, leak)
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
    pairs, score = _aligned_agreement(pdf, manifest, values, leak)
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
    pairs, score = _aligned_agreement(pdf, manifest, values, leak)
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
    pairs, score = _aligned_agreement(pdf, manifest, values, leak)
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
    pairs, score = _aligned_agreement(pdf, manifest, values, leak)
    assert [i for i, _ in pairs] == list(range(walk))
    assert score == len(values)


def test_unrelated_documents_score_below_the_floor():
    """Two corpus documents from other producers: their aligned slots whose
    values agree stay below M_min = (1 + 1/l) 2 ln(n / epsilon), the tracing
    floor (D5), here 35.8 for 4 users at 1e-6 and width 8."""
    floor = (1 + 1 / 8) * 2 * math.log(4 / 1e-6)
    names = ["latex-article", "writer-report", "cairo-slides", "chromium-page"]
    pdfs = {n: (CORPUS / f"{n}.pdf").read_bytes() for n in names}
    for a in names:
        _, manifest, values = signal.split(pdfs[a])
        for b in names:
            if a != b:
                _, score = _aligned_agreement(pdfs[a], manifest, values, pdfs[b])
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


def test_chains_link_only_at_the_stored_distance():
    """A value is linked to its leak partner's chain predecessor only when
    that predecessor is aligned as far back in the stored walk: stored slot 2
    is missing from the leak, so stored 3 (leak 2, whose predecessor is leak
    1 = stored 1) is two slots after stored 1 but one in the leak, and stays
    unlinked; stored 1 links to stored 0."""
    candidate = align.Candidate("d", [(0, 0), (1, 1), (3, 2)], 3, 0.0)
    assert align.chains(candidate, [None, 0, 1], [0, 1, 2, 3]) == [None, 0, None, None]


def test_chains_pass_through_a_baseline_zero_only_at_its_distance():
    """Stored walk: Signal value, baseline zero (C14), Signal value; the leak
    aligns slot for slot. A chain passes through the aligned zero only when
    the zero is as far back in the stored walk as in the leak: aligned with
    stored slot 1 it links stored 2 to stored 0; aligned with a stored zero
    elsewhere (slot 7) it links nothing."""
    near = align.Candidate("d", [(0, 0), (1, 2)], 2, 0.0, {1: 1})
    far = align.Candidate("d", [(0, 0), (1, 2)], 2, 0.0, {1: 7})
    assert align.chains(near, [None, 0, 1], [0, 2]) == [None, 0]
    assert align.chains(far, [None, 0, 1], [0, 2]) == [None, None]


class _Store:
    """The store's key-free reads that align.candidates uses."""

    def __init__(self, docs: dict, width: int = 8):
        # id -> (shapes, original, manifest), or the exception reading its
        # original raises (its shapes are then 50 flat slots)
        self.docs = docs
        self.engine = type("E", (), {"width": width})()

    def documents(self):
        return sorted(self.docs)

    def shapes(self, doc_id):
        d = self.docs[doc_id]
        return _flat(50) if isinstance(d, Exception) else d[0]

    def original(self, doc_id):
        d = self.docs[doc_id]
        if isinstance(d, Exception):
            raise d
        return d[1], d[2]


def _flat(m: int) -> dict:
    tokens = ["Td 0 1 -"] * m
    return {
        "format": signal.SHAPE_FORMAT,
        "streams": [
            {
                "hash": hashlib.sha256("\n".join(tokens).encode()).hexdigest(),
                "tokens": tokens,
            }
        ],
    }


def _manifest(m: int) -> dict:
    return {"format": 4, "count": m, "baseline_zeros": []}


# M_min (D5) for 4 users at 1e-6 and width 8: (1 + 1/8) 2 ln(4e6)
FLOOR = 2.25 * math.log(4 / 1e-6)


def test_tied_alignment_scores_are_ordered_by_gap():
    """D18's order: agreement, then the median gap, then the id. Two
    documents with the same 50 slots both agree on every value (agreement
    50, above the floor 35.8); the leak is 0.1 pt from "b" and 0.3 pt from
    "a", so "b" comes first despite its id."""
    base = [float(10 * i) for i in range(50)]
    store = _Store(
        {
            "a": (_flat(50), [v - 0.2 for v in base], _manifest(50)),
            "b": (_flat(50), base, _manifest(50)),
        }
    )
    leak = [v + 0.1 for v in base]
    found, skipped = align.candidates(store, _flat(50), leak, FLOOR)
    assert [c.doc_id for c in found] == ["b", "a"] and skipped == {}
    assert [c.agreement for c in found] == [50, 50]


def test_an_unreadable_document_is_skipped_not_fatal():
    """A stored document whose original cannot be read is skipped and
    reported, like a document without shapes; the others are still aligned
    (the same-count route ranks such a document last, D16)."""
    base = [float(10 * i) for i in range(50)]
    store = _Store(
        {
            "bad": OSError("original.bin is truncated"),
            "good": (_flat(50), base, _manifest(50)),
            "old": (None, base, _manifest(50)),  # encrypted before D18
        }
    )
    found, skipped = align.candidates(store, _flat(50), base, FLOOR)
    assert [c.doc_id for c in found] == ["good"]
    assert skipped == {"bad": "unreadable", "old": "no shapes"}


def test_documents_that_cannot_reach_the_floor_are_never_matched_token_by_token(
    monkeypatch,
):
    """Two exact upper bounds skip the costly work (aligned pairs join
    identical tokens only; the floor is 35.8):
    - "far" shares no token with the leak: skipped before its original is
      even read (the whole-document bound);
    - "moved" shares 40 tokens, but its unchanged stream's 20 values are
      5 pt off the leak's (agreement 0 there) and its changed stream shares
      20 tokens, 0 + 20 < 35.8: skipped before token matching (the
      changed-stream bound);
    - "same" (identical, 50 agreeing) is found, without token matching."""
    calls, reads = [], []
    real = align._token_pairs

    def counted(a, b):
        calls.append((len(a), len(b)))
        return real(a, b)

    monkeypatch.setattr(align, "_token_pairs", counted)
    base = [float(10 * i) for i in range(50)]
    twenty = ["Td 0 1 -"] * 20
    leak = _shapes(twenty, ["Td 0 1 -"] * 30)
    moved = _shapes(twenty, ["Td 0 1 -"] * 20 + ["Tm 4 1 -"] * 10)
    store = _Store(
        {
            "far": (_shapes(["cm 4 1 -"] * 50), base, _manifest(50)),
            "moved": (moved, [v + 5 for v in base[:20]] + base[20:], _manifest(50)),
            "same": (leak, base, _manifest(50)),
        }
    )
    real_original = store.original

    def original(doc_id):
        reads.append(doc_id)
        return real_original(doc_id)

    store.original = original
    found, _ = align.candidates(store, leak, base, FLOOR)
    assert [c.doc_id for c in found] == ["same"] and found[0].agreement == 50
    assert "far" not in reads and "moved" in reads
    assert calls == []
