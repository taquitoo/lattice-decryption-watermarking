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
        kappa = np.where(self.selected(orig_view), self.amplitude / SIGMA_W, 1.0)
        T = (np.array(view.points) + (kappa - 1.0) * w).tolist()
        copy, _ = snapping.write(copy, view, T, manifest)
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
    has_chains = any(q is not None for q in case.view.prev)
    eps = EPSILON / 2 if has_chains else EPSILON
    rr = float(r @ r)
    brute = {
        "scores": [float(r @ kw) / rr for kw in KW],
        "threshold": engine.trace_threshold((kappa * r).tolist(), case.record, n, eps)
        * float((kappa * r) @ (kappa * r))
        / rr,
    }
    if has_chains:
        D = _dense_chain(case.view.prev)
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
        "M": orig_view.M,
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


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--records", type=int, default=3)
    ap.add_argument("--users", type=int, default=20)
    ap.add_argument("--docs", nargs="*", default=bench.DOCS_QUICK)
    ap.add_argument("--out", default="A1")
    ap.add_argument("--validate-only", action="store_true")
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
    store_path = RESULTS / "A1-store"
    store, ids = snapping._ensure_store(store_path, args.users)
    keys = [k for batch in store.iter_users(64) for _, k in batch]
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
