"""The evaluation experiments (paper §6; DECISIONS.md G1).

X1  separation: leaker and innocent scores as the number of values M grows
X2  quantization and noise (Eq 9): the leaker's score against the threshold
X3  averaging coalitions (Eq 10): which members are caught as c grows
X4  real PDF (corpus: latex-article): attacks applied to the decrypted file
X5  grid dither: an integer-coordinate PDF rounded back to its grid
X6  invisible offsets: rigid per-block shifts against a grid-snapping attacker
X7  calibration: false accusations over ~10^5 innocent scores (not in the
    default run: about 45 minutes)
X8  coalition bounds: members caught near c*/4 and c* (A14; not in the
    default full run: about 30 minutes)
X9  derivation: leaks re-set in part or in whole, and rounded leaks, through
    the derivation verdict and the derived-only domain (E4)

Every trace accuses with the per-trace threshold (A15, revised 2026-10-22) and
records how many innocent users it accused; the a-priori AccusationThreshold
is recorded next to it where the predictions use it.

Each function returns a JSON-serializable dict; run.py saves it.
"""

from __future__ import annotations

import cmath
import io
import math
import operator
import random
import statistics
import time

from common import (
    EPSILON,
    Population,
    c_every,
    c_star,
    delta_fixed,
    delta_paper,
    delta_per_trace,
    guilty_mean,
    innocent_std,
    log,
    member_caught,
    member_tail,
    member_std,
    corpus_pdf,
    corpus_values,
    residual,
    trace,
    z_squared,
)


def _layout(M: int, rng: random.Random) -> list[float]:
    """A synthetic layout: M page coordinates. The values do not affect the
    scores (only the residual does); the range keeps them realistic."""
    return [round(rng.uniform(0, 792), 3) for _ in range(M)]


def separation(pop: Population, Ms: list[int], innocents: int, records: int) -> dict:
    """X1: one leaker scored against `innocents` users for each M."""
    engine = pop.engine
    users = pop.ensure(innocents + 1)
    rng = random.Random(1)
    rows = []
    for M in Ms:
        for r in range(records):
            values = _layout(M, rng)
            ct, record = engine.encrypt_signal(pop.public_key, values)
            w = residual(engine.decrypt_signal(users[0], ct), values)
            t = trace(pop, w, record, users)
            innocent = t["scores"][1:]
            rows.append(
                {
                    "M": M,
                    "record": r,
                    "sigma_w": statistics.pstdev(w),
                    "guilty": t["scores"][0],
                    "innocent_std": statistics.pstdev(innocent),
                    "innocent_max": max(innocent),
                    "threshold": t["threshold"],
                    "predicted_std": innocent_std(M, engine.width),
                    "accused": [
                        j for j, s in enumerate(t["scores"]) if s > t["threshold"]
                    ],
                    "false_accusations": sum(s > t["threshold"] for s in innocent),
                }
            )
        last = rows[-1]
        log(
            f"X1 M={M}: guilty {last['guilty']:.3f}, innocent std "
            f"{last['innocent_std']:.4f} (predicted {last['predicted_std']:.4f}), "
            f"threshold {last['threshold']:.4f}"
        )
    return {"n": len(users), "epsilon": EPSILON, "rows": rows}


def _quantize(x: float, step: float, offset: float) -> float:
    return offset + step * round((x - offset) / step)


