"""X12: detectability. Can one file tell that it is a protected copy?
(TODO.md, "The protection is still detectable from the content streams";
DECISIONS.md G7)

    uv run python evaluation/run.py --only X12          # corpus + wild + analysis
    uv run python evaluation/detectability.py --wild    # the wild part only
                                       [--jobs 2] [--limit N] [--memory-mb 2560]
    uv run python evaluation/detectability.py --analyse # from saved results

Before attacking a copy, a leaker has to notice that it is protected. With a
single file (their copy) and the /Producer it names, what tells it apart from
a normal PDF of that producer? Each file is reduced to features in three
groups (FEATURES, with the direction a copy moves them and the class of the
tell: cosmetic, costly or inherent):

- structure: the file as qpdf/pikepdf re-serializes it (qpdf's binary
  comment, objects renumbered in order, the trailer /ID, direct /Length,
  zlib's default level, Flate only);
- syntax: how the content streams are spelled (pikepdf's tokenization,
  ".5" vs "0.5", "1." and "+1", trailing zeros, hex case, operators per
  line), over the first SYNTAX_PAGES pages;
- values: the Signal values (signal.signal_values; C10): exact zeros,
  whole numbers, grids, decimals, trailing zeros, the last digit's
  uniformity, distinct values and the most common one per operand, repeated
  anchors (running heads and aligned blocks: a proxy for cross-page
  consistency, the public API has no page index), and the spread inside
  alignment clusters.

Data:

- the corpus (nine PDFs and docs/PIC.pdf) through the real pipeline:
  encrypt_document, decrypt_document for each user (production parameters),
  the same decrypted values written with a legacy (format-1) manifest (the
  rule before C7's revision), and a simulated copy (below) to validate the
  simulation against the real copies;
- the wild corpus's standard sample (corpus/wild, DECISIONS.md F13), each file
  in its own limited subprocess (python -I, address-space, CPU and wall-clock
  limits, as corpus/wild/run.py): its features, and those of three simulated
  copies, written exactly as the client writes (signal.split, then
  signal.inject of the Signal plus seeded 0.05 pt Gaussian noise): "matched"
  (today's manifest, C7), "legacy" (a format-1 manifest) and "exempt" (the
  matched rule with every exact zero of the original left unwatermarked, the
  first step of TODO.md's "Watermarking levels by document size"). No keys
  and no engine. Reports keep file identifiers and aggregates only.

Analysis (analyse): each feature's AUC per producer family (originals of
the family against copies of the same files), and combined detectors, a
ridge-regularized logistic regression on family-relative features (each
value's mid-rank among the other originals of its family: what "unusual for
this producer" means; a copy is never compared with its own original),
cross-validated by file, for tiers of features (TIERS): everything, the
values only (the file structure and syntax fixed), the values without the
cosmetic ones, and the inherent ones only. Detection at fixed false-alarm
rates is measured on the wild originals' scores, and the detection power
against document size on prefixes of the Signal (the first m values in walk
order, i.e. the first pages).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import statistics
import subprocess
import sys
import time
import zlib
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "corpus" / "wild"))

from common import RESULTS, SIGMA_W, corpus_pdf, log, pre_c14  # noqa: E402

GAP = 0.15  # pt: values closer than this are one alignment cluster (X11's gap)
GRID_TOL = 1e-6  # pt: "on a grid" means exactly, below every written step
SYNTAX_PAGES = 50  # syntax and compression are measured on the first pages
PREFIXES = (10, 30, 100, 300, 1000, 3000)  # Signal prefixes (detection vs M)
VARIANTS = ("matched", "legacy", "exempt")  # simulated copies of a wild file
QPDF_MARKER = b"%\xbf\xf7\xa2\xfe"  # the binary comment qpdf writes on line 2
FOLDS = 5
RIDGE = 1.0
FPRS = (0.01, 0.1)
# The documents of the real-pipeline part and the wild family each is compared
# with (corpus/manifest.json's producers)
CORPUS_FAMILIES = {
    "latex-article": "tex",
    "xelatex-cjk": "tex",
    "lualatex-a0": "tex",
    "writer-report": "libreoffice",
    "chromium-page": "skia-chrome",
    "reportlab-integer": "reportlab",
    "gs-redistilled": "ghostscript",
    "cairo-slides": "cairo",
    "scan": "ghostscript",
    "PIC": "tex",
}
# Files of the standard sample that exceed the memory or time limits
# (EVALUATION.md, "Wild corpus survey"; build/wild-corpus/standard-retry-6g):
# skipped instead of spending a worker's time limit on each
KNOWN_HEAVY = {
    "1758017.pdf",
    "2095299.pdf",
    "2998716.pdf",
    "3838139.pdf",
    "4308053.pdf",
    "4308141.pdf",
    "4367174.pdf",
    "6303983.pdf",
    "7243352.pdf",
    "7243527.pdf",
    "7371579.pdf",
}

# feature: (group, direction a copy moves it (+1 up, -1 down), class, fix).
# Classes: "cosmetic" = fixable by the broadcaster at no cost to tracing;
# "costly" = fixable only by leaving values unwatermarked (a smaller M);
# "inherent" = the watermark itself (values that are noise at 0.05 pt).
FEATURES = {
    # structure (pikepdf/qpdf re-serialization)
    "qpdf_marker": ("structure", +1, "cosmetic", "keep the original's header"),
    "objects_sorted": ("structure", +1, "cosmetic", "keep object numbers/order"),
    "id_differs": ("structure", +1, "cosmetic", "keep the original's /ID"),
    "id_missing": ("structure", -1, "cosmetic", "keep the original's /ID"),
    "indirect_lengths": ("structure", -1, "cosmetic", "keep /Length objects"),
    "zlib6_share": ("structure", +1, "cosmetic", "recompress like the original"),
    "flate_share": ("structure", +1, "cosmetic", "keep the original's filters"),
    # syntax (content-stream spelling)
    "canonical_pages": ("syntax", +1, "cosmetic", "rewrite numbers in place"),
    "leading_dot": ("syntax", -1, "cosmetic", "keep each number's spelling"),
    "dot_int": ("syntax", -1, "cosmetic", "keep each number's spelling"),
    "plus_sign": ("syntax", -1, "cosmetic", "keep each number's spelling"),
    "real_trailing_zero": ("syntax", -1, "cosmetic", "mimic the formatter"),
    "hex_lower": ("syntax", +1, "cosmetic", "keep the original's strings"),
    "ops_per_line": ("syntax", -1, "cosmetic", "keep the original's whitespace"),
    # values (the Signal)
    "zero_share": ("values", -1, "costly", "leave exact zeros unwatermarked"),
    "integer_share": ("values", -1, "inherent", "none (whole numbers)"),
    "grid_share": ("values", -1, "inherent", "none (a grid erases it, X5)"),
    "decimals_max": ("values", +1, "cosmetic", "match decimals (C7, done)"),
    "full_decimals_share": ("values", +1, "inherent", "none"),
    "trailing_zero_share": ("values", -1, "cosmetic", "mimic the formatter"),
    "digit_tail_tv": ("values", -1, "inherent", "none"),
    "distinct_ratio": ("values", +1, "costly", "leave repeats unwatermarked"),
    "mode_share": ("values", -1, "costly", "leave repeats unwatermarked"),
    "anchor_repeat": ("values", -1, "costly", "leave repeats unwatermarked"),
    "cluster_mad": ("values", +1, "inherent", "none (the watermark's size)"),
}
VALUE_FEATURES = [f for f, spec in FEATURES.items() if spec[0] == "values"]
TIERS = {
    "all": list(FEATURES),
    "structure+syntax": [f for f, s in FEATURES.items() if s[0] != "values"],
    "values": VALUE_FEATURES,
    "values-noncosmetic": [f for f in VALUE_FEATURES if FEATURES[f][2] != "cosmetic"],
    "inherent": [f for f in VALUE_FEATURES if FEATURES[f][2] == "inherent"],
}

# ------------------------------------------------------------- features ---


def _axis(v) -> str:
    if v.operator in ("Td", "TD"):
        return "x" if v.position == 0 else "y"
    return "x" if v.position == 4 else "y"


def _share(flags) -> float | None:
    flags = list(flags)
    return sum(flags) / len(flags) if flags else None


def _has_trailing_zero(w: Decimal) -> bool:
    t = format(w, "f")
    return "." in t and t.endswith("0")


def value_features(values) -> dict:
    """The values group of FEATURES for a list of SignalValues."""
    from ldw import signal

    out = {f: None for f in VALUE_FEATURES}
    out["M"] = len(values)
    if not values:
        return out
    dec = [signal.written_decimals(v.written) for v in values]
    dmax: dict[str, int] = {}  # this file's decimals per class (what one sees)
    for v, d in zip(values, dec):
        c = signal.operator_class(v.operator)
        dmax[c] = max(dmax.get(c, 0), d)
    nonzero = [(v, d) for v, d in zip(values, dec) if v.written != 0]
    out["zero_share"] = 1 - len(nonzero) / len(values)
    out["decimals_max"] = max(dec)
    if nonzero:
        out["integer_share"] = _share(d == 0 for _, d in nonzero)
        out["grid_share"] = _share(
            abs(v.point / 0.1 - round(v.point / 0.1)) * 0.1 < GRID_TOL
            for v, _ in nonzero
        )
        out["trailing_zero_share"] = _share(
            _has_trailing_zero(v.written) for v, _ in nonzero
        )
    tail = [
        (v, dmax[signal.operator_class(v.operator)])
        for v, _ in nonzero
        if dmax[signal.operator_class(v.operator)] >= 1
    ]
    if tail:
        out["full_decimals_share"] = _share(
            signal.written_decimals(v.written) == D for v, D in tail
        )
        digits = Counter(int(abs(v.written).scaleb(D) % 10) for v, D in tail)
        n = len(tail)
        out["digit_tail_tv"] = 0.5 * sum(abs(digits[i] / n - 0.1) for i in range(10))
    # Regularity: per operand (operator, position), nonzero written values
    groups: dict[tuple, list] = defaultdict(list)
    for v, _ in nonzero:
        groups[(v.operator, v.position)].append(v.written)
    if nonzero:
        out["distinct_ratio"] = sum(len(set(g)) for g in groups.values()) / len(nonzero)
        big = [g for g in groups.values() if len(g) >= 10]
        if big:
            out["mode_share"] = sum(Counter(g).most_common(1)[0][1] for g in big) / sum(
                len(g) for g in big
            )
    anchors = [v for v, _ in nonzero if v.prev is None]
    if anchors:
        seen = Counter((v.operator, v.position, v.written) for v in anchors)
        out["anchor_repeat"] = _share(
            seen[(v.operator, v.position, v.written)] > 1 for v in anchors
        )
    # Alignment clusters: per (class, axis), positions closer than GAP; the
    # median absolute deviation inside each cluster of >= 3, median over them
    points: dict[tuple, list[float]] = defaultdict(list)
    for v in values:
        points[(signal.operator_class(v.operator), _axis(v))].append(v.point)
    mads = []
    for ps in points.values():
        ps.sort()
        cluster = [ps[0]]
        for p in ps[1:] + [math.inf]:
            if p - cluster[-1] <= GAP:
                cluster.append(p)
                continue
            if len(cluster) >= 3:
                med = statistics.median(cluster)
                mads.append(statistics.median(abs(x - med) for x in cluster))
            cluster = [p]
    if mads:
        out["cluster_mad"] = statistics.median(mads)
    return out


_STRINGS = re.compile(rb"\((?:\\.|[^\\()])*\)|<[0-9A-Fa-f\s]*>", re.S)
_HEX = re.compile(rb"<([0-9A-Fa-f\s]*)>")
_INLINE = re.compile(rb"\bBI\b.*?\bID\b.*?\bEI\b", re.S)
_NUMBER = re.compile(rb"(?<![\w.#/+\-])[+\-]?(?:\d+\.?\d*|\.\d+)(?![\w.])")


def number_syntax(content: bytes) -> dict:
    """How the numbers of a decoded content stream are spelled (outside
    strings and inline images): shares among the numbers written with a
    point (reals) of ".5", "1.", and trailing zeros; of "+" among all
    numbers; lowercase letters among hex-string letters; operators per line
    (approximated by tokens that are neither numbers, names nor strings)."""
    hexes = b"".join(m.group(1) for m in _HEX.finditer(content))
    body = _STRINGS.sub(b" ", _INLINE.sub(b" BI EI ", content))
    numbers = _NUMBER.findall(body)
    reals = [n.lstrip(b"+-") for n in numbers if b"." in n]
    lower = sum(c in b"abcdef" for c in hexes)
    upper = sum(c in b"ABCDEF" for c in hexes)
    words = re.findall(rb"(?<![/\w])[A-Za-z'\"*]+[0-9]?\*?(?![\w])", body)
    lines = content.count(b"\n") + content.count(b"\r") - content.count(b"\r\n") + 1
    return {
        "numbers": len(numbers),
        "reals": len(reals),
        "leading_dot": sum(r.startswith(b".") for r in reals),
        "dot_int": sum(r.endswith(b".") for r in reals),
        "real_trailing_zero": sum(
            r.endswith(b"0") and not r.endswith(b".") for r in reals
        ),
        "plus_sign": sum(n.startswith(b"+") for n in numbers),
        "hex_lower": lower,
        "hex_letters": lower + upper,
        "operators": len(words),
        "lines": lines,
    }


def _exact(x):
    # As signal.py writes every operand of a rewritten stream (C7): a Decimal
    # as its fixed-point text
    import pikepdf

    return pikepdf.Operator(format(x, "f")) if isinstance(x, Decimal) else x


def _page_contents(page) -> tuple[list, bytes]:
    import pikepdf

    contents = page.obj.get("/Contents")
    if contents is None:
        return [], b""
    streams = list(contents) if isinstance(contents, pikepdf.Array) else [contents]
    streams = [s for s in streams if isinstance(s, pikepdf.Stream)]
    return streams, b"\n".join(s.read_bytes() for s in streams)


def file_features(data: bytes) -> dict:
    """The structure and syntax groups of FEATURES, plus attributes compared
    between an original and its copy (pair_changes)."""
    import pikepdf

    out: dict = {}
    out["qpdf_marker"] = float(QPDF_MARKER in data[:32])
    nums = [int(m) for m in re.findall(rb"(?:^|[\r\n])(\d+) \d+ obj\b", data)]
    out["objects_sorted"] = float(
        bool(nums) and nums[0] == 1 and all(b > a for a, b in zip(nums, nums[1:]))
    )
    out["indirect_lengths"] = float(bool(re.search(rb"/Length \d+ \d+ R", data)))
    attrs = {
        "eof": data.count(b"%%EOF"),
        "linearized": b"/Linearized" in data[:2048],
        "xref_stream": bool(re.search(rb"/Type\s*/XRef", data)),
        "objstm": bool(re.search(rb"/Type\s*/ObjStm", data)),
        "size": len(data),
    }
    with pikepdf.open(__import__("io").BytesIO(data)) as pdf:
        ids = pdf.trailer.get("/ID")
        ids = [bytes(x) for x in ids] if isinstance(ids, pikepdf.Array) else []
        out["id_missing"] = float(len(ids) < 2)
        out["id_differs"] = float(len(ids) >= 2 and ids[0] != ids[1])
        attrs.update(
            {
                "version": str(pdf.pdf_version),
                "id0": ids[0].hex() if ids else None,
                "objects": len(pdf.objects),
                "xmp": "/Metadata" in pdf.Root,
                "info": {
                    str(k): str(v)[:80]
                    for k, v in pdf.docinfo.items()
                    if str(k) in ("/Producer", "/Creator", "/ModDate", "/CreationDate")
                },
            }
        )
        flate = zlib6 = canonical = pages = 0
        totals: Counter = Counter()
        content_streams = 0
        for page in pdf.pages[:SYNTAX_PAGES]:
            streams, decoded = _page_contents(page)
            if not streams:
                continue
            pages += 1
            for s in streams:
                content_streams += 1
                f = s.get("/Filter")
                if f == pikepdf.Name.FlateDecode and "/DecodeParms" not in s:
                    flate += 1
                    raw = s.read_raw_bytes()
                    zlib6 += zlib.compress(s.read_bytes(), 6) == raw
            totals.update(number_syntax(decoded))
            if len(streams) == 1:
                instructions = [
                    item
                    if isinstance(item, pikepdf.ContentStreamInlineImage)
                    else ([_exact(x) for x in item.operands], item.operator)
                    for item in pikepdf.parse_content_stream(page)
                ]
                canonical += pikepdf.unparse_content_stream(instructions) == decoded
        out["flate_share"] = flate / content_streams if content_streams else None
        out["zlib6_share"] = zlib6 / flate if flate else None
        out["canonical_pages"] = canonical / pages if pages else None
    reals = totals["reals"]
    for key in ("leading_dot", "dot_int", "real_trailing_zero"):
        out[key] = totals[key] / reals if reals else None
    out["plus_sign"] = (
        totals["plus_sign"] / totals["numbers"] if totals["numbers"] else None
    )
    out["hex_lower"] = (
        totals["hex_lower"] / totals["hex_letters"] if totals["hex_letters"] else None
    )
    out["ops_per_line"] = (
        totals["operators"] / totals["lines"] if totals["operators"] else None
    )
    out["attrs"] = attrs
    return out


def features(data: bytes, prefixes=PREFIXES) -> dict:
    """Every feature of a PDF, and the value features of each Signal prefix
    of m values (m < M) for the detection-vs-size curve."""
    from ldw import signal

    values = signal.signal_values(data)
    out = {**file_features(data), **value_features(values)}
    out["prefix"] = {
        str(m): value_features(values[:m]) for m in prefixes if m < len(values)
    }
    return out


def pair_changes(original: dict, copy: dict) -> dict:
    """What re-serialization changed between an original and its copy."""
    a, b = original["attrs"], copy["attrs"]
    return {
        "version": a["version"] != b["version"],
        "eof": a["eof"] != b["eof"],
        "linearized": a["linearized"] != b["linearized"],
        "xref_stream": a["xref_stream"] != b["xref_stream"],
        "objstm": a["objstm"] != b["objstm"],
        "xmp": a["xmp"] != b["xmp"],
        "info": a["info"] != b["info"],
        "id0": a["id0"] != b["id0"],
        "objects": a["objects"] != b["objects"],
        "size_ratio": b["size"] / a["size"],
        **{
            f: original[f] != copy[f]
            for f in (
                "qpdf_marker",
                "objects_sorted",
                "id_differs",
                "id_missing",
                "indirect_lengths",
            )
        },
    }


def simulated_copies(data: bytes, seed: int) -> dict[str, bytes]:
    """Copies of a PDF written exactly as the client writes (split, then
    inject), with seeded Gaussian noise of SIGMA_W per Signal value standing
    in for the watermark: "matched" (today's manifest, C7), "legacy" (a
    format-1 manifest: the C7 step, no feedback) and "exempt" (matched, with
    every operand the original writes as an exact zero left at zero: an
    unchained one gets its original value, a chained one its predecessor's
    position, so its operand, the difference, is written as 0)."""
    from ldw import signal

    syntax, manifest, values = signal.split(data, baseline_zeros=False)  # as X12 ran
    rng = random.Random(seed)
    noisy = [v + rng.gauss(0, SIGMA_W) for v in values]
    legacy = {
        "format": signal.LEGACY_MANIFEST_FORMAT,
        "count": manifest["count"],
        "offsets": manifest["offsets"],
    }
    exempt = list(noisy)
    for i, v in enumerate(signal.signal_values(data)):
        if v.written == 0:
            exempt[i] = exempt[v.prev] if v.prev is not None else values[i]
    return {
        "matched": signal.inject(syntax, manifest, noisy),
        "legacy": signal.inject(syntax, legacy, noisy),
        "exempt": signal.inject(syntax, manifest, exempt),
    }


# --------------------------------------------------------- wild (worker) ---


def worker(path: str, memory_mb: int, cpu_s: int, copies: bool) -> None:
    """One wild file, under limits; prints one JSON line."""
    import hashlib
    import resource

    import pikepdf  # noqa: F401  (loaded before the limit)

    from ldw import signal  # noqa: F401

    resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 5))
    limit = memory_mb * 2**20
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    data = Path(path).read_bytes()
    out: dict = {}
    stage = "original"
    try:
        if b"%PDF-" not in data[:1024]:
            print(json.dumps({"status": "unsupported", "reason": "not a PDF"}))
            return
        start = time.monotonic()
        out["original"] = features(data)
        if out["original"]["M"] == 0:
            out["status"] = "unsupported"
            out["reason"] = "nothing to watermark"
        elif copies:
            stage = "copies"
            seed = int(hashlib.sha256(data).hexdigest()[:16], 16)
            for name, pdf in simulated_copies(data, seed).items():
                stage = name
                out[name] = features(pdf)
            out["changes"] = pair_changes(out["original"], out["matched"])
        out.setdefault("status", "ok")
        out["seconds_inside"] = round(time.monotonic() - start, 2)
    except Exception as e:
        name = type(e).__name__
        if name == "PasswordError":
            out = {"status": "unsupported", "reason": "encrypted (user password)"}
        else:
            out = {"status": "failure", "stage": stage, "error": f"{name}: {e}"[:300]}
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    out["max_rss_mb"] = round(peak / 1024)
    print(json.dumps(out))


def _run_one(entry: dict, root: Path, args) -> dict:
    from wildlib import local_path

    base = {"file": entry["file"], "family": entry["family"]}
    path = local_path(root, entry["file"])
    if not path.exists():
        return {**base, "status": "missing"}
    if entry["file"] in KNOWN_HEAVY:
        return {**base, "status": "skipped", "reason": "known to exceed the limits"}
    cmd = [
        sys.executable,
        "-I",
        str(Path(__file__).resolve()),
        "--worker",
        str(path),
        "--memory-mb",
        str(args.memory_mb),
        "--timeout",
        str(args.timeout),
    ]
    env = {**os.environ, "OMP_NUM_THREADS": "1"}
    start = time.monotonic()
    try:
        proc = subprocess.run(
            cmd, capture_output=True, timeout=args.timeout, cwd=RESULTS, env=env
        )
    except subprocess.TimeoutExpired:
        return {**base, "status": "failure", "stage": "limits", "error": "timeout"}
    seconds = round(time.monotonic() - start, 2)
    lines = proc.stdout.decode(errors="replace").strip().splitlines()
    if proc.returncode == 0 and lines:
        try:
            r = {**base, **json.loads(lines[-1]), "seconds": seconds}
            if "error" in r:  # no local paths in the results
                r["error"] = r["error"].replace(str(path), entry["file"])
            return r
        except json.JSONDecodeError:
            pass
    stderr = proc.stderr.decode(errors="replace")
    if "MemoryError" in stderr or "bad_alloc" in stderr:
        error = f"memory limit ({args.memory_mb} MB)"
    elif proc.returncode < 0:
        error = f"killed by signal {-proc.returncode}"
    else:
        error = f"worker exit {proc.returncode}"
    return {**base, "status": "failure", "stage": "limits", "error": error}


def wild(args) -> list[dict]:
    """Run the workers over the wild standard sample; results are appended to
    build/evaluation/X12-wild.jsonl as they come, and a rerun resumes."""
    from concurrent.futures import ThreadPoolExecutor

    from wildlib import data_dir, load_sample

    root = data_dir()
    files = load_sample(args.sample)
    if args.limit:
        files = files[: args.limit]
    RESULTS.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS / f"X12-wild{args.suffix}.jsonl"
    done = {}
    if out_path.exists():
        for line in out_path.read_text().splitlines():
            r = json.loads(line)
            done[r["file"]] = r
    todo = [f for f in files if f["file"] not in done]
    log(f"X12 wild: {len(files)} files, {len(done)} done, {args.jobs} at a time")
    start = time.time()
    with ThreadPoolExecutor(args.jobs) as pool, out_path.open("a") as sink:
        for n, r in enumerate(pool.map(lambda e: _run_one(e, root, args), todo), 1):
            done[r["file"]] = r
            sink.write(json.dumps(r) + "\n")
            sink.flush()
            if r["status"] == "failure":
                log(f"{r['file']} ({r['family']}): {r.get('error', '')[:120]}")
            if n % 50 == 0:
                log(f"{n}/{len(todo)} in {time.time() - start:.0f} s")
    log(f"X12 wild: {time.time() - start:.0f} s")
    keep = {f["file"] for f in files}
    return [r for name, r in done.items() if name in keep]


# ------------------------------------------------- corpus (real pipeline) ---


def corpus(store_path, users: int, documents) -> dict:
    """The corpus documents through the real pipeline: each user's copy
    (encrypt_document, decrypt_document), the same decrypted values written
    with a legacy manifest, and simulated copies for comparison."""
    import shutil

    from ldw import Credential, Payload, Store, decrypt_document, encrypt_document
    from ldw import signal
    from ldw_engine import Engine

    shutil.rmtree(store_path, ignore_errors=True)
    store = Store.create(store_path, {})
    ids = [f"user{j:02d}" for j in range(users)]
    for u in ids:
        store.add_user(u)
    credentials = store.credentials()
    out = {}
    for name in documents:
        start = time.time()
        pdf = _corpus_pdf(name)
        with pre_c14():  # X12 indexes the Signal by walk position
            payload = Payload.from_bytes(encrypt_document(store, pdf).to_bytes())
        _, original, manifest = store.document(payload.doc_id.hex)
        engine = Engine(**payload.config)
        row: dict = {
            "family": CORPUS_FAMILIES[name],
            "original": features(pdf),
            "real": [],
            "real_legacy": [],
        }
        legacy = {
            "format": signal.LEGACY_MANIFEST_FORMAT,
            "count": manifest["count"],
            "offsets": manifest["offsets"],
        }
        for u in ids:
            copy = decrypt_document(payload, credentials[u])
            user_key = engine.load_user_key(
                Credential.from_bytes(credentials[u]).user_key
            )
            values = engine.decrypt_signal(
                user_key, engine.load_signal_ciphertext(payload.c_sig)
            )
            assert signal.inject(copy, manifest, values) == copy, name
            row["real"].append(features(copy))
            row["real_legacy"].append(features(signal.inject(copy, legacy, values)))
        sims = simulated_copies(pdf, seed=12)
        row["simulated"] = {k: features(v) for k, v in sims.items()}
        row["changes"] = pair_changes(row["original"], row["real"][0])
        row["seconds"] = round(time.time() - start, 1)
        log(f"X12 corpus {name}: M = {row['original']['M']}, {row['seconds']} s")
        out[name] = row
    shutil.rmtree(store_path, ignore_errors=True)
    return out


def _corpus_pdf(name: str) -> bytes:
    if name == "PIC":
        return (HERE.parent / "docs" / "PIC.pdf").read_bytes()
    return corpus_pdf(name)


# ------------------------------------------------------------- analysis ---


def _ranks(x):
    import numpy as np

    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x))
    xs = np.asarray(x)[order]
    i = 0
    while i < len(xs):
        j = i
        while j + 1 < len(xs) and xs[j + 1] == xs[i]:
            j += 1
        ranks[order[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def auc(negatives, positives) -> float | None:
    """P(positive > negative) + P(equal)/2 (Mann-Whitney), None if a side is
    empty."""
    if not len(negatives) or not len(positives):
        return None
    r = _ranks(list(negatives) + list(positives))
    n0, n1 = len(negatives), len(positives)
    return float((r[n0:].sum() - n1 * (n1 + 1) / 2) / (n0 * n1))


def _logistic_fit(X, y, ridge: float = RIDGE):
    """Ridge-regularized logistic regression by Newton's method (the
    intercept is not penalized). X has no intercept column."""
    import numpy as np

    Xi = np.hstack([np.ones((len(X), 1)), X])
    w = np.zeros(Xi.shape[1])
    penalty = np.full(Xi.shape[1], ridge)
    penalty[0] = 0
    for _ in range(50):
        p = 1 / (1 + np.exp(-np.clip(Xi @ w, -30, 30)))
        grad = Xi.T @ (p - y) + penalty * w
        H = (Xi * (p * (1 - p))[:, None]).T @ Xi + np.diag(penalty)
        step = np.linalg.solve(H, grad)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w


def _logistic_score(w, X):
    return w[0] + X @ w[1:]


def _relative(rows: list[dict], feats: list[str], key: str) -> "list[list[float]]":
    """Family-relative features: for each row, each feature's mid-rank
    among the originals of its family other than the row's own original,
    in [0, 1], minus 1/2; 0 when the feature or the reference is missing.
    key selects the feature dict of the row ("x")."""
    import numpy as np

    refs: dict[tuple, list] = defaultdict(list)
    for r in rows:
        if r["label"] == 0:
            for f in feats:
                v = r[key].get(f)
                if v is not None:
                    refs[(r["family"], f)].append((r["file"], v))
    out = np.zeros((len(rows), len(feats)))
    sorted_refs = {
        k: (np.sort(np.array([v for _, v in vs])), dict(Counter(n for n, _ in vs)))
        for k, vs in refs.items()
    }
    own_value = {
        (r["file"], f): r[key].get(f) for r in rows if r["label"] == 0 for f in feats
    }
    for i, r in enumerate(rows):
        for j, f in enumerate(feats):
            v = r[key].get(f)
            ref = sorted_refs.get((r["family"], f))
            if v is None or ref is None:
                continue
            arr, _ = ref
            less = np.searchsorted(arr, v, "left")
            equal = np.searchsorted(arr, v, "right") - less
            n = len(arr)
            own = own_value.get((r["file"], f))
            if own is not None:  # leave the file's own original out
                n -= 1
                if own < v:
                    less -= 1
                elif own == v:
                    equal -= 1
            if n <= 0:
                continue
            out[i, j] = (less + 0.5 * equal) / n - 0.5
    return out


def _cv_scores(rows, feats, key: str = "x"):
    """Cross-validated logistic scores (folds by file, so a file's original
    and its copies are always on the same side)."""
    import numpy as np

    X = _relative(rows, feats, key)
    y = np.array([r["label"] for r in rows], dtype=float)
    files = sorted({r["file"] for r in rows})
    rng = random.Random(7)
    rng.shuffle(files)
    fold = {f: i % FOLDS for i, f in enumerate(files)}
    folds = np.array([fold[r["file"]] for r in rows])
    scores = np.zeros(len(rows))
    for k in range(FOLDS):
        test = folds == k
        w = _logistic_fit(X[~test], y[~test])
        scores[test] = _logistic_score(w, X[test])
    w_all = _logistic_fit(X, y)
    return scores, w_all


def _detection(rows, scores) -> dict:
    """AUC pooled and per family; detection (true-positive rate) at fixed
    false-alarm rates set on the originals' scores, and each family's false
    alarms at those thresholds."""
    import numpy as np

    scores = np.asarray(scores)
    labels = np.array([r["label"] for r in rows])
    neg, pos = scores[labels == 0], scores[labels == 1]
    out: dict = {"auc": auc(neg, pos), "n0": len(neg), "n1": len(pos), "at": {}}
    for fpr in FPRS:
        t = float(np.quantile(neg, 1 - fpr)) if len(neg) else math.inf
        fams = defaultdict(lambda: [0, 0, 0, 0])  # n0, alarms0, n1, alarms1
        for r, s in zip(rows, scores):
            c = fams[r["family"]]
            c[2 * r["label"]] += 1
            c[2 * r["label"] + 1] += s > t
        out["at"][str(fpr)] = {
            "threshold": t,
            "detected": float((pos > t).mean()) if len(pos) else None,
            "false_alarms": float((neg > t).mean()) if len(neg) else None,
            "families": {
                f: {
                    "false_alarms": c[1] / c[0] if c[0] else None,
                    "detected": c[3] / c[2] if c[2] else None,
                }
                for f, c in sorted(fams.items())
            },
        }
    fam_auc = {}
    for f in sorted({r["family"] for r in rows}):
        m = np.array([r["family"] == f for r in rows])
        fam_auc[f] = auc(scores[m & (labels == 0)], scores[m & (labels == 1)])
    out["families"] = fam_auc
    return out


def _rows(wild_rows: list[dict], variant: str, prefix: int | None = None):
    """Labelled rows (originals 0, copies of `variant` 1) with features "x"."""
    rows = []
    for r in wild_rows:
        if r.get("status") != "ok" or variant not in r:
            continue
        for label, src in ((0, r["original"]), (1, r[variant])):
            x = src if prefix is None else src["prefix"].get(str(prefix))
            if x is None:
                break
            rows.append(
                {"file": r["file"], "family": r["family"], "label": label, "x": x}
            )
    # Keep pairs only
    have = Counter(r["file"] for r in rows)
    return [r for r in rows if have[r["file"]] == 2]


def _feature_auc(rows, feature) -> dict:
    """Single-feature AUC, oriented by the expected direction (> 0.5: copies
    move as FEATURES says), pooled within families (each family's own AUC,
    weighted by its pairs) and per family; and the medians."""
    sign = FEATURES[feature][1]
    fams = defaultdict(lambda: ([], []))
    for r in rows:
        v = r["x"].get(feature)
        if v is not None:
            fams[r["family"]][r["label"]].append(sign * v)
    per = {f: auc(a, b) for f, (a, b) in sorted(fams.items())}
    weights = {f: min(len(a), len(b)) for f, (a, b) in fams.items()}
    num = sum(per[f] * weights[f] for f in per if per[f] is not None)
    den = sum(weights[f] for f in per if per[f] is not None)
    orig = [
        r["x"][feature]
        for r in rows
        if r["label"] == 0 and r["x"].get(feature) is not None
    ]
    copy = [
        r["x"][feature]
        for r in rows
        if r["label"] == 1 and r["x"].get(feature) is not None
    ]
    return {
        "auc_within_family": num / den if den else None,
        "families": per,
        "median_original": statistics.median(orig) if orig else None,
        "median_copy": statistics.median(copy) if copy else None,
    }


def analyse(wild_rows: list[dict], corpus_rows: dict | None) -> dict:
    """Every number the report quotes, from the raw results."""

    ok = [r for r in wild_rows if r.get("status") == "ok"]
    out: dict = {
        "status": dict(Counter(r.get("status") for r in wild_rows)),
        "families": dict(Counter(r["family"] for r in ok)),
        "features": {f: list(spec) for f, spec in FEATURES.items()},
        "tiers": TIERS,
    }
    # Exact zeros and the M an exemption leaves
    zeros = defaultdict(list)
    for r in ok:
        zeros[r["family"]].append(r["original"]["zero_share"] or 0)
    out["zero_share_by_family"] = {
        f: {"mean": statistics.mean(z), "median": statistics.median(z), "n": len(z)}
        for f, z in sorted(zeros.items())
    }
    # Re-serialization changes per family (matched copies)
    changes = defaultdict(lambda: Counter())
    counts = Counter()
    for r in ok:
        if "changes" not in r:
            continue
        counts[r["family"]] += 1
        for k, v in r["changes"].items():
            if k != "size_ratio":
                changes[r["family"]][k] += bool(v)
    out["changes"] = {
        f: {k: v / counts[f] for k, v in c.items()} for f, c in sorted(changes.items())
    }
    total = sum(counts.values())
    out["changes_all"] = {
        k: sum(changes[f][k] for f in changes) / total
        for k in (next(iter(changes.values())).keys() if changes else [])
    }
    ratios = [r["changes"]["size_ratio"] for r in ok if "changes" in r]
    out["size_ratio_median"] = statistics.median(ratios) if ratios else None
    # Simple alarm rules on the originals (false alarms) and the copies
    rules = {
        "qpdf_marker": lambda x: x.get("qpdf_marker") == 1,
        "canonical_pages": lambda x: x.get("canonical_pages") == 1,
        "qpdf_or_canonical": lambda x: x.get("qpdf_marker") == 1
        or x.get("canonical_pages") == 1,
        "no_zero_M100": lambda x: x["M"] >= 100 and x.get("zero_share") == 0,
    }
    out["rules"] = {}
    for name, rule in rules.items():
        fam = defaultdict(lambda: [0, 0])
        for r in ok:
            fam[r["family"]][0] += 1
            fam[r["family"]][1] += rule(r["original"])
        entry = {
            "false_alarms": sum(c[1] for c in fam.values())
            / max(1, sum(c[0] for c in fam.values())),
            "false_alarm_families": {
                f: c[1] / c[0] for f, c in sorted(fam.items()) if c[1]
            },
        }
        for v in VARIANTS:
            cs = [r[v] for r in ok if v in r]
            entry[f"detected_{v}"] = _share(rule(x) for x in cs)
        out["rules"][name] = entry
    # Per feature and per tier, for each copy variant
    out["variants"] = {}
    for v in VARIANTS:
        rows = _rows(ok, v)
        if not rows:
            continue
        entry = {"pairs": len(rows) // 2, "features": {}, "tiers": {}}
        for f in FEATURES:
            entry["features"][f] = _feature_auc(rows, f)
        for tier, feats in TIERS.items():
            scores, w = _cv_scores(rows, feats)
            entry["tiers"][tier] = {
                **_detection(rows, scores),
                "weights": dict(zip(["intercept"] + feats, map(float, w))),
            }
        out["variants"][v] = entry
    # Detection against size: value tiers on Signal prefixes
    out["prefix"] = {}
    for v in ("matched", "exempt"):
        curve = {}
        for m in PREFIXES:
            rows = _rows(ok, v, prefix=m)
            if len(rows) < 40:
                continue
            curve[str(m)] = {"pairs": len(rows) // 2}
            for tier in ("values", "values-noncosmetic", "inherent"):
                scores, _ = _cv_scores(rows, TIERS[tier])
                d = _detection(rows, scores)
                curve[str(m)][tier] = {
                    "auc": d["auc"],
                    "detected_1pct": d["at"]["0.01"]["detected"],
                }
            for f in ("zero_share", "mode_share", "cluster_mad", "digit_tail_tv"):
                curve[str(m)][f] = _feature_auc(rows, f)["auc_within_family"]
        # Whole documents, binned by M
        out["prefix"][v] = curve
    out["by_M"] = _by_size(ok)
    if corpus_rows:
        out["corpus"] = _corpus_analysis(ok, corpus_rows)
    return out


def _by_size(ok: list[dict]) -> dict:
    """The matched copies' value-tier AUC with whole documents binned by M
    (cross-validated over all files, evaluated per bin)."""
    import numpy as np

    rows = _rows(ok, "matched")
    out = {}
    for tier in ("values", "values-noncosmetic"):
        scores, _ = _cv_scores(rows, TIERS[tier])
        bins = [(1, 30), (30, 100), (100, 300), (300, 1000), (1000, 3000)]
        bins += [(3000, 10**9)]
        res = {}
        Ms = np.array([r["x"]["M"] for r in rows])
        labels = np.array([r["label"] for r in rows])
        for lo, hi in bins:
            m = (Ms >= lo) & (Ms < hi)
            res[f"{lo}-{hi}"] = {
                "pairs": int((m & (labels == 0)).sum()),
                "auc": auc(scores[m & (labels == 0)], scores[m & (labels == 1)]),
            }
        out[tier] = res
    return out


def _corpus_analysis(ok: list[dict], corpus_rows: dict) -> dict:
    """The corpus documents' real copies against the wild originals of their
    family: each tier's detector, trained on all wild pairs (matched or
    legacy), scores the corpus original and its real copies; reported as the
    share of the family's wild originals scoring at least as high (a
    p-value) and whether the pooled 1% false-alarm threshold is crossed.
    Also how far the simulated copy's value features are from the real
    copies' (the simulation's validity)."""
    import numpy as np

    out: dict = {"documents": {}}
    for v, real_key in (("matched", "real"), ("legacy", "real_legacy")):
        rows = _rows(ok, v)
        for tier in ("all", "values", "values-noncosmetic", "inherent"):
            feats = TIERS[tier]
            scores, _ = _cv_scores(rows, feats)
            labels = np.array([r["label"] for r in rows])
            t1 = float(np.quantile(scores[labels == 0], 0.99))
            for name, c in corpus_rows.items():
                extra = [
                    {
                        "file": "corpus",
                        "family": c["family"],
                        "label": 0,
                        "x": c["original"],
                    }
                ] + [
                    {"file": "corpus", "family": c["family"], "label": 1, "x": x}
                    for x in c[real_key]
                ]
                X = _relative(rows + extra, feats, "x")[len(rows) :]
                w = _logistic_fit(_relative(rows, feats, "x"), labels.astype(float))
                s = _logistic_score(w, X)
                fam = np.array(
                    [r["family"] == c["family"] and r["label"] == 0 for r in rows]
                )
                ref = scores[fam]
                d = out["documents"].setdefault(
                    name, {"family": c["family"], "M": c["original"]["M"]}
                )
                d.setdefault(v, {})[tier] = {
                    "original_p": float((ref >= s[0]).mean()) if len(ref) else None,
                    "copies_p": [float((ref >= x).mean()) for x in s[1:]]
                    if len(ref)
                    else None,
                    "original_flagged": bool(s[0] > t1),
                    "copies_flagged": float((s[1:] > t1).mean()),
                    "family_originals": int(fam.sum()),
                }
    # Simulation against the real copies (value features)
    for name, c in corpus_rows.items():
        diffs = {}
        for f in VALUE_FEATURES:
            real = [x[f] for x in c["real"] if x.get(f) is not None]
            sim = c["simulated"]["matched"].get(f)
            if real and sim is not None:
                diffs[f] = {"real": statistics.mean(real), "simulated": sim}
        out["documents"][name]["simulation"] = diffs
        out["documents"][name]["features"] = {
            "original": {f: c["original"].get(f) for f in FEATURES},
            "real": {f: c["real"][0].get(f) for f in FEATURES},
            "legacy": {f: c["real_legacy"][0].get(f) for f in FEATURES},
            "exempt": {f: c["simulated"]["exempt"].get(f) for f in FEATURES},
        }
        out["documents"][name]["changes"] = c["changes"]
    return out


# ----------------------------------------------------------------- entry ---


def experiment(
    store_path,
    users: int,
    documents=None,
    wild_jobs: int = 2,
    wild_limit: int | None = None,
    suffix: str = "",
) -> dict:
    """X12 for run.py: the corpus through the real pipeline, the wild sample
    (if fetched; resumes from build/evaluation/X12-wild<suffix>.jsonl), and
    the analysis."""
    from wildlib import data_dir

    documents = documents or list(CORPUS_FAMILIES)
    start = time.time()
    corpus_rows = corpus(store_path, users, documents)
    corpus_seconds = time.time() - start
    wild_rows: list[dict] = []
    if (data_dir() / "files").is_dir():
        args = argparse.Namespace(
            sample="standard",
            limit=wild_limit,
            jobs=wild_jobs,
            memory_mb=2560,
            timeout=600,
            suffix=suffix,
        )
        wild_rows = wild(args)
    else:
        log("X12: no wild corpus fetched (corpus/wild/fetch.py): corpus only")
    wild_seconds = time.time() - start - corpus_seconds
    result = analyse(wild_rows, corpus_rows) if wild_rows else {}
    result["seconds"] = {"corpus": round(corpus_seconds), "wild": round(wild_seconds)}
    result["corpus_rows"] = corpus_rows
    return result


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        p = argparse.ArgumentParser()
        p.add_argument("--worker", dest="path")
        p.add_argument("--memory-mb", type=int)
        p.add_argument("--timeout", type=int)
        p.add_argument("--no-copies", action="store_true")
        a = p.parse_args()
        worker(a.path, a.memory_mb, a.timeout, not a.no_copies)
        return
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--wild", action="store_true", help="run the wild part")
    parser.add_argument("--analyse", action="store_true", help="from saved results")
    parser.add_argument("--sample", default="standard")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--memory-mb", type=int, default=2560)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--suffix", default="")
    args = parser.parse_args()
    if args.wild:
        wild(args)
    if args.analyse:
        path = RESULTS / f"X12-wild{args.suffix}.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        saved = RESULTS / f"X12{args.suffix}.json"
        corpus_rows = None
        seconds = None
        if saved.is_file():
            old = json.loads(saved.read_text())
            corpus_rows = old.get("corpus_rows")
            seconds = old.get("seconds")
        result = analyse(rows, corpus_rows)
        result["corpus_rows"] = corpus_rows
        result["seconds"] = seconds
        saved.write_text(json.dumps(result, indent=1))
        log(f"wrote {saved}")


if __name__ == "__main__":
    main()
