"""Run the Signal traversal over the wild corpus sample (DECISIONS.md F13).

    uv run python corpus/wild/run.py [--sample small|standard]
                                     [--mode robustness|survey|both]
                                     [--jobs 3] [--timeout 600] [--memory-mb 3072]
                                     [--only 0123456.pdf ...] [--limit N]

Run fetch.py first. Each PDF is untrusted input: it is processed in its own
subprocess (python -I, this file with --worker) under a wall-clock timeout,
a CPU-time limit and an address-space limit, and the parent only reads the
JSON line the worker prints.

Modes (no keys, no lattice engine):

- robustness: split -> inject the Signal plus seeded Gaussian noise of
  0.05 pt (the size of a watermark, written as the client writes it: the
  original's decimals per operator class with error feedback, C7) -> extract.
  Checks that every value comes back within half its written step, that the fingerprint (D5) is the same for the original, the Syntax PDF
  and the copy, and that the text (PyMuPDF, whitespace removed) and page count
  are unchanged. Each file is ok, unsupported (not a PDF, encrypted with a
  user password, nothing to watermark) or a failure (an exception, a
  mismatch, a timeout, the memory limit, a crash), with the stage and error.
- survey: per file, the Signal count M and blocks at N = 2^15, the operand
  units k, the decimals the producer wrote, and evaluation/exposure.py's
  predictability measures; aggregated per producer family, with the share of
  documents too small to trace (the a-priori estimate, A15).

Writes build/wild-corpus/<sample>-<mode>.json (per file and aggregates) and
<sample>-<mode>.md (the tables), and prints the summary. Reports carry
file identifiers and aggregate statistics only, never content.

Not yet: the lattice pipeline (encrypt, decrypt, trace) and the X experiments
on a subset. --export-subset writes the candidates for that (TODO.md, "Wild
corpus").
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import statistics
import subprocess
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from wildlib import REPO, REPORTS, data_dir, load_sample, local_path, log  # noqa: E402

SIGMA_W = 0.05  # pt: the watermark size the noise stands in for (A11)
SLOTS = 2**15 // 2  # values per ciphertext block at production N
# A-priori traceability (A15's estimate, CLAUDE.md): a single leaker can be
# accused only if sqrt(2 ln(n/eps')) * sqrt((1 + 1/l)/M) < 1, with eps' = eps/2
# per tracing domain (E3). For n = 100 users, eps = 1e-6, l = 8: M > ~43.
USERS, EPSILON, WIDTH = 100, 1e-6, 8
M_MIN = 2 * (1 + 1 / WIDTH) * math.log(USERS / (EPSILON / 2))


# ---------------------------------------------------------------- worker ---


def _decimals(written) -> int:
    return max(0, -written.as_tuple().exponent)


def _text(pymupdf, data: bytes) -> list[str]:
    """Each page's text, whitespace removed."""
    # Every glyph, wherever it is: MuPDF otherwise drops glyphs outside the
    # page (TEXT_MEDIABOX_CLIP), and a glyph just past the edge leaves or
    # enters the text when a 0.05 pt shift moves it across
    flags = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_MEDIABOX_CLIP
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        return [
            re.sub(r"\s+", "", page.get_text(flags=flags, clip=pymupdf.INFINITE_RECT()))
            for page in doc
        ]


def _text_note(pages0: list[str], pages1: list[str]) -> str | None:
    """None if the texts are equal; else why they still count as equal, or
    raise ValueError with where they differ."""
    text0, text1 = "".join(pages0), "".join(pages1)
    if text0 == text1:
        return None
    if _runs(text0) == _runs(text1):
        # MuPDF drops a glyph drawn again at the same place (fake bold,
        # overprinted markers); a 0.05 pt shift can make two copies overlap
        # or stop overlapping, so a repeated character appears or goes.
        # Equal once runs of one character are collapsed: the glyphs drawn
        # are the same, only the extraction's de-duplication differs
        return "equal up to repeated glyphs (MuPDF de-duplication)"
    if all(Counter(a) == Counter(b) for a, b in zip(pages0, pages1)):
        # The same glyphs on every page in another order: MuPDF orders the
        # characters of a line by position, and right-to-left text drawn in
        # pieces at nearly equal positions (Arabic) swaps pieces when one
        # moves by 0.05 pt
        return "same glyphs per page, reading order differs (MuPDF line order)"
    at = next(
        (i for i, (a, b) in enumerate(zip(text0, text1)) if a != b),
        min(len(text0), len(text1)),
    )
    raise ValueError(
        f"text differs (whitespace ignored) at char {at} of "
        f"{len(text0)} / {len(text1)}"
    )


