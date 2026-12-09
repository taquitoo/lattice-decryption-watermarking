"""Track A1: an offline simulation of perceptual shaping (TODO.md, "Resist
rounding").

Perceptual shaping gives every Signal value a public scale kappa >= 1, held
in the manifest: the broadcaster encrypts m / kappa and the client multiplies
the decrypted value by kappa, so a copy carries m + kappa * w and the tracer
takes kappa * W_j as user j's expected watermark. Nothing of it is in `ldw`
yet: `KappaEncoding` produces the copy shaping would publish from the
leaker's current copy (T = P + (kappa - 1) w, written at the copy's own
decimals with error feedback), and snapping's Scorer traces it against
kappa * W. The robustness benchmark (bench.py, X14) then attacks it.

    uv run python evaluation/shaping.py                 # bench + validation
    uv run python evaluation/shaping.py --validate-only
    uv run python evaluation/shaping.py --docs integer --out A1-a  # in parts,
    uv run python evaluation/shaping.py --merge A1-a A1-b ...      # then merged

Follow-up checks (A1b, 2026-11-09), each in its own part, merged into A1b:

    uv run python evaluation/shaping.py --check scaled --docs ... --out A1b-s1
    uv run python evaluation/shaping.py --check weights --out A1b-w
    uv run python evaluation/shaping.py --check x11 --out A1b-x11
    uv run python evaluation/shaping.py --merge-followup A1b-s1 ... --out A1b

Rules (which values are scaled; the amplitude is kappa * sigma_w in pt):
  grid  values whose original absolute position is a multiple of 1, 0.5 or
        0.1 pt (within 1e-6 pt), or whose written operand is an integer
  line  every value (all Signal values are line- or block-level positions)
"""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402

import bench  # noqa: E402
import snapping  # noqa: E402
from common import EPSILON, RESULTS, SIGMA_W, log, save  # noqa: E402

GRIDS = (1.0, 0.5, 0.1)  # pt
AMPLITUDES = (0.1, 0.15, 0.2, 0.3)  # pt: kappa * sigma_w
RULES = ("grid", "line")


def grid_values(view: snapping.View) -> list[bool]:
    """Per value: the original's absolute position lies within 1e-6 pt of a
    multiple of 1, 0.5 or 0.1 pt, or its written operand is an integer.
    `view` is the original's (shared with Track B)."""
    out = []
    for p, x in zip(view.points, view.written):
        on_grid = any(abs(p / g - round(p / g)) * g < snapping.TOL for g in GRIDS)
        integer = Decimal(x) == Decimal(x).to_integral_value()
        out.append(on_grid or integer)
    return out


class KappaEncoding(snapping.Encoding):
    """Perceptual shaping simulated on the current pipeline's copy."""

    trace_check = False  # trace_document does not know kappa

    def __init__(self, rule: str, amplitude: float):
        if rule not in RULES:
            raise ValueError(rule)
        self.rule, self.amplitude = rule, amplitude
        self.name = f"kappa {rule} {amplitude:g}"

    def selected(self, orig_view: snapping.View) -> np.ndarray:
        if self.rule == "line":
            return np.ones(orig_view.M, dtype=bool)
        return np.array(grid_values(orig_view), dtype=bool)

    def shape(self, copy, view, w, manifest, orig_view):
        # Over the Signal values (C14: not the baseline zeros)
        kappa = np.where(
            self.selected(orig_view)[view.slots], self.amplitude / SIGMA_W, 1.0
        )
        copy, _ = snapping.write(copy, view, view.moved((kappa - 1.0) * w), manifest)
        return copy, kappa


ENCODINGS = [KappaEncoding(r, a) for r in RULES for a in AMPLITUDES]


def _dense_chain(prev) -> np.ndarray:
    """D as a dense matrix: (D x)_i = x_i - x_prev(i)."""
    M = len(prev)
    D = np.eye(M)
    for i, q in enumerate(prev):
        if q is not None:
            D[i, q] = -1.0
    return D