def quantization(
    pop: Population,
    datasets: dict[str, list[float]],
    deltas: list[float],
    innocents: int,
    records: int,
) -> dict:
    """X2: the leaker's copy is quantized (or noised) before it leaks.

    Attacks on every Signal value (absolute positions in page points):
      grid     rounding to a grid of step delta with a random offset per value
               (Eq 9's model: the grid is unrelated to the originals)
      aligned  rounding to multiples of delta (the grid of round originals)
      noise    adding Gaussian noise with the same variance, delta^2 / 12
    """
    engine = pop.engine
    users = pop.ensure(innocents + 1)
    rng = random.Random(2)
    rows = []
    for name, values in datasets.items():
        M = len(values)
        for r in range(records):
            ct, record = engine.encrypt_signal(pop.public_key, values)
            leaked = engine.decrypt_signal(users[0], ct)
            for delta in deltas:
                attacked = {
                    "grid": [
                        _quantize(x, delta, rng.uniform(0, delta)) for x in leaked
                    ],
                    "aligned": [_quantize(x, delta, 0.0) for x in leaked],
                    "noise": [x + rng.gauss(0, delta / 12**0.5) for x in leaked],
                }
                for attack, copy in attacked.items():
                    w = residual(copy, values)
                    if not any(w):  # the watermark is gone entirely
                        rows.append(
                            {
                                "dataset": name,
                                "M": M,
                                "record": r,
                                "delta": delta,
                                "attack": attack,
                                "erased": True,
                            }
                        )
                        continue
                    t = trace(pop, w, record, users)
                    v = delta**2 / 12
                    rows.append(
                        {
                            "dataset": name,
                            "M": M,
                            "record": r,
                            "delta": delta,
                            "attack": attack,
                            "erased": False,
                            "guilty": t["scores"][0],
                            "innocent_max": max(t["scores"][1:]),
                            "threshold": t["threshold"],
                            "estimate": t["estimate"],
                            "predicted_guilty": guilty_mean(1, v),
                            "predicted_innocent_std": innocent_std(
                                M, engine.width, 1, v
                            ),
                            "caught": t["scores"][0] > t["threshold"],
                            "false_accusations": sum(
                                s > t["threshold"] for s in t["scores"][1:]
                            ),
                        }
                    )
        log(
            f"X2 {name} (M={M}): delta* paper {delta_paper(M):.2f} pt, "
            f"per trace {delta_per_trace(M, len(users), engine.width):.2f} pt, "
            f"fixed threshold {delta_fixed(M, len(users), engine.width):.2f} pt"
        )
    return {
        "n": len(users),
        "epsilon": EPSILON,
        "datasets": {
            name: {
                "M": len(v),
                "delta_paper": delta_paper(len(v)),
                "delta_per_trace": delta_per_trace(len(v), len(users), engine.width),
                "delta_fixed": delta_fixed(len(v), len(users), engine.width),
            }
            for name, v in datasets.items()
        },
        "rows": rows,
    }


def collusion(
    pop: Population, Ms: list[int], cs: list[int], innocents: int, records: int
) -> dict:
    """X3: coalitions of c users average their copies (Eq 10).

    Members are users[innocents:innocents + c]; the first `innocents` users
    are never in a coalition. Every user (members and innocents) is scored.
    The tracer accuses with the per-trace threshold, which is not told c; the
    a-priori estimate for c_max = c is recorded next to it.
    """
    engine = pop.engine
    users = pop.ensure(innocents + max(cs))
    rng = random.Random(3)
    rows = []
    for M in Ms:
        for r in range(records):
            values = _layout(M, rng)
            ct, record = engine.encrypt_signal(pop.public_key, values)
            copies: list[list[float]] = []
            for c in cs:
                while len(copies) < c:
                    copies.append(
                        engine.decrypt_signal(users[innocents + len(copies)], ct)
                    )
                average = [sum(col) / c for col in zip(*copies)]
                w = residual(average, values)
                scored = users[: innocents + c]
                t = trace(pop, w, record, scored, c_max=c)
                members = t["scores"][innocents:]
                rows.append(
                    {
                        "M": M,
                        "record": r,
                        "c": c,
                        "n": len(scored),
                        "member_mean": statistics.fmean(members),
                        "member_min": min(members),
                        "innocent_max": max(t["scores"][:innocents]),
                        "threshold": t["threshold"],
                        "caught": sum(s > t["threshold"] for s in members) / c,
                        "false_accusations": sum(
                            s > t["threshold"] for s in t["scores"][:innocents]
                        ),
                        "estimate": t["estimate"],
                        "c_star": c_star(M, len(scored), engine.width),
                    }
                )
                log(
                    f"X3 M={M} r={r} c={c}: caught {rows[-1]['caught']:.2f}, "
                    f"threshold {t['threshold']:.3f}, member mean "
                    f"{rows[-1]['member_mean']:.3f}"
                )
    return {"innocents": innocents, "epsilon": EPSILON, "rows": rows}


TAIL_TS = [1.0, 2.0, 3.0, 3.5, 4.0, 4.5]  # X8's member tail points


