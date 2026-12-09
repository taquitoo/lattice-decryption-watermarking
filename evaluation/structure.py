"""D0: a cheap, offline feasibility check of a structure-preserving watermark
(TODO.md, "Resist rounding"; X6, X11, X14).

Today every Signal value carries its own watermark w_i. A blind attacker who
snaps the copy back onto the layout's regularity (X11) removes it on small
and regular documents. Two simulated alternatives, built in the harness from
the real pipeline's records (nothing in `ldw` changes):

  D-only        the original's exact alignment groups (same axis, same
                absolute position; repeat groups are subsets of these) share
                ONE watermark value, the slot of the group's first member;
                other values keep their own. M_eff = groups + singletons.
  D+complement  today's per-value w_i plus a group-coherent w_g taken from a
                second record (one slot per group, the group's first
                member's), x_i + a w_i + b w_g. Equal visibility:
                a^2 + b^2 = 1 for grouped values (b = sigma_g/sigma_total in
                {0.5, 0.7}); "free" adds w_g at full sigma_w (a = b = 1).

Every copy is the leaker's real decrypted copy with its watermark replaced by
the encoding's (written with `snapping.write`: the copy's decimals, error
feedback). Every user's expected watermark is built the same way, and every
score is a linear functional <u, W_j>/norm of one record's expected
watermark, so its per-trace threshold is the engine's trace_threshold(u)
times <u, u>/norm (A15; u depends only on the leak):

  current       absolute + operand domains, eps/2 each (= trace_document)
  D-only        u = B^T(r/n) and B^T(D^T D r/n) (B: the group broadcast,
                n: each value's group size, so every group counts once;
                --weight sum drops the /n), eps/2 each
  D+complement  record 1: a.r and a.D^T D r at eps/4 each; record 2: the
                group domain u = B^T(b.r/n) at eps/2. No joint bound is
                derived: the domains are scored separately and a union
                bound covers them.

Attacks: X14's rounding, X11's step / align / repeat and C2-C4, and two
inter-group attacks against group-coherent offsets:
  anchor g      X6's block snap: clusters of absolute positions per axis
                (align's clustering, gap 0.15, m >= 2); each cluster's common
                offset from a g pt grid, the circular mean of its members'
                fractional parts, removed when below 0.2 pt
  gapsnap g     per axis, the same clusters; each cluster's median distance
                to the most populated cluster's median rounded to a multiple
                of g when within 0.2 pt, and the cluster shifted by the
                correction

    OMP_NUM_THREADS=2 uv run python evaluation/structure.py   # ~7 min -> D0.json
    ... structure.py --weight sum                             # -> D0-sum.json
"""

from __future__ import annotations

import argparse
import math
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402

import bench  # noqa: E402
import snapping  # noqa: E402
from common import EPSILON, RESULTS, log, save  # noqa: E402
from snapping import TOL, View, _chain_diff, _rms  # noqa: E402

ANCHOR_T = 0.2  # pt: the largest offset an anchor/gap snap removes
CLUSTER_GAP = 0.15  # pt: the attacker's clustering (align x g=0.15)

ATTACKS = ["none", *bench.ROUNDING]
ATTACKS += ["step y g=0.15 m=3", "align x g=0.15 m=3", "repeat g=0.2 m=3"]
ATTACKS += ["C2 medium", "C3 strong", "C4 aggressive"]
INTER = ["anchor g=1.0", "anchor g=0.5", "gapsnap g=1.0", "gapsnap g=0.5"]
ATTACKS += INTER

# name -> (kind, b): b = sigma_g / sigma_total of grouped values
ENCODINGS = {
    "current": ("current", None),
    "D-only": ("donly", None),
    "D+c 0.5": ("dcomp", 0.5),
    "D+c 0.7": ("dcomp", 0.7),
    "D+c free": ("dcomp", "free"),
}


# ---------------------------------------------------------------------------
# Groups


