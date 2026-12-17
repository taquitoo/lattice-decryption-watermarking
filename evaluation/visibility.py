"""X20, visibility of the watermark: stimuli, judging package, objective measures, loader.

How large can the watermark be before a person notices it? X15's 84 documents are rebuilt
as X19 builds them (a record's expected watermark of one real user, scaled by the public
factor f, written as the client writes it with its decimals, C7; C14 baseline zeros kept;
the plain watermark, no perceptual shaping) at sigma_w = 0.03, 0.05, 0.10, 0.20 and 0.40
pt (f = 0.6, 1, 2, 4, 8), next to the original. The same draw is used at every size of a
(document, page), so the size is the only difference. (Version 1 of the study also had
0.02 and 0.04 pt and a two-alternative Part 2; see docs/TODO.md. Its plan is kept in
plan-v1.json to decode version 3 results; the renders at 0.02 and 0.04 stay on disk.)

One task, in `visibility_study.html` (self-contained, offline, filled by `package`):
"Does anything on this page look misaligned or uneven?" Yes / No, an optional comment per
page. 42 pages per judge: the original and each of the five sizes 7 times, every document
at most once per judge (about 10 minutes at 14 s a page).

Pages follow seeded random rules (SEED), never a look at the renders. Every
image is a lossless grayscale PNG from PyMuPDF, rendered at 1x and 2x device pixels per
CSS pixel (the app shows an image at naturalWidth / scale CSS px, so a browser at
devicePixelRatio 1 or 2 never resamples; other ratios are flagged in the results).

Objective measures (raw, per stimulus, `measures.json`) on the rendered word positions
(PyMuPDF) of the copy against the original: absolute shift, the step between consecutive
line starts that share a left edge in the original, line-gap change, within-line word
spacing change, and the pixel difference of the two renders actually shown (dpr 1).

    uv run python evaluation/visibility.py plan [--only NAME ...]
    uv run python evaluation/visibility.py render [--only NAME ...]   # resumable, adds
                                                  # the sizes a stored render lacks
    uv run python evaluation/visibility.py package                    # build/visibility/package/
    uv run python evaluation/visibility.py check                      # pixel/size checks
    uv run python evaluation/visibility.py add <result.json ...>      # store a judge's answers
    uv run python evaluation/visibility.py load [<results dir>]       # merge judges' JSON

Answers are kept in git (the user, 2026-12-17): `add` copies each received result to
docs/evaluation/data/x20/responses/ under a pseudonym (judge1, judge2, ...; the names
typed as session names stay in build/visibility/aliases.json, never in git), and the
answer keys (which page and size each opaque trial id was, per schedule) are committed
next to them as key-v1.json.gz (version 1 results) and key-v2.json.gz (version 2), so
the answers decode from a fresh clone.

Run `render` under `ulimit -v 2500000` with OMP_NUM_THREADS=1 (7 GB machine; take
build/.heavy.lock when no other long run holds it).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import random
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402

ROOT = HERE.parent
OUT = ROOT / "build" / "visibility"
PKG = OUT / "package"
SEED = 20261215
X15_DIR = ROOT / "build" / "worktrees" / "perceptual-render" / "build" / "evaluation"
SIZES = {
    "0.03": 0.6,
    "0.05": 1.0,
    "0.10": 2.0,
    "0.20": 4.0,
    "0.40": 8.0,
}  # sigma pt -> f, the conditions of version 2 of the study
OLD_SIZES = {
    "0.02": 0.4,
    "0.04": 0.8,
}  # version 1 only; their renders stay in the parts
RENDER_SIZES = {**OLD_SIZES, **SIZES}
CONDS = ["orig", *SIZES]
SCALES = (1, 2)  # device pixels per CSS pixel of the rendered variants
N_A = 72  # pool size (a judge sees 42)
N_JUDGE = 42  # pages per judge: 7 per condition
MAX_PAGE = (1100, 1500)  # CSS px at 100%: Letter 816x1056, A4 794x1123, slides 960x540
MIN_WORDS_A = 60
PX = 96 / 72  # CSS px per pt
DATA = ROOT / "docs" / "evaluation" / "data" / "x20"  # answers and keys, kept in git
RESPONSES = DATA / "responses"
ALIASES = OUT / "aliases.json"  # pseudonym -> typed session name; local only
KEY_FILES = {
    3: DATA / "key-v1.json.gz",
    4: DATA / "key-v2.json.gz",
}  # by result version


def write_key(version: int, schedules: dict) -> None:
    """The committed answer key of a results version: seed and trials per schedule."""
    import gzip

    DATA.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(schedules, separators=(",", ":"), sort_keys=True).encode()
    KEY_FILES[version].write_bytes(gzip.compress(blob, mtime=0))


def read_keys() -> dict:
    """Answer keys by results version: the committed ones, else the local plans."""
    import gzip

    keys = {}
    for v, f in KEY_FILES.items():
        if f.exists():
            keys[v] = json.loads(gzip.decompress(f.read_bytes()))
    local = {4: OUT / "plan.json", 3: OUT / "plan-v1.json"}
    for v, f in local.items():
        if v not in keys and f.exists():
            keys[v] = json.loads(f.read_text())["schedules"]
    return keys


def log(*a) -> None:
    print(*a, flush=True)


def _rng(*parts) -> random.Random:
    return random.Random("|".join(str(p) for p in (SEED, *parts)))


def _key(name: str) -> str:
    return hashlib.sha1(name.encode()).hexdigest()[:10]


# --- Rendering ------------------------------------------------------------------------


def page_px(page) -> tuple[int, int]:
    """The page's size in CSS px at 100% (width, height)."""
    r = page.rect
    return int(np.ceil(r.width * PX - 1e-6)), int(np.ceil(r.height * PX - 1e-6))


