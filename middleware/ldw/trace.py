"""Tracer: identify the user(s) behind a leaked PDF (paper §6.1, Eqs 6-8).

The leak is scored in two domains (DECISIONS.md E3): the absolute positions
the Signal encodes (C8), and the PDF's own operands, i.e. the differences
along each text-line chain. An attacker who rewrites the operands (rounds
them, say) adds noise that accumulates down every text block in the absolute
domain but stays per-operand in the operand domain, and vice versa for edits
to absolute positions. Each domain gets half of epsilon, so the probability
of accusing any innocent user stays at most epsilon.

Baseline zeros (DECISIONS.md C14), listed in the stored manifest (never
re-detected on the leak), are not scored in either domain: the leak's
positions are read as rendered and taken at the Signal values only, and a
value after a zero chains to its nearest ancestor in the Signal. An attacker
who writes something else than 0 there moves the rest of the line, as an edit
of any operand would.

The thresholds are computed for each trace (DECISIONS.md A15): given the
record and the leak, an innocent score is sub-Gaussian with a parameter the
engine computes (trace_deviation), so the bound holds whatever the leakers did
(any coalition, noise, rounding) and for any number of values, provided
OpenFHE's key sampler meets its specification.

Which stored document leaked (DECISIONS.md D5, D16): no marker is written
into protected PDFs. Unless the caller names the document (doc_id: its id, a
unique id prefix or its stored name), the candidates are every stored
document with the leak's walk count (a leak can be traced only against a
document whose slot k is its slot k), whatever its structural fingerprint:
nothing is excluded. They are traced in one pass, in order of how many of
their original values the leak's agree with (|leak - original| <= AGREE_PT,
no key; ties: the structural fingerprint first, then the median |leak -
original|, then the id), and the first
trace that accuses is returned, labelled "structure" (the leak has the
document's structural fingerprint, D5, and at least M_min values) or
"values". The candidates, their order and their number are fixed from the
leak and the stored originals before any score is computed, and each trace
runs at epsilon / (their number), so the probability of accusing any
innocent user stays at most epsilon over every trace (union bound);
stopping early only lowers the sum. A re-distilled leak (content streams
rewritten) keeps its pages and positions but not its operators: it has no
candidate; with --identify layout (or render) the method names its
document and the result says it could not be traced; by default it is "no
stored document matches".

A shaped document (DECISIONS.md C13) carries a public scale kappa per value:
user j's watermark there is kappa W_j, so a score is <r, kappa W_j>/<r, r>
(about 1 for the leaker): the engine's score of v = kappa r times <v, v>/<r, r>,
and the per-trace threshold of v takes the same factor (trace_deviation holds
for any v, A15); likewise in the operand domain with v = kappa D^T D r.
"""

from __future__ import annotations

import io
import math
import statistics
from dataclasses import dataclass, field

import pikepdf

from . import align, identify, shaping, signal
from .store import Store

# The labels of an accusing trace (Identification.stage)
STAGES = ("doc-id", "structure", "values", "aligned")
# beta (D18, the user's choice, 2026-12-09): the share of epsilon kept for
# the alignment round when some stored document has the leak's walk count;
# the same-count round gets the rest. Fixed before any score
ALIGNMENT_SHARE = 0.1