def groups(view: View) -> np.ndarray:
    """rep[i]: the first member of value i's exact alignment group (same
    axis, same absolute position to TOL); rep[i] = i for singletons."""
    first: dict = {}
    rep = np.arange(view.M)
    for i in range(view.M):
        key = (view.axis[i], round(view.points[i] / TOL))
        rep[i] = first.setdefault(key, i)
    return rep


def broadcast(rep: np.ndarray, x: np.ndarray) -> np.ndarray:
    """B x: every member takes its representative's slot."""
    return x[rep]


def gather(rep: np.ndarray, y: np.ndarray) -> np.ndarray:
    """B^T y: each group's sum at its representative's slot, 0 elsewhere."""
    out = np.zeros_like(y)
    np.add.at(out, rep, y)
    return out


def dtd(prev, r: np.ndarray) -> tuple[np.ndarray, float]:
    """(D^T D r, <Dr, Dr>) with D the chain differences (C8)."""
    d = _chain_diff(prev, r)
    out = d.copy()
    for i, q in enumerate(prev):
        if q is not None:
            out[q] -= d[i]
    return out, float(d @ d)


# ---------------------------------------------------------------------------
# Inter-group attacks (blind: the clusters come from the copy)


def _axis_clusters(view: View, T):
    for axis in "xy":
        idx = [i for i in range(view.M) if view.axis[i] == axis]
        xs = [T[i] for i in idx]
        yield [[idx[j] for j in c] for c in snapping.clusters(xs, CLUSTER_GAP, 2)]


def anchor_snap(view: View, T, g: float) -> list[float]:
    out = list(T)
    for cs in _axis_clusters(view, T):
        for c in cs:
            ph = [2 * math.pi * (T[i] / g) for i in c]
            phi = math.atan2(sum(map(math.sin, ph)), sum(map(math.cos, ph)))
            off = g * phi / (2 * math.pi)  # in (-g/2, g/2]
            if abs(off) < ANCHOR_T:
                for i in c:
                    out[i] = view.round_pt(i, T[i] - off)
    return out


def gap_snap(view: View, T, g: float) -> list[float]:
    out = list(T)
    for cs in _axis_clusters(view, T):
        if len(cs) < 2:
            continue
        ref = statistics.median(T[i] for i in max(cs, key=len))
        for c in cs:
            d = statistics.median(T[i] for i in c) - ref
            corr = round(d / g) * g - d
            if abs(corr) < ANCHOR_T:
                for i in c:
                    out[i] = view.round_pt(i, T[i] + corr)
    return out


def attack(view: View, name: str, preds) -> list[float]:
    if name in INTER:
        kind, g = name.split(" g=")
        fn = anchor_snap if kind == "anchor" else gap_snap
        return fn(view, list(view.points), float(g))
    return snapping.apply(view, bench.CATALOGUE[name]["steps"], preds)


# ---------------------------------------------------------------------------
# Scoring


def domain(engine, record, W, n, eps, u, norm) -> tuple[np.ndarray, float]:
    """Scores <u, W_j>/norm and their per-trace threshold (A15)."""
    uu = float(u @ u)
    if uu == 0 or norm == 0:
        return np.zeros(len(W)), math.inf
    t = engine.trace_threshold(u.tolist(), record, n, eps)
    return W @ u / norm, t * uu / norm


WEIGHT = "mean"  # how a group's members enter its slot: "sum" or "mean"


def score(enc, engine, rec1, rec2, W1, W2, rep, a, b, prev, r):
    """[(domain name, scores, threshold)] of residual r under encoding enc.

    A group slot collects its members' residuals: summed (the matched
    filter, dominated by the largest groups) or averaged (WEIGHT = "mean":
    every group counts once). Either is a linear functional of the leak, so
    the threshold is valid for both."""
    n = len(W1)
    size = np.bincount(rep, minlength=len(rep))[rep]
    wt = 1.0 / size if WEIGHT == "mean" else np.ones(len(rep))
    rr = float(r @ r)
    has_chains = any(q is not None for q in prev)
    t, dd = dtd(prev, r)
    out = []
    if enc == "current":
        e = EPSILON / 2 if has_chains else EPSILON
        out.append(("abs", *domain(engine, rec1, W1, n, e, r, rr)))
        if has_chains:
            out.append(("op", *domain(engine, rec1, W1, n, e, t, dd)))
    elif enc == "donly":
        e = EPSILON / 2 if has_chains else EPSILON
        out.append(("abs", *domain(engine, rec1, W1, n, e, gather(rep, wt * r), rr)))
        if has_chains:
            out.append(("op", *domain(engine, rec1, W1, n, e, gather(rep, wt * t), dd)))
    else:
        e = EPSILON / 4 if has_chains else EPSILON / 2
        out.append(("abs", *domain(engine, rec1, W1, n, e, a * r, rr)))
        if has_chains:
            out.append(("op", *domain(engine, rec1, W1, n, e, a * t, dd)))
        u = gather(rep, b * wt * r)
        out.append(("group", *domain(engine, rec2, W2, n, EPSILON / 2, u, rr)))
    return out