def render(page, box, k, z=1) -> np.ndarray:
    """Grayscale pixels of `box` = (x, y, w, h) in CSS px at 100%, at k device px per CSS
    px and zoom z. The box origin sits on the device pixel grid, so a copy and its
    original share the grid exactly; padded with white if the clip leaves the page."""
    import pymupdf

    x, y, w, h = box
    s = PX * k * z
    clip = pymupdf.Rect(x / PX, y / PX, (x + w) / PX, (y + h) / PX)
    pix = page.get_pixmap(
        matrix=pymupdf.Matrix(s, s), clip=clip, colorspace=pymupdf.csGRAY, alpha=False
    )
    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[
        :, : pix.width
    ]
    H, W = h * k * z, w * k * z
    out = np.full((H, W), 255, np.uint8)
    out[: min(H, a.shape[0]), : min(W, a.shape[1])] = a[:H, :W]
    return out


def png(a: np.ndarray) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.fromarray(a, "L").save(buf, "PNG", optimize=True)
    return buf.getvalue()


# --- Word-position measures -----------------------------------------------------------


def _stats(v) -> dict:
    v = np.asarray(v, float)
    if v.size == 0:
        return {"n": 0, "rms": None, "max": None}
    return {
        "n": int(v.size),
        "rms": float(np.sqrt(np.mean(v * v))),
        "max": float(np.max(np.abs(v))),
    }


def word_measures(wo, wc, region_pt=None) -> dict:
    """Shifts of the copy's words `wc` against the original's `wo` (PyMuPDF word tuples of
    one page), in pt. `region_pt` (x0, y0, x1, y1) keeps the words whose original centre
    lies inside. Words pair by (block, line, word number) and must carry the same text."""
    import difflib

    # Pair the words by their text in page order (a larger shift can split or join a
    # word in PyMuPDF's segmentation, which would break pairing by word number); the
    # pair is keyed by the original word's (block, line, word number).
    sm = difflib.SequenceMatcher(
        None, [w[4] for w in wo], [w[4] for w in wc], autojunk=False
    )
    co = {(w[5], w[6], w[7]): w for w in wo}
    pairs = []
    for blk in sm.get_matching_blocks():
        for t in range(blk.size):
            a, b = wo[blk.a + t], wc[blk.b + t]
            if region_pt is not None:
                cx, cy = (a[0] + a[2]) / 2, (a[1] + a[3]) / 2
                if not (
                    region_pt[0] <= cx < region_pt[2]
                    and region_pt[1] <= cy < region_pt[3]
                ):
                    continue
            pairs.append(((a[5], a[6], a[7]), a, b))
    dx = {k: b[0] - a[0] for k, a, b in pairs}
    dy = {k: b[3] - a[3] for k, a, b in pairs}
    shift = [np.hypot(dx[k], dy[k]) for k in dx]
    lines: dict = {}
    for k, a, b in pairs:
        lines.setdefault((k[0], k[1]), []).append((k, a, b))
    starts = []  # per line, in (block, line) order: left word and its shifts
    spacing = []
    for lk in sorted(lines):
        ws = sorted(lines[lk], key=lambda t: t[1][0])
        k0, a0, _ = ws[0]
        starts.append((lk, a0[0], a0[3], dx[k0], dy[k0]))
        d = [dx[t[0]] for t in ws]
        spacing += [d[i + 1] - d[i] for i in range(len(d) - 1)]
    steps, gaps = [], []
    for p, q in zip(starts, starts[1:]):
        if abs(p[1] - q[1]) < 0.01:  # a shared left edge in the original
            steps.append(q[3] - p[3])
        if p[0][0] == q[0][0]:  # same block: consecutive lines
            gaps.append(q[4] - p[4])
    return {
        "words": len(pairs),
        "words_total": len(co),
        "abs_shift": _stats(shift),
        "abs_dx": _stats(list(dx.values())),
        "abs_dy": _stats(list(dy.values())),
        "line_start_step": _stats(steps),
        "line_gap_change": _stats(gaps),
        "word_spacing_change": _stats(spacing),
    }


