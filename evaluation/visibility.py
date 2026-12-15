"""X20, visibility of the watermark: stimuli, judging package, objective measures, loader.

How large can the watermark be before a person notices it? X15's 84 documents are rebuilt
as X19 builds them (a record's expected watermark of one real user, scaled by the public
factor f, written as the client writes it with its decimals, C7; C14 baseline zeros kept;
the plain watermark, no perceptual shaping) at sigma_w = 0.02, 0.03, 0.04, 0.05 pt
(f = 0.4 .. 1.0) and a visible control of 0.20 pt (f = 4.0), next to the original. The
same draw is used at every size of a (document, page), so the size is the only difference.

Two parts, both in `visibility_study.html` (self-contained, offline, filled by `package`):

- Part A (single page): "Does anything on this page look misaligned or uneven?" Yes / No.
  About 70 trials: the original in 20, each size in 10; each page at most once per judge.
- Part B (two-alternative forced choice): the original and a copy side by side, left/right
  random, "which one has been slightly altered?"; 5 sizes x 2 views (page region at 100%,
  small region at 300%) x 6 trials; 3 practice trials at 0.20 pt with feedback first.

Pages and regions follow seeded random rules (SEED), never a look at the renders. Every
image is a lossless grayscale PNG from PyMuPDF, rendered at 1x and 2x device pixels per
CSS pixel (the app shows an image at naturalWidth / scale CSS px, so a browser at
devicePixelRatio 1 or 2 never resamples; other ratios are flagged in the results).

Objective measures (raw, per stimulus, `measures.json`) on the rendered word positions
(PyMuPDF) of the copy against the original: absolute shift, the step between consecutive
line starts that share a left edge in the original, line-gap change, within-line word
spacing change, and the pixel difference of the two renders actually shown (dpr 1).

    uv run python evaluation/visibility.py plan [--only NAME ...]
    uv run python evaluation/visibility.py render [--only NAME ...]   # resumable
    uv run python evaluation/visibility.py package                    # build/visibility/package/
    uv run python evaluation/visibility.py check                      # pixel/size checks
    uv run python evaluation/visibility.py load <results dir>         # merge judges' JSON

Run `render` under `flock build/.heavy.lock` with `ulimit -v 3000000` (7 GB machine).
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
    "0.02": 0.4,
    "0.03": 0.6,
    "0.04": 0.8,
    "0.05": 1.0,
    "0.20": 4.0,
}  # sigma pt -> f
CONDS = ["orig", *SIZES]
SCALES = (1, 2)  # device pixels per CSS pixel of the rendered variants
N_A, N_BPAGE, N_BZOOM = 72, 32, 32  # pool sizes (a judge sees 70, 30, 30)
N_PRACTICE = ("page", "page", "zoom")
PAGE_BOX = (600, 560)  # Part B page-view region, CSS px at 100%
ZOOM_BOX = (
    200,
    186,
)  # Part B zoom region, CSS px of the page; shown at 300% (600 x 558)
ZOOM = 3
MAX_PAGE = (1100, 1500)  # CSS px at 100%: Letter 816x1056, A4 794x1123, slides 960x540
MIN_WORDS_A, MIN_WORDS_PAGE, MIN_WORDS_ZOOM, MIN_LINES_ZOOM = 60, 50, 12, 3
PX = 96 / 72  # CSS px per pt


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


def _regions(words, W, H, box, step, min_words, min_lines=0) -> list:
    """Grid positions (x, y) of a box (CSS px) holding enough words (centres inside)."""
    c = np.array(
        [[(w[0] + w[2]) / 2 * PX, (w[1] + w[3]) / 2 * PX, w[5], w[6]] for w in words]
    )
    if len(c) == 0:
        return []
    bw, bh = box
    out = []
    for y in range(0, H - bh + 1, step):
        for x in range(0, W - bw + 1, step):
            m = (
                (c[:, 0] >= x)
                & (c[:, 0] < x + bw)
                & (c[:, 1] >= y)
                & (c[:, 1] < y + bh)
            )
            if m.sum() >= min_words and len({(r[2], r[3]) for r in c[m]}) >= min_lines:
                out.append((x, y))
    return out


def scan_document(name, pdf) -> dict:
    """Eligible pages of a document, from a seeded sample of at most 40 pages."""
    import pymupdf

    out = {"A": [], "page": [], "zoom": []}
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
            words = page.get_text("words")
            if len(words) >= MIN_WORDS_A:
                out["A"].append(pno)
            if W >= PAGE_BOX[0] and H >= PAGE_BOX[1]:
                r = _regions(words, W, H, PAGE_BOX, 20, MIN_WORDS_PAGE)
                if r:
                    out["page"].append((pno, r))
            if W >= ZOOM_BOX[0] and H >= ZOOM_BOX[1]:
                r = _regions(words, W, H, ZOOM_BOX, 10, MIN_WORDS_ZOOM, MIN_LINES_ZOOM)
                if r:
                    out["zoom"].append((pno, r))
    return out


def plan(args) -> None:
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

    def take(kind, label, doc_order, count, k0):
        got = 0
        passes = 0
        while got < count and passes < 6:
            for name in doc_order:
                if got >= count:
                    break
                cand = [
                    e
                    for e in scans[name][kind if kind == "A" else kind]
                    if (name, e if kind == "A" else e[0]) not in used
                ]
                if not cand:
                    continue
                r = _rng("pick", kind, label, name, got)
                e = r.choice(cand)
                pno = e if kind == "A" else e[0]
                used.add((name, pno))
                item = {"doc": name, "page": pno, "pool": label}
                if kind == "A":
                    item.update(view="page", region=None)
                else:
                    x, y = r.choice(e[1])
                    box = PAGE_BOX if kind == "page" else ZOOM_BOX
                    item.update(view=kind, region=[x, y, *box])
                item["id"] = f"{label}{k0 + got:03d}"
                items.append(item)
                got += 1
            passes += 1
        return got

    take("A", "A", names, N_A, 0)
    rev = names[::-1]  # Part B starts from the documents Part A used last
    take("page", "Bp", rev, N_BPAGE, 0)
    take("zoom", "Bz", rev[len(rev) // 2 :] + rev[: len(rev) // 2], N_BZOOM, 0)
    for j, kind in enumerate(N_PRACTICE):
        take(kind, "P", rev[j * 7 :] + rev[: j * 7], 1, j)
        items[-1]["id"] = f"P{j}"
    users = {}
    for it in items:
        it["user"] = _rng("user", it["doc"], it["page"]).randrange(20)
        users[it["id"]] = it["user"]
    counts = {
        p: sum(1 for i in items if i["pool"] == p) for p in ("A", "Bp", "Bz", "P")
    }
    out = {
        "seed": SEED,
        "counts": counts,
        "documents": len(names),
        "skipped": skipped,
        "docs_in_A": len({i["doc"] for i in items if i["pool"] == "A"}),
        "docs_in_B": len({i["doc"] for i in items if i["pool"] in ("Bp", "Bz")}),
        "items": items,
    }
    (OUT / "plan.json").write_text(json.dumps(out, indent=1))
    log("plan:", counts, "documents", len(names), "skipped", len(skipped))
    if counts["A"] < 70 or counts["Bp"] < 30 or counts["Bz"] < 30:
        log("WARNING: pools smaller than a judge needs (70 / 30 / 30)")


# --- Render: copies, images, measures ------------------------------------------------


def _copies(store, keys, line, pdf, user) -> dict:
    """{cond: PDF bytes} of one user's copy at every size, as X19 builds them.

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
    for c, f in SIZES.items():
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


