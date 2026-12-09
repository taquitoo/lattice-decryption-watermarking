"""X15, perceptual shaping maps: the raw run (analysis is a separate step).

Each candidate map gives every perceptual class (`perceptual.classify`; `TD` x values
split as their own class) an amplitude in pt RMS; a copy's watermark is scaled per
coordinate by kappa = amplitude / sigma_w, the public per-value scale the tracer uses.

Paired: each record is encrypted once and decrypted by one leaker (rotating), and every
map is applied to that same copy, so maps differ only by the map. Each map's copy is
attacked (none; every position rounded to 1 pt; every operand rounded to 1 unit) and all
users are scored in both domains with the per-trace thresholds (A15).

Nothing is aggregated here. Everything needed to measure later is saved per document
in build/evaluation/X15/: `index.jsonl` (one line per document: source, stratum or family,
M (the Signal's size), the walk's size, the store's doc id and the leaker of each record,
status) and `<n>.npz` with
- per walk value (`signal_values`): original position `points`, chain predecessor `prev`
  (-1: none), `axis`, original operand `written` (exact text), `classes`
- per Signal value (since C14 the walk without its baseline zeros): its walk index
  `slots`, coarse `offsets`, its chain predecessor among the Signal values `sprev`,
  `kappa` (map x M); runs before C14 saved no `slots` or `sprev` (Signal = walk)
- per record: the leaker's watermark before shaping `w0` (record x M)
- per record, map and attack: the residual `r` (position minus original; attack "none" is
  the shaped copy), every user's `scores` and the `threshold`, the operand domain's
  `op_scores` and `op_threshold` (NaN without chains), `erased`
The store (`build/evaluation/X15-store`) keeps every record, so thresholds or expected
watermarks can be recomputed later.

Documents: X5's whole-number report, the corpus with PIC.pdf, the wild per-family subset
(X11's, one file per producer family) and a stratified wild sample: STRATUM_SIZE files
per share of coordinates on a whole point (none, low < 5%, medium 5-30%, high >= 30%;
from the population run `build/perceptual-render/grid-population-v2.jsonl`), at most
MAX_M coordinates, seeded, X11's files excluded.

Small documents are excluded (MIN_M): with no map and no attack the leaker's margin is
about sqrt(M) / (z sqrt(1 + 1/l)) = sqrt(M) / 6.3 here (20 users, epsilon = 1e-6 split
over the two domains; measured 1.51 at M = 82, predicted 1.44), so below about 40
coordinates no leaker can be accused whatever the map, and at 50 the margin is 1.13.
Such documents cannot tell maps apart; 296 of the 1,953 wild files (15%) are below 50.

    uv run python evaluation/shaping_maps.py [--records 5] [--users 20] [--only NAME ...]
    uv run python evaluation/shaping_maps.py --shard 0/8 &   # ... --shard 7/8, each with
                                                    # OMP_NUM_THREADS=1, then --measure
    uv run python evaluation/shaping_maps.py --status
    uv run python evaluation/shaping_maps.py --measure   # the measurement phase only

After the run, the measurement phase reads only the saved data (`measure`, `report`) and
writes build/evaluation/X15-measures.json; add measurements there, never in the run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402

import bench  # noqa: E402
import perceptual  # noqa: E402
import snapping  # noqa: E402
from common import EPSILON, RESULTS, SIGMA_W, log  # noqa: E402

OUT = RESULTS / "X15"
STORE = RESULTS / "X15-store"
POPULATION = HERE.parent / "build" / "perceptual-render" / "grid-population-v2.jsonl"
STRATA = {
    "none": (0.0, 1e-12),
    "low": (1e-12, 0.05),
    "medium": (0.05, 0.30),
    "high": (0.30, 1.01),
}
STRATUM_SIZE = 10
MIN_M = 50  # coordinates: smaller documents are untraceable under any map (above)
MAX_M = 20_000
SEED = 20261112
ATTACKS = ["none", "round absolute g=1.0", "round operand g=1.0"]
CLASS_KEYS = [
    *perceptual.CLASSES,
    "td-x",
    "glyph-y",
]  # glyph-y: Baselines inside a line
# on a glyph-positioned line (`perceptual.glyph_baselines`, added 2026-11-15)


def uniform(a: float) -> dict:
    return {k: a for k in CLASS_KEYS}


def enlarged(classes, a: float) -> dict:
    m = uniform(SIGMA_W)
    m.update({k: a for k in classes})
    return m


# The candidate maps (shaping-study/candidate-maps.md, 2026-11-12)
# fmt: off
V2 = {"furniture": .2, "block": .2, "aligned-x": .2, "inline-x": .3, "isolated-x": .2,
      "td-x": .2, "inline-y": .1, "glyph-y": .1, "leading-y": .05, "other-y": .1}
MAPS = {
    "1 no map": uniform(SIGMA_W),
    "2 uniform 0.15": uniform(.15),
    "3 uniform 0.2": uniform(.2),
    "4 your v2": V2,
    "5 four classes at 0.2": enlarged(["furniture", "block", "aligned-x", "td-x"], .2),
    "6 two classes at 0.2": enlarged(["furniture", "block"], .2),
    "7 four classes at 0.15": enlarged(["furniture", "block", "aligned-x", "td-x"], .15),
    # Added 2026-11-12 after the first results (`--add-maps`, same records and leakers):
    # map A, every class at 0.15 except regular line spacing at the accepted 0.1
    "8 A: uniform 0.15, spacing 0.1": {**uniform(.15), "leading-y": .1},
    # Added 2026-11-15 (`--add-maps`): map A with the baselines of glyph-positioned lines
    # kept small (the user rejected map A on three such documents: letters up and down)
    "9 A, glyph baselines 0.05": {**uniform(.15), "leading-y": .1, "glyph-y": .05},
    "10 A, glyph baselines 0.1": {**uniform(.15), "leading-y": .1, "glyph-y": .1},
}
# fmt: on


def classes_of(pdf: bytes) -> list[str]:
    values, pages, cls, info = perceptual.classify(pdf)
    for i in perceptual.glyph_baselines(values, pages, cls, info["leading"]):
        cls[i] = "glyph-y"
    for i in info["unpaired_index"]:
        cls[i] = "td-x"
    assert len(cls) == len(values) and None not in cls
    return cls


class Paired(snapping.Encoding):
    """The current pipeline; record n's payload is encrypted once and reused."""

    name = "paired"

    def __init__(self):
        self.payloads: dict = {}
        self.rec = 0

    def encrypt(self, store, pdf: bytes):
        key = (hashlib.sha256(pdf).hexdigest(), self.rec)
        if key not in self.payloads:
            self.payloads.clear()  # about 5 MB each: keep only the current record's
            self.payloads[key] = super().encrypt(store, pdf)
        return self.payloads[key]