def _runs(text: str) -> str:
    """Text with every run of one repeated character collapsed to one."""
    return re.sub(r"(.)\1+", r"\1", text)


def _robustness(data: bytes, sha: str) -> dict:
    import random

    import pymupdf

    from ldw import signal

    stage = "split"
    try:
        syntax, manifest, values = signal.split(data)
        m = len(values)
        if m == 0:
            return {"status": "unsupported", "reason": "nothing to watermark", "M": 0}
        stage = "inject"
        rng = random.Random(int(sha[:16], 16))
        noisy = [v + rng.gauss(0, SIGMA_W) for v in values]
        copy = signal.inject(syntax, manifest, noisy)
        stage = "extract"
        layout = signal.read(copy)
        got = layout.signal(manifest)
        if len(got) != m:
            return _mismatch(stage, f"{len(got)} values read back, {m} injected", m)
        # Each value is written with its class's matched decimals (C7) and
        # error feedback along chains (C8), so every position read back is
        # within half its own step of the value injected; the baseline
        # zeros (C14) stay out of the Signal and are written 0
        walk = signal.signal_values(copy)
        if any(walk[i].written != 0 for i in manifest["baseline_zeros"]):
            return _mismatch(stage, "a baseline zero is not written as 0", m)
        written = [walk[i] for i in signal.signal_slots(manifest)]
        decimals = manifest["decimals"]
        worst = 0.0
        bad = 0
        for v, x, y in zip(written, noisy, got):
            d = signal.matched_decimals(
                v.k, decimals[signal.operator_class(v.operator)]
            )
            b = v.k * 10.0**-d / 2
            err = abs(x - y)
            tol = b * (1 + 1e-6) + 1e-9 + 1e-12 * abs(x)
            worst = max(worst, err / b)
            bad += err > tol
        if bad:
            return _mismatch(
                stage, f"{bad} values off by more than their written step", m, worst
            )
        stage = "fingerprint"
        fps = {signal.fingerprint(data), signal.fingerprint(syntax), layout.fingerprint}
        if len(fps) != 1:
            return _mismatch(stage, "fingerprint differs between original and copy", m)
        stage = "text"
        try:
            pages0 = _text(pymupdf, data)
        except Exception as e:  # MuPDF cannot read the original: no text check
            return {
                "status": "ok",
                "M": m,
                "max_error_over_bound": worst,
                "text_check": f"skipped: MuPDF: {type(e).__name__}",
            }
        pages1 = _text(pymupdf, copy)
        if len(pages0) != len(pages1):
            return _mismatch(
                stage, f"{len(pages1)} pages in the copy, {len(pages0)} before", m
            )
        try:
            note = _text_note(pages0, pages1)
        except ValueError as e:
            return _mismatch(stage, str(e), m)
        out = {"status": "ok", "M": m, "max_error_over_bound": worst}
        if note:
            out["text_check"] = note
        return out
    except Exception as e:
        return {
            "status": "failure",
            "stage": stage,
            "error": f"{type(e).__name__}: {str(e)[:300]}",
        }


def _mismatch(stage: str, error: str, m: int, worst: float | None = None) -> dict:
    out = {"status": "failure", "stage": stage, "error": error, "M": m}
    if worst is not None:
        out["max_error_over_bound"] = worst
    return out


