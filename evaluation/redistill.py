"""X17: re-distilled leaks (TODO.md, "Re-distilled leaks are not traced", step 1).

A leaker who rewrites a watermarked copy into a new PDF (a "re-distiller":
print to PDF, Ghostscript, MuPDF, qpdf's normalization) changes the content
streams, so C6's walk and D5's structure hash no longer line up and `ldw
trace` stops. This experiment measures, over the corpus and a seeded sample
of the wild corpus, what each re-distiller keeps:

- whether `ldw trace` finds the document today (default and with --doc-id);
- the text (glyph count) and whether it became outlines or page images;
- the watermark in the glyph positions: glyphs of the leak and of each user's
  clean copy are matched to the original's (page, character, nearest
  position within 0.5 pt, after a fitted page transform when the tool moved
  or scaled the page), and the leak's displacement from the original is
  correlated with each user's own displacement. A measurement prototype, not
  a tracer: glyphs on one text line share one Signal value, so the glyph
  count overstates the independent values;
- which cheap identification checks survive: D5 fingerprint, page count,
  page sizes, Info Title, XMP DocumentID, and whether Producer/Creator moved;
- across the originals, how discriminating page count+sizes, Title and
  DocumentID are (how many other documents share each value, how often it
  is missing).

Stages (each resumable; `all` runs them in order):

    uv run python evaluation/redistill.py prepare      # store, copies (~10 min)
    uv run python evaluation/redistill.py redistill    # the tools, in docker
    uv run python evaluation/redistill.py measure      # raw measurements
    uv run python evaluation/redistill.py summarize    # tables -> summary.json/.md

Everything is written under build/evaluation/x17/ (git-ignored): the store,
keys, per document its original, the four clean copies, the leaker's
re-distilled leaks, `manifest.json` (doc, leaker, paths), `redistill.json`
(the tools' exit status, time, size), `measure.jsonl` and `originals.jsonl`
(raw). The re-distillers run in the `ldw-redistill` image
(docker/redistill.Dockerfile), as the host user, with only this folder
mounted. Wild-corpus PDFs and anything derived from them stay under build/;
the raw files hold hashes of metadata values, never the values or text.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
OUT = REPO / "build" / "evaluation" / "x17"
IMAGE = "ldw-redistill"
USERS = ["alice", "bob", "carol", "dave"]
SEED = 17
WILD_SAMPLE = 150
WILD_MAX_BYTES = 20 * 2**20
TOL = 0.5  # pt: glyph matching tolerance
CONTROL = "none"  # the leaker's clean copy itself

# The re-distillers: name -> command (inside the container; {i} input, {o} output)
TOOLS = {
    "mutool-clean": ["mutool", "clean", "{i}", "{o}"],  # control: keeps tracing
    "qpdf": ["qpdf", "{i}", "{o}"],  # control: plain re-save
    "qpdf-normalize": ["qpdf", "--qdf", "--normalize-content=y", "{i}", "{o}"],
    "mutool-clean-s": ["mutool", "clean", "-s", "{i}", "{o}"],
    "mutool-convert": ["mutool", "convert", "-F", "pdf", "-o", "{o}", "{i}"],
    "pdftocairo": ["pdftocairo", "-pdf", "{i}", "{o}"],
    "gs-pdfwrite": [
        "gs",
        "-q",
        "-dNOPAUSE",
        "-dBATCH",
        "-dSAFER",
        "-sDEVICE=pdfwrite",
        "-sOutputFile={o}",
        "{i}",
    ],
    "gs-nooutputfonts": [
        "gs",
        "-q",
        "-dNOPAUSE",
        "-dBATCH",
        "-dSAFER",
        "-sDEVICE=pdfwrite",
        "-dNoOutputFonts",
        "-sOutputFile={o}",
        "{i}",
    ],
    # Firefox's print to PDF of the PDF opened in its viewer (pdf.js), driven
    # through Marionette (ffprint below; Debian packages no geckodriver),
    # WebDriver's default paper (US Letter, shrink to fit), zero margins
    "firefox-print": ["python3", "-I", "/x17/redistill.py", "ffprint", "{i}", "{o}"],
}
# Not run: Chromium's headless --print-to-pdf of a PDF prints one blank page
# (headless Chromium has no PDF viewer; tried --headless=new and
# --virtual-time-budget, 2026-11-20); see REPORT.md
TOOL_TIMEOUT = 300


def log(*args) -> None:
    print(time.strftime("%H:%M:%S"), *args, file=sys.stderr, flush=True)


def h(value) -> str | None:
    """A short hash of a metadata value (raw files never hold wild content)."""
    if value is None or value == "":
        return None
    return hashlib.sha256(str(value).encode()).hexdigest()[:16]


# ----------------------------------------------------------------- prepare ---


def select_documents() -> list[dict]:
    docs = [
        {"slug": f"corpus-{p.stem}", "source": "corpus", "name": p.name, "path": str(p)}
        for p in sorted((REPO / "corpus" / "pdf").glob("*.pdf"))
    ]
    sys.path.insert(0, str(REPO / "corpus" / "wild"))
    import wildlib

    root = wildlib.data_dir()
    survey = json.loads(
        (REPO / "build/wild-corpus/standard-both-merged.json").read_text()
    )
    ok = sorted(
        f["file"]
        for f in survey["files"]
        if f["status"] == "ok"
        and f["size"] <= WILD_MAX_BYTES
        and wildlib.local_path(root, f["file"]).exists()
    )
    for name in random.Random(SEED).sample(ok, WILD_SAMPLE):
        docs.append(
            {
                "slug": f"wild-{Path(name).stem}",
                "source": "wild",
                "name": name,
                "path": str(wildlib.local_path(root, name)),
            }
        )
    return docs


def ldw(*args, check=True) -> subprocess.CompletedProcess:
    env = {**os.environ, "OMP_NUM_THREADS": "1"}
    r = subprocess.run(
        [sys.executable, "-m", "ldw", *map(str, args)],
        capture_output=True,
        text=True,
        errors="replace",
        env=env,
        timeout=1800,
    )
    if check and r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-500:])
    return r


def prepare(args) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    store, keys = OUT / "store", OUT / "keys"
    if not store.exists():
        log("init store (N = 2^15)")
        ldw("init", store)
    keys.mkdir(mode=0o700, exist_ok=True)
    for u in USERS:
        if not (keys / f"{u}.key").exists():
            log("add user", u)
            ldw("add-user", store, u, "-o", keys / f"{u}.key")
    mpath = OUT / "manifest.json"
    manifest = json.loads(mpath.read_text()) if mpath.exists() else {"docs": {}}
    manifest.update(
        {
            "seed": SEED,
            "users": USERS,
            "tools": list(TOOLS),
            "tol_pt": TOL,
            "wild_sample": WILD_SAMPLE,
            "wild_max_bytes": WILD_MAX_BYTES,
        }
    )
    docs = select_documents()
    for k, d in enumerate(docs):
        slug = d["slug"]
        if slug in manifest["docs"] and manifest["docs"][slug].get("status"):
            continue
        ddir = OUT / "docs" / slug
        ddir.mkdir(parents=True, exist_ok=True)
        (ddir / "original.pdf").write_bytes(Path(d["path"]).read_bytes())
        leaker = random.Random(f"x17:{slug}").choice(USERS)
        entry = {**d, "leaker": leaker, "dir": str(ddir.relative_to(OUT))}
        t0 = time.time()
        try:
            r = ldw("encrypt", store, ddir / "original.pdf", "-o", ddir / "payload.bin")
            entry["doc_id"] = re.search(r"Document ([0-9a-f]+)", r.stdout).group(1)
            entry["encrypt_warnings"] = r.stderr.strip()[-300:] or None
            for u in USERS:
                ldw(
                    "decrypt",
                    "--key",
                    keys / f"{u}.key",
                    "-o",
                    ddir / f"copy-{u}.pdf",
                    ddir / "payload.bin",
                )
            (ddir / "payload.bin").unlink()  # 5+ MB each; the copies are what we need
            entry["status"] = "ok"
        except Exception as e:  # noqa: BLE001 - recorded and triaged in the report
            entry["status"] = "failed"
            entry["error"] = str(e)[-500:]
        entry["prepare_s"] = round(time.time() - t0, 2)
        manifest["docs"][slug] = entry
        mpath.write_text(json.dumps(manifest, indent=1))
        log(f"[{k + 1}/{len(docs)}] {slug}: {entry['status']} ({entry['prepare_s']} s)")


# --------------------------------------------------------------- redistill ---


def load_status(root: Path = OUT) -> dict:
    """The tools' records: redistill.json merged with any shard files."""
    status = {}
    for f in sorted(root.glob("redistill*.json")):
        try:
            status.update(json.loads(f.read_text()))
        except json.JSONDecodeError:  # a shard being written
            pass
    return status