def validate(store, ids, keys, name: str, encoding: KappaEncoding) -> dict:
    """The kappa scorer against a brute-force computation on one shaped copy:
    score_j = <r, kappa W_j>/<r, r> with W_j fresh from expected_watermark,
    the threshold trace_threshold(kappa r) <kappa r, kappa r>/<r, r>; the
    operand domain likewise with d = D r, D dense (scores <d, D kappa W_j>/
    <d, d>, threshold trace_threshold(kappa D^T d) |kappa D^T d|^2/<d, d>)."""
    from ldw import signal

    pdf = bench.document_pdf(name)
    orig_view = snapping.View(signal.signal_values(pdf))
    case = snapping.CopyCase(store, ids, keys, pdf, orig_view, 0, encoding)
    engine, msk, n = store.engine, store.master_key, len(keys)
    kappa = case.kappa
    r = case.w  # the clean shaped copy's residual
    W = np.array([engine.expected_watermark(case.record, k, msk) for k in keys])
    KW = kappa * W
    has_chains = any(q is not None for q in case.view.sprev)
    eps = EPSILON / 2 if has_chains else EPSILON
    rr = float(r @ r)
    brute = {
        "scores": [float(r @ kw) / rr for kw in KW],
        "threshold": engine.trace_threshold((kappa * r).tolist(), case.record, n, eps)
        * float((kappa * r) @ (kappa * r))
        / rr,
    }
    if has_chains:
        D = _dense_chain(case.view.sprev)
        d = D @ r
        dd = float(d @ d)
        v = kappa * (D.T @ d)
        brute["operand_scores"] = [float(d @ (D @ kw)) / dd for kw in KW]
        brute["operand_threshold"] = (
            engine.trace_threshold(v.tolist(), case.record, n, eps) * float(v @ v) / dd
        )
    fast = case.scorer.score(r)
    diff = 0.0
    for key, b in brute.items():
        f = fast[key]
        diff = max(diff, float(np.max(np.abs(np.atleast_1d(b) - np.atleast_1d(f)))))
    li = case.li
    out = {
        "document": name,
        "encoding": encoding.name,
        "M": len(case.view.slots),
        "scaled": int(np.sum(kappa > 1)),
        "max_abs_diff": diff,
        "leaker": brute["scores"][li],
        "threshold": brute["threshold"],
        "innocent_max": max(s for j, s in enumerate(brute["scores"]) if j != li),
        "w_rms": float(np.sqrt(np.mean(r * r))),
    }
    if has_chains:
        out.update(
            operand_leaker=brute["operand_scores"][li],
            operand_threshold=brute["operand_threshold"],
            operand_innocent_max=max(
                s for j, s in enumerate(brute["operand_scores"]) if j != li
            ),
        )
    out["false_accusations"] = sum(
        1
        for j in range(n)
        if j != li
        and (
            brute["scores"][j] > brute["threshold"]
            or (has_chains and brute["operand_scores"][j] > brute["operand_threshold"])
        )
    )
    log(f"A1 validate {name} [{encoding.name}]: {out}")
    assert diff < 1e-9, out
    return out


# ---------------------------------------------------------------------------
# Follow-up check 1: snapping attacks scaled to the amplitude

# Each encoding against X14's attacks and their variants scaled to its own
# amplitude (the attacker reads kappa sigma_w in the manifest)
FOLLOWUP_ENCODINGS = [
    (bench.CURRENT, None),
    (KappaEncoding("line", 0.15), 0.15),
    (KappaEncoding("line", 0.2), 0.2),
    (KappaEncoding("grid", 0.2), 0.2),
]


def scaled_check(docs, records, users, store_path) -> dict:
    """bench.run per encoding, with the attacks scaled to its amplitude."""
    out = None
    for enc, amplitude in FOLLOWUP_ENCODINGS:
        extra = bench.scaled_attacks(amplitude) if amplitude else {}
        part = bench.run(
            [enc],
            docs,
            records,
            users,
            store_path,
            attacks=[*bench.ATTACKS, *extra],
            catalogue={**bench.CATALOGUE, **extra},
        )
        if out is None:
            out = {**part, "attacks": {}}
        else:
            for name, entry in part["docs"].items():
                out["docs"].setdefault(name, {}).update(entry)
            out["seconds"] += part["seconds"]
        out["attacks"][enc.name] = list(part["attacks"])
    return out


# ---------------------------------------------------------------------------
# Follow-up check 3: weighted scores kappa^p