def _survey(data: bytes) -> dict:
    import importlib.util

    from ldw import signal

    try:
        values = signal.signal_values(data)
    except Exception as e:
        return {"error": f"{type(e).__name__}: {str(e)[:300]}"}
    m = len(values)
    ks = [v.k for v in values]
    out = {
        "M": m,
        "blocks": math.ceil(m / SLOTS),
        "operators": dict(Counter(v.operator for v in values)),
        "chained": sum(v.prev is not None for v in values),
        "offsets": sum(abs(v.point) > 1024 for v in values),
        "k_one": sum(abs(k - 1) < 1e-9 for k in ks),
        "k_over_5": sum(k > 5 for k in ks),
        "k_max": max(ks) if ks else None,
        "k_median": statistics.median(ks) if ks else None,
        "producer_decimals": dict(
            Counter(min(_decimals(v.written), 6) for v in values)
        ),
    }
    if m == 0:
        return out
    spec = importlib.util.spec_from_file_location(
        "exposure", REPO / "evaluation" / "exposure.py"
    )
    exposure = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(exposure)
        out["exposure"] = exposure.measure(data)
    except Exception as e:
        out["exposure_error"] = f"{type(e).__name__}: {str(e)[:300]}"
    return out


def worker(mode: str, path: str, memory_mb: int, cpu_s: int) -> None:
    import hashlib
    import resource

    import pikepdf
    import pymupdf  # noqa: F401  (loaded before the limit, like ldw)

    from ldw import signal  # noqa: F401

    resource.setrlimit(resource.RLIMIT_CPU, (cpu_s, cpu_s + 5))
    limit = memory_mb * 2**20
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    data = Path(path).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    result: dict = {}
    if b"%PDF-" not in data[:1024]:
        result = {"status": "unsupported", "reason": "not a PDF"}
    else:
        try:
            with pikepdf.open(path) as pdf:
                result["encrypted"] = pdf.is_encrypted  # owner password only
                result["pages"] = len(pdf.pages)
                result["pdf_version"] = pdf.pdf_version
        except pikepdf.PasswordError:
            result = {"status": "unsupported", "reason": "encrypted (user password)"}
        except Exception as e:
            result = {
                "status": "failure",
                "stage": "open",
                "error": f"{type(e).__name__}: {str(e)[:300]}",
            }
    if "status" not in result:
        if mode in ("robustness", "both"):
            result.update(_robustness(data, sha))
        if mode in ("survey", "both"):
            result["survey"] = _survey(data)
        result.setdefault("status", "ok")
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # KiB on Linux
    result["max_rss_mb"] = round(peak / 1024)
    print(json.dumps(result))


# ---------------------------------------------------------------- parent ---


