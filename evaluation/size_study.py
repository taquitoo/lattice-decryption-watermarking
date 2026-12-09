"""X19, watermark size: the raw run (analysis is a separate step).

How small can the watermark be and still serve? Every copy of X15's documents is rebuilt
at several sizes (a factor f of today's sigma_w = 0.05 pt, applied as one public scale
kappa = f to every value: exactly the copy a scale Delta / f would give), attacked and
traced. Two watermarks: the plain one and the shaping map `map9` (DECISIONS.md C13; every
amplitude times f). A third axis, measured at f = 1 for now: **baseline zeros kept**
("bz"): a `Td`/`TD` whose vertical operand is exactly 0 in the original (the next glyph
or run on the same baseline; pdfium, Canva and Skia place every glyph so) keeps its 0 and
leaves the Signal, so a line's glyphs share one baseline shift (TODO.md, the user's
check of map 9 on 2026-12-07). Such a value's position is its chain predecessor's, it is
written as the operand 0, and the tracer skips it in both domains.

Reuses X15 (`shaping_maps.py`): its 84 documents, its store (`X15-store`: every record,
the 20 users' keys) and each record's leaker. No encryption runs here. Each user's
watermark is the engine's expected watermark for the record (checked against X15's
decrypted copy: it writes the same copy except at rounding ties, one written step on
under 1% of the values), so coalitions need no decryption either; the leaker's plain
copy at f = 1 is X15's decrypted one itself. Copies and attacks are computed on positions and written back as the client and
`snapping.write` write them (C7: the copy's decimals per class, error feedback along
chains), without rewriting the PDF; at f = 1 the plain copy and its scores reproduce
X15's exactly (asserted on every record). Since C14 (2026-12-08) X15 itself keeps the
baseline zeros out of the Signal: on an X15 run made since (it saves `slots`), every
copy keeps them, the "bz" copies are skipped as identical to the plain ones, and traces
are over the Signal values. The first run of X19 (2026-12-07/08) used X15's run of
2026-11-15, from before C14.

Attacks (each copy):
- none; rounding every position (absolute) to 0.01, 0.1, 0.5, 1 pt or every operand to
  0.01, 0.1, 1 unit; Gaussian noise of 0.01, 0.025, 0.05, 0.1 pt RMS added to every
  position (seeded); X11's blind snapping attacks with their tolerances scaled to the
  watermark (s = f for the plain watermark, 3 f for map9, whose classes are mostly at
  0.15 pt), font-metric predictions taken from the original (a slightly stronger
  attacker than the copy would allow); X11's coherent drift (0.1 pt, not scaled);
  coalitions averaging 2, 4 and 8 copies (the leaker and the next users).
- Re-distillation (X17's tools) is not here: such leaks are not traced at any size until
  tracing from glyph positions exists (TODO.md, "Re-distilled leaks are not traced").

Saved per document in build/evaluation/X19/ (`index.jsonl`, `<n>.npz`): per coordinate
`bz` (the mask), `kappa9` (map9 at f = 1), `classes`; per record, copy and attack every
user's `scores` and `threshold`, the operand domain's `op_scores`, `op_threshold`, and
`erased`, plus displacement statistics (`copy_rms`, `copy_q997`: the copy from the
original; `att_rms`, `att_q997`: the attack from the copy). Every residual is
deterministic from X15's saved data and the seeds (rebuild with `rebuild`), so a new
measurement never needs the run again.

    uv run python evaluation/size_study.py [--records 5] [--only NAME ...] [--shard I/N]
    uv run python evaluation/size_study.py --status
    uv run python evaluation/size_study.py --fixed-tolerances [--shard I/N]   # added pass
    uv run python evaluation/size_study.py --measure   # writes build/evaluation/X19-measures.json
"""

from __future__ import annotations

import argparse
import copy as _copy
import hashlib
import json
import resource
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402

import bench  # noqa: E402
import shaping_maps  # noqa: E402
import snapping  # noqa: E402
from common import EPSILON, RESULTS, ROOT, log  # noqa: E402