# ---------------------------------------------------------------------------
# Driver


def run_document(store, ids, keys, name, pdf, records, attacks) -> dict:
    from ldw import Payload, decrypt_document, encrypt_document, signal

    engine, msk = store.engine, store.master_key
    orig_view = View(signal.signal_values(pdf))
    # The Signal (C14: the walk without its baseline zeros); each group's
    # representative is its first Signal member
    slots = signal.signal_slots(signal.split(pdf)[1])
    M = len(slots)
    first: dict = {}
    walk_rep = groups(orig_view)
    rep = np.array([first.setdefault(walk_rep[i], j) for j, i in enumerate(slots)])
    grouped = np.bincount(rep, minlength=M)[rep] > 1
    n_groups = len(set(rep[grouped].tolist()))
    m_eff = n_groups + int((~grouped).sum())
    log(
        f"D0 {name}: M={M}, {n_groups} groups, {int(grouped.sum())} grouped, M_eff={m_eff}"
    )
    orig_pts = np.array(orig_view.points)
    rows = []
    start = time.time()
    for rec in range(records):
        li = rec % len(ids)
        recs = []
        for _ in range(2):
            p = Payload.from_bytes(encrypt_document(store, pdf).to_bytes())
            record, original, manifest = store.document(p.doc_id.hex)
            recs.append((p, record, np.array(original), manifest))
        (p1, rec1, orig, manifest), (_, rec2, _, _) = recs
        offsets = np.array(
            [float(manifest["offsets"].get(str(i), 0.0)) for i in range(M)]
        )
        copy = decrypt_document(p1, store.credential(ids[li]))
        cview = View(signal.signal_values(copy), manifest)
        assert cview.slots == slots, name
        w = cview.signal(cview.points) - offsets - orig  # the leaker's w_i
        W1 = np.array([engine.expected_watermark(rec1, k, msk) for k in keys])
        W2 = np.array([engine.expected_watermark(rec2, k, msk) for k in keys])
        for enc_name, (enc, bv) in ENCODINGS.items():
            a = np.ones(M)
            b = np.zeros(M)
            if enc == "current":
                wt = w
                ecopy, eview = copy, cview
            else:
                if enc == "donly":
                    wt = broadcast(rep, w)
                else:
                    bb, aa = (1.0, 1.0) if bv == "free" else (bv, math.sqrt(1 - bv**2))
                    a[grouped], b[grouped] = aa, bb
                    wt = a * w + b * broadcast(rep, W2[li])
                ecopy, _ = snapping.write(copy, cview, cview.moved(wt - w), manifest)
                eview = View(signal.signal_values(ecopy), manifest)
            preds = snapping.metric_predictions(ecopy, eview)
            seen: dict = {}
            for att in attacks:
                T = attack(eview, att, preds)
                attacked, R = snapping.write(ecopy, eview, T, manifest)
                P = np.array([v.point for v in signal.signal_values(attacked)])
                assert np.max(np.abs(P - np.array(R))) < 1e-9, (name, att)
                r = eview.signal(P) - offsets - orig
                row = {
                    "document": name,
                    "encoding": enc_name,
                    "record": rec,
                    "attack": att,
                    "disp_orig_rms": _rms(P - orig_pts),
                    "disp_orig_q997": float(np.quantile(np.abs(P - orig_pts), 0.997)),
                }
                if not np.any(r):
                    row.update(erased=True, caught=False, false_accusations=0)
                    rows.append(row)
                    continue
                key = r.tobytes()
                if key not in seen:
                    seen[key] = score(
                        enc, engine, rec1, rec2, W1, W2, rep, a, b, cview.sprev, r
                    )
                doms = seen[key]
                accused = set()
                margins = {}
                for dname, s, thr in doms:
                    accused |= {j for j, x in enumerate(s) if x > thr}
                    margins[dname] = float(s[li] / thr) if math.isfinite(thr) else 0.0
                row.update(
                    erased=False,
                    margins=margins,
                    best_margin=max(margins.values()),
                    caught=li in accused,
                    false_accusations=len(accused - {li}),
                )
                rows.append(row)
            none = next(
                x
                for x in rows
                if x["record"] == rec
                and x["encoding"] == enc_name
                and x["attack"] == "none"
            )
            log(
                f"D0 {name} r={rec} [{enc_name}]: clean {none.get('margins')}, "
                f"{time.time() - start:.0f} s"
            )
    return {
        "M": M,
        "groups": n_groups,
        "grouped": int(grouped.sum()),
        "M_eff": m_eff,
        "rows": rows,
    }