def coalition_bounds(
    pop: Population,
    Ms: list[int],
    factors: list[float],
    users: int,
    records: int,
    min_innocents: int = 20,
) -> dict:
    """X8: averaging coalitions sampled densely around c*/4 and c* (A14).

    One pool of `users` users is scored in every trace, so n (and with it z,
    c* and c*/4) is the same for every coalition size. For each M the sizes
    are c = round(f · c*(M, n)) for f in `factors` (at least 2, distinct, and
    leaving at least `min_innocents` innocent users). Each record encrypts a
    fresh layout, shuffles the pool (seeded), and for every c averages the
    copies of the first c users of that order: the coalitions of one record
    are nested, those of different records independent. The tracer accuses
    with the per-trace threshold (A15), which is not told c.

    Scoring shortcut (accepted by the user, 2026-10-22). The tracer's
    TraceScores recomputes every user's expected watermark (ExpectedWatermark,
    about 21 ms per user at production size) each time it is called. X8
    scores many coalitions of the same record against the same users, so
    going through TraceScores once per coalition would recompute the same
    `users` watermarks once per coalition size: about 50 s per record and
    3 hours for the full run. Instead, every user's ExpectedWatermark is
    computed once per record, and each coalition's scores are
    <w, w_exp,j> / <w, w>, the exact formula TraceScores applies (A14), as
    plain dot products; the threshold still comes from the engine
    (TraceDeviation) for each coalition. The full run takes about 13 minutes.
    Safeguard: on the first record of each M the shortcut's scores and
    threshold are compared with the engine path (common.trace) and must
    agree, so if TraceScores ever changed, a rerun of X8 fails instead of
    silently measuring something else.

    Predictions per trace: the Gaussian member model (members ~ N(1,
    (1 + 1/l)(c - 1)/M), common.member_caught) against the trace's own
    threshold and against the a-priori estimate; "at least one member
    accused" is guaranteed whenever the threshold is below 1, since an exact
    average's member scores sum to c (recorded as member_sum).

    What it resolves: the model predicts no miss at c*/4 (the margin 1 - tau
    is about z member deviations, z ≈ 6), so the measurement is an upper
    bound on the per-member miss rate there: with K member scores at c ≈ c*/4
    and none missed, below 3/K at 95%. With 100 records that is K ≈ 2,400 at
    M = 4,096 (c ≈ 24, rate < 0.13%; every member caught in each trace, rate
    of a trace with a miss < 3%) and K ≈ 600 at M = 1,024 (rate < 0.5%).
    Near c* the caught fraction per point is a mean over records × c member
    scores, well within a few percent of its value. Because no miss at c*/4
    can be observed directly, the run also checks the members' score
    distribution itself (`member_tail`, as X7 does for innocent users): the
    lower tail of (S_i - 1) / sqrt((1 + 1/l)(c - 1)/M) over all member scores
    against the Gaussian model that predicts the miss rate.
    """
    engine = pop.engine
    width = engine.width
    pool = pop.ensure(users)
    n = len(pool)
    z = math.sqrt(z_squared(n))
    sizes = {}
    for M in Ms:
        cs = sorted({max(2, round(f * c_star(M, n, width))) for f in factors})
        if cs[-1] > n - min_innocents:
            raise ValueError(
                f"M = {M}: c up to {cs[-1]} leaves fewer than {min_innocents} "
                f"innocent users among {n}; raise `users`"
            )
        sizes[M] = cs
        log(f"X8 M={M}: c* = {c_star(M, n, width):.1f}, c = {cs}")
    rng = random.Random(8)
    rows = []
    for M in Ms:
        cs = sizes[M]
        for r in range(records):
            start = time.time()
            values = _layout(M, rng)
            ct, record = engine.encrypt_signal(pop.public_key, values)
            order = list(range(n))
            rng.shuffle(order)
            expected = [
                engine.expected_watermark(record, pool[j], pop.master_key)
                for j in range(n)
            ]
            total = [0.0] * M  # running sum of the members' copies
            joined = 0
            for c in cs:
                while joined < c:
                    copy = engine.decrypt_signal(pool[order[joined]], ct)
                    total = [a + b for a, b in zip(total, copy)]
                    joined += 1
                w = residual([t / c for t in total], values)
                ww = sum(x * x for x in w)
                scores = [sum(map(operator.mul, w, e)) / ww for e in expected]
                deviation = engine.trace_deviation(w, record)
                threshold = deviation * z
                estimate = engine.accusation_threshold(M, n, EPSILON, c)
                if r == 0 and c == cs[0]:
                    check = trace(pop, w, record, pool, c_max=c)
                    assert abs(check["threshold"] - threshold) <= 1e-12 * threshold
                    assert all(
                        abs(a - b) <= 1e-9 for a, b in zip(check["scores"], scores)
                    )
                members = [scores[j] for j in order[:c]]
                innocent = [scores[j] for j in order[c:]]
                accused = [s > threshold for s in members]
                s_pred = member_std(M, width, c)
                rows.append(
                    {
                        "M": M,
                        "record": r,
                        "c": c,
                        "n": n,
                        "c_star": c_star(M, n, width),
                        "c_every": c_every(M, n, width),
                        "threshold": threshold,
                        "estimate": estimate,
                        "caught": sum(accused) / c,
                        "at_least_one": any(accused),
                        "member_min": min(members),
                        "member_mean": statistics.fmean(members),
                        # around their mean, which is exactly 1 (sum c), so
                        # without Bessel's correction (stdev would be biased
                        # up by sqrt(c / (c - 1)))
                        "member_std": statistics.pstdev(members),
                        "member_sum": sum(members),
                        "member_std_pred": s_pred,
                        # the lowest member's margin over the threshold, in
                        # predicted member deviations
                        "margin": (min(members) - threshold) / s_pred,
                        "pred_caught": member_caught(threshold, M, width, c),
                        "pred_caught_apriori": member_caught(estimate, M, width, c),
                        "innocents": len(innocent),
                        "innocent_max": max(innocent),
                        "false_accusations": sum(s > threshold for s in innocent),
                        "members": [round(s, 6) for s in members],
                    }
                )
            last = rows[-1]
            log(
                f"X8 M={M} r={r}: c={cs[0]}..{cs[-1]}, at c={last['c']} caught "
                f"{last['caught']:.2f} (threshold {last['threshold']:.3f}), "
                f"{time.time() - start:.1f} s"
            )
    return {
        "users": n,
        "width": width,
        "epsilon": EPSILON,
        "records": records,
        "factors": factors,
        "sizes": {str(M): cs for M, cs in sizes.items()},
        "member_tail": {
            str(M): member_tail([r for r in rows if r["M"] == M], width, TAIL_TS)
            for M in Ms
        },
        "rows": rows,
    }