def stratified(exclude: set) -> list[tuple[str, str]]:
    """(file, stratum): STRATUM_SIZE wild files per whole-point stratum, seeded."""
    rng = np.random.default_rng(SEED)
    rows = [json.loads(line) for line in POPULATION.read_text().splitlines()]
    rows = [r for r in rows if r["source"] == "wild" and r["status"] == "ok"]
    out = []
    for stratum, (lo, hi) in STRATA.items():
        pool = []
        for r in sorted(rows, key=lambda r: r["doc"]):
            m = sum(v[0] for v in r["classes"].values())
            on = sum(v[1] for v in r["classes"].values())
            if r["doc"] not in exclude and MIN_M <= m <= MAX_M and lo <= on / m < hi:
                pool.append(r["doc"])
        out += [
            (str(f), stratum) for f in rng.choice(pool, STRATUM_SIZE, replace=False)
        ]
    return out


def documents():
    """(name, source, group, loader) for every document, in run order."""
    for name in bench.DOCS_FULL:
        yield name, "local", None, lambda name=name: bench.document_pdf(name)
    sys.path.insert(0, str(snapping.ROOT / "corpus" / "wild"))
    import wildlib

    def loader(file):
        path = wildlib.local_path(wildlib.data_dir(), file)
        return lambda: path.read_bytes() if path.is_file() else None

    chosen = json.loads(snapping.WILD_SUBSET.read_text())
    for family, entry in sorted(chosen.items()):
        yield entry["file"], "wild-family", family, loader(entry["file"])
    for file, stratum in stratified({e["file"] for e in chosen.values()}):
        yield file, "wild-stratum", stratum, loader(file)