@dataclass
class Identification:
    """How the tracer chose the stored documents it traced (D16)."""

    # The label of the accusing trace: "doc-id" (named by the caller),
    # "structure" (the leak has the document's structural fingerprint, D5,
    # and at least min_values values), "values" (its structure changed,
    # its values still line up) or "aligned" (no stored document has its walk
    # count; traced on the values aligned with one by their slot shapes,
    # D18); None: no trace accused
    stage: str | None
    # The accusing trace's document; without an accusation, the document
    # the opt-in method names (plausible[0]), else None
    document: str | None
    # The opt-in method that names the probable document when nothing
    # accuses ("layout" or "render"); None (the default): none
    method: str | None
    # The method's score (0 to 1) of every stored document that has its
    # fingerprint; empty when no method was requested, a trace accused, or
    # the ranking was not possible
    scores: dict[str, float] = field(default_factory=dict)
    plausible: list[str] = field(default_factory=list)  # score >= PLAUSIBLE, best first
    # Plausible documents the leak was not traced against: neither a
    # same-count candidate nor an aligned one (D18; alignment runs only when
    # no stored document has the leak's walk count). Usually a re-distilled
    # copy, its content streams rewritten, which is not implemented yet
    # (TODO.md, "Re-distilled leaks are not traced")
    restructured: list[str] = field(default_factory=list)
    traced: list[str] = field(default_factory=list)  # in the order traced
    # Documents whose structural fingerprint the leak has although it has
    # fewer Signal values than min_values (D5): such a match is no
    # identification claim (it only breaks ties in the order)
    small_match: list[str] = field(default_factory=list)
    # M_min, the a-priori tracing floor for this store and epsilon (D5):
    # below it a structure match is not trusted; None when doc_id named the
    # document
    min_values: float | None = None
    # Each candidate's ranking keys (rank_candidates): the number of values
    # that agree with its original (-1: its files could not be read) and the
    # median |leak - original| in points (inf: unreadable)
    agreements: dict[str, int] = field(default_factory=dict)
    differences: dict[str, float] = field(default_factory=dict)


@dataclass
class TraceResult:
    doc_id: str
    scores: dict[str, float]  # user id -> normalized score, ~1 guilty, ~0 innocent
    threshold: float  # per-trace threshold for `scores` (DECISIONS.md A15)
    accused: list[str]  # users above a threshold in either domain, best first
    coordinates: int  # M, the number of layout values compared
    epsilon: float  # bound on the probability of accusing any innocent user
    # Every threshold is at least 1: not even a single leaker (score ~1) can be
    # accused from this leak (too few values, or too much added noise)
    untraceable: bool
    # The same in the operand domain (None when the document has no
    # text-line chains, and then `scores` uses all of epsilon)
    operand_scores: dict[str, float] | None = None
    operand_threshold: float | None = None
    # The stored documents the leak could be traced against (those with its
    # walk count, in id order; Identification.traced gives the order
    # traced), which share epsilon (D16); just doc_id when the caller named
    # the document
    candidates: list[str] = field(default_factory=list)
    # The document's shaping map (DECISIONS.md C13), None when it is not shaped
    shaping: str | None = None
    identification: Identification | None = None
    # Traced by alignment (DECISIONS.md D18; no stored document has the leak's
    # walk count): the stored values aligned and agreeing with the leak's;
    # None otherwise
    aligned: int | None = None
    # What the reading of the leak skipped as unreadable (signal.Layout.skipped)
    skipped: list[str] = field(default_factory=list)


@dataclass
class NoAccusation:
    """No traced document produces an accusation. `results` holds the trace
    against each document traced (each at epsilon / len(candidates)); it is
    empty when the leak could not be traced against any stored document but
    the requested method names one (identification.restructured: a
    document the leak was not traced against, usually a re-distilled copy)."""

    candidates: list[str]
    results: dict[str, TraceResult]
    accused: list[str] = field(default_factory=list)  # always empty
    doc_id: None = None
    identification: Identification | None = None
    # What the reading of the leak skipped as unreadable (signal.Layout.skipped)
    skipped: list[str] = field(default_factory=list)


def _operand_residual(residual: list[float], prev: list[int | None]):
    """(D r, D^T D r) for the chain-difference operator D, (D r)_i = r_i -
    r_prev(i). Scoring D^T D r with the engine scores D r against D w_j:
    <D^T D r, w_j> = <D r, D w_j>."""
    d = [x - (residual[q] if q is not None else 0.0) for x, q in zip(residual, prev)]
    dtd = list(d)
    for i, q in enumerate(prev):
        if q is not None:
            dtd[q] -= d[i]
    return d, dtd


def _weighted(
    x: list[float], kappas: list[float] | None, norm: float
) -> tuple[list[float], float]:
    """(v, <v, v>/norm), v = kappa x (C13): the engine scores <v, W_j>/<v, v>,
    so times <v, v>/norm the score is <x, kappa W_j>/norm, and the threshold
    takes the same factor. Without shaping v = x."""
    v = x if kappas is None else [k * a for k, a in zip(kappas, x)]
    return v, sum(a * a for a in v) / norm