def _round_operands(pdf_bytes: bytes, decimals: int) -> bytes:
    """An attacker re-saves the PDF with every Signal operand rounded to
    `decimals` decimals of its own unit (what a lower-precision rewrite does)."""
    from ldw import signal

    return signal.rewrite_signal(
        pdf_bytes, lambda v: signal.format_operand(v.value, decimals)
    )


DOCUMENT = "latex-article"  # corpus/manifest.json
INTEGER_DOCUMENT = "reportlab-integer"


def pdf_attacks(store_path, users: int) -> dict:
    """X4: the real pipeline on a real PDF (the corpus's pdfLaTeX article):
    decrypt, attack the PDF, trace (the per-trace threshold needs no
    coalition size)."""
    from ldw import Payload, Store, decrypt_document, encrypt_document, signal
    from ldw import trace_document

    store = Store.create(store_path, {})
    ids = [f"user{j:02d}" for j in range(users)]
    log(f"X4: {users} users")
    for u in ids:
        store.add_user(u)
    payload = Payload.from_bytes(
        encrypt_document(store, corpus_pdf(DOCUMENT)).to_bytes()
    )
    credentials = store.credentials()
    copies = {u: decrypt_document(payload, credentials[u]) for u in ids[:3]}
    _, original, manifest = store.document(payload.doc_id.hex)
    integer_originals = sum(abs(v - round(v)) < 1e-9 for v in original) / len(original)

    def run(name: str, pdf: bytes, guilty: list[str]) -> dict:
        result = trace_document(store, pdf)
        values = signal.extract(pdf, manifest)
        shifts = [a - b for a, b in zip(values, original)]
        row = {
            "attack": name,
            "guilty": guilty,
            "accused": result.accused,
            "threshold": result.threshold,
            "guilty_scores": [result.scores[u] for u in guilty],
            "innocent_max": max(s for u, s in result.scores.items() if u not in guilty),
            "false_accusations": sum(u not in guilty for u in result.accused),
            "operand_threshold": result.operand_threshold,
            "untraceable": result.untraceable,
            "operand_guilty_scores": [result.operand_scores[u] for u in guilty],
            "operand_innocent_max": max(
                s for u, s in result.operand_scores.items() if u not in guilty
            ),
            "shift_rms": statistics.pstdev(shifts) if any(shifts) else 0.0,
            "shift_max": max(abs(s) for s in shifts),
        }
        log(f"X4 {name}: accused {row['accused']}, threshold {row['threshold']:.3f}")
        return row

    rows = [run("none", copies[ids[0]], [ids[0]])]
    for decimals in (3, 2, 1, 0):
        rows.append(
            run(
                f"round operands to {decimals} decimals",
                _round_operands(copies[ids[0]], decimals),
                [ids[0]],
            )
        )
    for c in (2, 3):
        extracted = [signal.extract(copies[u], manifest) for u in ids[:c]]
        average = [sum(col) / c for col in zip(*extracted)]
        rows.append(
            run(
                f"average of {c} copies",
                signal.inject(copies[ids[0]], manifest, average),
                ids[:c],
            )
        )
    return {
        "document": DOCUMENT,
        "M": len(original),
        "users": users,
        "integer_originals": integer_originals,
        "rows": rows,
    }