def run_one(store, ids, keys, name, pdf, records, check) -> tuple[dict, dict]:
    """Every record, map and attack of one document: (index fields, arrays)."""
    from ldw import signal

    orig_view = snapping.View(signal.signal_values(pdf))
    # The Signal (C14: the walk without the baseline zeros); the arrays
    # points .. classes are over the walk, kappa, w0, r over the Signal
    slots = signal.signal_slots(signal.split(pdf)[1])
    M = len(slots)
    if M < MIN_M:
        raise ValueError(f"M = {M} < MIN_M = {MIN_M}: untraceable under any map")
    cls = classes_of(pdf)
    kappa = np.array([[MAPS[n][cls[i]] / SIGMA_W for i in slots] for n in MAPS])
    nm, na, nu = len(MAPS), len(ATTACKS), len(ids)
    a = {
        "points": np.array(orig_view.points),
        "prev": np.array([-1 if q is None else q for q in orig_view.prev]),
        "axis": np.array(orig_view.axis),
        "written": np.array([str(x) for x in orig_view.written]),
        "classes": np.array(cls),
        "slots": np.array(slots),
        "kappa": kappa,
        "w0": np.zeros((records, M)),
        "r": np.zeros((records, nm, na, M)),
        "scores": np.full((records, nm, na, nu), np.nan),
        "threshold": np.full((records, nm, na), np.nan),
        "op_scores": np.full((records, nm, na, nu), np.nan),
        "op_threshold": np.full((records, nm, na), np.nan),
        "erased": np.zeros((records, nm, na), dtype=bool),
    }
    idx = {"M": M, "walk": orig_view.M, "doc_ids": [], "leakers": []}
    paired = Paired()
    for rec in range(records):
        paired.rec = rec
        base = snapping.CopyCase(store, ids, keys, pdf, orig_view, rec, paired)
        idx["doc_ids"].append(base.doc_id)
        idx["leakers"].append(base.leaker)
        assert base.view.slots == slots, name
        if rec == 0:
            a["offsets"] = base.offsets
            a["sprev"] = np.array([-1 if q is None else q for q in base.view.sprev])
        a["w0"][rec] = base.w
        for mi in range(nm):
            _map_attacks(store, ids, keys, base, kappa[mi], a, rec, mi, name, check)
    return idx, a


def _map_attacks(store, ids, keys, base, k, a, rec, mi, name, check) -> None:
    """One map on one record's copy (`base`): shape, attack, score into the arrays."""
    from ldw import signal

    if np.all(k == 1.0):
        copy, view, kk = base.copy, base.view, None
    else:
        T = base.view.moved((k - 1.0) * base.w)
        copy, _ = snapping.write(base.copy, base.view, T, base.manifest)
        view, kk = snapping.View(signal.signal_values(copy), base.manifest), k
    scorer = snapping.Scorer(store.engine, base.record, keys, store.master_key,
                             view.sprev, epsilon=EPSILON, kappa=kk)  # fmt: skip
    for ai, attack in enumerate(ATTACKS):
        spec = bench.CATALOGUE[attack]
        T = snapping.apply(view, spec["steps"], None)
        attacked, R = snapping.write(copy, view, T, base.manifest)
        P = np.array([v.point for v in signal.signal_values(attacked)])
        assert np.max(np.abs(P - np.array(R))) < 1e-9, (name, attack)
        r = view.signal(P) - base.offsets - base.orig
        a["r"][rec, mi, ai] = r
        if not np.any(r):
            a["erased"][rec, mi, ai] = True
            continue
        t = scorer.score(r)
        a["scores"][rec, mi, ai] = t["scores"]
        a["threshold"][rec, mi, ai] = t["threshold"]
        if "operand_scores" in t:
            a["op_scores"][rec, mi, ai] = t["operand_scores"]
            a["op_threshold"][rec, mi, ai] = t["operand_threshold"]
        if check and rec == 0 and kk is None and attack == "none":
            _check_against_tracer(store, attacked, base.doc_id, ids, t)