def pixel_measures(a: np.ndarray, b: np.ndarray) -> dict:
    d = np.abs(a.astype(int) - b.astype(int))
    return {
        "mean_abs": float(d.mean()),
        "max": int(d.max()),
        "fraction_changed": float((d > 0).mean()),
        "pixels": int(d.size),
    }


# --- Plan: which pages and regions --------------------------------------------------


def _documents():
    import shaping_maps
    import size_study  # noqa: F401  (points shaping_maps at X15's population file)

    return {name: (src, grp, load) for name, src, grp, load in shaping_maps.documents()}


def _ok_lines(only=None):
    idx = X15_DIR / "X15" / "index.jsonl"
    lines = [json.loads(x) for x in idx.read_text().splitlines()]
    return [
        ln for ln in lines if ln["status"] == "ok" and (not only or ln["doc"] in only)
    ]


def scan_document(name, pdf) -> list:
    """Eligible pages of a document, from a seeded sample of at most 40 pages."""
    import pymupdf

    out = []
    with pymupdf.open(stream=pdf) as doc:
        order = list(range(len(doc)))
        _rng("scan", name).shuffle(order)
        for pno in order[:40]:
            page = doc[pno]
            W, H = page_px(page)
            if W > MAX_PAGE[0] or H > MAX_PAGE[1]:
                continue
            if page.get_images():  # raster images: big noisy PNGs, and not text pages
                continue
            if len(page.get_text("words")) >= MIN_WORDS_A:
                out.append(pno)
    return out


def plan(args) -> None:
    """The pool of pages: N_A pages, one document at a time in a seeded order, a page
    drawn at random from the document's eligible ones (the picks of version 1's Part 1,
    unchanged, so the renders already made are reused)."""
    OUT.mkdir(parents=True, exist_ok=True)
    docs = _documents()
    lines = _ok_lines(args.only)
    scans = {}
    skipped = {}
    for ln in lines:
        name = ln["doc"]
        pdf = docs[name][2]()
        if pdf is None:
            skipped[name] = "document file not available"
            continue
        try:
            scans[name] = scan_document(name, pdf)
        except Exception as e:  # noqa: BLE001
            skipped[name] = f"{type(e).__name__}: {e}"
    names = sorted(scans)
    _rng("docs").shuffle(names)
    used: set = set()
    items: list = []
    got = passes = 0
    while got < N_A and passes < 6:
        for name in names:
            if got >= N_A:
                break
            cand = [p for p in scans[name] if (name, p) not in used]
            if not cand:
                continue
            pno = _rng("pick", "A", "A", name, got).choice(cand)
            used.add((name, pno))
            items.append(
                {
                    "doc": name,
                    "page": pno,
                    "pool": "A",
                    "view": "page",
                    "region": None,
                    "id": f"A{got:03d}",
                    "user": _rng("user", name, pno).randrange(20),
                }
            )
            got += 1
        passes += 1
    docs_in = len({i["doc"] for i in items})
    out = {
        "seed": SEED,
        "version": 2,
        "counts": {"A": got},
        "documents": len(names),
        "skipped": skipped,
        "docs_in_A": docs_in,
        "items": items,
    }
    (OUT / "plan.json").write_text(json.dumps(out, indent=1))
    log("plan:", out["counts"], "documents", len(names), "in pool", docs_in)
    if got < N_JUDGE or docs_in < N_JUDGE:
        log(
            f"WARNING: pool smaller than a judge needs ({N_JUDGE} pages, distinct docs)"
        )