def run_one(entry: dict, root: Path, args) -> dict:
    path = local_path(root, entry["file"])
    base = {
        "file": entry["file"],
        "family": entry["family"],
        "size": entry["size"],
    }
    if not path.exists():
        return {**base, "status": "missing", "reason": "not fetched (fetch.py)"}
    cmd = [
        sys.executable,
        "-I",
        str(Path(__file__).resolve()),
        "--worker",
        args.mode,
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
            cmd,
            capture_output=True,
            timeout=args.timeout,
            cwd=REPORTS,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return {
            **base,
            "status": "failure",
            "stage": "limits",
            "error": f"timeout ({args.timeout} s)",
            "seconds": round(time.monotonic() - start, 1),
        }
    seconds = round(time.monotonic() - start, 2)
    lines = proc.stdout.decode(errors="replace").strip().splitlines()
    if proc.returncode == 0 and lines:
        try:
            r = {**base, **json.loads(lines[-1]), "seconds": seconds}
            if "error" in r:  # no local paths in reports
                r["error"] = r["error"].replace(str(path), entry["file"])
            return _memory(r, args)
        except json.JSONDecodeError:
            pass
    stderr = proc.stderr.decode(errors="replace")
    if "MemoryError" in stderr or "bad_alloc" in stderr:
        error = f"memory limit ({args.memory_mb} MB)"
    elif proc.returncode < 0:
        error = f"killed by signal {-proc.returncode}"
        if -proc.returncode == 24:  # SIGXCPU
            error = f"CPU time limit ({args.timeout} s)"
    else:
        last = stderr.strip().splitlines()[-1:] or ["no output"]
        error = f"worker exit {proc.returncode}: {last[0][:300]}"
    return {
        **base,
        "status": "failure",
        "stage": "limits",
        "error": error,
        "seconds": seconds,
    }


def _memory(r: dict, args) -> dict:
    """A failure caused by the address-space limit, whatever it says: qpdf
    reports a failed allocation while inflating a stream as a decoding error
    ("errors while decoding content stream"), Python as a MemoryError."""
    if r["status"] != "failure" or r.get("stage") == "limits":
        return r
    error = r.get("error", "")
    near = (r.get("max_rss_mb") or 0) > 0.5 * args.memory_mb
    if near or "MemoryError" in error or "bad_alloc" in error:
        r["error"] = f"memory limit ({args.memory_mb} MB) in {r['stage']}: {error}"
        r["stage"] = "limits"
    return r


def cause(r: dict) -> str:
    """A failure's cause for grouping: stage, exception and message with the
    numbers and names that differ between files masked."""
    if r.get("error", "").startswith("memory limit"):
        return "limits: memory limit"
    error = re.sub(r"\d+(\.\d+)?", "#", r.get("error", ""))
    error = re.sub(r"/[A-Za-z0-9_.#-]+", "/…", error)
    return f"{r.get('stage', '?')}: {error[:140]}"


def _mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 4) if xs else None


