"""X17's leak set through the D16 pipeline (2026-12-07): one ordered pass.

Re-runs every leak of X17 (build/evaluation/x17: manifest.json, the leaker's
copy and docs/<slug>/leaks/*.pdf, against X17's store) through
`trace_document` with its defaults (no --doc-id, no --identify, epsilon
1e-6), and records per leak: the outcome (accused, no accusation, error),
the document found, the users accused, the label of the accusing trace,
the number of candidates and of traces, and the rank and difference of the
leak's own document among the candidates. X17's own trace (D5 at the time)
is kept beside it for comparison.

Each leak runs in its own subprocess under an address-space cap
(X17_MEM_GB, default 3.5 GB: the machine has 7 GB, and a leak whose text
became outlines can be large) and a timeout; results are appended to
results.jsonl as they come, so the run resumes where it stopped. Run it
under the machine's heavy-process lock, one process at a time:

    uv run python evaluation/x17_pipeline.py shapes   # once: D18's shape.json
    flock build/.heavy.lock uv run python evaluation/x17_pipeline.py run
    uv run python evaluation/x17_pipeline.py summarize

The wild PDFs and every derived file stay under build/ (DECISIONS.md F13);
the outputs hold identifiers (slugs, tools, document ids) and aggregates
only.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The worktree's build/ may not hold X17: default to the main checkout's
X17 = Path(
    os.environ.get(
        "X17_DIR", "/home/taco/lattice-decryption-watermarking/build/evaluation/x17"
    )
)
OUT = Path(
    os.environ.get(
        "X17_PIPELINE_OUT",
        "/home/taco/lattice-decryption-watermarking/build/evaluation/x17-pipeline",
    )
)
TIMEOUT = int(os.environ.get("X17_PIPELINE_TIMEOUT", "900"))
EPSILON = 1e-6
# The leaks the review asked about (hash changed, values still line up)
FOCUS = [
    ("corpus-cairo-slides", "mutool-clean-s"),
    ("corpus-cairo-slides", "pdftocairo"),
    ("corpus-chromium-page", "mutool-clean-s"),
    ("wild-2611476", "gs-pdfwrite"),
]


def leaks(manifest: dict) -> list[tuple[str, str, Path]]:
    """(slug, tool, path) of every leak: the leaker's copy itself (tool
    "none", the control) and every re-distilled file."""
    out = []
    for slug, d in sorted(manifest["docs"].items()):
        if d.get("status") != "ok":
            continue
        ddir = X17 / d["dir"]
        out.append((slug, "none", ddir / f"copy-{d['leaker']}.pdf"))
        for p in sorted((ddir / "leaks").glob("*.pdf")):
            out.append((slug, p.stem, p))
    return out


def one(slug: str, tool: str, path: str) -> None:
    """One leak, in this (capped) process: print one JSON line."""
    import resource

    limit = int(float(os.environ.get("X17_MEM_GB", "3.5")) * 2**30)
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    from ldw import NoAccusation, Store, trace_document

    manifest = json.loads((X17 / "manifest.json").read_text())
    d = manifest["docs"][slug]
    rec: dict = {"slug": slug, "tool": tool, "leaker": d["leaker"], "doc": d["doc_id"]}
    t0 = time.time()
    try:
        result = trace_document(
            Store(X17 / "store"), Path(path).read_bytes(), epsilon=EPSILON
        )
    except (ValueError, MemoryError) as e:
        rec.update(outcome="error", error=f"{type(e).__name__}: {str(e)[:160]}")
    else:
        ident = result.identification
        rec.update(
            outcome="no-accusation"
            if isinstance(result, NoAccusation) or not result.accused
            else "accused",
            found=result.doc_id,
            accused=list(result.accused),
            label=ident.stage if ident else None,
            candidates=len(result.candidates),
            traced=len(ident.traced) if ident else None,
            aligned=(
                max((r.aligned or 0) for r in result.results.values())
                if isinstance(result, NoAccusation)
                else result.aligned
            ),
            untraceable=(
                all(r.untraceable for r in result.results.values())
                if isinstance(result, NoAccusation)
                else result.untraceable
            ),
        )
        if ident and ident.differences:
            # The traced order: most agreeing values first, then difference
            order = sorted(
                ident.differences,
                key=lambda k: (-ident.agreements.get(k, -1), ident.differences[k], k),
            )
            if d["doc_id"] in ident.differences:
                rec["own_rank"] = order.index(d["doc_id"]) + 1
                rec["own_difference"] = ident.differences[d["doc_id"]]
                rec["own_agreement"] = ident.agreements.get(d["doc_id"])
            others = [v for k, v in ident.differences.items() if k != d["doc_id"]]
            rec["best_other_difference"] = min(others) if others else None
    rec["seconds"] = round(time.time() - t0, 2)
    rec["max_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)
    print(json.dumps(rec))


def run(args) -> None:
    manifest = json.loads((X17 / "manifest.json").read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    results = OUT / "results.jsonl"
    done = set()
    if results.exists():
        for line in results.read_text().splitlines():
            r = json.loads(line)
            done.add((r["slug"], r["tool"]))
    todo = [x for x in leaks(manifest) if (x[0], x[1]) not in done]
    if args.limit:
        todo = todo[: args.limit]
    env = {**os.environ, "OMP_NUM_THREADS": "1"}
    for k, (slug, tool, path) in enumerate(todo):
        t0 = time.time()
        cmd = [
            sys.executable,
            "-I",
            str(Path(__file__).resolve()),
            "one",
            slug,
            tool,
            str(path),
        ]
        try:
            r = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                errors="replace",
                env=env,
                timeout=TIMEOUT,
            )
            lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
            if r.returncode == 0 and lines:
                rec = json.loads(lines[-1])
            else:
                tail = (r.stderr.strip().splitlines() or [""])[-1][:200]
                rec = {
                    "slug": slug,
                    "tool": tool,
                    "outcome": "crash",
                    "error": f"exit {r.returncode}: {tail}",
                }
        except subprocess.TimeoutExpired:
            rec = {
                "slug": slug,
                "tool": tool,
                "outcome": "timeout",
                "error": f"timeout after {TIMEOUT} s",
            }
        rec.setdefault("seconds", round(time.time() - t0, 2))
        with results.open("a") as f:
            f.write(json.dumps(rec) + "\n")
        print(
            f"[{k + 1}/{len(todo)}] {slug} {tool}: {rec['outcome']} {rec.get('accused', '')} {rec['seconds']} s",
            flush=True,
        )


def x17_traces() -> dict:
    """X17's own default trace per (slug, tool), the last record of each."""
    out = {}
    for line in (X17 / "measure.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r.get("kind") == "leak":
            out[(r["slug"], r["tool"])] = r.get("trace") or {}
    return out


def summarize(args) -> None:
    manifest = json.loads((X17 / "manifest.json").read_text())
    recs = {}
    for line in (OUT / "results.jsonl").read_text().splitlines():
        r = json.loads(line)
        recs[(r["slug"], r["tool"])] = r
    old = x17_traces()
    per_tool: dict[str, Counter] = defaultdict(Counter)
    traces: dict[str, Counter] = defaultdict(Counter)
    false, labels = [], Counter()
    for (slug, tool), r in sorted(recs.items()):
        leaker = manifest["docs"][slug]["leaker"]
        doc = manifest["docs"][slug]["doc_id"]
        c = per_tool[tool]
        c["leaks"] += 1
        c[r["outcome"]] += 1
        acc = r.get("accused") or []
        if acc:
            c["accused (automatically)"] += 1
            if leaker in acc and r.get("found") == doc:
                c["right user"] += 1
            wrong = [u for u in acc if u != leaker]
            if wrong or r.get("found") != doc:
                false.append((slug, tool, r.get("found") == doc, wrong))
                c["false accusations"] += 1
            labels[(tool, r.get("label"))] += 1
        if r.get("traced") is not None:
            traces[tool][r["traced"]] += 1
        if "own_rank" in r:
            c["own document a candidate"] += 1
            c["own document ranked first"] += r["own_rank"] == 1
        o = old.get((slug, tool), {})
        c["X17 accused (D5)"] += bool(o.get("accused"))
    cols = [
        "leaks",
        "accused (automatically)",
        "right user",
        "false accusations",
        "X17 accused (D5)",
        "own document a candidate",
        "own document ranked first",
        "no-accusation",
        "error",
        "crash",
        "timeout",
    ]
    lines = [
        "# X17's leaks through the D16 pipeline (one ordered pass)",
        "",
        f"`evaluation/x17_pipeline.py`, epsilon = {EPSILON}, default options (no --doc-id, "
        "no --identify), X17's store (4 users). Generated "
        + time.strftime("%Y-%m-%d")
        + ".",
        "",
        "| tool | " + " | ".join(cols) + " |",
        "|---|" + "---|" * len(cols),
    ]
    total = Counter()
    for tool in sorted(per_tool):
        c = per_tool[tool]
        total.update(c)
        lines.append(f"| {tool} | " + " | ".join(str(c[k]) for k in cols) + " |")
    lines.append("| **all** | " + " | ".join(str(total[k]) for k in cols) + " |")
    lines += [
        "",
        "Traces per leak (number of traces: leaks), leaks with at least one candidate:",
        "",
    ]
    for tool in sorted(traces):
        lines.append(
            f"- {tool}: "
            + ", ".join(f"{n}: {k}" for n, k in sorted(traces[tool].items()))
        )
    lines += [
        "",
        "Labels of the accusing traces: "
        + ", ".join(
            f"{t} {lab}: {k}"
            for (t, lab), k in sorted(
                labels.items(), key=lambda x: (x[0][0], str(x[0][1]))
            )
        ),
    ]
    lines += [
        "",
        "False accusations (wrong user, or an accusation through another document): "
        + (
            ", ".join(
                f"{s} {t} (own document: {d}, wrong users: {w})" for s, t, d, w in false
            )
            or "none"
        ),
    ]
    lines += [
        "",
        "## The four leaks of the review",
        "",
        "| leak | tool | outcome | accused | label | candidates | traces | own rank | own difference (pt) | X17 (D5) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for slug, tool in FOCUS:
        r = recs.get((slug, tool), {})
        o = old.get((slug, tool), {})
        diff = r.get("own_difference")
        lines.append(
            f"| {slug} | {tool} | {r.get('outcome')} | {', '.join(r.get('accused') or []) or '-'} | "
            f"{r.get('label')} | {r.get('candidates')} | {r.get('traced')} | {r.get('own_rank')} | "
            f"{'-' if diff is None else f'{diff:.3f}'} | "
            f"{', '.join(o.get('accused') or []) or (o.get('error') or '-')[:60]} |"
        )
    errors = Counter(
        (r["outcome"], (r.get("error") or "")[:70])
        for r in recs.values()
        if r["outcome"] in ("error", "crash", "timeout")
    )
    lines += ["", "Errors (outcome, message start: leaks):", ""]
    lines += [f"- {o}: {m!r}: {k}" for (o, m), k in errors.most_common()]
    secs = sorted(r.get("seconds", 0) for r in recs.values())
    if secs:
        lines += [
            "",
            f"Seconds per leak: median {secs[len(secs) // 2]}, max {secs[-1]}, total {sum(secs) / 60:.1f} min.",
        ]
    text = "\n".join(lines) + "\n"
    (OUT / "summary.md").write_text(text)
    print(text)


def add_shapes(_args) -> None:
    """Give X17's stored documents their slot shapes (shape.json, D18), from
    each original, so that the merged pipeline can align leaks with them
    (X17's store predates D18). Shapes cover every walk slot and hold no
    value; an existing file is kept. The store's own file mode (0600)."""
    from ldw import signal

    manifest = json.loads((X17 / "manifest.json").read_text())
    added = 0
    for d in manifest["docs"].values():
        if d.get("status") != "ok":
            continue
        target = X17 / "store" / "documents" / d["doc_id"] / "shape.json"
        if target.exists():
            continue
        pdf = (X17 / d["dir"] / "original.pdf").read_bytes()
        data = signal.dump_shapes(signal.shapes(pdf))
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        added += 1
    print(f"shape.json added to {added} stored documents")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument(
        "--limit", type=int, default=0, help="at most this many leaks (0: all)"
    )
    p.set_defaults(func=run)
    p = sub.add_parser("summarize")
    p.set_defaults(func=summarize)
    p = sub.add_parser("shapes", help="add slot shapes (D18) to X17's store")
    p.set_defaults(func=add_shapes)
    p = sub.add_parser("one")
    p.add_argument("slug")
    p.add_argument("tool")
    p.add_argument("path")
    p.set_defaults(func=lambda a: one(a.slug, a.tool, a.path))
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
