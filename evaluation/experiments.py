"""The evaluation experiments (paper §6; DECISIONS.md G1).

X1  separation: leaker and innocent scores as the number of values M grows
X2  quantization and noise (Eq 9): the leaker's score against the threshold
X3  averaging coalitions (Eq 10): which members are caught as c grows
X4  real PDF (PIC.pdf): attacks applied to the decrypted file itself

Every trace accuses with AccusationThreshold (A15) and records how many
innocent users it accused.

Each function returns a JSON-serializable dict; run.py saves it.
"""

from __future__ import annotations

import io
import random
import statistics

from common import (
    EPSILON,
    PIC,
    Population,
    c_star,
    delta_corrected,
    delta_paper,
    guilty_mean,
    innocent_std,
    innocent_tail,
    log,
    pic_values,
    residual,
    trace,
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
            f"corrected {delta_corrected(M, len(users)):.2f} pt"
        )
    return {
        "n": len(users),
        "epsilon": EPSILON,
        "datasets": {
            name: {
                "M": len(v),
                "delta_paper": delta_paper(len(v)),
                "delta_corrected": delta_corrected(len(v), len(users)),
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
    The tracer accuses with c_max = c (the true coalition size); the
    threshold for c_max = 1 is recorded too, to show what underestimating the
    coalition does to innocent users.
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
                tau1 = engine.accusation_threshold(M, len(scored), EPSILON, 1)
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
                        "c_star": c_star(M, len(scored)),
                        "threshold_c1": tau1,
                        "caught_c1": sum(s > tau1 for s in members) / c,
                        "false_accusations_c1": sum(
                            s > tau1 for s in t["scores"][:innocents]
                        ),
                        "predicted_false_c1": innocents
                        * innocent_tail(tau1, innocent_std(M, engine.width, c)),
                    }
                )
                log(
                    f"X3 M={M} r={r} c={c}: caught {rows[-1]['caught']:.2f}, "
                    f"threshold {t['threshold']:.3f}, member mean "
                    f"{rows[-1]['member_mean']:.3f}"
                )
    return {"innocents": innocents, "epsilon": EPSILON, "rows": rows}


def _round_operands(pdf_bytes: bytes, decimals: int) -> bytes:
    """An attacker re-saves the PDF with every Signal operand rounded to
    `decimals` decimals of its own unit (what a lower-precision rewrite does)."""
    import pikepdf

    from ldw import signal

    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        streams, slots = signal._walk(pdf)
        for slot in slots:
            operands = signal._operands(streams, slot)
            operands[slot.operand] = signal._format(
                float(operands[slot.operand]), decimals
            )
        signal._write_back(pdf, streams)
        return signal._save(pdf)


def pdf_attacks(store_path, users: int) -> dict | None:
    """X4: the real pipeline on PIC.pdf: decrypt, attack the PDF, trace with
    c_max = the number of copies combined."""
    if not PIC.is_file():
        log("X4 skipped: docs/PIC.pdf is missing")
        return None
    from ldw import Payload, Store, decrypt_document, encrypt_document, signal
    from ldw import trace_document

    store = Store.create(store_path, {})
    ids = [f"user{j:02d}" for j in range(users)]
    log(f"X4: {users} users")
    for u in ids:
        store.add_user(u)
    payload = Payload.from_bytes(encrypt_document(store, PIC.read_bytes()).to_bytes())
    credentials = store.credentials()
    copies = {u: decrypt_document(payload, credentials[u]) for u in ids[:3]}
    _, original, manifest = store.document(payload.doc_id.hex)
    integer_originals = sum(abs(v - round(v)) < 1e-9 for v in original) / len(original)

    def run(name: str, pdf: bytes, guilty: list[str]) -> dict:
        result = trace_document(store, pdf, c_max=len(guilty))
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
        "M": len(original),
        "users": users,
        "integer_originals": integer_originals,
        "rows": rows,
    }


def datasets(rng_seed: int = 4) -> dict[str, list[float]]:
    """X2's inputs: PIC.pdf's real Signal (if present) and a synthetic
    full block."""
    out = {}
    pic = pic_values()
    if pic is not None:
        out["PIC.pdf"] = pic
    out["synthetic (1 block)"] = _layout(16384, random.Random(rng_seed))
    return out