def _quantile(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def _wquantile(pairs: list[tuple[float, float]], q: float) -> float | None:
    if not pairs:
        return None
    pairs = sorted(pairs)
    total = sum(w for _, w in pairs)
    acc = 0.0
    for x, w in pairs:
        acc += w
        if acc >= q * total:
            return x
    return pairs[-1][0]


def aggregate(results: list[dict], population: dict) -> dict:
    by_family: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        by_family[r["family"]].append(r)
    status = {
        fam: dict(Counter(r["status"] for r in rs)) for fam, rs in by_family.items()
    }
    failures: dict[str, list[str]] = defaultdict(list)
    unsupported: Counter = Counter()
    for r in results:
        if r["status"] == "failure":
            failures[cause(r)].append(r["file"])
        elif r["status"] == "unsupported":
            unsupported[r["reason"]] += 1
    out = {
        "status": dict(Counter(r["status"] for r in results)),
        "status_by_family": status,
        "unsupported": dict(unsupported),
        "failure_causes": {
            c: {"count": len(fs), "examples": fs[:5]}
            for c, fs in sorted(failures.items(), key=lambda x: -len(x[1]))
        },
    }
    surveyed = [r for r in results if "M" in r.get("survey", {})]
    if not surveyed:
        return out
    # Population weights: the sample is stratified by family, so a pooled
    # share over the sample over-represents rare producers; weighting each
    # file by (family share in the corpus) / (family share in the sample)
    # estimates the corpus-wide value
    total_pop = sum(population.values())
    count = Counter(r["family"] for r in surveyed)
    weight = {
        f: population.get(f, 0) / total_pop / (count[f] / len(surveyed)) for f in count
    }

    def summarize(rs: list[dict], weighted: bool = False) -> dict:
        ss = [r["survey"] for r in rs]
        w = [weight[r["family"]] if weighted else 1.0 for r in rs]
        tw = sum(w)

        def share(flags):
            return round(sum(wi for wi, f in zip(w, flags) if f) / tw, 4)

        ms = [s["M"] for s in ss]
        values = sum(ms)
        exp = [s["exposure"] for s in ss if "exposure" in s]
        row = {
            "files": len(rs),
            "M_zero": share([m == 0 for m in ms]),
            "M_median": _wquantile(list(zip(ms, w)), 0.5),
            "M_p10": _wquantile(list(zip(ms, w)), 0.1),
            "M_p90": _wquantile(list(zip(ms, w)), 0.9),
            "M_max": max(ms),
            "untraceable": share([m <= M_MIN for m in ms]),
            "multi_block": share([s["blocks"] > 1 for s in ss]),
            "values": values,
        }
        if weighted:
            return row
        row.update(
            {
                # Per-file shares, averaged over files: pooling the values
                # would let one file of a million values decide the row
                "k_one": _mean([s["k_one"] / s["M"] for s in ss if s["M"]]),
                "files_k_over_5": share([s["k_over_5"] > 0 for s in ss]),
                "k_max": max((s["k_max"] or 0) for s in ss),
                "chained": _mean([s["chained"] / s["M"] for s in ss if s["M"]]),
                "producer_decimals": {
                    d: _mean(
                        [
                            s["producer_decimals"].get(str(d), 0) / s["M"]
                            for s in ss
                            if s["M"]
                        ]
                    )
                    for d in range(7)
                },
                "predictable_median": _quantile([e["predictable"] for e in exp], 0.5),
                "whole_points_median": _quantile([e["whole_points"] for e in exp], 0.5),
                "client_decimals_median": _quantile(
                    [e["client_decimals"]["median"] for e in exp], 0.5
                ),
                "producer_decimals_max_median": _quantile(
                    [e["producer_decimals"]["max"] for e in exp], 0.5
                ),
            }
        )
        return row

    fams = defaultdict(list)
    for r in surveyed:
        fams[r["family"]].append(r)
    out["survey"] = {
        "m_min": round(M_MIN, 1),
        "families": {f: summarize(rs) for f, rs in sorted(fams.items())},
        "sample": summarize(surveyed),
        "corpus_weighted": summarize(surveyed, weighted=True),
    }
    return out


def markdown(name: str, agg: dict, results: list[dict]) -> str:
    lines = [f"# Wild corpus: {name}", ""]
    lines += ["| Status | Files |", "|---|---|"]
    lines += [f"| {s} | {n} |" for s, n in sorted(agg["status"].items())]
    if agg["unsupported"]:
        lines += ["", "| Unsupported | Files |", "|---|---|"]
        lines += [f"| {s} | {n} |" for s, n in agg["unsupported"].items()]
    if agg["failure_causes"]:
        lines += ["", "| Failure cause | Files | Examples |", "|---|---|---|"]
        for c, v in agg["failure_causes"].items():
            text = c.replace("|", "\\|")
            lines.append(f"| {text} | {v['count']} | {', '.join(v['examples'][:3])} |")
    lines += ["", "| Family | " + " | ".join(["ok", "unsupported", "failure"]) + " |"]
    lines.append("|---|---|---|---|")
    for fam, st in sorted(agg["status_by_family"].items()):
        lines.append(
            f"| {fam} | {st.get('ok', 0)} | {st.get('unsupported', 0)} | "
            f"{st.get('failure', 0)} |"
        )
    if "survey" in agg:
        sv = agg["survey"]
        lines += [
            "",
            f"Survey (untraceable: M ≤ {sv['m_min']}, the a-priori estimate for "
            f"n = {USERS} users, ε = {EPSILON} over two domains):",
            "",
            "| Family | Files | M median (p10–p90) | M = 0 | untraceable | "
            "> 1 block | k = 1 | files with k > 5 | chained | producer decimals "
            "0/1/2/3/4/5/6+ | predictable | whole pt |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        rows = list(sv["families"].items()) + [
            ("**sample**", sv["sample"]),
        ]
        for fam, r in rows:
            dec = r.get("producer_decimals", {})
            decs = "/".join(f"{100 * (dec.get(d) or 0):.0f}" for d in range(7))
            lines.append(
                f"| {fam} | {r['files']} | {r['M_median']} ({r['M_p10']}–{r['M_p90']}) "
                f"| {r['M_zero']:.0%} | {r['untraceable']:.0%} | {r['multi_block']:.0%} "
                f"| {_pct(r.get('k_one'))} | {_pct(r.get('files_k_over_5'))} "
                f"| {_pct(r.get('chained'))} | {decs} "
                f"| {_pct(r.get('predictable_median'))} "
                f"| {_pct(r.get('whole_points_median'))} |"
            )
        cw = sv["corpus_weighted"]
        lines += [
            "",
            f"Weighted to the corpus's family shares: M median {cw['M_median']} "
            f"(p10 {cw['M_p10']}, p90 {cw['M_p90']}), M = 0 in {cw['M_zero']:.1%}, "
            f"untraceable {cw['untraceable']:.1%}, more than one block "
            f"{cw['multi_block']:.1%}.",
        ]
    times = [r["seconds"] for r in results if "seconds" in r]
    if times:
        lines += [
            "",
            f"Time per file: median {statistics.median(times):.1f} s, "
            f"max {max(times):.1f} s.",
        ]
    return "\n".join(lines) + "\n"


def _pct(x) -> str:
    return "–" if x is None else f"{100 * x:.0f}%"


def export_subset(results: list[dict], path: Path) -> None:
    """For the lattice pipeline later: per family, the ok file with the
    largest M among those a single leaker could be traced in (one block)."""
    best: dict[str, dict] = {}
    for r in results:
        m = r.get("M") or 0
        if r["status"] == "ok" and M_MIN < m <= SLOTS:
            if r["family"] not in best or m > best[r["family"]]["M"]:
                best[r["family"]] = {"file": r["file"], "M": m}
    path.write_text(json.dumps(best, indent=1) + "\n")
    log(f"wrote {path} ({len(best)} files)")


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        p = argparse.ArgumentParser()
        p.add_argument("--worker", dest="mode")
        p.add_argument("path")
        p.add_argument("--memory-mb", type=int)
        p.add_argument("--timeout", type=int)
        a = p.parse_args()
        worker(a.mode, a.path, a.memory_mb, a.timeout)
        return
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--sample", default="small", choices=["small", "standard"])
    parser.add_argument(
        "--mode", default="both", choices=["robustness", "survey", "both"]
    )
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--timeout", type=int, default=600, help="seconds per file")
    parser.add_argument("--memory-mb", type=int, default=3072)
    parser.add_argument("--only", nargs="*", help="file names (e.g. 0123456.pdf)")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--export-subset", action="store_true")
    parser.add_argument(
        "--strict", action="store_true", help="exit 1 if any file is a failure (CI)"
    )
    args = parser.parse_args()

    root = data_dir()
    sample = json.loads((HERE / "sample.json").read_text())
    files = load_sample(args.sample)
    if args.only:
        files = [f for f in files if f["file"] in set(args.only)]
    if args.limit:
        files = files[: args.limit]
    REPORTS.mkdir(parents=True, exist_ok=True)
    log(f"{args.sample}/{args.mode}: {len(files)} files, {args.jobs} at a time")
    results: list[dict] = []
    with ThreadPoolExecutor(args.jobs) as pool:
        for n, r in enumerate(pool.map(lambda e: run_one(e, root, args), files), 1):
            results.append(r)
            if r["status"] == "failure":
                log(f"{r['file']} ({r['family']}): {r['stage']}: {r['error'][:150]}")
            if n % 50 == 0:
                log(f"{n}/{len(files)}")
    agg = aggregate(results, sample["population"])
    name = f"{args.sample}-{args.mode}" + (
        "-partial" if args.only or args.limit else ""
    )
    report = {
        "sample": args.sample,
        "mode": args.mode,
        "date": time.strftime("%Y-%m-%d"),
        "limits": {"timeout_s": args.timeout, "memory_mb": args.memory_mb},
        "summary": agg,
        "files": results,
    }
    (REPORTS / f"{name}.json").write_text(json.dumps(report, indent=1) + "\n")
    md = markdown(name, agg, results)
    (REPORTS / f"{name}.md").write_text(md)
    print(md)
    log(f"wrote {REPORTS / name}.json and .md")
    if args.export_subset:
        export_subset(results, REPORTS / f"{args.sample}-subset.json")
    if args.strict and any(r["status"] == "failure" for r in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