# --- Render: copies, images, measures ------------------------------------------------


def _copies(store, keys, line, pdf, user, conds) -> dict:
    """{cond: PDF bytes} of one user's copy at the sizes `conds`, as X19 builds them.

    X15's records all predate C14 (no `slots` saved), so the baseline zeros are kept as
    X19 does for its "bz" copies: a value whose vertical operand is exactly 0 in the
    original follows its chain predecessor and is written as the operand 0. The
    positions are X19's (`size_study.watermark`, `written` with the client's decimals
    per value); the PDF is the original with those operands rewritten."""
    import snapping
    import size_study
    from ldw import signal

    values = signal.signal_values(pdf)
    view = snapping.View(values)
    bz = size_study.bz_mask(values)
    record, original, manifest = store.document(line["doc_ids"][0])
    base = np.array(view.points)
    w = np.array(store.engine.expected_watermark(record, keys[user], store.master_key))
    assert len(w) == view.M == len(original), line["doc"]
    cdec = size_study.client_decimals(values, manifest)
    out = {}
    for c in conds:
        f = RENDER_SIZES[c]
        T = base + size_study.watermark(w, f, bz, view.prev)
        new, R = {}, []
        for i in range(view.M):
            q = view.prev[i]
            b = R[q] if q is not None else 0.0
            if bz[i]:
                R.append(b)
                continue
            if T[i] == base[i] and (q is None or R[q] == base[q]):
                R.append(base[i])
                continue
            x = signal.format_operand((T[i] - b) / view.k[i], cdec[i])
            new[i] = x
            R.append(float(x) * view.k[i] + b)
        out[c] = bytes(signal.rewrite_signal(pdf, lambda v: new.get(v.index), manifest))
    return out


def render_document(store, keys, line, pdf, items, imgdir, have) -> list:
    """The stored result of every item, with the sizes of SIZES it lacks rendered and
    added (`have`: {item id: stored result}); the original and the sizes already stored
    are not rendered again."""
    import pymupdf

    out = []
    for it in items:
        old = have.get(it["id"])
        todo = [c for c in SIZES if not old or c not in old["files"]]
        if not todo:
            out.append(old)
            continue
        copies = _copies(store, keys, line, pdf, it["user"], todo)
        with pymupdf.open(stream=pdf) as do:
            page_o = do[it["page"]]
            W, H = page_px(page_o)
            box = (0, 0, W, H)
            words_o = page_o.get_text("words")
            arrs = {}
            r1 = render(page_o, box, 1)
            files = {c: dict(d) for c, d in old["files"].items()} if old else {}
            measures = dict(old["measures"]) if old else {}
            if not old:
                for k in SCALES:
                    arrs[("orig", k)] = render(page_o, box, k)
            for c in todo:
                with pymupdf.open(stream=copies[c]) as dc:
                    page_c = dc[it["page"]]
                    assert page_px(page_c) == (W, H)
                    for k in SCALES:
                        arrs[(c, k)] = render(page_c, box, k)
                    wc = page_c.get_text("words")
                measures[c] = {
                    "words_page": word_measures(words_o, wc),
                    "pixels": pixel_measures(r1, arrs[(c, 1)]),
                }
            for (c, k), a in arrs.items():
                name = _key(f"{SEED}/{it['id']}/{c}/{k}") + ".png"
                (imgdir / name).write_bytes(png(a))
                files.setdefault(c, {})[str(k)] = name
            out.append(
                {
                    **it,
                    "box": list(box),
                    "zoom": 1,
                    "size_css": [W, H],
                    "files": files,
                    "measures": measures,
                    "page_css": [W, H],
                }
            )
    return out