POWERS = (-1, 0, 1, 2)  # p = 1 is the Scorer's (expected watermark kappa W)


def weighted_vectors(r, kappa, prev, p):
    """The residual transforms whose engine scores <v, W_j>/<v, v> define
    the weighted scores (W_j unscaled): absolute v = kappa^p r, operands
    v = kappa^p D^T D r. Normalised so that a clean leaker scores 1:
    score_j = <v, W_j>/<r, kappa^(p-1) r> (operands <Dr, D kappa^(p-1) r>),
    with the threshold trace_threshold(v) <v, v>/(that norm). The margin
    score/threshold does not depend on the norm, and A15 holds for any v."""
    kp = kappa**p
    out = {"absolute": (kp * r, float(r @ (kappa ** (p - 1) * r)))}
    if any(q is not None for q in prev):
        d = snapping._chain_diff(prev, r)
        dtd = d.copy()
        for i, q in enumerate(prev):
            if q is not None:
                dtd[q] -= d[i]
        u = snapping._chain_diff(prev, kappa ** (p - 1) * r)
        out["operand"] = (kp * dtd, float(d @ u))
    return out


def weighted_margins(engine, record, W, r, kappa, prev, li, eps, p) -> dict:
    """Per domain: the leaker's score, threshold and margin, the largest
    innocent margin, and the accused innocents (W: unscaled expected
    watermarks, one row per user)."""
    n = len(W)
    out = {}
    for domain, (v, norm) in weighted_vectors(r, kappa, prev, p).items():
        vv = float(v @ v)
        if vv == 0 or norm == 0:
            out[domain] = None
            continue
        raw = W @ v / vv  # trace_scores(v)
        t = engine.trace_threshold(v.tolist(), record, n, eps)
        margins = raw / t
        out[domain] = {
            "score": float(raw[li] * vv / norm),
            "threshold": t * vv / norm,
            "margin": float(margins[li]),
            "innocent_max": float(np.max(np.delete(margins, li))),
            "false": int(np.sum(np.delete(margins, li) > 1)),
        }
    return out


def effective_m(kappa, p) -> float:
    """(sum kappa^(p+1))^2 / sum kappa^(2p+2): the participation of the
    clean leaker's weighted score (M when every kappa is equal)."""
    a = kappa ** (p + 1)
    return float(a.sum() ** 2 / (a @ a))


def validate_weights(store, ids, keys, name, encoding) -> dict:
    """weighted_margins against brute force: W_j fresh from
    expected_watermark, dense D, scores <r, kappa^p W_j>/<r, kappa^(p-1) r>
    and <Dr, D kappa^p W_j>/<Dr, D kappa^(p-1) r> computed directly, the
    thresholds trace_threshold(v) <v, v>/norm; and p = 1 against the
    Scorer (A1's kappa scorer)."""
    from ldw import signal

    pdf = bench.document_pdf(name)
    orig_view = snapping.View(signal.signal_values(pdf))
    case = snapping.CopyCase(store, ids, keys, pdf, orig_view, 0, encoding)
    engine, msk, n = store.engine, store.master_key, len(keys)
    kappa, r, prev, li = case.kappa, case.w, case.view.sprev, case.li
    W = np.array([engine.expected_watermark(case.record, k, msk) for k in keys])
    eps = case.scorer.eps
    D = _dense_chain(prev)
    has_chains = case.scorer.has_chains
    diff = 0.0
    for p in POWERS:
        fast = weighted_margins(
            engine, case.record, case.scorer.W / kappa, r, kappa, prev, li, eps, p
        )
        kp, km = kappa**p, kappa ** (p - 1)
        norm = float(r @ (km * r))
        v = kp * r
        scores = np.array([float(r @ (kp * w)) for w in W]) / norm
        thr = engine.trace_threshold(v.tolist(), case.record, n, eps) * (v @ v) / norm
        diff = max(diff, abs(scores[li] - fast["absolute"]["score"]))
        diff = max(diff, abs(thr - fast["absolute"]["threshold"]) / thr)
        diff = max(diff, abs(scores[li] / thr - fast["absolute"]["margin"]))
        if has_chains:
            d = D @ r
            norm = float(d @ (D @ (km * r)))
            v = kp * (D.T @ d)
            scores = np.array([float(d @ (D @ (kp * w))) for w in W]) / norm
            thr = (
                engine.trace_threshold(v.tolist(), case.record, n, eps) * (v @ v) / norm
            )
            f = fast["operand"]
            diff = max(diff, abs(scores[li] - f["score"]))
            diff = max(diff, abs(thr - f["threshold"]) / thr)
            diff = max(diff, abs(scores[li] / thr - f["margin"]))
        if p == 1:
            ref = case.scorer.score(r)
            diff = max(diff, abs(ref["scores"][li] - fast["absolute"]["score"]))
            diff = max(diff, abs(ref["threshold"] - fast["absolute"]["threshold"]))
            if has_chains:
                diff = max(
                    diff,
                    abs(ref["operand_scores"][li] - fast["operand"]["score"]),
                    abs(ref["operand_threshold"] - fast["operand"]["threshold"]),
                )
    out = {
        "document": name,
        "encoding": encoding.name,
        "scaled": int(np.sum(kappa > 1)),
        "max_rel_diff": float(diff),
    }
    log(f"A1b validate weights {name} [{encoding.name}]: {out}")
    assert diff < 1e-9, out
    return out


