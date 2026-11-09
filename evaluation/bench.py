"""X14: the robustness benchmark (DECISIONS.md G9, TODO.md "Resist rounding").

One yardstick for every defence against an informed leaker: the same
documents, the same attacks (rounding back to a grid, as X5, and X11's blind
regularity snapping) and the same metrics, for copies produced by any
`snapping.Encoding` (the current pipeline, a dither mode, perceptual shaping,
a structure-preserving variant, ...). Displacements are reported in units of
the visibility budget B0 = Eq 12 (99.7% of the shifts within 0.15 pt, so an
RMS of 0.05 pt): `rms_b0` = RMS / 0.05 and `q997_b0` = 99.7% quantile / 0.15.

Used as a library by the tracks' drivers:

    import bench
    result = bench.run([bench.CURRENT, MyEncoding()], bench.DOCS_QUICK, records=3)
    bench.summarize(result)

and from the command line for the current pipeline (`bench.py --quick`).
Scores come from snapping's cached-watermark Scorer, checked against
trace_document for encodings `ldw` traces itself (Encoding.trace_check).
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import snapping  # noqa: E402
from common import RESULTS, log, save  # noqa: E402
from snapping import CURRENT, Encoding  # noqa: E402,F401  (re-exported)

B0_RMS = 0.05  # pt: Eq 12, sigma_w
B0_Q997 = 0.15  # pt: Eq 12, the 3-sigma envelope

# Rounding back to a grid (X5): every value rounded, in the operand domain
# (operands; chained lines follow) or the absolute one (positions; written
# back as differences, as X5's position rounding). t = g covers every value.
ROUNDING = {
    f"round {domain} g={g}": {
        "family": "round",
        "steps": [("grid", {"g": g, "t": g, "domain": domain})],
        "params": {"g": g, "domain": domain},
    }
    for domain, g in (
        ("operand", 1.0),
        ("operand", 0.1),
        ("absolute", 1.0),
        ("absolute", 0.5),
    )
}
CATALOGUE = {**snapping._sweep(), **ROUNDING}

ATTACKS = ["none", *ROUNDING]
ATTACKS += [a for a in snapping.QUICK_ATTACKS if a not in ("none", snapping.STRONGEST)]
ATTACKS += ["C2 medium", snapping.STRONGEST, "C4 aggressive"]

INTEGER = "integer"  # X5's generated whole-number document (M = 4,960)
DOCS_QUICK = [
    INTEGER,
    "reportlab-integer",
    "writer-report",
    "chromium-page",
    "xelatex-cjk",
    "latex-article",
]
DOCS_FULL = [INTEGER, *snapping.DOCUMENTS]


def document_pdf(name: str) -> bytes:
    if name == INTEGER:
        from experiments import integer_document

        return integer_document()
    return snapping.document_pdf(name)


def run(
    encodings,
    documents=DOCS_QUICK,
    records: int = 3,
    users: int = 20,
    store_path: Path | None = None,
    attacks=ATTACKS,
) -> dict:
    """Every attack on `records` copies of each document under each encoding."""
    store_path = store_path or RESULTS / "X14-store"
    store, ids = snapping._ensure_store(store_path, users)
    keys = [k for batch in store.iter_users(64) for _, k in batch]
    out = {"users": users, "records": records, "attacks": list(attacks), "docs": {}}
    start = time.time()
    for name in documents:
        pdf = document_pdf(name)
        for enc in encodings:
            r = snapping.run_document(
                store,
                ids,
                keys,
                name,
                pdf,
                records,
                attacks,
                encoding=enc,
                catalogue=CATALOGUE,
            )
            out["docs"].setdefault(name, {"M": r["M"], "surface": r["surface"]})
            out["docs"][name][enc.name] = r["rows"]
            log(f"X14 {name} [{enc.name}]: {time.time() - start:.0f} s")
    out["seconds"] = time.time() - start
    return out


def summarize(result: dict) -> list[dict]:
    """One line per (document, encoding, attack): leaker caught/records, the
    mean of the best margin, false accusations, and the displacement from the
    original in B0 units (the encoding's own cost is the 'none' row)."""
    lines = []
    for doc, entry in result["docs"].items():
        for enc, rows in entry.items():
            if enc in ("M", "surface"):
                continue
            by = defaultdict(list)
            for row in rows:
                by[row["attack"]].append(row)
            for attack, rs in by.items():
                margins = [
                    r["best_margin"]
                    for r in rs
                    if not r["erased"] and "best_margin" in r
                ]
                lines.append(
                    {
                        "document": doc,
                        "M": entry["M"],
                        "encoding": enc,
                        "attack": attack,
                        "caught": sum(r["caught"] for r in rs),
                        "records": len(rs),
                        "erased": sum(r["erased"] for r in rs),
                        "margin": statistics.fmean(margins) if margins else None,
                        "false": sum(r["false_accusations"] for r in rs),
                        "rms_b0": statistics.fmean(r["disp_orig_rms"] for r in rs)
                        / B0_RMS,
                        "q997_b0": statistics.fmean(r["disp_orig_q997"] for r in rs)
                        / B0_Q997,
                        "disp_copy_rms": statistics.fmean(
                            r["disp_copy_rms"] for r in rs
                        ),
                    }
                )
    return lines


def table(lines: list[dict]) -> str:
    """A plain-text table of `summarize`'s lines."""
    head = f"{'document':18} {'encoding':22} {'attack':28} caught  margin  false  rms/B0  q997/B0"
    out = [head]
    for x in lines:
        m = "erased" if x["margin"] is None else f"{x['margin']:.2f}"
        out.append(
            f"{x['document'][:18]:18} {x['encoding'][:22]:22} {x['attack'][:28]:28} "
            f"{x['caught']}/{x['records']:<4} {m:>6}  {x['false']:5}  "
            f"{x['rms_b0']:6.2f}  {x['q997_b0']:7.2f}"
        )
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--quick", action="store_true", help="the quick document set, 1 record"
    )
    ap.add_argument("--records", type=int, default=3)
    ap.add_argument("--users", type=int, default=20)
    args = ap.parse_args()
    docs = DOCS_QUICK if args.quick else DOCS_FULL
    records = 1 if args.quick else args.records
    result = run([CURRENT], docs, records, args.users)
    result["summary"] = summarize(result)
    save("X14-quick" if args.quick else "X14", result)
    print(table(result["summary"]))
    false = sum(x["false"] for x in result["summary"])
    if false:
        log(f"X14: {false} false accusations")


if __name__ == "__main__":
    main()