def render_all(args) -> None:
    import snapping
    import size_study  # noqa: F401  (sets the X15 population path)

    plan_ = json.loads((OUT / "plan.json").read_text())
    imgdir = OUT / "images"
    partdir = OUT / "parts"
    imgdir.mkdir(exist_ok=True)
    partdir.mkdir(exist_ok=True)
    docs = _documents()
    lines = {ln["doc"]: ln for ln in _ok_lines()}
    by_doc: dict = {}
    for it in plan_["items"]:
        by_doc.setdefault(it["doc"], []).append(it)
    store = keys = None
    for name, its in sorted(by_doc.items()):
        if args.only and name not in args.only:
            continue
        part = partdir / (_key(name) + ".json")
        have = {}
        if part.exists():
            # stored items match the plan's by (page, user); ids of version 1 are the same
            have = {
                x["id"]: x
                for x in json.loads(part.read_text())
                if any(
                    x["id"] == i["id"]
                    and x["page"] == i["page"]
                    and x["user"] == i["user"]
                    for i in its
                )
            }
        if all(
            i["id"] in have and all(c in have[i["id"]]["files"] for c in SIZES)
            for i in its
        ):
            part.write_text(json.dumps([have[i["id"]] for i in its]))
            continue
        if store is None:
            store, _ = snapping._ensure_store(X15_DIR / "X15-store", 20)
            keys = [k for batch in store.iter_users(64) for _, k in batch]
        try:
            res = render_document(
                store, keys, lines[name], docs[name][2](), its, imgdir, have
            )
        except Exception as e:  # noqa: BLE001
            log(f"{name}: FAILED {type(e).__name__}: {e}")
            part.with_suffix(".err").write_text(f"{type(e).__name__}: {e}")
            continue
        part.write_text(json.dumps(res))
        log(f"{name}: {len(res)} items")


# --- Package ---------------------------------------------------------------------------


N_SCHEDULES = 40
PER_COND = N_JUDGE // len(CONDS)  # 7 pages per condition


def make_schedule(index: int, pool: list) -> tuple[dict, dict]:
    """One judge's blinded schedule from its own seed: (trials, key). A trial is an
    opaque id plus the image files to show; the key maps the id to what it is. N_JUDGE
    pages of N_JUDGE distinct documents, PER_COND of each condition."""
    seed = int(_rng("schedule", index).getrandbits(32))
    rnd = random.Random(seed)
    by_doc: dict = {}
    for it in pool:
        by_doc.setdefault(it["doc"], []).append(it)
    docs = sorted(by_doc)
    rnd.shuffle(docs)
    pages = [rnd.choice(by_doc[d]) for d in docs[:N_JUDGE]]
    conds = [c for c in CONDS for _ in range(PER_COND)]
    rnd.shuffle(conds)
    trials, key = [], {}
    for it, c in zip(pages, conds):
        tid = "t" + _key(f"{SEED}/{index}/{len(key)}")[:8]
        key[tid] = {
            "part": "A",
            "stimulus": f"{it['id']}-{c}",
            "item": it["id"],
            "doc": it["doc"],
            "page": it["page"],
            "region": None,
            "view": "page",
            "size": 0.0 if c == "orig" else float(c),
            "side": None,
            "practice": False,
        }
        trials.append({"t": tid, "f": it["files"][c]})
    return {"seed": seed, "A": trials}, key