X15_DIR = ROOT / "build" / "worktrees" / "perceptual-render" / "build" / "evaluation"
OUT = RESULTS / "X19"
# X15 chose its wild sample from this population run (kept in the same worktree)
shaping_maps.POPULATION = (
    X15_DIR.parent / "perceptual-render" / "grid-population-v2.jsonl"
)
SEED = 20261207
FACTORS = [
    1.0,
    0.8,
    0.6,
    0.4,
    0.2,
    0.1,
]  # sigma = 0.05, 0.04, 0.03, 0.02, 0.01, 0.005 pt
MAP9 = shaping_maps.MAPS["9 A, glyph baselines 0.05"]
# (name, map or None, factor, baseline zeros kept, snapping tolerance scale per f)
COPIES = [("plain", None, f, False, 1.0) for f in FACTORS]
COPIES += [("map9", MAP9, f, False, 3.0) for f in FACTORS]
COPIES += [("plain-bz", None, 1.0, True, 1.0), ("map9-bz", MAP9, 1.0, True, 3.0)]


def _grid(domain: str, g: float) -> dict:
    return {"family": "round", "steps": [("grid", {"g": g, "t": g, "domain": domain})]}


ROUNDING = {
    f"round absolute g={g}": _grid("absolute", g) for g in (0.01, 0.1, 0.5, 1.0)
}
ROUNDING |= {f"round operand g={g}": _grid("operand", g) for g in (0.01, 0.1, 1.0)}
NOISE = {f"noise {s}": s for s in (0.01, 0.025, 0.05, 0.1)}
SNAPPING = [a for a in bench.ATTACKS if a != "none" and a not in bench.ROUNDING]
SNAPPING = [a for a in SNAPPING if not a.startswith("drift")]
DRIFT = "drift y d=0.1"
COALITIONS = {f"coalition {c}": c for c in (2, 4, 8)}
ATTACKS = ["none", *ROUNDING, *NOISE, *SNAPPING, DRIFT, *COALITIONS]
# Added 2026-12-08 (`--fixed-tolerances`, saved in X19/fixed/): X11's snapping attacks
# with the tolerances of today's watermark (s = 1 plain, 3 map9) on every smaller copy.
# Scaled tolerances make the attacks weaker as the watermark shrinks, and an attacker
# need not scale them, so the scaled rows understate the attacker below f = 1.
FIXED_SUFFIX = " @0.05"
FIXED = [a + FIXED_SUFFIX for a in SNAPPING]


# --- Writing and scoring on positions ------------------------------------------------


def written(view, T, decimals=None) -> np.ndarray:
    """The positions a copy holding T reads back: `snapping.write` without the PDF (each
    operand rounded to the copy's decimals per class, error feedback along chains), or
    with `decimals` per value (`client_decimals`: how the client writes a copy)."""
    from ldw import signal

    R = np.empty(view.M)
    pts = view.points
    for i in range(view.M):
        q = view.prev[i]
        base = R[q] if q is not None else 0.0
        if i in view.pinned:  # a baseline zero of a C14 copy keeps its operand 0
            R[i] = base
            continue
        if T[i] == pts[i] and (q is None or R[q] == pts[q]):
            R[i] = pts[i]
            continue
        k = view.k[i]
        d = view.decimals[view.cls[i]] if decimals is None else decimals[i]
        x = signal.format_operand((T[i] - base) / k, d)
        R[i] = float(x) * k + base
    return R


def client_decimals(values, manifest) -> list[int]:
    """Each value's written decimals as the client writes a copy (C7: its class's
    decimals from the manifest, clamped per value by its unit k)."""
    from ldw import signal

    dec = manifest["decimals"]
    return [
        signal.matched_decimals(v.k, dec[signal.operator_class(v.operator)])
        for v in values
    ]


def ancestors(prev, mask) -> list:
    """Each chain predecessor, skipping the values in `mask` (which leave the Signal)."""
    out = []
    for q in prev:
        while q is not None and mask[q]:
            q = prev[q]
        out.append(q)
    return out