def add_maps(args) -> None:
    """Maps added to MAPS after a document was run, on the same records and leakers:
    each record's copy is rebuilt from the store (the original values and manifest) and
    the saved watermark `w0` (split, then inject original + w0: what the client wrote),
    checked against the saved no-map residual and scores, then shaped and attacked."""
    from types import SimpleNamespace

    from ldw import signal

    lines = [json.loads(x) for x in (OUT / "index.jsonl").read_text().splitlines()]
    loaders = {name: load for name, _s, _g, load in documents()}
    store, ids = snapping._ensure_store(STORE, args.users)
    keys = [k for batch in store.iter_users(64) for _, k in batch]
    start = time.time()
    for i, line in enumerate(lines):
        if line["status"] != "ok":
            continue
        if args.shard and i % args.shard[1] != args.shard[0]:
            continue
        z = dict(np.load(OUT / line["file"]))
        # the document's own map list: the index is synced only after every worker ends,
        # so after an interrupted run it lags behind the files (resuming must not re-add)
        have = [str(m) for m in z["maps"]] if "maps" in z else line.get("maps", [])
        new = [n for n in MAPS if n not in have]
        if not new:
            continue
        line["maps"] = have
        t0 = time.time()
        pdf = loaders[line["doc"]]()
        syntax = signal.split(pdf)[0]
        cls = classes_of(pdf)  # the saved classes, glyph-y split out (2026-11-15)
        saved = list(z["classes"])
        assert all(
            c == s or (c, s) == ("glyph-y", "inline-y") for c, s in zip(cls, saved)
        )
        z["glyph_y"] = np.array([c == "glyph-y" for c in cls])
        R, M, nu, na = line["records"], line["M"], len(ids), len(ATTACKS)
        # Runs before C14 saved no slots: their Signal was the whole walk
        slots = z["slots"] if "slots" in z else np.arange(len(cls))
        b = {
            "kappa": np.array(
                [[MAPS[n][cls[i]] / SIGMA_W for i in slots] for n in new]
            ),
            "r": np.zeros((R, len(new), na, M)),
            "scores": np.full((R, len(new), na, nu), np.nan),
            "threshold": np.full((R, len(new), na), np.nan),
            "op_scores": np.full((R, len(new), na, nu), np.nan),
            "op_threshold": np.full((R, len(new), na), np.nan),
            "erased": np.zeros((R, len(new), na), dtype=bool),
        }
        for rec in range(R):
            record, original, manifest = store.document(line["doc_ids"][rec])
            orig = np.array(original)
            copy = signal.inject(syntax, manifest, (orig + z["w0"][rec]).tolist())
            view = snapping.View(signal.signal_values(copy), manifest)
            w = view.signal(view.points) - z["offsets"] - orig
            # The rebuilt copy is the one the run traced (exactly)
            assert np.array_equal(w, z["r"][rec, 0, 0]), (line["doc"], rec)
            base = SimpleNamespace(copy=copy, view=view, w=w, manifest=manifest,
                                   offsets=z["offsets"], orig=orig, record=record,
                                   doc_id=line["doc_ids"][rec])  # fmt: skip
            if rec == 0:  # the no-map clean scores reproduce too
                c = {k: np.zeros_like(v[:, :1]) if k != "kappa" else v[:1]
                     for k, v in b.items()}  # fmt: skip
                c["r"], c["erased"] = (
                    np.zeros((R, 1, na, M)),
                    np.zeros((R, 1, na), bool),
                )
                _map_attacks(
                    store, ids, keys, base, np.ones(M), c, 0, 0, line["doc"], False
                )
                assert np.allclose(
                    c["scores"][0, 0, 0], z["scores"][0, 0, 0], atol=1e-12
                )
            for mi, n in enumerate(new):
                _map_attacks(store, ids, keys, base, b["kappa"][mi], b, rec, mi,
                             line["doc"], False)  # fmt: skip
        for k, v in b.items():
            z[k] = np.concatenate([z[k], v], axis=0 if k == "kappa" else 1)
        z["maps"] = np.array([*line.get("maps", []), *new])
        np.savez_compressed(OUT / (line["file"] + ".tmp.npz"), **z)
        (OUT / (line["file"] + ".tmp.npz")).replace(OUT / line["file"])
        log(f"X15 add {new} {line['doc']}: {time.time() - t0:.0f} s "
            f"(total {time.time() - start:.0f} s)")  # fmt: skip