def datasets(rng_seed: int = 4) -> dict[str, list[float]]:
    """X2's inputs: two real Signals from the corpus (a LaTeX article, and a
    ReportLab document whose coordinates are all whole numbers, where the
    aligned grid is the grid of the originals) and a synthetic full block."""
    return {
        DOCUMENT: corpus_values(DOCUMENT),
        INTEGER_DOCUMENT: corpus_values(INTEGER_DOCUMENT),
        "synthetic (1 block)": _layout(16384, random.Random(rng_seed)),
    }


def integer_document(pages: int = 40, lines: int = 55) -> bytes:
    """A text document whose layout coordinates are all integers, as many
    generators write them (`72 740 Td`, `0 -13 Td`): the case where rounding
    a copy back to whole points recovers the original layout."""
    import pikepdf

    pdf = pikepdf.new()
    font = pdf.make_indirect(
        pikepdf.Dictionary(
            Type=pikepdf.Name.Font,
            Subtype=pikepdf.Name.Type1,
            BaseFont=pikepdf.Name.Helvetica,
        )
    )
    resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font))
    for p in range(pages):
        ops = [b"BT /F1 10 Tf 72 740 Td"]
        for i in range(lines - 1):
            indent = 18 if i % 9 == 0 else 0  # paragraph starts
            ops.append(
                b"(Page %d line %d of the document) Tj %d -13 Td" % (p, i, indent)
            )
            if indent:
                ops.append(b"-%d 0 Td" % indent)
        ops.append(b"(last line) Tj ET")
        ops.append(b"BT /F1 9 Tf 1 0 0 1 300 40 Tm (%d) Tj ET" % (p + 1))
        page = pikepdf.Dictionary(
            Type=pikepdf.Name.Page,
            MediaBox=[0, 0, 612, 792],
            Resources=resources,
            Contents=pdf.make_stream(b"\n".join(ops)),
        )
        pdf.pages.append(pikepdf.Page(page))
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue()


def _round_positions(pdf_bytes: bytes, manifest: dict, step: float) -> bytes:
    """An attacker rounds every absolute position (not the operands) to a
    multiple of `step` points and writes the differences back."""
    from ldw import signal

    values = signal.extract(pdf_bytes, manifest)
    return signal.inject(pdf_bytes, manifest, [_quantize(v, step, 0.0) for v in values])


def dither(store_path, users: int, amplitudes: list[float], records: int) -> dict:
    """X5: the grid dither (DECISIONS.md C9) against rounding to the grid of
    an integer-coordinate document, through the whole pipeline.

    Attacks on the leaker's decrypted PDF: its operands rounded to whole
    units, and its absolute positions rounded to whole points. The visible
    cost is the displacement of a user's copy from the clean original.
    """
    from ldw import Payload, Store, decrypt_document, encrypt_document, signal
    from ldw import trace_document

    store = Store.create(store_path, {})
    ids = [f"user{j:02d}" for j in range(users)]
    log(f"X5: {users} users")
    for u in ids:
        store.add_user(u)
    credentials = store.credentials()
    document = integer_document()
    clean = signal.split(document)[2]
    rows = []
    for amplitude in amplitudes:
        for r in range(records):
            payload = encrypt_document(store, document, dither=amplitude)
            payload = Payload.from_bytes(payload.to_bytes())
            copy = decrypt_document(payload, credentials[ids[0]])
            _, original, manifest = store.document(payload.doc_id.hex)
            shown = signal.extract(copy, manifest)
            shift = [a - b for a, b in zip(shown, clean)]
            dith = [a - b for a, b in zip(original, clean)]
            attacks = {
                "none": copy,
                "operands to whole units": _round_operands(copy, 0),
                "positions to whole points": _round_positions(copy, manifest, 1.0),
            }
            for attack, pdf in attacks.items():
                row = {
                    "amplitude": amplitude,
                    "record": r,
                    "attack": attack,
                    "M": len(clean),
                    "shift_rms": statistics.pstdev(shift),
                    "shift_max": max(abs(s) for s in shift),
                    "dither_rms": statistics.pstdev(dith),
                }
                try:
                    t = trace_document(store, pdf, doc_id=payload.doc_id.hex)
                except ValueError as e:  # no watermark left at all
                    row.update(erased=True, caught=False, error=str(e))
                else:
                    row.update(
                        erased=False,
                        caught=ids[0] in t.accused,
                        false_accusations=len(set(t.accused) - {ids[0]}),
                        absolute_margin=t.scores[ids[0]] / t.threshold,
                        operand_margin=t.operand_scores[ids[0]] / t.operand_threshold,
                    )
                rows.append(row)
            log(
                f"X5 A={amplitude} r={r}: "
                + ", ".join(
                    f"{x['attack']}: {'caught' if x['caught'] else 'missed'}"
                    for x in rows[-3:]
                )
                + f"; shift rms {rows[-1]['shift_rms']:.3f} max {rows[-1]['shift_max']:.3f}"
            )
    return {"users": users, "M": len(clean), "rows": rows}