class Tracer:
    """`snapping.Scorer` with cached expected watermarks W (users x M, kappa = 1),
    any public scale kappa and a mask of values outside the Signal (skipped in both
    domains: their residual and operand count as 0, chains skip them). `prepare` once
    per copy, then `score` each residual."""

    def __init__(self, engine, record, W, eps):
        self.engine, self.record, self.W, self.eps = engine, record, W, eps
        self.n = W.shape[0]

    def _thr(self, v, kappa, norm):
        v = v * kappa
        return self.engine.trace_threshold(
            v.tolist(), self.record, self.n, self.eps
        ) * (float(v @ v) / norm)

    def prepare(self, kappa, mask, prev) -> dict:
        p = np.array([-1 if q is None else q for q in prev])
        has = p >= 0
        KW = self.W * kappa
        ctx = {"kappa": kappa, "mask": mask, "p": p, "has": has, "KW": KW}
        if has.any():
            DW = KW.copy()
            DW[:, has] -= KW[:, p[has]]
            if mask is not None:
                DW[:, mask] = 0.0
            ctx["DW"] = DW
        return ctx

    def score(self, ctx, r) -> dict:
        kappa, mask, p, has = ctx["kappa"], ctx["mask"], ctx["p"], ctx["has"]
        if mask is not None:
            r = np.where(mask, 0.0, r)
        rr = float(r @ r)
        out = {"scores": ctx["KW"] @ r / rr, "threshold": self._thr(r, kappa, rr)}
        if "DW" in ctx:
            d = r.copy()
            d[has] -= r[p[has]]
            if mask is not None:
                d[mask] = 0.0
            dtd = d.copy()
            np.subtract.at(dtd, p[has], d[has])
            dd = float(d @ d)
            if dd == 0:
                out["op_scores"], out["op_threshold"] = np.zeros(self.n), np.inf
            else:
                out["op_scores"] = ctx["DW"] @ d / dd
                out["op_threshold"] = self._thr(dtd, kappa, dd)
        return out


# --- The run -------------------------------------------------------------------------


def bz_mask(values) -> np.ndarray:
    """Vertical Td/TD operands written as exactly 0 in the original."""
    m = np.array(
        [
            v.operator in ("Td", "TD") and v.position == 1 and v.written == 0
            for v in values
        ]
    )
    for v in values:
        if m[v.index] and v.prev is not None:
            assert values[v.prev].position == 1, v  # chains stay on the y axis
    return m


def watermark(w, kappa, mask, prev) -> np.ndarray:
    """The copy's displacement: kappa * w, values in `mask` on their predecessor's
    position (operand 0; at a chain start, the anchor's: 0)."""
    out = kappa * w
    if mask is not None:
        for i in np.flatnonzero(mask):
            q = prev[i]
            out[i] = out[q] if q is not None else 0.0
    return out


def _seed(name: str) -> int:
    return int.from_bytes(hashlib.sha256(name.encode()).digest()[:4], "little")