def redistill(args) -> None:
    """Run the container stage in the ldw-redistill image."""
    cmd = [
        "docker",
        "run",
        "--rm",
        "-u",
        f"{os.getuid()}:{os.getgid()}",
        "-v",
        f"{OUT}:/data",
        "-v",
        f"{Path(__file__).resolve()}:/x17/redistill.py:ro",
        IMAGE,
        "python3",
        "-I",
        "/x17/redistill.py",
        "container",
    ]
    if args.tools:
        cmd += ["--tools", *args.tools]
    if args.shard:
        cmd += ["--shard", args.shard, "--start", str(args.start)]
    log(" ".join(cmd))
    subprocess.run(cmd, check=True)


def container(args) -> None:
    """Inside the image: every (document, tool), with a timeout, resumable."""
    data = Path("/data")
    manifest = json.loads((data / "manifest.json").read_text())
    spath = data / "redistill.json"
    if args.shard:  # k/n: every n-th document from the k-th, own status file
        k0, n0 = map(int, args.shard.split("/"))
        spath = data / f"redistill-{k0}-of-{n0}.json"
    status = json.loads(spath.read_text()) if spath.exists() else {}
    done_elsewhere = load_status(data)
    versions = {}
    for tool, cmd in [
        ("poppler", ["pdftocairo", "-v"]),
        ("gs", ["gs", "--version"]),
        ("qpdf", ["qpdf", "--version"]),
        ("mutool", ["mutool", "-v"]),
        ("chromium", ["chromium", "--version"]),
        ("firefox", ["firefox-esr", "--version"]),
    ]:
        r = subprocess.run(cmd, capture_output=True, text=True)
        versions[tool] = (r.stdout + r.stderr).strip().splitlines()[0]
    status["_versions"] = versions
    tools = args.tools or list(TOOLS)
    docs = [d for d in manifest["docs"].values() if d["status"] == "ok"]
    if args.shard:
        docs = docs[args.start :][k0::n0]
    docs = [
        d for d in docs if any(f"{d['slug']}/{t}" not in done_elsewhere for t in tools)
    ]
    for k, d in enumerate(docs):
        ddir = data / d["dir"]
        (ddir / "leaks").mkdir(exist_ok=True)
        src = ddir / f"copy-{d['leaker']}.pdf"
        for tool in tools:
            key = f"{d['slug']}/{tool}"
            if key in status:
                continue
            out = ddir / "leaks" / f"{tool}.pdf"
            if out.exists():
                out.unlink()
            cmd = [a.format(i=src, o=out, n=os.getpid()) for a in TOOLS[tool]]
            t0 = time.time()
            try:
                r = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    errors="replace",
                    timeout=TOOL_TIMEOUT,
                )
                rc, err = r.returncode, (r.stderr or "")[-400:]
            except subprocess.TimeoutExpired:
                rc, err = None, f"timeout after {TOOL_TIMEOUT} s"
            status[key] = {
                "exit": rc,
                "seconds": round(time.time() - t0, 2),
                "stderr": err.strip() or None,
                "size": out.stat().st_size if out.exists() else None,
                "input_size": src.stat().st_size,
            }
        spath.write_text(json.dumps(status, indent=1))
        print(f"[{k + 1}/{len(docs)}] {d['slug']}", flush=True)