def _read(pdf_bytes: bytes) -> signal.Layout | None:
    """The leak's Signal layout, or None if the traversal fails on it (a
    foreign file: identification still runs). A file that is not a PDF at
    all is a ValueError."""
    try:
        pikepdf.open(io.BytesIO(pdf_bytes)).close()
    except pikepdf.PdfError as e:
        raise ValueError(f"cannot read the leaked file as a PDF ({e})") from e
    try:
        return signal.read(pdf_bytes)
    except (pikepdf.PdfError, ValueError, TypeError, RecursionError):
        return None


def _rank(store: Store, pdf_bytes: bytes, method: str) -> dict[str, float]:
    """Every stored document's score under `method` against the leak;
    empty when no document has that fingerprint or the leak's cannot be
    computed (then the method names nothing)."""
    stored = store.identification(method)
    if not stored:
        return {}
    try:
        leak = identify.fingerprint(method, pdf_bytes, leak=True)
    except ValueError:
        return {}
    return identify.scores(method, stored, leak)


# A leak value agrees with an original value within 1 pt: the watermark is
# under about 0.3 pt (5 sigma_w; C7's rounding adds under 0.001 pt), and an
# attacker's rounding to whole points stays within 0.5 pt (D16)
AGREE_PT = align.AGREE_PT  # one rule for both routes (D16, D18)


def difference(layout: signal.Layout, original: list[float], manifest: dict) -> float:
    """The median |leak - original| over the values, the leak decoded with
    the document's own manifest (its coarse offsets, C3): about 0.67 sigma_w
    (0.034 pt) for the leak's own document, the typical layout difference
    for another one. Unweighted, so a shaped document (C13) needs no kappa.
    Key-free: it reads only the leak and the stored original (D16)."""
    return statistics.median(
        abs(a - b) for a, b in zip(layout.signal(manifest), original)
    )


def agreement(layout: signal.Layout, original: list[float], manifest: dict) -> int:
    """How many leak values agree with the original's (|leak - original| <=
    AGREE_PT), the leak decoded with the document's own manifest. Unlike
    the median it separates near-identical documents (the same report with
    a few paragraphs changed): the leak's own document agrees on every
    value, its near-sibling only where the two are equal. Key-free (D16)."""
    return sum(
        1 for a, b in zip(layout.signal(manifest), original) if abs(a - b) <= AGREE_PT
    )


def rank_candidates(
    store: Store, layout: signal.Layout, docs: list[str]
) -> list[tuple[str, int, float]]:
    """(doc, agreement, difference) for each of `docs`, most agreeing values
    first, then smallest difference, then id. A document whose original or
    manifest cannot be read (or does not fit the leak) gets (-1, inf):
    ranked last, never dropped. It uses no user key and no trace, so the
    order cannot depend on a score (D16's epsilon argument)."""
    keyed = []
    for d in docs:
        try:
            original, manifest = store.original(d)
            key = (
                agreement(layout, original, manifest),
                difference(layout, original, manifest),
            )
        except (OSError, ValueError, KeyError, TypeError):
            key = (-1, math.inf)
        keyed.append((d, *key))
    return sorted(keyed, key=lambda x: (-x[1], x[2], x[0]))