WEIGHT_ATTACKS = ["none", *bench.ROUNDING]


def weights_check(store, ids, keys, docs, records, encodings) -> dict:
    """The weighted scores for every p on the clean copy and under the
    rounding attacks: per (document, encoding, attack, p), the leaker's
    best margin per record, false accusations and the effective M."""
    from ldw import signal

    rows = []
    for name in docs:
        pdf = bench.document_pdf(name)
        orig_view = snapping.View(signal.signal_values(pdf))
        for enc in encodings:
            for rec in range(records):
                case = snapping.CopyCase(store, ids, keys, pdf, orig_view, rec, enc)
                view = case.view
                M = len(view.slots)
                kappa = np.ones(M) if case.kappa is None else np.asarray(case.kappa)
                W = case.scorer.W / kappa
                for attack in WEIGHT_ATTACKS:
                    spec = bench.CATALOGUE[attack]
                    T = snapping.apply(view, spec["steps"], None)
                    _, R = snapping.write(case.copy, view, T, case.manifest)
                    r = view.signal(R) - case.offsets - case.orig
                    for p in POWERS:
                        row = {
                            "document": name,
                            "M": M,
                            "encoding": enc.name,
                            "record": rec,
                            "attack": attack,
                            "p": p,
                            "effective_M": effective_m(kappa, p),
                            "erased": not np.any(r),
                        }
                        if np.any(r):
                            m = weighted_margins(
                                store.engine,
                                case.record,
                                W,
                                r,
                                kappa,
                                view.sprev,
                                case.li,
                                case.scorer.eps,
                                p,
                            )
                            row["domains"] = m
                            best = [x["margin"] for x in m.values() if x]
                            row["best_margin"] = max(best) if best else None
                            row["caught"] = bool(best) and max(best) > 1
                            row["false"] = sum(x["false"] for x in m.values() if x)
                        rows.append(row)
                log(f"A1b weights {name} [{enc.name}] r={rec}")
    return {"powers": list(POWERS), "attacks": WEIGHT_ATTACKS, "rows": rows}


def weights_summary(rows) -> list[dict]:
    from collections import defaultdict
    import statistics

    by = defaultdict(list)
    for r in rows:
        by[(r["document"], r["encoding"], r["attack"], r["p"])].append(r)
    out = []
    for (doc, enc, attack, p), rs in by.items():
        ms = [r["best_margin"] for r in rs if r.get("best_margin") is not None]
        out.append(
            {
                "document": doc,
                "encoding": enc,
                "attack": attack,
                "p": p,
                "effective_M": rs[0]["effective_M"],
                "caught": sum(bool(r.get("caught")) for r in rs),
                "records": len(rs),
                "margin": statistics.fmean(ms) if ms else None,
                "false": sum(r.get("false", 0) for r in rs),
            }
        )
    return out