def render_document(store, keys, line, pdf, items, imgdir) -> list:
    import pymupdf

    out = []
    for it in items:
        copies = _copies(store, keys, line, pdf, it["user"])
        with pymupdf.open(stream=pdf) as do:
            page_o = do[it["page"]]
            W, H = page_px(page_o)
            box = (0, 0, W, H) if it["region"] is None else tuple(it["region"])
            z = ZOOM if it["view"] == "zoom" else 1
            files, measures = {}, {}
            words_o = page_o.get_text("words")
            arrs = {}
            for k in SCALES:
                arrs[("orig", k)] = render(page_o, box, k, z)
            reg_pt = (
                None
                if it["region"] is None
                else tuple(
                    v / PX for v in (box[0], box[1], box[0] + box[2], box[1] + box[3])
                )
            )
            for c in SIZES:
                with pymupdf.open(stream=copies[c]) as dc:
                    page_c = dc[it["page"]]
                    assert page_px(page_c) == (W, H)
                    for k in SCALES:
                        arrs[(c, k)] = render(page_c, box, k, z)
                    wc = page_c.get_text("words")
                m = {"words_page": word_measures(words_o, wc)}
                if reg_pt is not None:
                    m["words_region"] = word_measures(words_o, wc, reg_pt)
                m["pixels"] = pixel_measures(arrs[("orig", 1)], arrs[(c, 1)])
                measures[c] = m
            for (c, k), a in arrs.items():
                name = _key(f"{SEED}/{it['id']}/{c}/{k}") + ".png"
                (imgdir / name).write_bytes(png(a))
                files.setdefault(c, {})[str(k)] = name
            out.append(
                {
                    **it,
                    "box": list(box),
                    "zoom": z,
                    "size_css": [box[2], box[3]],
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
    store, ids = snapping._ensure_store(X15_DIR / "X15-store", 20)
    keys = [k for batch in store.iter_users(64) for _, k in batch]
    for name, its in sorted(by_doc.items()):
        if args.only and name not in args.only:
            continue
        part = partdir / (_key(name) + ".json")
        if part.exists():
            continue
        try:
            res = render_document(
                store, keys, lines[name], docs[name][2](), its, imgdir
            )
        except Exception as e:  # noqa: BLE001
            log(f"{name}: FAILED {type(e).__name__}: {e}")
            part.with_suffix(".err").write_text(f"{type(e).__name__}: {e}")
            continue
        part.write_text(json.dumps(res))
        log(f"{name}: {len(res)} items")


# --- Package ---------------------------------------------------------------------------


SCALES = (1, 2)  # both renders, so any screen sees its own pixel ratio
N_SCHEDULES = 40


def _balanced_sides(rnd) -> list:
    sides = ["left"] * 3 + ["right"] * 3
    rnd.shuffle(sides)
    return sides


def make_schedule(index: int, pools: dict) -> tuple[dict, dict]:
    """One judge's blinded schedule from its own seed: (trials, key). A trial is an
    opaque id plus the image files to show; the key maps the id to what it is."""
    seed = int(_rng("schedule", index).getrandbits(32))
    rnd = random.Random(seed)
    sizes = list(SIZES)
    trials, key = {"A": [], "P": [], "B": []}, {}

    def add(part, item, size, side, practice, view):
        tid = "t" + _key(f"{SEED}/{index}/{len(key)}")[:8]
        key[tid] = {
            "part": part,
            "stimulus": f"{item['id']}-{size}",
            "item": item["id"],
            "doc": item["doc"],
            "page": item["page"],
            "region": item["region"],
            "view": view,
            "size": 0.0 if size == "orig" else float(size),
            "side": side,
            "practice": practice,
        }
        return tid

    pagesA = rnd.sample(pools["A"], 70)
    conds = ["orig"] * 20 + [c for c in sizes for _ in range(10)]
    rnd.shuffle(conds)
    for it, c in zip(pagesA, conds):
        tid = add("A", it, c, None, False, "page")
        trials["A"].append({"t": tid, "f": it["files"][c]})

    def pair(it, c, side, tid):
        o, w = it["files"]["orig"], it["files"][c]
        left, right = (w, o) if side == "left" else (o, w)
        return {"t": tid, "l": left, "r": right}

    for it in pools["P"]:
        side = rnd.choice(["left", "right"])
        tid = add("B", it, "0.20", side, True, it["view"])
        trials["P"].append(
            {**pair(it, "0.20", side, tid), "alt": side}
        )  # practice feedback
    B = []
    for view, pool, n in (("page", pools["Bp"], 30), ("zoom", pools["Bz"], 30)):
        items = rnd.sample(pool, n)
        cells = []
        for c in sizes:
            cells += [(c, sd) for sd in _balanced_sides(rnd)]
        rnd.shuffle(cells)
        for it, (c, sd) in zip(items, cells):
            B.append(pair(it, c, sd, add("B", it, c, sd, False, view)))
    rnd.shuffle(B)
    trials["B"] = B
    return {"seed": seed, **trials}, key


def package(args) -> None:
    """The judging folder, build/visibility/package (index.html, manifest.js, i/): both
    scales, so any screen gets the render at its own pixel ratio (1 = most laptops, 2 =
    hi-dpi). Opened locally in a browser; no zip (the user, 2026-12-15). The package holds only blinded schedules (opaque trial ids and file names); what each
    trial is lives in plan.json ("schedules"), outside the package."""
    import base64

    parts = [json.loads(p.read_text()) for p in sorted((OUT / "parts").glob("*.json"))]
    items = sorted((it for p in parts for it in p), key=lambda i: i["id"])
    pools = {p: [i for i in items if i["pool"] == p] for p in ("A", "Bp", "Bz", "P")}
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
        sc, key = make_schedule(i, pools)
        scheds.append(sc)
        keys[i] = {"seed": sc["seed"], "trials": key}
    plan_ = json.loads((OUT / "plan.json").read_text())
    plan_["schedules"] = {str(i): v for i, v in keys.items()}
    (OUT / "plan.json").write_text(json.dumps(plan_, indent=1))

    def used(sc, scales):
        out = []
        for part in ("A", "P", "B"):
            for t in sc[part]:
                for k in ("f", "l", "r"):
                    if k in t:
                        out += [t[k][str(s)] for s in scales]
        return out

    for scales in (SCALES,):
        pkg = PKG
        if pkg.exists():
            shutil.rmtree(pkg)
        (pkg / "i").mkdir(parents=True)
        names = set()
        out_sched = []
        for sc in scheds:
            o = {"A": [], "P": [], "B": []}
            for part in ("A", "P", "B"):
                for t in sc[part]:
                    t2 = dict(t)
                    for k in ("f", "l", "r"):
                        if k in t2:
                            t2[k] = {str(s): t2[k][str(s)] for s in scales}
                    o[part].append(t2)
            out_sched.append(o)
            names.update(used(sc, scales))
        for name in sorted(names):
            shutil.copy(OUT / "images" / name, pkg / "i" / name)
        blob = json.dumps(
            {"scales": list(scales), "schedules": out_sched}, separators=(",", ":")
        )
        enc = base64.b64encode(blob.encode()).decode()
        (pkg / "manifest.js").write_text(f'window.PACKED = "{enc}";\n')
        shutil.copy(HERE / "visibility_study.html", pkg / "index.html")
        log(f"{pkg}: {len(names)} images")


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
        A = [x for x in t if x["part"] == "A"]
        B = [x for x in t if x["part"] == "B" and not x["practice"]]
        ok = (
            len(A) == 70
            and len({(x["doc"], x["page"]) for x in A}) == 70
            and Counter(x["size"] for x in A)
            == Counter({0.0: 20, 0.02: 10, 0.03: 10, 0.04: 10, 0.05: 10, 0.2: 10})
            and len(B) == 60
            and len({(x["doc"], x["page"]) for x in B}) == 60
            and all(v == 6 for v in Counter((x["view"], x["size"]) for x in B).values())
        )
        if not ok:
            bad += 1
            log("schedule", si, "unbalanced")
    log(f"checked {n} images and {len(plan_['schedules'])} schedules, problems: {bad}")


# --- Loader ----------------------------------------------------------------------------


def load(args) -> None:
    """Merge the judges' JSON files, decoding trial ids through plan.json."""
    d = Path(args.dir)
    plan_ = json.loads((OUT / "plan.json").read_text())["schedules"]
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
        key = plan_[str(r["schedule"])]["trials"]
        judges.append(
            {
                "file": f.name,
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
                    "correct": (chosen == k["side"])
                    if k["part"] == "B" and chosen
                    else None,
                }
            )
    (d / "merged.json").write_text(
        json.dumps({"judges": judges, "trials": rows}, indent=1)
    )
    if rows:
        with (d / "merged.csv").open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            for r in rows:
                w.writerow(
                    {
                        k: (json.dumps(v) if isinstance(v, (list, dict)) else v)
                        for k, v in r.items()
                    }
                )
    log(f"{len(judges)} judges, {len(rows)} trials -> {d / 'merged.json'}, merged.csv")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("plan", "render"):
        p = sub.add_parser(n)
        p.add_argument("--only", nargs="*")
    sub.add_parser("package")
    sub.add_parser("check")
    p = sub.add_parser("load")
    p.add_argument("dir")
    args = ap.parse_args()
    {
        "plan": plan,
        "render": render_all,
        "package": package,
        "check": check,
        "load": load,
    }[args.cmd](args)


if __name__ == "__main__":
    main()