def _signal_count(store: Store, doc_id: str) -> int:
    """A stored document's number of Signal values M (its manifest's count;
    the baseline zeros, C14, are not among them); 0 when unreadable."""
    try:
        return int(store.original(doc_id)[1]["count"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def tracing_floor(store: Store, n: int, epsilon: float) -> float:
    """M_min = (1 + 1/l) 2 ln(n / epsilon), the tracing floor (X1: the
    a-priori threshold reaches 1 there; D14's warning is the same rule), for
    l the key width: a leak with fewer Signal values cannot be traced, so its
    structure match is not trusted (D5; the user's choice, 2026-12-07), and
    a stored document agreeing on fewer aligned values is not an alignment
    candidate (D18). The a-priori estimate is
    sqrt((1 + 1/l) f 2 ln(n / epsilon) / M) with f(1) = 1 (A15), so its
    square at M = 1 is the floor."""
    return store.engine.accusation_threshold(1, n, epsilon, 1) ** 2


def _candidates(
    store: Store, layout: signal.Layout | None, structural: dict[str, str]
) -> list[tuple[str, int, float]]:
    """The candidates (D16) in the order they are traced, each with its
    agreement and difference (rank_candidates): every stored document with
    the leak's walk count (M plus its baseline zeros, C14), whatever its structural fingerprint (nothing
    excluded), most agreeing values first; ties: the leak's structural
    fingerprint first, then the smaller difference, then the id. Fixed from
    the leak and the stored originals alone, before any score."""
    if layout is None:
        return []
    m = len(layout.positions)
    same_count = [d for d, c in store.walk_counts().items() if c == m]
    return sorted(
        rank_candidates(store, layout, same_count),
        key=lambda x: (-x[1], structural.get(x[0]) != layout.fingerprint, x[2], x[0]),
    )


def trace_document(
    store: Store,
    leaked_pdf: bytes,
    doc_id: str | None = None,
    epsilon: float = 1e-6,
    batch_size: int = 64,
    method: str | None = None,
) -> TraceResult | NoAccusation:
    """Score every user against a leaked copy.

    epsilon bounds the probability of accusing any innocent user, whatever
    the leakers did to their copies (A15: the thresholds are computed for
    this leak, so no coalition size is needed); it is split evenly between
    the two domains. User keys are loaded and scored
    batch_size at a time (a key is about 2 MB at production parameters, and
    peak memory is about 100 MB + 6 MB x batch_size: EVALUATION.md, "Scale");
    the scores do not depend on the batching.

    doc_id names the document (its id, a unique id prefix or its stored
    name; ambiguous: ValueError listing the matches) and skips
    identification. Without it, the candidates are every stored document
    with the leak's walk count, each traced at epsilon / k for k
    candidates (D16), most agreeing values first (|leak - original| <=
    AGREE_PT, key-free; ties: structural fingerprint match first, then the
    median |leak - original|, then id); the first trace that accuses is returned, labelled "structure"
    (the leak has the document's structural fingerprint and at least M_min
    values, tracing_floor) or "values". If none accuses, the leak is
    aligned with the rest of the store by slot shapes (D18) and those
    candidates traced on their agreeing values, labelled "aligned": the
    same-count round gets (1 - ALIGNMENT_SHARE) epsilon and the alignment
    round ALIGNMENT_SHARE epsilon, each shared evenly among its candidates;
    with no same-count document, alignment gets all of epsilon. Without an
    accusation: the
    single trace's TraceResult if there was one candidate, else
    NoAccusation. `method` ("layout", D16, or "render", D17; None, the
    default, computes no leak fingerprint) runs when the same-count round
    accuses nobody: its plausible documents not yet candidates are traced in
    the alignment round
    on whatever values line up with them, and it names the probable document
    when nothing accuses (a re-distilled copy with nothing lining up:
    NoAccusation with empty results); it never orders the same-count round.
    ValueError if nothing matches.
    """
    if not 0 < epsilon < 1:
        # Each domain and candidate gets a share of epsilon, so a value >= 1
        # could reach the engine as a valid-looking bound (1.5 -> 0.75 per
        # domain) and accuse innocent users
        raise ValueError(
            f"epsilon must be in (0, 1), got {epsilon}: it is the largest "
            "probability of accusing any innocent user, so 0 would accuse "
            "nobody ever and 1 or more would bound nothing"
        )
    if method is not None and method not in identify.METHODS:
        raise ValueError(
            f"unknown identification method {method!r} (use one of "
            f"{', '.join(identify.METHODS)})"
        )
    n = store.user_count()
    if not n:
        raise ValueError("the store has no users")
    layout = _read(leaked_pdf)
    if doc_id is not None:
        result = _trace_named(
            store, leaked_pdf, layout, doc_id, n, epsilon, batch_size, method
        )
    else:
        result = _trace_leak(store, leaked_pdf, layout, n, epsilon, batch_size, method)
    if layout is not None:
        result.skipped = list(layout.skipped)
    return result


def _trace_leak(
    store: Store,
    leaked_pdf: bytes,
    layout: signal.Layout | None,
    n: int,
    epsilon: float,
    batch_size: int,
    method: str | None,
) -> TraceResult | NoAccusation:
    """trace_document without a named document, on the leak already read."""
    structural = store.fingerprints()
    # The candidates, their order and their number are fixed here, before
    # any score: from the leak (its walk count, values and fingerprint)
    # and the stored originals and shapes, never from a user key or a
    # trace, so each candidate's trace is an ordinary per-trace test at
    # epsilon / k and the union bound keeps P[any innocent accused] <=
    # epsilon over all of them; stopping at the first accusation only
    # lowers the sum (D16). Every stored document with the leak's walk
    # count is a candidate, whatever its structural fingerprint: a leak
    # whose structure changed while its values still line up with its
    # document (X17 has four: clean -s, pdftocairo, Ghostscript) would
    # otherwise lose its document to a same-count one whose structure
    # matches by chance or by the leaker's design. Nothing is excluded.
    order = _candidates(store, layout, structural)
    same = sorted(d for d, _, _ in order)
    # The split between the rounds depends only on whether a same-count
    # document exists: known from the leak and the store before any score
    first = (1 - ALIGNMENT_SHARE) * epsilon if order else 0.0
    # A structure match labels an accusing trace "structure" only when the
    # leak has at least M_min values (D5: X17 matched unrelated 4- and
    # 8-value documents 16 times on collapsed leaks; below the floor a
    # match is no evidence and no trace can accuse anyway). M_min is fixed
    # by n and epsilon, before any score
    floor = tracing_floor(store, n, epsilon)
    matching = [d for d in same if structural.get(d) == layout.fingerprint]
    small_match: list[str] = []
    # The floor is on the Signal values M (the matched document's manifest
    # count), not the walk count m, which also holds baseline zeros (C14)
    if matching and min(_signal_count(store, d) for d in matching) < floor:
        small_match, matching = matching, []
    ident = Identification(
        None,
        None,
        method,
        small_match=small_match,
        min_values=floor,
        agreements={d: a for d, a, _ in order},
        differences={d: x for d, _, x in order},
    )
    candidates = list(same)
    results: dict[str, TraceResult] = {}
    errors: list[Exception] = []

    def done(result: TraceResult, d: str, stage: str) -> TraceResult:
        result.candidates = candidates
        result.epsilon = epsilon  # the bound over all candidate traces
        result.identification = ident
        ident.stage, ident.document = stage, d
        return result

    for d, _, _ in order:
        try:
            result = _trace(store, layout, d, n, first / len(order), batch_size)
        except (OSError, ValueError) as e:  # e.g. the leak equals its original
            errors.append(e)
            continue
        results[d] = result
        ident.traced.append(d)
        if result.accused:
            return done(result, d, "structure" if d in matching else "values")
        result.candidates, result.epsilon, result.identification = (
            candidates,
            epsilon,
            ident,
        )

    # Nobody accused. The opt-in method (D16, D17) is needed only from here
    # (it adds its plausible documents to the alignment round), so it runs
    # only now: it reads only the leak and the stored files, never a score,
    # and the round's candidate set is still fixed before any of its scores
    if method is not None:
        ident.scores = _rank(store, leaked_pdf, method)
        ident.plausible = sorted(
            (d for d, x in ident.scores.items() if x >= identify.PLAUSIBLE),
            key=lambda d: (-ident.scores[d], d),
        )

    # Align the leak with the rest of the store (D18)
    skipped: dict[str, str] = {}
    if layout is not None:
        leak_shapes = signal.shapes(leaked_pdf)
        found, skipped = align.candidates(store, leak_shapes, layout.positions, floor)
        found = [c for c in found if c.doc_id not in same]
        # Plausible documents (--identify) not yet candidates are traced too,
        # on whatever values line up with them (with none, they cannot be)
        aligned_ids = {c.doc_id for c in found}
        for d in ident.plausible:
            if d in same or d in aligned_ids:
                continue
            c = align.candidate_for(store, d, leak_shapes, layout.positions)
            if c is not None and c.agreement:
                found.append(c)
        candidates.extend(c.doc_id for c in found)
        candidates.sort()
        ident.agreements.update((c.doc_id, c.agreement) for c in found)
        ident.differences.update((c.doc_id, c.gap) for c in found)
        share = (epsilon - first) / len(found) if found else 0.0
        for c in found:
            try:
                result = _trace_aligned(store, layout, c, n, share, batch_size)
            except ValueError as e:  # the aligned values equal this original
                errors.append(e)
                continue
            results[c.doc_id] = result
            ident.traced.append(c.doc_id)
            if result.accused:
                return done(result, c.doc_id, "aligned")
            result.candidates, result.epsilon, result.identification = (
                candidates,
                epsilon,
                ident,
            )

    # No accusation: the opt-in method names the probable document
    if ident.plausible:
        ident.document = ident.plausible[0]
    # Plausible, but not traced: no value of the leak lines up with it
    ident.restructured = [d for d in ident.plausible if d not in candidates]
    if not results:
        if ident.restructured:
            return NoAccusation(candidates, {}, identification=ident)
        if errors:
            raise errors[0]
        why = {
            "no shapes": "have no slot shapes to align a partial copy with "
            "(encrypted before DECISIONS.md D18; re-encrypt them)",
            "unreadable": "could not be read to align a partial copy with",
        }
        unaligned = "".join(
            f"; {len(ids)} stored document(s) {why[r]}: {', '.join(ids)}"
            for r in why
            if (ids := sorted(d for d, x in skipped.items() if x == r))
        )
        if method is None:
            raise ValueError(
                "no stored document matches this file's structure, number of "
                "layout values or aligned values: the copy may have been "
                "re-distilled (its content streams rewritten, e.g. by printing "
                "to PDF); pass --identify layout to name the probable document"
                + unaligned
            )
        raise ValueError(
            "no stored document matches this file's structure or layout" + unaligned
        )
    if len(results) == 1 and len(candidates) == 1:
        (result,) = results.values()
        return result
    return NoAccusation(candidates, results, identification=ident)


def _trace_named(
    store: Store,
    leaked_pdf: bytes,
    layout: signal.Layout | None,
    ref: str,
    n: int,
    epsilon: float,
    batch_size: int,
    method: str | None,
) -> TraceResult:
    """Trace against the document the caller named, at all of epsilon."""
    doc_id = identify.resolve_document(store.documents(), ref)
    expected = store.walk_counts().get(doc_id)
    found = len(layout.positions) if layout is not None else None
    if found == expected:
        result = _trace(store, layout, doc_id, n, epsilon, batch_size)
    else:
        # Part of the copy cut off or added (D18): align it with the named
        # document only, and trace it on the agreeing values if at least
        # M_min of them line up (fewer could never accuse anyone)
        candidate = (
            align.candidate_for(
                store, doc_id, signal.shapes(leaked_pdf), layout.positions
            )
            if layout is not None
            else None
        )
        floor = tracing_floor(store, n, epsilon)
        if candidate is None or candidate.agreement < floor:
            seen = (
                f"{found} layout values found, {expected} expected"
                + (
                    f"; {candidate.agreement} line up with it after alignment, "
                    f"fewer than the {floor:.1f} any accusation needs"
                    if candidate is not None
                    else ""
                )
                if found is not None
                else "its content streams cannot be walked"
            )
            raise ValueError(
                f"the copy's structure does not match document {doc_id} ({seen}): "
                "it was probably re-distilled (its content streams rewritten, "
                "e.g. by printing to PDF), and tracing such copies is not "
                "implemented yet"
            )
        result = _trace_aligned(store, layout, candidate, n, epsilon, batch_size)
    result.candidates = [doc_id]
    result.identification = Identification("doc-id", doc_id, method, traced=[doc_id])
    return result


def _trace(
    store: Store,
    layout: signal.Layout,
    doc_id: str,
    n: int,
    epsilon: float,
    batch_size: int,
) -> TraceResult:
    """Trace a leak (already walked) against one stored document, scoring the
    store's n users batch_size at a time."""
    record, original, manifest = store.document(doc_id)
    leaked = layout.signal(manifest)
    residual = [a - b for a, b in zip(leaked, original)]  # Eq 6
    if not any(residual):
        raise ValueError(
            "the leaked copy carries no watermark: its layout equals the "
            "original (e.g. rounded back to round original coordinates; "
            "see DECISIONS.md C9)"
        )
    return _score(
        store,
        doc_id,
        record,
        manifest,
        residual,
        layout.signal_chains(manifest),  # the baseline zeros skipped (C14)
        n,
        epsilon,
        batch_size,
    )


def _score(
    store: Store,
    doc_id: str,
    record,
    manifest: dict,
    residual: list[float],
    prev: list[int | None],
    n: int,
    epsilon: float,
    batch_size: int,
) -> TraceResult:
    """Score the store's n users against a residual over a stored document's
    values (prev: its text-line chain links), in both domains (E3)."""
    engine, msk = store.engine, store.master_key
    kappas = shaping.kappa_of(manifest)  # None: not shaped
    has_chains = any(q is not None for q in prev)
    eps = epsilon / 2 if has_chains else epsilon

    # Shaped: the engine scores v = kappa r, rescaled by <v, v>/<r, r>; without
    # shaping v = r and the factor is 1, so an unshaped trace is unchanged
    v, factor = _weighted(residual, kappas, sum(x * x for x in residual))
    # The thresholds depend on the leak, the record and the number of users,
    # not on the keys (A15)
    threshold = engine.trace_threshold(v, record, n, eps) * factor
    operand_threshold = operand_scores = None
    if has_chains:
        d, dtd = _operand_residual(residual, prev)
        # Rescale to <D r, D w_j> / <D r, D r>: ~1 for a leaker, as in A14.
        # The engine scores D^T D r (kappa D^T D r when shaped), and the
        # deviation of those scores scales with them, so the threshold takes
        # the same factor
        dv, scale = _weighted(dtd, kappas, sum(x * x for x in d))
        operand_threshold = engine.trace_threshold(dv, record, n, eps) * scale
        operand_scores = {}

    by_user: dict[str, float] = {}
    for batch in store.iter_users(batch_size):
        ids, keys = [u for u, _ in batch], [k for _, k in batch]
        raw = engine.trace_scores(v, record, keys, msk)
        by_user.update((u, s * factor) for u, s in zip(ids, raw))
        if has_chains:
            raw = engine.trace_scores(dv, record, keys, msk)
            operand_scores.update((u, s * scale) for u, s in zip(ids, raw))
        del batch, keys  # release these keys before the next batch is loaded

    accused = {u for u, s in by_user.items() if s > threshold}
    if has_chains:
        accused |= {u for u, s in operand_scores.items() if s > operand_threshold}

    def margin(u: str) -> float:
        best = by_user[u] / threshold
        if operand_scores is not None:
            best = max(best, operand_scores[u] / operand_threshold)
        return best

    return TraceResult(
        doc_id,
        by_user,
        threshold,
        sorted(accused, key=lambda u: -margin(u)),
        len(residual),
        epsilon,
        threshold >= 1 and (operand_threshold is None or operand_threshold >= 1),
        operand_scores,
        operand_threshold,
        shaping=manifest["shaping"]["map"] if kappas is not None else None,
    )


def _trace_aligned(
    store: Store,
    layout: signal.Layout,
    candidate: align.Candidate,
    n: int,
    epsilon: float,
    batch_size: int,
) -> TraceResult:
    """Trace a partial leak against one stored document on its agreeing
    aligned values (D18): the residual is the leak value (decoded with the
    stored value's coarse offset, C3) minus the original on those Signal
    values and 0 elsewhere; text-line chains link only aligned neighbours,
    through aligned baseline zeros (C14). A15's threshold holds for any
    residual vector, so the scoring is _trace's."""
    record, original, manifest = store.document(candidate.doc_id)
    offsets = signal.manifest_offsets(manifest)
    residual = [0.0] * len(original)
    for i, j in candidate.pairs:
        residual[i] = layout.positions[j] - offsets[i] - original[i]
    if not any(residual):
        raise ValueError(
            "the leaked copy carries no watermark on its aligned values: they "
            "equal the original's"
        )
    prev = align.chains(candidate, layout.chains, signal.signal_slots(manifest))
    result = _score(
        store,
        candidate.doc_id,
        record,
        manifest,
        residual,
        prev,
        n,
        epsilon,
        batch_size,
    )
    result.aligned = len(candidate.pairs)
    return result