def x11_check(store, ids, keys, name="reportlab-integer") -> dict:
    """X11's quick attacks on one record of `name` (the current pipeline),
    with run_document's trace_document cross-check on the clean copy and
    the strongest combined attack."""
    pdf = bench.document_pdf(name)
    r = snapping.run_document(
        store, ids, keys, name, pdf, 1, snapping.QUICK_ATTACKS, check=True
    )
    return {
        "document": name,
        "checked": [x["attack"] for x in r["rows"] if x.get("checked")],
        "rows": [
            {k: x.get(k) for k in ("attack", "caught", "best_margin", "disp_copy_rms")}
            for x in r["rows"]
        ],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--records", type=int, default=3)
    ap.add_argument("--users", type=int, default=20)
    ap.add_argument("--docs", nargs="*", default=bench.DOCS_QUICK)
    ap.add_argument("--out", default="A1")
    ap.add_argument("--validate-only", action="store_true")
    ap.add_argument("--check", choices=("scaled", "weights", "x11"))
    ap.add_argument("--merge-followup", nargs="+", metavar="NAME")
    ap.add_argument(
        "--merge",
        nargs="+",
        metavar="NAME",
        help="merge earlier runs' results (build/evaluation/NAME.json) into --out",
    )
    args = ap.parse_args()
    if args.merge:
        parts = [json.loads((RESULTS / f"{m}.json").read_text()) for m in args.merge]
        result = {**parts[0], "docs": {}, "seconds": 0.0}
        for part in parts:
            result["docs"].update(part["docs"])
            result["seconds"] += part["seconds"]
        result["summary"] = bench.summarize(result)
        save(args.out, result)
        print(bench.table(result["summary"]))
        return
    if args.merge_followup:
        result: dict = {"seconds": 0.0}
        for m in args.merge_followup:
            part = json.loads((RESULTS / f"{m}.json").read_text())
            result["seconds"] += part.pop("seconds", 0.0)
            for key, value in part.items():
                if key == "scaled" and "scaled" in result:
                    result["scaled"]["docs"].update(value["docs"])
                else:
                    result[key] = value
        if "scaled" in result:
            result["scaled"]["summary"] = bench.summarize(result["scaled"])
            print(bench.table(result["scaled"]["summary"]))
        save(args.out, result)
        return
    store_path = RESULTS / "A1-store"
    store, ids = snapping._ensure_store(store_path, args.users)
    keys = [k for batch in store.iter_users(64) for _, k in batch]
    if args.check == "scaled":
        part = scaled_check(args.docs, args.records, args.users, store_path)
        part["summary"] = bench.summarize(part)
        save(args.out, {"scaled": part, "seconds": part["seconds"]})
        print(bench.table(part["summary"]))
        return
    if args.check == "weights":
        import time

        start = time.time()
        checks = [
            validate_weights(
                store, ids, keys, "latex-article", KappaEncoding("grid", 0.2)
            ),
            validate_weights(
                store, ids, keys, "xelatex-cjk", KappaEncoding("grid", 0.2)
            ),
            validate_weights(
                store, ids, keys, "writer-report", KappaEncoding("line", 0.2)
            ),
        ]
        encs = [bench.CURRENT, KappaEncoding("line", 0.2), KappaEncoding("grid", 0.2)]
        part = weights_check(store, ids, keys, args.docs, args.records, encs)
        part["validation"] = checks
        part["summary"] = weights_summary(part["rows"])
        save(args.out, {"weights": part, "seconds": time.time() - start})
        return
    if args.check == "x11":
        save(args.out, {"x11_reportlab": x11_check(store, ids, keys)})
        return
    # Brute force (dense D) on chained documents: kappa varying along 164
    # chain links (latex-article, grid rule), and constant on every value
    checks = [
        validate(store, ids, keys, "latex-article", KappaEncoding("grid", 0.3)),
        validate(store, ids, keys, "xelatex-cjk", KappaEncoding("grid", 0.2)),
        validate(store, ids, keys, bench.INTEGER, KappaEncoding("line", 0.2)),
    ]
    if args.validate_only:
        return
    result = bench.run(
        [bench.CURRENT, *ENCODINGS], args.docs, args.records, args.users, store_path
    )
    result["validation"] = checks
    result["summary"] = bench.summarize(result)
    save(args.out, result)
    print(bench.table(result["summary"]))
    false = sum(x["false"] for x in result["summary"])
    log(f"A1: {false} false accusations")


if __name__ == "__main__":
    main()