def sync_index() -> None:
    """After --add-maps: each index line's map list from its document's saved arrays."""
    index = OUT / "index.jsonl"
    lines = [json.loads(x) for x in index.read_text().splitlines()]
    for line in lines:
        if line["status"] == "ok":
            z = np.load(OUT / line["file"])
            if "maps" in z.files:
                line["maps"] = [str(x) for x in z["maps"]]
            assert z["kappa"].shape[0] == len(line["maps"]), line["doc"]
    tmp = index.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(x) + "\n" for x in lines))
    tmp.replace(index)


def _check_against_tracer(store, attacked, doc_id, ids, t) -> None:
    """The shortcut scorer equals the real tracer (no map, the clean copy)."""
    from ldw.trace import trace_document

    real = trace_document(store, attacked, doc_id=doc_id)
    assert abs(real.threshold - t["threshold"]) < 1e-9 * max(1, t["threshold"])
    for j, u in enumerate(ids):
        assert abs(real.scores[u] - t["scores"][j]) < 1e-9


def _file(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name) + ".npz"


def run(args) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    index = OUT / "index.jsonl"
    done = set()
    if index.exists():
        done = {json.loads(line)["doc"] for line in index.read_text().splitlines()}
    store, ids = snapping._ensure_store(STORE, args.users)
    keys = [k for batch in store.iter_users(64) for _, k in batch]
    start = time.time()
    for i, (name, source, group, load) in enumerate(documents()):
        if name in done or (args.only and name not in args.only):
            continue
        if args.shard and i % args.shard[1] != args.shard[0]:
            continue
        t0 = time.time()
        line = {"doc": name, "source": source, "group": group, "records": args.records,
                "maps": list(MAPS), "attacks": ATTACKS, "users": ids}  # fmt: skip
        try:
            pdf = load()
            if pdf is None:
                raise FileNotFoundError("not in the wild cache")
            idx, arrays = run_one(store, ids, keys, name, pdf, args.records, check=True)
            np.savez_compressed(OUT / _file(name), **arrays)
            line.update(idx, status="ok", file=_file(name))
        except Exception as e:  # noqa: BLE001 - one bad file must not stop the run
            line.update(status="error", error=f"{type(e).__name__}: {e}")
        line["seconds"] = round(time.time() - t0, 1)
        with index.open("a") as f:
            f.write(json.dumps(line) + "\n")
        log(
            f"X15 {name}: {line['status']}, {line['seconds']} s (total {time.time() - start:.0f} s)"
        )