def package(args) -> None:
    """The judging folder, build/visibility/package (index.html, manifest.js, i/): both
    scales, so any screen gets the render at its own pixel ratio (1 = most laptops, 2 =
    hi-dpi). Opened locally in a browser; no zip (the user, 2026-12-15). The package
    holds only blinded schedules (opaque trial ids and file names); what each trial is
    lives in plan.json ("schedules"), outside the package."""
    import base64

    plan_ = json.loads((OUT / "plan.json").read_text())
    ids = {i["id"]: i for i in plan_["items"]}
    items = []
    for p in sorted((OUT / "parts").glob("*.json")):
        for it in json.loads(p.read_text()):
            i = ids.get(it["id"])
            if i and i["doc"] == it["doc"] and i["page"] == it["page"]:
                items.append(it)
    items.sort(key=lambda i: i["id"])
    assert len(items) == len(ids), f"{len(items)} rendered items of {len(ids)} planned"
    meas = {
        it["id"]: {
            "doc": it["doc"],
            "page": it["page"],
            "view": it["view"],
            "region": it["region"],
            "user": it["user"],
            "box": it["box"],
            "zoom": it["zoom"],
            "files": it["files"],
            "measures": it["measures"],
        }
        for it in items
    }
    (OUT / "measures.json").write_text(json.dumps(meas))
    scheds, keys = [], {}
    for i in range(N_SCHEDULES):
        sc, key = make_schedule(i, items)
        scheds.append(sc)
        keys[i] = {"seed": sc["seed"], "trials": key}
    plan_["schedules"] = {str(i): v for i, v in keys.items()}
    (OUT / "plan.json").write_text(json.dumps(plan_, indent=1))
    write_key(4, plan_["schedules"])  # seeded: unchanged unless the pool changes
    if PKG.exists():
        shutil.rmtree(PKG)
    (PKG / "i").mkdir(parents=True)
    names = set()
    out_sched = []
    for sc in scheds:
        trials = []
        for t in sc["A"]:
            f = {str(s): t["f"][str(s)] for s in SCALES}
            names.update(f.values())
            trials.append({"t": t["t"], "f": f})
        out_sched.append({"A": trials})
    for name in sorted(names):
        shutil.copy(OUT / "images" / name, PKG / "i" / name)
    blob = json.dumps(
        {"scales": list(SCALES), "schedules": out_sched}, separators=(",", ":")
    )
    enc = base64.b64encode(blob.encode()).decode()
    (PKG / "manifest.js").write_text(f'window.PACKED = "{enc}";\n')
    shutil.copy(HERE / "visibility_study.html", PKG / "index.html")
    log(f"{PKG}: {len(names)} images")


# --- Checks ----------------------------------------------------------------------------


def check(args) -> None:
    """Every shipped image against its expected size and the stored pixel measure, and
    every schedule against the plan (balance of conditions, distinct pages, sides)."""
    from collections import Counter

    from PIL import Image

    meas = json.loads((OUT / "measures.json").read_text())
    plan_ = json.loads((OUT / "plan.json").read_text())
    bad = n = 0
    where = {}  # file -> (item id, cond, scale)
    for iid, m in meas.items():
        for c, d in m["files"].items():
            for k, name in d.items():
                where[name] = (iid, c, int(k))
    for name, (iid, c, k) in where.items():
        if not (PKG / "i" / name).exists():  # no schedule uses it
            continue
        w, h = (meas[iid]["box"][2], meas[iid]["box"][3])
        z = meas[iid]["zoom"]
        im = np.array(Image.open(PKG / "i" / name))
        n += 1
        if im.shape != (h * k * z, w * k * z):
            bad += 1
            log("size mismatch", iid, c, k, im.shape)
        if c != "orig" and k == 1:
            if not (PKG / "i" / meas[iid]["files"]["orig"]["1"]).exists():
                continue
            ref = np.array(Image.open(PKG / "i" / meas[iid]["files"]["orig"]["1"]))
            if (
                abs(
                    float((im != ref).mean())
                    - meas[iid]["measures"][c]["pixels"]["fraction_changed"]
                )
                > 1e-12
            ):
                bad += 1
                log("pixel measure mismatch", iid, c)
    for si, sc in plan_["schedules"].items():
        t = sc["trials"].values()
        A = list(t)
        ok = (
            len(A) == N_JUDGE
            and len({x["doc"] for x in A}) == N_JUDGE
            and Counter(x["size"] for x in A)
            == Counter({0.0: 7, 0.03: 7, 0.05: 7, 0.1: 7, 0.2: 7, 0.4: 7})
        )
        if not ok:
            bad += 1
            log("schedule", si, "unbalanced")
    log(f"checked {n} images and {len(plan_['schedules'])} schedules, problems: {bad}")


# --- Loader ----------------------------------------------------------------------------


