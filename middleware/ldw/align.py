"""Aligning a partial leak with stored documents (DECISIONS.md D18).

A leak whose content streams are intact but which lost or gained content (its
end cut off, a page deleted or inserted, a stream edited) no longer has any
stored document's fingerprint (D5). Its values are lined up with a stored
document's by their slot shapes (signal.shapes, stored at encryption):

1. Streams with identical hashes are matched in order (a longest common
   subsequence of the stream hashes, _stream_pairs); such streams are paired
   slot by slot.
2. Streams changed on both sides (between two matches, where pairing them
   loses no match) are paired in order and their tokens matched: the common
   prefix and suffix, then difflib's SequenceMatcher (autojunk off) in
   between, up to MAX_TOKEN_MATCH (_token_pairs).
   Deleted and inserted streams pair nothing: inserted content aligns to
   nothing and lowers no score.
3. An aligned slot counts when the leak's value, decoded with the stored
   slot's own coarse offset (C3), is within AGREE_PT of the original: the
   watermark is under 0.3 pt, C7's rounding under 0.001 pt. The number of such
   slots is the document's alignment score; it is a candidate when the score
   reaches floor(), and candidates are traced best first.

Everything here depends only on the leak and the store's public tracing data
(shapes, originals, manifests), never on a user key, so the candidates and
their number k are fixed before any score and the union bound over k traces at
epsilon / k each holds (A15).
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from . import signal

# An aligned value agrees with the original within this many points
AGREE_PT = 1.0
# Largest middle (tokens x tokens) of two changed streams matched with
# SequenceMatcher; beyond it only their common prefix and suffix are paired.
# Its longest-run-first search is quadratic or worse on long runs of a few
# repeated tokens: one wild store document (8,048 tokens in a stream) took
# 186 s against one leak (evaluation/truncation.py, 2026-12-07)
MAX_TOKEN_MATCH = 10**6


def _starts(shapes: dict) -> list[int]:
    """The global index of each stream's first slot."""
    out, n = [], 0
    for s in shapes["streams"]:
        out.append(n)
        n += len(s["tokens"])
    return out


def _stream_pairs(a: list[str], b: list[str]) -> list[tuple[int, int, bool]]:
    """(stored stream, leak stream, identical) for the streams the hash
    sequences a and b pair: a longest common subsequence, after the common
    prefix and suffix, taken at the earliest matches; where neither side
    matches, the streams in between are paired in order as changed (False)
    when that loses no match, and are otherwise left out (deleted from the
    stored document, or inserted in the leak).

    Not difflib's SequenceMatcher: it takes the longest contiguous run first,
    so with repeated stream hashes (identical page layouts) a document whose
    fifth page was edited had its last seven pages paired with its first
    seven."""
    out = []
    p = 0
    while p < len(a) and p < len(b) and a[p] == b[p]:
        out.append((p, p, True))
        p += 1
    s = 0
    while s < len(a) - p and s < len(b) - p and a[-1 - s] == b[-1 - s]:
        s += 1
    ma, mb = a[p : len(a) - s], b[p : len(b) - s]
    if set(ma) & set(mb):
        n, m = len(ma), len(mb)
        lcs = [[0] * (m + 1) for _ in range(n + 1)]  # of the suffixes ma[i:], mb[j:]
        for i in range(n - 1, -1, -1):
            row, below, x = lcs[i], lcs[i + 1], ma[i]
            for j in range(m - 1, -1, -1):
                row[j] = below[j + 1] + 1 if x == mb[j] else max(below[j], row[j + 1])
        i = j = 0
        while i < n and j < m:
            if ma[i] == mb[j]:
                out.append((p + i, p + j, True))
                i, j = i + 1, j + 1
            elif lcs[i + 1][j + 1] == lcs[i][j]:
                out.append((p + i, p + j, False))
                i, j = i + 1, j + 1
            elif lcs[i + 1][j] == lcs[i][j]:
                i += 1
            else:
                j += 1
    else:
        out.extend((p + t, p + t, False) for t in range(min(len(ma), len(mb))))
    out.extend((len(a) - s + t, len(b) - s + t, True) for t in range(s))
    return out


def align(stored: dict, leak: dict) -> list[tuple[int, int]]:
    """Pairs (stored slot, leak slot) of a stored document's shapes and a
    leak's, increasing in both."""
    a, b = stored["streams"], leak["streams"]
    sa, sb = _starts(stored), _starts(leak)
    pairs: list[tuple[int, int]] = []
    for i, j, same in _stream_pairs([s["hash"] for s in a], [s["hash"] for s in b]):
        if same:
            pairs.extend((sa[i] + t, sb[j] + t) for t in range(len(a[i]["tokens"])))
        else:
            pairs.extend(
                (sa[i] + x, sb[j] + y)
                for x, y in _token_pairs(a[i]["tokens"], b[j]["tokens"])
            )
    return pairs