def run_one(store, ids, keys, line, pdf, records, attacks=ATTACKS) -> dict:
    """Every record, copy and attack of one document. With `attacks` = FIXED only the
    copies below f = 1 without baseline zeros run (the others are left NaN)."""
    fixed = attacks is FIXED
    from ldw import signal

    z = np.load(X15_DIR / "X15" / line["file"])
    values = signal.signal_values(pdf)
    orig_view = snapping.View(values)
    M = orig_view.M  # the walk; the copies are built on it
    prev = orig_view.prev
    bz = bz_mask(values)
    prev_bz = ancestors(prev, bz)
    # An X15 run since C14 ("slots" saved) has the baseline zeros out of its Signal
    # already: every copy keeps them (the "bz" copies are the plain ones), and tracing
    # is over the Signal values (`sig`), chained by `sprev`. Before C14 the Signal is
    # the walk and the "bz" copies simulate C14 with a mask, as first run.
    c14 = "slots" in z.files
    sig = z["slots"] if c14 else np.arange(M)
    assert len(sig) == line["M"]
    if c14:
        assert np.array_equal(np.flatnonzero(bz), np.setdiff1d(np.arange(M), sig))
        sprev = [None if q < 0 else int(q) for q in z["sprev"]]
    cls = shaping_maps.classes_of(pdf)
    kappa9 = np.array([MAP9[c] / shaping_maps.SIGMA_W for c in cls])
    predictions = snapping.metric_predictions(pdf, orig_view)
    syntax = signal.split(pdf)[0]
    trace_prev = sprev if c14 else prev
    eps = EPSILON / 2 if any(q is not None for q in trace_prev) else EPSILON
    nc, na, nu = len(COPIES), len(attacks), len(ids)
    shape4, shape3 = (records, nc, na, nu), (records, nc, na)
    a = {
        "bz": bz,
        "kappa9": kappa9,
        "classes": np.array(cls),
        "scores": np.full(shape4, np.nan),
        "threshold": np.full(shape3, np.nan),
        "op_scores": np.full(shape4, np.nan),
        "op_threshold": np.full(shape3, np.nan),
        "erased": np.zeros(shape3, dtype=bool),
        "copy_rms": np.full((records, nc), np.nan),
        "copy_q997": np.full((records, nc), np.nan),
        "att_rms": np.full(shape3, np.nan),
        "att_q997": np.full(shape3, np.nan),
    }
    snap_specs = {}
    for rec in range(records):
        record, original, manifest = store.document(line["doc_ids"][rec])
        orig = np.array(original)
        offsets = z["offsets"]
        base_pts = np.array(orig_view.points)  # the original's positions (walk)
        assert np.array_equal(base_pts[sig], orig + offsets), line["doc"]
        copy = signal.inject(syntax, manifest, (orig + z["w0"][rec]).tolist())
        view = snapping.View(signal.signal_values(copy), manifest)
        cdec = client_decimals(values, manifest)
        assert np.array_equal(
            view.signal(view.points) - offsets - orig, z["r"][rec, 0, 0]
        )
        W = np.array(
            [store.engine.expected_watermark(record, k, store.master_key) for k in keys]
        )  # over the Signal
        W_walk = np.zeros((len(keys), M))  # the baseline zeros take their chain's
        W_walk[:, sig] = W
        li = ids.index(line["leakers"][rec])
        # The expected watermark is the leaker's decrypted one, up to the written step
        assert np.max(np.abs(W[li] - z["w0"][rec])) < 1e-3, line["doc"]
        tracer = Tracer(store.engine, record, W, eps)
        for ci, (vname, vmap, f, keep_bz, snap_s) in enumerate(COPIES):
            kappa = f * (kappa9 if vmap is not None else np.ones(M))
            mask = bz if (keep_bz or c14) else None
            if keep_bz and (c14 or not bz.any()):
                continue  # the same copy as without
            if fixed and (keep_bz or f == 1.0):
                continue  # at f = 1 the fixed tolerances are the scaled ones
            if c14:
                ctx = tracer.prepare(kappa[sig], None, sprev)
            else:
                ctx = tracer.prepare(kappa, mask, prev_bz if keep_bz else prev)

            def copy_of(j):
                return written(
                    view, base_pts + watermark(W_walk[j], kappa, mask, prev), cdec
                )

            R0 = copy_of(li)
            if not keep_bz and vmap is None and f == 1.0:
                # The expected watermark rounds like the decrypted one except at ties
                # (one written step, on up to 6.5% of the values where steps are fine):
                # use the real copy, so X15's traces reproduce exactly
                dd = np.abs(R0 - np.array(view.points))
                one_step = np.array([v.k * 10.0**-d for v, d in zip(values, cdec)])
                assert np.all(dd <= 1.001 * one_step), line["doc"]
                R0 = np.array(view.points)
            if mask is not None:  # the kept zeros are written as the operand 0
                ops = np.array(view.operands(R0.tolist()))
                assert np.all(ops[bz] == 0.0), line["doc"]
            c = R0 - base_pts
            a["copy_rms"][rec, ci] = np.sqrt(np.mean(c * c))
            a["copy_q997"][rec, ci] = np.quantile(np.abs(c), 0.997)
            cview = _copy.copy(view)
            cview.points = R0.tolist()
            for ai, attack in enumerate(attacks):
                if attack == "none":
                    R = R0
                elif attack in COALITIONS:
                    members = [(li + j) % nu for j in range(COALITIONS[attack])]
                    avg = np.mean(
                        [R0 if j == li else copy_of(j) for j in members], axis=0
                    )
                    R = written(cview, avg.tolist())
                elif attack in NOISE:
                    rng = np.random.default_rng([SEED, _seed(line["doc"]), rec, ci, ai])
                    R = written(cview, (R0 + rng.normal(0, NOISE[attack], M)).tolist())
                else:
                    if attack in ROUNDING:
                        spec = ROUNDING[attack]
                    elif attack == DRIFT:
                        spec = bench.CATALOGUE[DRIFT]
                    else:
                        name = attack.removesuffix(FIXED_SUFFIX)
                        s = round(snap_s if fixed else f * snap_s, 6)
                        if (name, s) not in snap_specs:
                            snap_specs[name, s] = bench.scaled_attack(name, s)[1]
                        spec = snap_specs[name, s]
                    R = written(
                        cview, snapping.apply(cview, spec["steps"], predictions)
                    )
                r = R - base_pts
                d = R - R0
                a["att_rms"][rec, ci, ai] = np.sqrt(np.mean(d * d))
                a["att_q997"][rec, ci, ai] = np.quantile(np.abs(d), 0.997)
                if c14:
                    r = r[sig]
                if not np.any(
                    np.where(mask, 0.0, r) if mask is not None and not c14 else r
                ):
                    a["erased"][rec, ci, ai] = True
                    continue
                t = tracer.score(ctx, r)
                a["scores"][rec, ci, ai] = t["scores"]
                a["threshold"][rec, ci, ai] = t["threshold"]
                if "op_scores" in t:
                    a["op_scores"][rec, ci, ai] = t["op_scores"]
                    a["op_threshold"][rec, ci, ai] = t["op_threshold"]
                # f = 1, plain: X15's traces of the same copy, exactly
                if ci == 0 and attack in shaping_maps.ATTACKS:
                    x = shaping_maps.ATTACKS.index(attack)
                    assert np.allclose(t["scores"], z["scores"][rec, 0, x], atol=1e-9)
                    assert np.isclose(t["threshold"], z["threshold"][rec, 0, x])
    return a