def summarize(result: dict) -> list[dict]:
    lines = []
    for doc, entry in result["docs"].items():
        by = defaultdict(list)
        for row in entry["rows"]:
            by[(row["encoding"], row["attack"])].append(row)
        for (enc, att), rs in by.items():
            ms = [r["best_margin"] for r in rs if not r["erased"]]
            doms = defaultdict(list)
            for r in rs:
                for d, m in r.get("margins", {}).items():
                    doms[d].append(m)
            lines.append(
                {
                    "document": doc,
                    "M": entry["M"],
                    "M_eff": entry["M_eff"],
                    "encoding": enc,
                    "attack": att,
                    "caught": sum(r["caught"] for r in rs),
                    "records": len(rs),
                    "margin": statistics.fmean(ms) if len(ms) == len(rs) else None,
                    "domains": {d: statistics.fmean(m) for d, m in doms.items()},
                    "false": sum(r["false_accusations"] for r in rs),
                    "rms_b0": statistics.fmean(r["disp_orig_rms"] for r in rs)
                    / bench.B0_RMS,
                }
            )
    return lines


def table(lines: list[dict]) -> str:
    out = [
        f"{'document':18} {'encoding':9} {'attack':24} caught margin false rms/B0"
        "  group"
    ]
    for x in lines:
        m = "erased" if x["margin"] is None else f"{x['margin']:.2f}"
        out.append(
            f"{x['document'][:18]:18} {x['encoding']:9} {x['attack'][:24]:24} "
            f"{x['caught']}/{x['records']:<4} {m:>6} {x['false']:5} {x['rms_b0']:6.2f}"
            + (f"  {x['domains']['group']:.2f}" if "group" in x["domains"] else "")
        )
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--records", type=int, default=2)
    ap.add_argument("--users", type=int, default=20)
    ap.add_argument("--docs", nargs="*", default=bench.DOCS_QUICK)
    ap.add_argument("--weight", choices=("mean", "sum"), default="mean")
    args = ap.parse_args()
    global WEIGHT
    WEIGHT = args.weight
    store, ids = snapping._ensure_store(RESULTS / "D0-store", args.users)
    keys = [k for batch in store.iter_users(64) for _, k in batch]
    result = {"users": args.users, "records": args.records, "attacks": ATTACKS}
    result["weight"] = WEIGHT
    result["docs"] = {}
    start = time.time()
    for name in args.docs:
        result["docs"][name] = run_document(
            store, ids, keys, name, bench.document_pdf(name), args.records, ATTACKS
        )
    result["seconds"] = time.time() - start
    result["summary"] = summarize(result)
    save("D0" if WEIGHT == "mean" else "D0-sum", result)
    print(table(result["summary"]))


if __name__ == "__main__":
    main()