def _token_pairs(a: list[str], b: list[str]) -> list[tuple[int, int]]:
    """Pairs of equal tokens of two changed streams: their common prefix and
    suffix, and SequenceMatcher's matching runs (autojunk off) in between
    when it is at most MAX_TOKEN_MATCH tokens by tokens.
    Stripping them first keeps a stream cut at its end (or edited in one
    place) from costing a quadratic match over thousands of repeated tokens."""
    p = 0
    while p < len(a) and p < len(b) and a[p] == b[p]:
        p += 1
    s = 0
    while s < len(a) - p and s < len(b) - p and a[-1 - s] == b[-1 - s]:
        s += 1
    out = [(t, t) for t in range(p)]
    ma, mb = a[p : len(a) - s], b[p : len(b) - s]
    if ma and mb and len(ma) * len(mb) <= MAX_TOKEN_MATCH:
        inner = SequenceMatcher(None, ma, mb, autojunk=False)
        for x, y, size in inner.get_matching_blocks():
            out.extend((p + x + t, p + y + t) for t in range(size))
    out.extend((len(a) - s + t, len(b) - s + t) for t in range(s))
    return out


def agreeing(
    pairs: list[tuple[int, int]],
    leak_values: list[float],
    original: list[float],
    manifest: dict,
) -> list[tuple[int, int]]:
    """The aligned pairs (stored walk index, leak walk index) on the stored
    document's Signal values whose leak value (page points, as
    signal.Layout.positions), less the stored value's coarse offset, is within
    AGREE_PT of the original, as (Signal index, leak walk index). Pairs on a
    baseline zero (C14) are not Signal values and are left out."""
    signal_of = {w: k for k, w in enumerate(signal.signal_slots(manifest))}
    offsets = signal.manifest_offsets(manifest)
    out = []
    for i, j in pairs:
        k = signal_of.get(i)
        if k is None:  # a baseline zero
            continue
        if abs(leak_values[j] - offsets[k] - original[k]) <= AGREE_PT:
            out.append((k, j))
    return out


def score(
    pairs: list[tuple[int, int]],
    leak_values: list[float],
    original: list[float],
    manifest: dict,
) -> int:
    """The alignment score: aligned slots whose values agree."""
    return len(agreeing(pairs, leak_values, original, manifest))


def floor(n: int, epsilon: float, width: int) -> float:
    """M_min, the tracing floor: the number of values below which A15's
    a-priori estimate for a single leaker among n users, at epsilon / 2 per
    domain (E3), is at least 1, i.e. 2 (1 + 1/l) ln(n / (epsilon / 2)) (D14's
    rule with one block)."""
    return 2 * (1 + 1 / width) * math.log(n / (epsilon / 2))


def chains(
    candidate: Candidate, leak_chains: list[int | None], slots: list[int]
) -> list[int | None]:
    """Text-line chain links over the stored Signal values for an aligned
    trace (slots: signal.signal_slots, each Signal value's walk index). A
    value is linked only when its leak partner's chain predecessor is aligned
    as far back in the stored walk as in the leak (aligned tokens carry the
    same chain distance, so it is the stored value's own predecessor),
    passing through aligned baseline zeros (C14) to the nearest agreeing
    Signal value; otherwise it has none."""
    signal_of = {j: k for k, j in candidate.pairs}
    out: list[int | None] = [None] * len(slots)
    for k, j in candidate.pairs:
        q = leak_chains[j]
        while q is not None and candidate.zeros.get(q) == slots[k] - (j - q):
            q = leak_chains[q]
        if (
            q is not None
            and q in signal_of
            and slots[signal_of[q]] == slots[k] - (j - q)
        ):
            out[k] = signal_of[q]
    return out


@dataclass
class Candidate:
    doc_id: str
    # The agreeing pairs (stored Signal index, leak walk index)
    pairs: list[tuple[int, int]]
    score: int  # len(pairs)
    gap: float  # median |leak - original| over them, pt
    # Leak walk index -> stored walk index of the pairs on a stored baseline
    # zero (C14): no Signal value, but chains pass through them
    zeros: dict[int, int] = field(default_factory=dict)


def candidates(
    store, leak_shapes: dict, leak_values: list[float], n: int, epsilon: float
) -> tuple[list[Candidate], list[str]]:
    """(the stored documents whose alignment score reaches floor(), best
    first: score descending, then median gap, then id; the ids of stored
    documents without shapes, which cannot be aligned). Key-free."""
    m_min = floor(n, epsilon, store.engine.width)
    found, without = [], []
    for doc_id in store.documents():
        stored = store.shapes(doc_id)
        if stored is None:
            without.append(doc_id)
            continue
        original, manifest = store.original(doc_id)
        offsets = signal.manifest_offsets(manifest)
        pairs = align(stored, leak_shapes)
        good = agreeing(pairs, leak_values, original, manifest)
        if len(good) >= m_min:
            gap = statistics.median(
                abs(leak_values[j] - offsets[k] - original[k]) for k, j in good
            )
            kept = set(signal.signal_slots(manifest))  # the rest: baseline zeros
            zeros = {j: i for i, j in pairs if i not in kept}
            found.append(Candidate(doc_id, good, len(good), gap, zeros))
    found.sort(key=lambda c: (-c.score, c.gap, c.doc_id))
    return found, without