def _circular_offset(values: list[float]) -> float:
    """The common fractional offset of values that sit near a unit grid
    shifted by an unknown amount (circular mean of the fractional parts)."""
    z = sum(cmath.exp(2j * math.pi * v) for v in values) / len(values)
    return cmath.phase(z) / (2 * math.pi)


def invisible_offsets(pop: Population, blocks: int, per_block: int, users: int) -> dict:
    """X6: can an offset that keeps every block's internal alignment (hence
    invisible) protect integer coordinates against rounding?

    Layout: `blocks` text blocks of `per_block` integer coordinates. Offsets:
    none; per value d ~ U(-0.5, 0.5) (C9, visible); one d ~ U(-0.5, 0.5) per
    block (a rigid, invisible shift of the block). Attacks: round every value
    to the integer grid; snap each block back onto the grid after estimating
    its common offset (equally invisible to readers).
    """
    engine = pop.engine
    keys = pop.ensure(users)
    rng = random.Random(6)
    M = blocks * per_block
    clean = [float(rng.randint(50, 750)) for _ in range(M)]
    rows = []
    for variant in ("none", "per value", "per block (rigid)"):
        if variant == "none":
            d = [0.0] * M
        elif variant == "per value":
            d = [rng.uniform(-0.5, 0.5) for _ in range(M)]
        else:
            shifts = [rng.uniform(-0.5, 0.5) for _ in range(blocks)]
            d = [shifts[i // per_block] for i in range(M)]
        original = [x + y for x, y in zip(clean, d)]
        ct, record = engine.encrypt_signal(pop.public_key, original)
        copy = engine.decrypt_signal(keys[0], ct)
        snapped = []
        for b in range(blocks):
            part = copy[b * per_block : (b + 1) * per_block]
            o = _circular_offset(part)
            snapped += [float(round(v - o)) for v in part]
        attacks = {
            "round to grid": [float(round(v)) for v in copy],
            "snap blocks": snapped,
        }
        row = {
            "variant": variant,
            "shift_rms": math.sqrt(sum((a - b) ** 2 for a, b in zip(copy, clean)) / M),
        }
        for name, attacked in attacks.items():
            w = residual(attacked, original)
            if not any(abs(x) > 1e-12 for x in w):
                row[name] = None  # erased: the copy equals the original
                continue
            t = trace(pop, w, record, keys)
            row[name] = t["scores"][0] / t["threshold"]
            row[name + " innocent max"] = max(t["scores"][1:]) / t["threshold"]
            row[name + " false accusations"] = sum(
                s > t["threshold"] for s in t["scores"][1:]
            )
        rows.append(row)
        log(f"X6 {variant}: {row}")
    return {"M": M, "blocks": blocks, "users": users, "rows": rows}


def calibration(
    store_path,
    users: int,
    Ms: list[int],
    records: int,
    coalition: int,
    batch_size: int = 64,
) -> dict:
    """X7: how often the per-trace threshold accuses innocent users, measured
    over many innocent scores (DECISIONS.md G3, A15).

    A store of `users` users lives on disk at store_path and is reused across
    runs (key generation dominates). Every case encrypts `records` fresh
    layouts; the leak is one user's copy (c = 1, for each M in Ms) or the
    average of `coalition` users' copies (at the largest M). All residuals and
    records are prepared first, then the users are streamed once in batches
    (Store.iter_users) and each batch scores every residual, so each key is
    loaded once. Every innocent score is kept, normalized by its trace's
    TraceDeviation (z, whose tail the sub-Gaussian bound covers) and by the
    a-priori spread sqrt((1 + 1/l) c/M) (z_apriori), for the tail comparison
    in EVALUATION.md.
    """
    from pathlib import Path

    from ldw import Store

    path = Path(store_path)
    store = Store(path) if (path / "config.json").is_file() else Store.create(path, {})
    have = store.user_count()
    if have < users:
        log(f"X7: generating {users - have} user keys (have {have})")
        start = time.time()
        for i in range(have, users):
            store.add_user(f"u{i:05d}")
        log(f"  done in {time.time() - start:.0f} s")
    ids = store.user_ids()
    n = len(ids)
    engine, pk, msk = store.engine, store.public_key, store.master_key
    rng = random.Random(7)

    cases = [(M, 1) for M in Ms] + [(max(Ms), coalition)]
    traces = []  # (M, c, members, residual, record)
    for M, c in cases:
        for r in range(records):
            values = _layout(M, rng)
            ct, record = engine.encrypt_signal(pk, values)
            members = [ids[(len(traces) * c + k) % n] for k in range(c)]
            copies = [engine.decrypt_signal(store.user_key(m), ct) for m in members]
            average = [sum(col) / c for col in zip(*copies)]
            w = residual(average, values)
            traces.append((M, c, members, w, record, engine.trace_deviation(w, record)))
    log(f"X7: {len(traces)} traces prepared, scoring {n} users")

    scores: list[dict[str, float]] = [{} for _ in traces]
    start = time.time()
    for b, batch in enumerate(store.iter_users(batch_size)):
        keys = [k for _, k in batch]
        for t, (_, _, _, w, record, _) in enumerate(traces):
            scores[t].update(
                zip((u for u, _ in batch), engine.trace_scores(w, record, keys, msk))
            )
        del batch, keys
        log(f"  batch {b + 1}: {time.time() - start:.0f} s")

    epsilons = [1e-2, 1e-3, 1e-6]
    rows = []
    spread = 1 + 1 / engine.width
    for (M, c, members, _, _, dev), by_user in zip(traces, scores):
        innocent = [s for u, s in by_user.items() if u not in members]
        thresholds = {
            str(eps): dev * math.sqrt(2 * math.log(n / eps)) for eps in epsilons
        }
        rows.append(
            {
                "M": M,
                "c": c,
                "members": [by_user[m] for m in members],
                "innocent_std": statistics.pstdev(innocent),
                "innocent_max": max(innocent),
                "deviation": dev,
                "thresholds": thresholds,
                "estimates": {
                    str(eps): engine.accusation_threshold(M, n, eps, c)
                    for eps in epsilons
                },
                "false_accusations": {
                    e: sum(s > tau for s in innocent) for e, tau in thresholds.items()
                },
                # normalized by the per-trace deviation, and by the a-priori
                # spread sqrt((1 + 1/l) c/M)
                "z": [round(s / dev, 4) for s in innocent],
                "z_apriori": [
                    round(s * math.sqrt(M / (spread * c)), 4) for s in innocent
                ],
            }
        )
    return {
        "users": n,
        "width": engine.width,
        "epsilons": epsilons,
        "cases": [{"M": M, "c": c} for M, c in cases],
        "records": records,
        "rows": rows,
    }


def _reset(pdf_bytes: bytes, manifest: dict, original: list[float], p: float, rng):
    """A leaker re-sets a random fraction p of the copy's Signal values to new
    positions drawn uniformly over the range of the document's positions (as
    re-typesetting or retyping part of it would); the others keep the copy's."""
    from ldw import signal

    values = signal.extract(pdf_bytes, manifest)
    low, high = min(original), max(original)
    for i in rng.sample(range(len(values)), round(p * len(values))):
        values[i] = rng.uniform(low, high)
    return signal.inject(pdf_bytes, manifest, values)


def _retypeset(pdf_bytes, manifest, original, rng, copy_operands: bool):
    """A leaker re-typesets keeping the leading: every chain start (and every
    value without a chain link) moves to a new random position over the range
    of the document's positions, and each later line keeps its step from the
    line before: the original's step (a re-typeset layout: no watermark left),
    or the copy's (`copy_operands`: whole text blocks shifted, the operands
    still carrying the watermark)."""
    from ldw import signal

    values = signal.extract(pdf_bytes, manifest)
    prev = signal.chains(pdf_bytes)
    low, high = min(original), max(original)
    new: list[float] = []
    for i, q in enumerate(prev):
        if q is None:
            new.append(rng.uniform(low, high))
        else:
            step = values[i] - values[q] if copy_operands else original[i] - original[q]
            new.append(new[q] + step)
    return signal.inject(pdf_bytes, manifest, new)


def derivation(
    store_path, users: int, fractions: list[float], repeats: int, leakers: int = 3
) -> dict:
    """X9: leaks that are not (entirely) derived from a watermarked copy
    (DECISIONS.md E4), through trace_document on the corpus's LaTeX article.

    Attacks on a leaker's decrypted PDF: none; a random fraction p of the
    values re-set to new random positions on the page (`_reset`), for each p
    in `fractions`, `repeats` times (seeded, the leaker rotating among the
    first `leakers` users); a re-typeset keeping the leading (`_retypeset`:
    chain starts moved, the original's steps), and the same with the copy's
    steps (whole blocks moved), `repeats` times each; the operands rounded
    to one decimal and to whole units. Every trace records the verdict and the three fractions, the
    leaker's score and threshold in each domain that ran, which domains
    accused the leaker, and the false accusations.
    """
    from ldw import Payload, Store, decrypt_document, encrypt_document, signal
    from ldw import trace_document
    from ldw.trace import derived_residual

    store = Store.create(store_path, {})
    ids = [f"user{j:02d}" for j in range(users)]
    log(f"X9: {users} users")
    for u in ids:
        store.add_user(u)
    payload = Payload.from_bytes(
        encrypt_document(store, corpus_pdf(DOCUMENT)).to_bytes()
    )
    doc_id = payload.doc_id.hex
    credentials = store.credentials()
    copies = {u: decrypt_document(payload, credentials[u]) for u in ids[:leakers]}
    _, original, manifest = store.document(doc_id)
    rng = random.Random(9)

    def run(attack: str, p: float | None, repeat: int, leaker: str, pdf: bytes):
        start = time.time()
        t = trace_document(store, pdf, doc_id=doc_id, epsilon=EPSILON)
        values = signal.extract(pdf, manifest)
        shifts = [a - b for a, b in zip(values, original)]
        domains = {"absolute": (t.scores, t.threshold)}
        if t.operand_scores is not None:
            domains["operands"] = (t.operand_scores, t.operand_threshold)
        if t.derived_scores is not None:
            domains["derived"] = (t.derived_scores, t.derived_threshold)
        # What the derived-only domain would give if it ran for every leak
        # (analysis only: it runs only when a value moved far, E4), at the
        # epsilon / 3 it would get with chains
        masked = derived_residual(shifts)
        if any(masked):
            record = store.document(doc_id)[0]
            key = store.user_key(leaker)
            engine = store.engine
            score = engine.trace_scores(masked, record, [key], store.master_key)[0]
            tau = engine.trace_threshold(masked, record, users, EPSILON / 3)
            if_run = score / tau
        else:
            if_run = None
        row = {
            "attack": attack,
            "p": p,
            "repeat": repeat,
            "leaker": leaker,
            "derivation": t.derivation,
            "restored": t.restored_fraction,
            "shifted": t.shifted_fraction,
            "moved": t.moved_fraction,
            "scores": {d: s[leaker] for d, (s, _) in domains.items()},
            "thresholds": {d: tau for d, (_, tau) in domains.items()},
            "accused_by": [d for d, (s, tau) in domains.items() if s[leaker] > tau],
            "caught": leaker in t.accused,
            "accused": t.accused,
            "false_accusations": sum(u != leaker for u in t.accused),
            "innocent_max_margin": max(
                s[u] / tau for s, tau in domains.values() for u in s if u != leaker
            ),
            "untraceable": t.untraceable,
            "derived_margin_if_run": if_run,
            "shift_rms": math.sqrt(sum(x * x for x in shifts) / len(shifts)),
            "seconds": time.time() - start,
        }
        log(
            f"X9 {attack} r={repeat}: {t.derivation} (moved {t.moved_fraction:.3f}),"
            f" leaker {'caught' if row['caught'] else 'missed'} by "
            f"{row['accused_by']}, false {row['false_accusations']}; derived-only "
            f"margin if run {if_run if if_run is None else round(if_run, 2)}"
        )
        return row

    rows = [run("none", None, 0, ids[0], copies[ids[0]])]
    for p in fractions:
        for r in range(repeats):
            leaker = ids[r % leakers]
            pdf = _reset(copies[leaker], manifest, original, p, rng)
            rows.append(run("re-set", p, r, leaker, pdf))
    for r in range(repeats):
        leaker = ids[r % leakers]
        for name, keep in (
            ("re-typeset keeping the leading", False),
            ("blocks moved, the copy's operands kept", True),
        ):
            pdf = _retypeset(copies[leaker], manifest, original, rng, keep)
            rows.append(run(name, None, r, leaker, pdf))
    for decimals in (1, 0):
        rows.append(
            run(
                f"operands rounded to {decimals} decimal{'s' if decimals != 1 else ''}",
                None,
                0,
                ids[0],
                _round_operands(copies[ids[0]], decimals),
            )
        )
    return {
        "document": DOCUMENT,
        "M": len(original),
        "users": users,
        "epsilon": EPSILON,
        "rows": rows,
    }