def add(args) -> None:
    """Store received results in git under a pseudonym: a session already stored keeps
    its pseudonym (and is replaced only by a copy with more trials), a new one gets the
    next judgeN. The typed session name goes to the local ALIASES file only."""
    RESPONSES.mkdir(parents=True, exist_ok=True)
    aliases = json.loads(ALIASES.read_text()) if ALIASES.exists() else {}
    stored = {}  # session -> (pseudonym, trials)
    for f in RESPONSES.glob("judge*.json"):
        r = json.loads(f.read_text())
        stored[r.get("session") or f.stem] = (f.stem, len(r["trials"]))
    for src in args.files:
        r = json.loads(Path(src).read_text())
        assert r.get("study") == "X20" and "trials" in r, f"{src}: not an X20 result"
        assert r.get("version", 3) in read_keys(), f"{src}: no key for its version"
        sid = r.get("session") or Path(src).name
        if sid in stored:
            name, n = stored[sid]
            if len(r["trials"]) <= n:
                log(f"{src}: session already stored as {name}, skipped")
                continue
        else:
            nums = [int(v[5:]) for v, _ in stored.values()] + [
                int(k[5:]) for k in aliases
            ]
            name = f"judge{max(nums, default=0) + 1}"
        aliases[name] = r.get("alias")
        r["alias"] = name
        (RESPONSES / f"{name}.json").write_text(json.dumps(r, indent=1) + "\n")
        stored[sid] = (name, len(r["trials"]))
        log(f"{src}: stored as {name} ({len(r['trials'])} trials)")
    OUT.mkdir(parents=True, exist_ok=True)
    ALIASES.write_text(json.dumps(aliases, indent=1))


def load(args) -> None:
    """Merge the judges' JSON files (default: the ones kept in git), decoding trial ids
    through the answer keys; merged.json and merged.csv go to build/visibility/."""
    d = Path(args.dir) if args.dir else RESPONSES
    # Results of version 4 decode with key-v2; version 3 (the first study, with its
    # two-alternative part) with key-v1, the plan as it was then.
    plans = read_keys()
    rows, judges = [], []
    # One result per session (version 3: a session may arrive both downloaded
    # and pasted from Copy): the one with the most trials is kept
    results: dict[str, tuple[str, dict]] = {}
    for f in sorted(d.glob("*.json")):
        if f.name.startswith("merged"):
            continue
        r = json.loads(f.read_text())
        if "trials" not in r:
            continue
        sid = r.get("session") or f.name
        if sid not in results or len(r["trials"]) > len(results[sid][1]["trials"]):
            results[sid] = (f.name, r)
    for name, r in sorted(results.values(), key=lambda x: x[0]):
        f = Path(name)
        dev = r.get("device", {})
        plan_ = plans[r.get("version", 3)]
        key = plan_[str(r["schedule"])]["trials"]
        judges.append(
            {
                "file": f.name,
                "version": r.get("version", 3),
                "session": r.get("session"),
                "schedule": r["schedule"],
                "alias": r.get("alias"),
                "device": dev,
                "end_comment": r.get("end_comment"),
                "trials": len(r["trials"]),
                "complete": r.get("complete"),
            }
        )
        for i, t in enumerate(r["trials"]):
            k = key[t["trial"]]
            chosen = t.get("answer")
            rows.append(
                {
                    "judge_seed": plan_[str(r["schedule"])]["seed"],
                    "alias": r.get("alias"),
                    "order": i,
                    "dpr": dev.get("devicePixelRatio"),
                    "part": k["part"],
                    "stimulus": k["stimulus"],
                    "doc": k["doc"],
                    "page": k["page"],
                    "region": k["region"],
                    "view": k["view"],
                    "size": k["size"],
                    "side": k["side"],
                    "answer": chosen,
                    "rt_ms": t.get("rt_ms"),
                    "comment": t.get("comment"),
                    "practice": k["practice"],
                    "one_to_one": t.get("one_to_one"),
                    "revised": t.get("revised", False),
                    "first_answer": t.get("first_answer"),
                    "correct": (chosen == k["side"])
                    if k["part"] == "B" and chosen
                    else None,
                }
            )
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "merged.json").write_text(
        json.dumps({"judges": judges, "trials": rows}, indent=1)
    )
    if rows:
        with (OUT / "merged.csv").open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            for r in rows:
                w.writerow(
                    {
                        k: (json.dumps(v) if isinstance(v, (list, dict)) else v)
                        for k, v in r.items()
                    }
                )
    log(
        f"{len(judges)} judges, {len(rows)} trials -> {OUT / 'merged.json'}, merged.csv"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("plan", "render"):
        p = sub.add_parser(n)
        p.add_argument("--only", nargs="*")
    sub.add_parser("package")
    sub.add_parser("check")
    p = sub.add_parser("add")
    p.add_argument("files", nargs="+")
    p = sub.add_parser("load")
    p.add_argument("dir", nargs="?")
    args = ap.parse_args()
    {
        "plan": plan,
        "render": render_all,
        "package": package,
        "check": check,
        "add": add,
        "load": load,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