def status() -> None:
    total = list(documents())
    index = OUT / "index.jsonl"
    lines = (
        [json.loads(x) for x in index.read_text().splitlines()]
        if index.exists()
        else []
    )
    ok = sum(x["status"] == "ok" for x in lines)
    print(f"{len(lines)}/{len(total)} documents run, {ok} ok, "
          f"{sum(x['seconds'] for x in lines):.0f} s")  # fmt: skip
    for x in lines:
        if x["status"] != "ok":
            print(f"  {x['doc']}: {x['error']}")


# --- Measurement phase: from the saved raw data only (add measurements here) ---------

GROUPS = ["local", "wild-family", "none", "low", "medium", "high"]


def _group(line) -> str:
    return line["group"] if line["source"] == "wild-stratum" else line["source"]


def threshold_factor(line, z, store_size: int | None) -> float:
    """The thresholds at `store_size` users over the measured ones: the per-trace threshold
    is D sqrt(2 ln(n / eps)) with D independent of n (A15), so margins and the leaker's
    accusation rescale exactly. False accusations stay as measured (the run's users)."""
    n0 = len(line["users"])
    if not store_size or store_size == n0:
        return 1.0
    prev = z["sprev"] if "sprev" in z.files else z["prev"]  # the Signal's chains (C14)
    eps = EPSILON / 2 if np.any(prev >= 0) else EPSILON  # as the Scorer splits it
    return float(np.sqrt(np.log(store_size / eps) / np.log(n0 / eps)))


def measure_document(line, z, store_size: int | None = None) -> dict:
    """Per map: means over records of the leaker's margins (score / threshold, the better
    domain; 0 when erased), and counts over records; thresholds at `store_size` users."""
    R = line["records"]
    k = threshold_factor(line, z, store_size)
    li = np.array([line["users"].index(u) for u in line["leakers"]])
    assert len(li) == R
    # leaker scores per (record, map, attack), both domains
    lead = np.take_along_axis(z["scores"], li[:, None, None, None], axis=3)[..., 0]
    lead_op = np.take_along_axis(z["op_scores"], li[:, None, None, None], axis=3)[
        ..., 0
    ]
    m_abs = lead / (k * z["threshold"])
    m_op = lead_op / (k * z["op_threshold"])
    best = np.where(z["erased"], 0.0, np.fmax(m_abs, m_op))
    above = (z["scores"] > z["threshold"][..., None]) | (
        z["op_scores"] > z["op_threshold"][..., None]
    )  # (records, maps, attacks, users); NaN compares False
    caught = (lead > k * z["threshold"]) | (lead_op > k * z["op_threshold"])
    false = above.sum(axis=3) - caught
    rounding = np.minimum(best[:, :, 1], best[:, :, 2])  # the attacker's best rounding
    caught_rounding = caught[:, :, 1] & caught[:, :, 2]
    disp = np.abs(
        z["r"][:, :, 0, :]
    )  # the shaped copy's displacement from the original
    out = {}
    for mi, name in enumerate(line["maps"]):
        out[name] = {
            "clean": float(best[:, mi, 0].mean()),
            "rounding": float(rounding[:, mi].mean()),
            "caught_clean": int(caught[:, mi, 0].sum()),
            "caught_rounding": int(caught_rounding[:, mi].sum()),
            "false": int(false[:, mi].sum()),
            "disp_rms": float(np.sqrt((disp[:, mi] ** 2).mean())),
            "disp_q997": float(np.quantile(disp[:, mi], 0.997)),
        }
    return out


def measure(store_size: int | None = None) -> dict:
    lines = [json.loads(x) for x in (OUT / "index.jsonl").read_text().splitlines()]
    docs = {}
    for line in lines:
        if line["status"] != "ok":
            continue
        z = np.load(OUT / line["file"])
        pts = z["points"][z["slots"]] if "slots" in z.files else z["points"]
        whole = np.abs(pts - np.round(pts)) < perceptual.GRID_TOL
        docs[line["doc"]] = {
            "group": _group(line),
            "family": line["group"] if line["source"] == "wild-family" else None,
            "M": line["M"],
            "records": line["records"],
            "whole_point": float(whole.mean()),
            "maps": measure_document(line, z, store_size),
        }
    result = {
        "store_size": store_size or len(lines[0]["users"]),
        "docs": docs,
        "excluded": [x["doc"] for x in lines if x["status"] != "ok"],
    }
    (RESULTS / "X15-measures.json").write_text(json.dumps(result, indent=1))
    return result