def ffprint(src: str, dst: str) -> None:
    """Inside the image: Firefox (headless) opens src in pdf.js and prints it
    to dst with WebDriver:Print over a minimal Marionette client."""
    import base64
    import shutil
    import socket
    import tempfile

    port = 20000 + os.getpid() % 20000
    prof = tempfile.mkdtemp(prefix="ff-")
    Path(prof, "user.js").write_text(f'user_pref("marionette.port", {port});\n')
    ff = subprocess.Popen(
        ["firefox-esr", "--headless", "--marionette", "--no-remote", "--profile", prof],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(120):
            try:
                sock = socket.create_connection(("127.0.0.1", port))
                break
            except OSError:
                time.sleep(0.5)
        else:
            raise RuntimeError("Marionette did not start")
        buf = [b""]

        def recv():
            while b":" not in buf[0]:
                buf[0] += sock.recv(65536)
            n, rest = buf[0].split(b":", 1)
            while len(rest) < int(n):
                rest += sock.recv(1 << 20)
            buf[0] = rest[int(n) :]
            return json.loads(rest[: int(n)])

        recv()  # the server's hello
        ids = [0]

        def cmd(name, params):
            ids[0] += 1
            data = json.dumps([0, ids[0], name, params]).encode()
            sock.sendall(str(len(data)).encode() + b":" + data)
            while True:
                r = recv()
                if r[1] == ids[0]:
                    if r[2]:
                        raise RuntimeError(str(r[2])[:300])
                    return r[3]

        cmd("WebDriver:NewSession", {"capabilities": {}})
        cmd("WebDriver:Navigate", {"url": "file://" + os.path.abspath(src)})
        script = (
            "return (window.PDFViewerApplication && PDFViewerApplication.pdfDocument)"
            " ? PDFViewerApplication.pagesCount : 0;"
        )
        for _ in range(240):
            if cmd("WebDriver:ExecuteScript", {"script": script, "args": []}).get(
                "value"
            ):
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("pdf.js did not load the document")
        time.sleep(1)
        r = cmd(
            "WebDriver:Print",
            {
                "background": True,
                "shrinkToFit": True,
                "margin": {"top": 0, "bottom": 0, "left": 0, "right": 0},
            },
        )
        Path(dst).write_bytes(base64.b64decode(r["value"]))
    finally:
        ff.kill()
        ff.wait()
        shutil.rmtree(prof, ignore_errors=True)


# ----------------------------------------------------------------- measure ---


def glyphs(doc) -> list[tuple[list[str], object]]:
    """Per page: the non-space characters and their origins (rotated page space)."""
    import numpy as np
    import pymupdf

    flags = (pymupdf.TEXT_PRESERVE_LIGATURES | pymupdf.TEXT_PRESERVE_WHITESPACE) & ~(
        pymupdf.TEXT_MEDIABOX_CLIP
    )
    pages = []
    for page in doc:
        chars, xy = [], []
        d = page.get_text("rawdict", flags=flags, clip=pymupdf.INFINITE_RECT())
        for b in d["blocks"]:
            if b.get("type") != 0:
                continue
            for line in b["lines"]:
                for span in line["spans"]:
                    for ch in span["chars"]:
                        if ch["c"].isspace():
                            continue
                        chars.append(ch["c"])
                        xy.append(ch["origin"])
        pages.append((chars, np.asarray(xy, dtype=float).reshape(-1, 2)))
    return pages


def nearest(oc, oxy, lc, lxy, tol=TOL, anychar=False) -> list[tuple[int, int]]:
    """Greedy one-to-one matching: each original glyph to the nearest unused
    leak glyph with the same character (any character if anychar) within tol."""
    from collections import defaultdict

    grid = defaultdict(list)
    for j in range(len(lc)):
        x, y = lxy[j]
        grid[("" if anychar else lc[j], int(x // 1), int(y // 1))].append(j)
    used, pairs = set(), []
    for i in range(len(oc)):
        x, y = oxy[i]
        c = "" if anychar else oc[i]
        cx, cy = int(x // 1), int(y // 1)
        best, bd = None, tol * tol
        for gx in (cx - 1, cx, cx + 1):
            for gy in (cy - 1, cy, cy + 1):
                for j in grid.get((c, gx, gy), ()):
                    if j in used:
                        continue
                    dx, dy = lxy[j][0] - x, lxy[j][1] - y
                    d2 = dx * dx + dy * dy
                    if d2 <= bd:
                        best, bd = j, d2
        if best is not None:
            used.add(best)
            pairs.append((i, best))
    return pairs


def fit_affine(src, dst):
    """Least-squares affine map src -> dst (n x 2 each): (A 2x2, t 2)."""
    import numpy as np

    X = np.hstack([src, np.ones((len(src), 1))])
    sol, *_ = np.linalg.lstsq(X, dst, rcond=None)
    return sol[:2].T, sol[2]


def align_page(oc, oxy, lc, lxy, anychar=False) -> tuple[dict, dict]:
    """Match a page's glyphs (original -> other): {i: (dx, dy)} and notes.

    Identity first; if under half of the glyphs match, the page transform is
    estimated from a character sequence alignment (difflib) and a robust
    affine fit, and the other file's positions are mapped back before the
    nearest-position matching. Otherwise, on a page with at least 20 matched
    glyphs not all on one line, an affine map fitted to the matches is
    removed too. This is done the same way for every file (clean copies,
    control and leaks), so every correlation is measured on what is left
    after a per-page 6-parameter map, which absorbs a small part of the
    watermark (about 6 / the page's independent values) alike for all."""
    import difflib

    import numpy as np

    notes = {"transform": None}
    n = min(len(oc), len(lc))
    if n == 0:
        return {}, notes
    pairs = nearest(oc, oxy, lc, lxy, anychar=anychar)
    mapped = lxy
    if len(pairs) < 0.5 * n:
        if max(len(oc), len(lc)) > 30000:
            sm = difflib.SequenceMatcher(None, oc, lc, autojunk=True)
        else:
            sm = difflib.SequenceMatcher(None, oc, lc, autojunk=False)
        seq = [
            (a + k, b + k)
            for a, b, size in sm.get_matching_blocks()
            for k in range(size)
        ]
        if len(seq) >= 6:
            src = lxy[[b for _, b in seq]]
            dst = oxy[[a for a, _ in seq]]
            keep = np.ones(len(seq), bool)
            for cut in (20.0, 5.0, 2.0, 1.0):
                if keep.sum() < 6:
                    break
                A, t = fit_affine(src[keep], dst[keep])
                res = np.linalg.norm(src @ A.T + t - dst, axis=1)
                keep = res < cut
            if keep.sum() >= 6:
                A, t = fit_affine(src[keep], dst[keep])
                notes["transform"] = "sequence"
                notes["A"] = A.round(6).tolist()
                notes["t"] = t.round(4).tolist()
                mapped = lxy @ A.T + t
                pairs = nearest(oc, oxy, lc, mapped)
    elif len(pairs) >= 20:
        A, t = fit_affine(lxy[[j for _, j in pairs]], oxy[[i for i, _ in pairs]])
        if np.linalg.matrix_rank(np.hstack([oxy, np.ones((len(oxy), 1))])) == 3:
            notes["transform"] = "refit"
            notes["A"] = A.round(6).tolist()
            notes["t"] = t.round(4).tolist()
            mapped = lxy @ A.T + t
            pairs = nearest(oc, oxy, lc, mapped, anychar=anychar)
    disp = {
        i: (float(mapped[j][0] - oxy[i][0]), float(mapped[j][1] - oxy[i][1]))
        for i, j in pairs
    }
    return disp, notes


def align(orig, other, anychar=False):
    """The other file's displacement from the original per original glyph, as
    one dense float32 array (glyphs x 2, NaN where unmatched; pages in order,
    over the pages both have), and per-page notes. Dense arrays keep a
    500,000-glyph document at a few MB per file (a dict per glyph took
    hundreds)."""
    import numpy as np

    total = sum(len(c) for c, _ in orig)
    disp = np.full((total, 2), np.nan, dtype=np.float32)
    notes, base = [], 0
    for p in range(len(orig)):
        oc, oxy = orig[p]
        if p < len(other):
            lc, lxy = other[p]
            d, n = align_page(oc, oxy, lc, lxy, anychar)
            for i, v in d.items():
                disp[base + i] = v
            if n["transform"]:
                notes.append({"page": p, **n})
        base += len(oc)
    return disp, notes


def correlate(leak, copy) -> dict:
    """Pearson correlation of the leak's and a copy's displacements over the
    glyphs both matched (x and y centred separately, then concatenated), the
    regression slope of leak on copy, and the residual RMS."""
    import numpy as np

    both = ~np.isnan(leak[:, 0]) & ~np.isnan(copy[:, 0])
    n = int(both.sum())
    if n < 3:
        return {"n": n, "r": None}
    a = leak[both].astype(np.float64)
    b = copy[both].astype(np.float64)
    a = (a - a.mean(axis=0)).ravel()
    b = (b - b.mean(axis=0)).ravel()
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return {"n": n, "r": None}
    return {
        "n": n,
        "r": round(float(a @ b / (na * nb)), 4),
        "slope": round(float(a @ b / (nb * nb)), 4),
        "resid_rms": round(
            float(np.sqrt(np.mean((a - b) ** 2) * 2)), 5
        ),  # per glyph (x,y)
        "leak_rms": round(float(na / np.sqrt(n)), 5),
    }


def matched(disp) -> int:
    import numpy as np

    return int((~np.isnan(disp[:, 0])).sum())


def page_info(doc) -> list[dict]:
    """Per page: rotated size (CropBox), MediaBox size after rotation, drawings,
    page-covering images, Type 3 fonts."""
    out = []
    for page in doc:
        r, mb, rot = page.rect, page.mediabox, page.rotation % 180
        mw, mh = (mb.height, mb.width) if rot == 90 else (mb.width, mb.height)
        area = max(r.width * r.height, 1e-9)
        cover = 0
        try:
            for im in page.get_image_info():
                x0, y0, x1, y1 = im["bbox"]
                if abs((x1 - x0) * (y1 - y0)) >= 0.5 * area:
                    cover += 1
        except Exception:  # noqa: BLE001
            cover = None
        try:
            drawings = len(page.get_cdrawings())
        except Exception:  # noqa: BLE001
            drawings = None
        try:
            type3 = sum(1 for f in page.get_fonts() if f[2] == "Type3")
        except Exception:  # noqa: BLE001
            type3 = None
        out.append(
            {
                "w": round(r.width, 3),
                "h": round(r.height, 3),
                "mw": round(mw, 3),
                "mh": round(mh, 3),
                "rot": page.rotation,
                "drawings": drawings,
                "cover_images": cover,
                "type3_fonts": type3,
            }
        )
    return out


def metadata(data: bytes) -> dict:
    import pikepdf

    m = {}
    try:
        with pikepdf.open(__import__("io").BytesIO(data)) as pdf:
            info = pdf.docinfo
            for key in ("Title", "Producer", "Creator"):
                v = info.get(f"/{key}")
                m[key] = str(v).strip() if v is not None else None
            try:
                with pdf.open_metadata() as x:
                    m["DocumentID"] = x.get("xmpMM:DocumentID")
                    m["xmp_Producer"] = x.get("pdf:Producer")
                    m["xmp_CreatorTool"] = x.get("xmp:CreatorTool")
                    m["xmp_Title"] = x.get("dc:title")
            except Exception:  # noqa: BLE001
                m["DocumentID"] = None
    except Exception as e:  # noqa: BLE001
        m["error"] = f"{type(e).__name__}: {str(e)[:200]}"
    return m


def fp(data: bytes) -> tuple[str | None, str | None]:
    from ldw import signal

    try:
        return signal.fingerprint(data), None
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {str(e)[:200]}"


def trace(leak: Path, doc_id: str | None) -> dict:
    args = ["trace", OUT / "store", leak] + (["--doc-id", doc_id] if doc_id else [])
    t0 = time.time()
    env = {**os.environ, "OMP_NUM_THREADS": "1"}
    r = subprocess.run(
        [
            "/usr/bin/time",
            "-f",
            "X17MAXRSS %M",
            sys.executable,
            "-m",
            "ldw",
            *map(str, args),
        ],
        capture_output=True,
        text=True,
        errors="replace",
        env=env,
        timeout=1800,
    )
    rss = re.search(r"X17MAXRSS (\d+)", r.stderr)
    stderr = "\n".join(  # without /usr/bin/time's own lines
        ln
        for ln in r.stderr.splitlines()
        if not ln.startswith(
            ("X17MAXRSS ", "Command exited with", "Command terminated by")
        )
    )
    killed = re.search(r"Command terminated by signal (\d+)", r.stderr)
    if killed:  # e.g. 6: std::bad_alloc under the X17_MEM_GB limit
        stderr += f"\n(killed by signal {killed.group(1)})"
    found = re.search(r"^Document ([0-9a-f]+), (\d+) layout values", r.stdout, re.M)
    return {
        "exit": r.returncode,
        "found": found.group(1) if found else None,
        "accused": re.findall(r"^\s+(\S+)\s.*ACCUSED$", r.stdout, re.M),
        "no_accusation": "No user accused" in r.stdout,
        "error": (stderr.strip().splitlines() or [None])[-1],
        "stderr_tail": stderr.strip()[-300:] or None,
        "seconds": round(time.time() - t0, 2),
        "max_rss_mb": round(int(rss.group(1)) / 1024) if rss else None,
    }


def same_sizes(a: list[dict], b: list[dict], key=("w", "h")) -> bool:
    return len(a) == len(b) and all(
        abs(x[key[0]] - y[key[0]]) <= 0.01 and abs(x[key[1]] - y[key[1]]) <= 0.01
        for x, y in zip(a, b)
    )


def measure_one(slug: str) -> None:
    """One document, all tools (run in its own limited subprocess)."""
    import resource

    import pymupdf

    # WSL here has 7 GB in all: a process past its limit fails with
    # MemoryError (recorded) instead of taking the whole VM down
    limit = int(float(os.environ.get("X17_MEM_GB", "2.5")) * 2**30)
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    manifest = json.loads((OUT / "manifest.json").read_text())
    status = load_status()
    d = manifest["docs"][slug]
    ddir = OUT / d["dir"]
    odata = (ddir / "original.pdf").read_bytes()
    with pymupdf.open(stream=odata, filetype="pdf") as doc:
        og, opi = glyphs(doc), page_info(doc)
    ofp, _ = fp(odata)
    ometa = metadata(odata)
    copies = {}
    for u in USERS:
        with pymupdf.open(ddir / f"copy-{u}.pdf") as doc:
            copies[u], _ = align(og, glyphs(doc))
        pymupdf.TOOLS.store_shrink(100)
    n_orig = sum(len(c) for c, _ in og)
    original = {
        "slug": slug,
        "source": d["source"],
        "pages": len(og),
        "glyphs": n_orig,
        "page_sizes": [(p["w"], p["h"]) for p in opi],
        "title": h(ometa.get("Title")),
        "xmp_title": h(ometa.get("xmp_Title")),
        "document_id": h(ometa.get("DocumentID")),
        "fingerprint": ofp,
        "copy_matched": {u: matched(copies[u]) for u in USERS},
        "drawings": sum(p["drawings"] or 0 for p in opi),
        "cover_images": sum(p["cover_images"] or 0 for p in opi),
        "type3_fonts": sum(p["type3_fonts"] or 0 for p in opi),
        "meta_error": ometa.get("error"),
    }
    print(json.dumps({"kind": "original", **original}), flush=True)
    for tool in [CONTROL, *TOOLS]:
        if tool == CONTROL:
            leak = ddir / f"copy-{d['leaker']}.pdf"
            st = {"exit": 0, "size": leak.stat().st_size}
        else:
            leak = ddir / "leaks" / f"{tool}.pdf"
            st = status.get(f"{slug}/{tool}")
            if st is None:
                continue
        rec = {
            "kind": "leak",
            "slug": slug,
            "source": d["source"],
            "tool": tool,
            "leaker": d["leaker"],
            "tool_exit": st["exit"],
            "size": st.get("size"),
            "input_size": (ddir / f"copy-{d['leaker']}.pdf").stat().st_size,
        }
        if not leak.exists() or not st.get("size"):
            rec["usable"] = False
            print(json.dumps(rec), flush=True)
            continue
        data = leak.read_bytes()
        try:
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                lg, lpi = glyphs(doc), page_info(doc)
            pymupdf.TOOLS.store_shrink(100)
        except Exception as e:  # noqa: BLE001
            rec.update(usable=False, open_error=f"{type(e).__name__}: {str(e)[:200]}")
            print(json.dumps(rec), flush=True)
            continue
        rec["usable"] = True
        rec["trace"] = trace(leak, None)
        rec["trace_doc_id"] = trace(leak, d["doc_id"])
        disp, notes = align(og, lg)
        anychar = 0
        for p in range(min(len(og), len(lg))):
            anychar += len(
                nearest(og[p][0], og[p][1], lg[p][0], lg[p][1], anychar=True)
            )
        rec.update(
            glyphs=sum(len(c) for c, _ in lg),
            glyphs_orig=n_orig,
            matched=matched(disp),
            matched_anychar_identity=anychar,
            transformed_pages=len(notes),
            transforms=notes[:3],
            drawings=sum(p["drawings"] or 0 for p in lpi),
            drawings_orig=original["drawings"],
            cover_images=sum(p["cover_images"] or 0 for p in lpi),
            cover_images_orig=original["cover_images"],
            type3_fonts=sum(p["type3_fonts"] or 0 for p in lpi),
            type3_fonts_orig=original["type3_fonts"],
            corr={u: correlate(disp, copies[u]) for u in USERS},
        )
        lfp, lfp_err = fp(data)
        lmeta = metadata(data)
        rec["checks"] = {
            "fingerprint": lfp is not None and lfp == ofp,
            "fingerprint_error": lfp_err,
            "page_count": len(lg) == len(og),
            "page_sizes": same_sizes(opi, lpi),
            "mediabox_sizes": same_sizes(opi, lpi, ("mw", "mh")),
            "title": ometa.get("Title") or None,
            "document_id": ometa.get("DocumentID") or None,
        }
        c = rec["checks"]
        c["title"] = (
            None if not c["title"] else (lmeta.get("Title") or None) == c["title"]
        )
        c["xmp_title"] = (
            None
            if not ometa.get("xmp_Title")
            else lmeta.get("xmp_Title") == ometa.get("xmp_Title")
        )
        c["document_id"] = (
            None
            if not c["document_id"]
            else lmeta.get("DocumentID") == ometa.get("DocumentID")
        )
        c["producer_changed"] = lmeta.get("Producer") != ometa.get("Producer")
        c["creator_changed"] = lmeta.get("Creator") != ometa.get("Creator")
        c["leak_producer"] = lmeta.get("Producer") if tool != CONTROL else None
        c["leak_has_title"] = bool(lmeta.get("Title"))
        c["leak_has_document_id"] = bool(lmeta.get("DocumentID"))
        del lg, disp, data
        print(json.dumps(rec), flush=True)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # KiB, this process only
    print(
        json.dumps({"kind": "peak", "slug": slug, "max_rss_mb": round(peak / 1024)}),
        flush=True,
    )


def measure_anychar(args) -> None:
    """Supplement: leaks whose characters no longer match the original's
    (a re-distiller that re-encodes fonts, so the extracted Unicode changes:
    mutool convert) but whose glyph positions do. For each (doc, tool) with
    under half of the glyphs matched by character and at least half matched
    by position alone, the leak is matched to the original by position only
    (nearest glyph of any character within 0.5 pt, the same page map) and
    correlated with each user's copy (matched by character as before).
    Writes anychar.jsonl. One document at a time, in-process, under the
    X17_MEM_GB limit."""
    import resource

    import pymupdf

    limit = int(float(os.environ.get("X17_MEM_GB", "2.5")) * 2**30)
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    leaks, _, _ = load_records()
    out = OUT / "anychar.jsonl"
    done = set()
    if out.exists():
        done = {
            (json.loads(ln)["slug"], json.loads(ln)["tool"])
            for ln in out.read_text().splitlines()
        }
    todo = sorted(
        (s, t)
        for (s, t), r in leaks.items()
        if r.get("usable")
        and r.get("glyphs_orig")
        and (s, t) not in done
        and r["matched"] < 0.5 * min(r["glyphs"], r["glyphs_orig"])
        and r["matched_anychar_identity"] >= 0.5 * r["glyphs_orig"]
    )
    manifest = json.loads((OUT / "manifest.json").read_text())
    by_doc: dict[str, list[str]] = {}
    for s_, t in todo:
        by_doc.setdefault(s_, []).append(t)
    with out.open("a") as f:
        for k, (slug, tools) in enumerate(by_doc.items()):
            t0 = time.time()
            ddir = OUT / manifest["docs"][slug]["dir"]
            try:
                with pymupdf.open(ddir / "original.pdf") as doc:
                    og = glyphs(doc)
                copies = {}
                for u in USERS:
                    with pymupdf.open(ddir / f"copy-{u}.pdf") as doc:
                        copies[u], _ = align(og, glyphs(doc))
                    pymupdf.TOOLS.store_shrink(100)
                for tool in tools:
                    with pymupdf.open(ddir / "leaks" / f"{tool}.pdf") as doc:
                        lg = glyphs(doc)
                    pymupdf.TOOLS.store_shrink(100)
                    disp, notes = align(og, lg, anychar=True)
                    f.write(
                        json.dumps(
                            {
                                "slug": slug,
                                "tool": tool,
                                "matched": matched(disp),
                                "transformed_pages": len(notes),
                                "corr": {u: correlate(disp, copies[u]) for u in USERS},
                            }
                        )
                        + "\n"
                    )
                    del lg, disp
            except MemoryError as e:
                for tool in tools:
                    f.write(
                        json.dumps(
                            {"slug": slug, "tool": tool, "error": f"MemoryError {e}"}
                        )
                        + "\n"
                    )
            f.flush()
            log(f"[{k + 1}/{len(by_doc)}] {slug} {tools} ({time.time() - t0:.1f} s)")


def measure(args) -> None:
    from concurrent.futures import ThreadPoolExecutor

    manifest = json.loads((OUT / "manifest.json").read_text())
    path = OUT / "measure.jsonl"
    done = set()
    if path.exists():
        for line in path.read_text().splitlines():
            r = json.loads(line)
            if r.get("kind") == "done":
                done.add(r["slug"])
    slugs = [
        s for s, d in manifest["docs"].items() if d["status"] == "ok" and s not in done
    ]
    if args.only:
        slugs = [s for s in slugs if s in args.only]
    status = load_status()  # only documents every tool has been run on
    slugs = [s for s in slugs if all(f"{s}/{t}" in status for t in TOOLS)]

    def run(slug):
        t0 = time.time()
        try:
            r = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    str(Path(__file__).resolve()),
                    "measure-one",
                    slug,
                ],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=3600,
                env={**os.environ, "OMP_NUM_THREADS": "1"},
            )
            lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
            err = None if r.returncode == 0 else r.stderr.strip()[-600:]
        except subprocess.TimeoutExpired:
            lines, err = [], "timeout"
        return slug, lines, err, round(time.time() - t0, 1)

    with ThreadPoolExecutor(args.jobs) as pool, path.open("a") as f:
        for k, (slug, lines, err, secs) in enumerate(pool.map(run, slugs)):
            for ln in lines:
                f.write(ln + "\n")
            f.write(
                json.dumps(
                    {"kind": "done", "slug": slug, "error": err, "seconds": secs}
                )
                + "\n"
            )
            f.flush()
            log(
                f"[{k + 1}/{len(slugs)}] {slug} ({secs} s){' ERROR ' + err[-200:] if err else ''}"
            )


# --------------------------------------------------------------- summarize ---


def load_records():
    """The latest record per (slug, tool) and per original."""
    leaks, originals, done = {}, {}, {}
    for line in (OUT / "measure.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r["kind"] == "leak":
            leaks[(r["slug"], r["tool"])] = r
        elif r["kind"] == "original":
            originals[r["slug"]] = r
        elif r["kind"] == "done":
            done[r["slug"]] = r
    return leaks, originals, done


def with_anychar(leaks: dict) -> dict:
    """The leak records with measure-anychar's position-only matching in place
    of the character matching where it was run (characters re-encoded)."""
    path = OUT / "anychar.jsonl"
    if not path.exists():
        return leaks
    out = dict(leaks)
    for line in path.read_text().splitlines():
        a = json.loads(line)
        key = (a["slug"], a["tool"])
        if "error" in a or key not in out:
            continue
        out[key] = {
            **out[key],
            "corr": a["corr"],
            "matched_char": out[key]["matched"],
            "matched": a["matched"],
            "position_only": True,
        }
    return out


def summarize(args) -> None:
    import statistics as st

    leaks, originals, done = load_records()
    leaks = with_anychar(leaks)
    manifest = json.loads((OUT / "manifest.json").read_text())

    def pct(k, n):
        return None if n == 0 else round(100 * k / n, 1)

    def med(xs):
        xs = [x for x in xs if x is not None]
        return None if not xs else round(st.median(xs), 3)

    def q(xs, p):
        xs = sorted(x for x in xs if x is not None)
        return None if not xs else round(xs[min(len(xs) - 1, int(p * len(xs)))], 3)

    tools = [CONTROL, *TOOLS]
    # "traceable": the documents whose unmodified copy `ldw trace` traces (the
    # ones with too few values to trace at all would only add noise)
    traceable = {
        s
        for (s, t), r in leaks.items()
        if t == CONTROL and r.get("usable") and r["trace"]["accused"] == [r["leaker"]]
    }

    def member(r, source):
        if source == "all":
            return True
        if source == "traceable":
            return r["slug"] in traceable
        return r["source"] == source

    table = {}
    for source in ("all", "corpus", "wild", "traceable"):
        rows = {}
        for tool in tools:
            rs = [r for (s, t), r in leaks.items() if t == tool and member(r, source)]
            ok = [r for r in rs if r.get("usable")]
            n = len(ok)
            textual = [r for r in ok if r["glyphs_orig"] > 0]
            kept = [r["glyphs"] / r["glyphs_orig"] for r in textual]
            lost = [r for r in textual if r["glyphs"] < 0.1 * r["glyphs_orig"]]
            outlined = [
                r
                for r in lost
                if r["drawings"] > r["drawings_orig"]
                and r["cover_images"] <= r["cover_images_orig"]
            ]
            raster = [r for r in lost if r["cover_images"] > r["cover_images_orig"]]
            lr, ir, gap, mt = [], [], [], []
            detect = 0
            wm = [r for r in textual if r["corr"][r["leaker"]].get("r") is not None]
            for r in wm:
                a = r["corr"][r["leaker"]]["r"]
                inn = [
                    r["corr"][u]["r"]
                    for u in USERS
                    if u != r["leaker"] and r["corr"][u].get("r") is not None
                ]
                lr.append(a)
                if inn:
                    ir.append(max(inn))
                    gap.append(a - max(inn))
                    detect += a > max(inn) and a >= 0.5
                mt.append(r["matched"] / r["glyphs_orig"])
            checks = {}
            for c in (
                "fingerprint",
                "page_count",
                "page_sizes",
                "mediabox_sizes",
                "title",
                "xmp_title",
                "document_id",
                "producer_changed",
                "creator_changed",
            ):
                vals = [r["checks"][c] for r in ok if r["checks"].get(c) is not None]
                checks[c] = {
                    "n": len(vals),
                    "true": sum(vals),
                    "pct": pct(sum(vals), len(vals)),
                }
            rows[tool] = {
                "docs": len(rs),
                "tool_failed": sum(1 for r in rs if not r.get("usable")),
                "tool_nonzero_exit": sum(
                    1 for r in rs if r.get("tool_exit") not in (0,)
                ),
                "traced": sum(1 for r in ok if r["trace"]["accused"] == [r["leaker"]]),
                "traced_doc_id": sum(
                    1 for r in ok if r["trace_doc_id"]["accused"] == [r["leaker"]]
                ),
                "false_accusations": sum(
                    1
                    for r in ok
                    for u in r["trace"]["accused"] + r["trace_doc_id"]["accused"]
                    if u != r["leaker"]
                ),
                "outcomes": _count(outcome(r) for r in ok),
                "outcomes_doc_id": _count(outcome(r, "trace_doc_id") for r in ok),
                "trace_errors": _count(
                    r["trace"]["error"] for r in ok if not r["trace"]["accused"]
                ),
                "trace_doc_id_errors": _count(
                    r["trace_doc_id"]["error"]
                    for r in ok
                    if not r["trace_doc_id"]["accused"]
                ),
                "usable": n,
                "with_text": len(textual),
                "text_kept_median": med(kept),
                "text_kept_p10": q(kept, 0.1),
                "text_kept_ge_95pct": pct(sum(k >= 0.95 for k in kept), len(kept)),
                "text_lost": len(lost),
                "outlined": len(outlined),
                "rasterized": len(raster),
                "corr_docs": len(wm),
                "matched_share_median": med(mt),
                "leaker_r_median": med(lr),
                "leaker_r_p10": q(lr, 0.1),
                "best_innocent_r_median": med(ir),
                "best_innocent_r_p90": q(ir, 0.9),
                "best_innocent_r_max": max(ir) if ir else None,
                "gap_median": med(gap),
                "leaker_top_and_r_ge_0.5": detect,
                "position_only": sum(1 for r in ok if r.get("position_only")),
                "size_ratio_median": med([r["size"] / r["input_size"] for r in ok]),
                "trace_max_rss_mb": max(
                    (
                        x["max_rss_mb"] or 0
                        for r in ok
                        for x in (r["trace"], r["trace_doc_id"])
                        if x.get("max_rss_mb") is not None
                    ),
                    default=None,
                ),
                "trace_killed": sum(
                    1
                    for r in ok
                    for x in (r["trace"], r["trace_doc_id"])
                    if "killed by signal" in (x.get("error") or "")
                ),
                "checks": checks,
                "producers": _count(
                    r["checks"]["leak_producer"]
                    for r in ok
                    if r["checks"].get("producer_changed")
                ),
            }
        table[source] = rows
    disc = discriminating(originals)
    summary = {
        "tables": table,
        "discriminating": disc,
        "prepare": _count(d["status"] for d in manifest["docs"].values()),
        "prepare_errors": {
            s: d.get("error")
            for s, d in manifest["docs"].items()
            if d["status"] != "ok"
        },
        "measure_errors": {s: r["error"] for s, r in done.items() if r.get("error")},
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1))
    (OUT / "summary.md").write_text(markdown(summary))
    print(
        json.dumps({k: v for k, v in summary.items() if k != "tables"}, indent=1)[:4000]
    )


def markdown(summary: dict) -> str:
    """The per-tool tables and the discriminating power, as Markdown."""

    def f(x):
        return "–" if x is None else str(x)

    out = []
    for source, rows in summary["tables"].items():
        out.append(f"### {source}\n")
        out.append(
            "| tool | docs | tool failed | traced | traced --doc-id | text kept (median, p10) "
            "| text ≥95% | text lost / outlined / raster | corr docs | matched share "
            "| leaker r (median, p10) | best innocent r (median, p90, max) "
            "| leaker top & r≥0.5 |"
        )
        out.append("|" + "---|" * 13)
        for tool, r in rows.items():
            out.append(
                f"| {tool} | {r['docs']} | {r['tool_failed']} | {r['traced']} | {r['traced_doc_id']} "
                f"| {f(r['text_kept_median'])}, {f(r['text_kept_p10'])} | {f(r['text_kept_ge_95pct'])}% "
                f"| {r['text_lost']} / {r['outlined']} / {r['rasterized']} | {r['corr_docs']} "
                f"| {f(r['matched_share_median'])} | {f(r['leaker_r_median'])}, {f(r['leaker_r_p10'])} "
                f"| {f(r['best_innocent_r_median'])}, {f(r['best_innocent_r_p90'])}, "
                f"{f(r['best_innocent_r_max'])} | {r['leaker_top_and_r_ge_0.5']} |"
            )
        out.append("")
        out.append(
            "| tool | fingerprint | page count | page sizes | MediaBox sizes | Title | XMP title "
            "| DocumentID | Producer changed | Creator changed |"
        )
        out.append("|" + "---|" * 10)
        for tool, r in rows.items():
            c = r["checks"]
            out.append(
                f"| {tool} | "
                + " | ".join(
                    f"{c[k]['true']}/{c[k]['n']}"
                    for k in (
                        "fingerprint",
                        "page_count",
                        "page_sizes",
                        "mediabox_sizes",
                        "title",
                        "xmp_title",
                        "document_id",
                        "producer_changed",
                        "creator_changed",
                    )
                )
                + " |"
            )
        out.append("")
    out.append(
        "### Trace outcomes (all documents; default identification | --doc-id)\n"
    )
    out.append("| tool | default | --doc-id | trace peak RSS max (MB) |")
    out.append("|---|---|---|---|")
    for tool, r in summary["tables"]["all"].items():
        out.append(
            f"| {tool} | {r['outcomes']} | {r['outcomes_doc_id']} | {r['trace_max_rss_mb']} |"
        )
    out.append("")
    out.append("### Discriminating power over the originals\n")
    out.append(
        "| set | key | n | missing | unique | others sharing (median, max) | largest groups |"
    )
    out.append("|---|---|---|---|---|---|---|")
    for source, d in summary["discriminating"].items():
        for key, v in d.items():
            if key in ("n", "combined"):
                continue
            out.append(
                f"| {source} | {key} | {d['n']} | {v['missing']} | {v['unique']} "
                f"| {f(v['shared_median'])}, {f(v['shared_max'])} | {v['largest_groups']} |"
            )
        out.append(
            f"| {source} | pages+sizes+title+DocumentID | {d['n']} | – "
            f"| {d['combined']['unique']} | – | {d['combined']['largest_groups']} |"
        )
    return "\n".join(out) + "\n"


def outcome(r: dict, key: str = "trace") -> str:
    """A trace's outcome: leaker, other accused, no accusation, not found
    (the structure does not match), memory (MemoryError, std::bad_alloc or
    killed under the X17_MEM_GB limit; distinct from not found), other error."""
    t = r[key]
    if t["accused"]:
        return "leaker" if t["accused"] == [r["leaker"]] else "other accused"
    if t["exit"] == 0:
        return "no accusation"
    tail = (t.get("stderr_tail") or "") + (t.get("error") or "")
    if re.search(r"MemoryError|bad_alloc|killed by signal", tail) or (
        t.get("max_rss_mb")
        and t["max_rss_mb"] > 0.95 * 1024 * float(os.environ.get("X17_MEM_GB", "3.5"))
    ):
        return "memory"
    if "structure" in tail:
        return "not found"
    return "other error"


def _count(xs) -> dict:
    from collections import Counter

    return dict(Counter(xs).most_common(8))


def discriminating(originals: dict) -> dict:
    from collections import Counter

    res = {}
    for source in ("all", "corpus", "wild"):
        os_ = [
            o for o in originals.values() if source == "all" or o["source"] == source
        ]
        keys = {
            "page_count": lambda o: o["pages"],
            "pages_and_sizes": lambda o: (
                o["pages"],
                tuple((round(w, 2), round(hh, 2)) for w, hh in o["page_sizes"]),
            ),
            "title": lambda o: o["title"],
            "xmp_title": lambda o: o["xmp_title"],
            "document_id": lambda o: o["document_id"],
            "fingerprint": lambda o: o["fingerprint"],
        }
        out = {"n": len(os_)}
        for name, f in keys.items():
            vals = [f(o) for o in os_]
            present = [v for v in vals if v is not None]
            c = Counter(present)
            shared = [c[v] - 1 for v in present]
            out[name] = {
                "missing": len(vals) - len(present),
                "unique": sum(1 for s in shared if s == 0),
                "shared_median": sorted(shared)[len(shared) // 2] if shared else None,
                "shared_max": max(shared) if shared else None,
                "largest_groups": sorted(c.values(), reverse=True)[:5],
            }
        # Combined: pages+sizes, then title, then document id (None = no value)
        combo = Counter(
            (keys["pages_and_sizes"](o), o["title"], o["document_id"]) for o in os_
        )
        out["combined"] = {
            "unique": sum(
                1
                for o in os_
                if combo[(keys["pages_and_sizes"](o), o["title"], o["document_id"])]
                == 1
            ),
            "largest_groups": sorted(combo.values(), reverse=True)[:5],
        }
        res[source] = out
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "stage",
        choices=[
            "prepare",
            "redistill",
            "container",
            "measure",
            "measure-one",
            "measure-anychar",
            "ffprint",
            "summarize",
            "all",
        ],
    )
    ap.add_argument("slug", nargs="*")
    ap.add_argument("--tools", nargs="*", choices=list(TOOLS))
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--jobs", type=int, default=1)  # 7 GB VM: one at a time
    ap.add_argument(
        "--start", type=int, default=0, help="shards skip the first documents"
    )
    ap.add_argument("--shard", help="k/n: run the k-th of n parallel tool shards")
    args = ap.parse_args()
    if args.stage == "measure-one":
        measure_one(args.slug[0])
    elif args.stage == "ffprint":
        ffprint(*args.slug)
    elif args.stage == "all":
        for f in (prepare, redistill, measure, summarize):
            f(args)
    else:
        {
            "prepare": prepare,
            "redistill": redistill,
            "container": container,
            "measure": measure,
            "measure-anychar": measure_anychar,
            "summarize": summarize,
        }[args.stage](args)


if __name__ == "__main__":
    main()