def run(args) -> None:
    out_dir = OUT / "fixed" if args.fixed_tolerances else OUT
    attacks = FIXED if args.fixed_tolerances else ATTACKS
    out_dir.mkdir(parents=True, exist_ok=True)
    index = out_dir / "index.jsonl"
    done = set()
    if index.exists():
        done = {json.loads(x)["doc"] for x in index.read_text().splitlines()}
    lines = [
        json.loads(x)
        for x in (X15_DIR / "X15" / "index.jsonl").read_text().splitlines()
    ]
    loaders = {name: load for name, _s, _g, load in shaping_maps.documents()}
    store, ids = snapping._ensure_store(X15_DIR / "X15-store", 20)
    keys = [k for batch in store.iter_users(64) for _, k in batch]
    start = time.time()
    for i, line in enumerate(lines):
        if line["doc"] in done or line["status"] != "ok":
            continue
        if args.only and line["doc"] not in args.only:
            continue
        if args.shard and i % args.shard[1] != args.shard[0]:
            continue
        assert line["users"] == ids
        t0 = time.time()
        out = {"doc": line["doc"], "source": line["source"], "group": line["group"],
               "M": line["M"], "records": args.records, "leakers": line["leakers"][: args.records],
               "users": ids, "copies": [c[:4] for c in COPIES], "attacks": attacks}  # fmt: skip
        try:
            arrays = run_one(
                store, ids, keys, line, loaders[line["doc"]](), args.records, attacks
            )
            name = shaping_maps._file(line["doc"])
            np.savez_compressed(out_dir / (name + ".tmp.npz"), **arrays)
            (out_dir / (name + ".tmp.npz")).replace(out_dir / name)
            out.update(status="ok", file=name, bz=int(arrays["bz"].sum()))
        except Exception as e:  # noqa: BLE001 - one bad file must not stop the run
            import traceback

            where = traceback.extract_tb(e.__traceback__)[-1]
            out.update(
                status="error", error=f"{type(e).__name__}: {e} (line {where.lineno})"
            )
        out["seconds"] = round(time.time() - t0, 1)
        out["peak_mb"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
        with index.open("a") as fh:
            fh.write(json.dumps(out) + "\n")
        log(f"X19 {line['doc']}: {out['status']} {out.get('error', '')} {out['seconds']} s, "
            f"peak {out['peak_mb']} MB (total {time.time() - start:.0f} s)")  # fmt: skip


def status() -> None:
    for out_dir in (OUT, OUT / "fixed"):
        if out_dir.exists():
            print(f"{out_dir.relative_to(RESULTS)}:")
            _status(out_dir / "index.jsonl")


def _status(index) -> None:
    lines = (
        [json.loads(x) for x in index.read_text().splitlines()]
        if index.exists()
        else []
    )
    ok = sum(x["status"] == "ok" for x in lines)
    print(
        f"{len(lines)}/84 documents run, {ok} ok, {sum(x['seconds'] for x in lines):.0f} s"
    )
    for x in lines:
        if x["status"] != "ok":
            print(f"  {x['doc']}: {x['error']}")


# --- Measurement phase: from the saved raw data only (add measurements here) ---------


def measure_document(line, z) -> dict:
    """Per copy and attack, over records: the leaker's mean margin (score / threshold, the
    better domain; 0 when erased), records with the leaker accused, accused coalition
    members (coalitions), and false accusations (any innocent user above a threshold)."""
    R, nu = line["records"], len(line["users"])
    li = np.array([line["users"].index(u) for u in line["leakers"]])
    above = (z["scores"] > z["threshold"][..., None]) | (
        z["op_scores"] > z["op_threshold"][..., None]
    )  # (records, copies, attacks, users); NaN compares False
    m_abs = z["scores"] / z["threshold"][..., None]
    m_op = z["op_scores"] / z["op_threshold"][..., None]
    margin = np.where(z["erased"][..., None], 0.0, np.fmax(m_abs, m_op))
    out = {}
    for ci, c in enumerate(line["copies"]):
        cname = f"{c[0]} x{c[2]:g}"
        if np.all(np.isnan(z["threshold"][:, ci])) and not z["erased"][:, ci].any():
            continue  # not run (a bz copy of a document without baseline zeros)
        per = {}
        for ai, attack in enumerate(line["attacks"]):
            size = COALITIONS.get(attack, 1)
            guilty = np.zeros((R, nu), bool)
            for r in range(R):
                guilty[r, [(li[r] + j) % nu for j in range(size)]] = True
            lead = margin[np.arange(R), ci, ai, li]
            acc = above[:, ci, ai]
            per[attack] = {
                "margin": float(np.mean(lead)),
                "caught": int(acc[np.arange(R), li].sum()),
                "members_caught": int((acc & guilty).sum()),
                "members": int(guilty.sum()),
                "false": int((acc & ~guilty).sum()),
            }
        out[cname] = {
            "copy_rms": float(np.nanmean(z["copy_rms"][:, ci])),
            "copy_q997": float(np.nanmean(z["copy_q997"][:, ci])),
            "attacks": per,
        }
    return out


def measure() -> dict:
    lines = [json.loads(x) for x in (OUT / "index.jsonl").read_text().splitlines()]
    docs = {}
    for line in lines:
        if line["status"] != "ok":
            continue
        z = np.load(OUT / line["file"])
        docs[line["doc"]] = {
            "group": line["group"]
            if line["source"] == "wild-stratum"
            else line["source"],
            "family": line["group"] if line["source"] == "wild-family" else None,
            "M": line["M"],
            "bz": int(z["bz"].sum()),
            "records": line["records"],
            "copies": measure_document(line, z),
        }
    fixed = OUT / "fixed" / "index.jsonl"
    if fixed.exists():  # the --fixed-tolerances pass: its attacks join each copy's
        for line in map(json.loads, fixed.read_text().splitlines()):
            if line["status"] != "ok" or line["doc"] not in docs:
                continue
            extra = measure_document(line, np.load(OUT / "fixed" / line["file"]))
            for cname, c in extra.items():
                docs[line["doc"]]["copies"][cname]["attacks"].update(c["attacks"])
    result = {"docs": docs, "failed": [x["doc"] for x in lines if x["status"] != "ok"]}
    (RESULTS / "X19-measures.json").write_text(json.dumps(result, indent=1))
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--records", type=int, default=5)
    ap.add_argument("--only", nargs="+")
    ap.add_argument("--shard", type=lambda x: tuple(map(int, x.split("/"))))
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--measure", action="store_true", help="the measurement phase only")
    ap.add_argument(
        "--fixed-tolerances",
        action="store_true",
        help="the added pass: snapping at today's tolerances on the smaller copies",
    )
    args = ap.parse_args()
    if args.status:
        status()
    elif args.measure:
        measure()
    else:
        run(args)


if __name__ == "__main__":
    main()