def report(result) -> None:
    docs = result["docs"]
    names = list(MAPS)
    print(f"documents: {len(docs)} measured, {len(result['excluded'])} excluded or failed; "
          f"margins at {result['store_size']} users (false accusations as measured)")  # fmt: skip
    print(
        "\ncell: clean margin as % of no map (clean margin); margin after rounding to 1 pt"
    )
    print("| group | document | M | on a whole point | " + " | ".join(names) + " |")
    print("|---" * (len(names) + 4) + "|")
    for g in GROUPS:
        for d, e in docs.items():
            if e["group"] != g:
                continue
            base = e["maps"][names[0]]["clean"]
            cells = [f"{100 * c['clean'] / base:.0f}% ({c['clean']:.2f}); {c['rounding']:.2f}"
                     for c in (e["maps"][n] for n in names)]  # fmt: skip
            print(f"| {g} | {e['family'] or d} | {e['M']} | {100 * e['whole_point']:.0f}% | "
                  + " | ".join(cells) + " |")  # fmt: skip
    print("\nper map: documents with the leaker caught after rounding in every record;")
    print(
        "median margin after rounding; median clean % of no map; documents where the map"
    )
    print(
        "loses the clean leaker in a record that another map keeps; median 99.7% displacement"
    )
    print("(pt; Eq 12: 0.15); false accusations")
    for g in [*GROUPS, "all"]:
        sel = [e for e in docs.values() if g == "all" or e["group"] == g]
        if not sel:
            continue
        print(f"\n{g} ({len(sel)} documents)")
        for n in names:
            c = [e["maps"][n] for e in sel]
            caught = sum(x["caught_rounding"] == e["records"] for x, e in zip(c, sel))
            pct = [
                100 * x["clean"] / e["maps"][names[0]]["clean"] for x, e in zip(c, sel)
            ]
            lost = sum(
                x["caught_clean"] < max(e["maps"][m]["caught_clean"] for m in names)
                for x, e in zip(c, sel)
            )
            print(f"  {n:24} {caught:3}/{len(sel)}  {np.median([x['rounding'] for x in c]):5.2f}"
                  f"  {np.median(pct):4.0f}%  lost {lost:2}"
                  f"  {np.median([x['disp_q997'] for x in c]):.3f}"
                  f"  false {sum(x['false'] for x in c)}")  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--records", type=int, default=5)
    ap.add_argument("--users", type=int, default=20)
    ap.add_argument("--only", nargs="+", help="run only these documents")
    ap.add_argument(
        "--shard",
        type=lambda x: tuple(map(int, x.split("/"))),
        help="I/N: run only documents I, I+N, ... (parallel workers, each a "
        "process: the engine is not thread-safe); skips the measurement phase",
    )
    ap.add_argument("--status", action="store_true", help="progress only")
    ap.add_argument("--measure", action="store_true", help="only the measurement phase")
    ap.add_argument("--store-size", type=int, help="rescale margins to this many users")
    ap.add_argument(
        "--add-maps",
        action="store_true",
        help="run the maps added to MAPS on the saved records (with --shard: "
        "then --sync-index once)",
    )
    ap.add_argument(
        "--sync-index", action="store_true", help="after --add-maps workers"
    )
    args = ap.parse_args()
    if args.status:
        return status()
    if args.add_maps:
        add_maps(args)
        if args.shard:
            return
        sync_index()
        return report(measure(args.store_size))
    if args.sync_index:
        sync_index()
        return report(measure(args.store_size))
    if not args.measure:
        run(args)
        if args.shard:
            return
    report(measure(args.store_size))


if __name__ == "__main__":
    main()
