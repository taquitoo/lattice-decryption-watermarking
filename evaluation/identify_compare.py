"""X18: identification methods compared on X17's re-distilled leaks.

The layout fingerprint (D16, option (b)) against the rendered-page hash (D17,
option (d)), on the leak set of X17 (`evaluation/redistill.py`, kept in
build/evaluation/x17/): for every original, both fingerprints are computed
as at encrypt time; for every leak (and the leaker's clean copy, "none"),
both fingerprints of the leak are scored against every stored original.
Candidate tracing (option (e)) is taken from X17's own records: whether
`ldw trace --doc-id` (the trace against the right document) accuses the
leaker, which is what (e) would find if the leak kept the document's Signal
count.

Stages (each document in its own subprocess, one at a time, memory capped
by X18_MEM_GB, default 3: the WSL machine has 7 GB):
  stored     both fingerprints of every original -> stored/<slug>.json
  leaks      every leak's fingerprints and scores -> leaks.jsonl (resumable)
  summarize  summary.json and summary.md

Wild PDFs and everything derived from them stay under build/ (F13); the
outputs hold identifiers and aggregates only.
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# X17's leak set (from a worktree, point X17_DIR at the main checkout's)
X17 = Path(os.environ.get("X17_DIR", str(ROOT / "build" / "evaluation" / "x17")))
OUT = Path(os.environ.get("X18_DIR", str(X17.parent / "x18")))
METHODS = ("layout", "render")


def _limit() -> None:
    limit = int(float(os.environ.get("X18_MEM_GB", "3")) * 2**30)
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def _peak_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


def stored_one(slug: str) -> None:
    from ldw import identify

    _limit()
    manifest = json.loads((X17 / "manifest.json").read_text())
    data = (X17 / manifest["docs"][slug]["dir"] / "original.pdf").read_bytes()
    rec = {"slug": slug}
    for method in METHODS:
        t0 = time.perf_counter()
        try:
            fp = identify.fingerprint(method, data)
            rec[method] = fp
            rec[f"{method}_bytes"] = len(json.dumps(fp, separators=(",", ":")))
        except Exception as e:  # recorded, the document then has no fingerprint
            rec[method] = None
            rec[f"{method}_error"] = f"{type(e).__name__}: {e}"[:300]
        rec[f"{method}_seconds"] = round(time.perf_counter() - t0, 3)
    rec["peak_mb"] = _peak_mb()
    (OUT / "stored" / f"{slug}.json").write_text(json.dumps(rec))


def leaks_one(slug: str) -> None:
    from ldw import identify

    _limit()
    manifest = json.loads((X17 / "manifest.json").read_text())
    doc = manifest["docs"][slug]
    stored = {m: {} for m in METHODS}
    for f in sorted((OUT / "stored").glob("*.json")):
        r = json.loads(f.read_text())
        for m in METHODS:
            if r.get(m) is not None:
                stored[m][r["slug"]] = r[m]
    ddir = X17 / doc["dir"]
    files = {"none": ddir / f"copy-{doc['leaker']}.pdf"}
    files.update({p.stem: p for p in sorted((ddir / "leaks").glob("*.pdf"))})
    for tool, path in files.items():
        rec = {"slug": slug, "tool": tool}
        data = path.read_bytes()
        rec["size"] = len(data)
        for m in METHODS:
            t0 = time.perf_counter()
            try:
                leak = identify.fingerprint(m, data, leak=True)
            except Exception as e:
                rec[m] = {"error": f"{type(e).__name__}: {e}"[:300]}
                continue
            t1 = time.perf_counter()
            scores = identify.scores(m, stored[m], leak)
            t2 = time.perf_counter()
            ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
            own = scores.get(slug)
            wrong = [(d, s) for d, s in ranked if d != slug]
            rec[m] = {
                "fingerprint_s": round(t1 - t0, 3),
                "score_s": round(t2 - t1, 4),
                "n_stored": len(scores),
                "own": None if own is None else round(own, 4),
                "rank": next(
                    (i + 1 for i, (d, _) in enumerate(ranked) if d == slug), None
                ),
                "best_wrong": round(wrong[0][1], 4) if wrong else None,
                "best_wrong_doc": wrong[0][0] if wrong else None,
                "plausible": [d for d, s in ranked if s >= identify.PLAUSIBLE],
                "points": sum(len(p.get("points", ())) for p in leak.get("pages", []))
                if m == "layout"
                else None,
            }
        rec["peak_mb"] = _peak_mb()
        print(json.dumps(rec), flush=True)


def _run(stage: str, slugs: list[str], sink=None) -> None:
    for k, slug in enumerate(slugs):
        t0 = time.time()
        r = subprocess.run(
            [sys.executable, "-I", str(Path(__file__).resolve()), f"{stage}-one", slug],
            capture_output=True,
            text=True,
            timeout=7200,
            env={**os.environ, "OMP_NUM_THREADS": "1"},
        )
        err = None if r.returncode == 0 else r.stderr.strip()[-400:]
        if sink is not None:
            for ln in r.stdout.splitlines():
                if ln.startswith("{"):
                    sink.write(ln + "\n")
            sink.write(json.dumps({"kind": "done", "slug": slug, "error": err}) + "\n")
            sink.flush()
        elif err:
            (OUT / "stored" / f"{slug}.error").write_text(err)
        print(
            f"[{stage} {k + 1}/{len(slugs)}] {slug} {time.time() - t0:.1f} s"
            + (f" ERROR {err[-160:]}" if err else ""),
            flush=True,
        )


def _slugs() -> list[str]:
    manifest = json.loads((X17 / "manifest.json").read_text())
    return [s for s, d in manifest["docs"].items() if d["status"] == "ok"]


def stored(_args) -> None:
    (OUT / "stored").mkdir(parents=True, exist_ok=True)
    todo = [s for s in _slugs() if not (OUT / "stored" / f"{s}.json").exists()]
    _run("stored", todo)


def leaks(_args) -> None:
    path = OUT / "leaks.jsonl"
    done = set()
    if path.exists():
        done = {
            json.loads(ln)["slug"]
            for ln in path.read_text().splitlines()
            if '"kind": "done"' in ln
        }
    todo = [s for s in _slugs() if s not in done]
    with path.open("a") as f:
        _run("leaks", todo, f)


def summarize(_args) -> None:
    import statistics as st

    from ldw import identify

    manifest = json.loads((X17 / "manifest.json").read_text())
    x17 = {}
    for ln in (X17 / "measure.jsonl").read_text().splitlines():
        r = json.loads(ln)
        if r.get("kind") == "leak":
            x17[(r["slug"], r["tool"])] = r
    stored_recs = {
        json.loads(f.read_text())["slug"]: json.loads(f.read_text())
        for f in (OUT / "stored").glob("*.json")
    }
    rows = [
        json.loads(ln)
        for ln in (OUT / "leaks.jsonl").read_text().splitlines()
        if '"kind"' not in ln
    ]
    # The traceable subset of X17: documents whose clean copy ldw trace traces
    traceable = {
        s
        for (s, t), r in x17.items()
        if t == "none" and r["trace"].get("accused") == [manifest["docs"][s]["leaker"]]
    }

    def ident(r, m):
        """'right' (own document first and plausible), 'wrong' (another
        document first and plausible), 'none' (nothing plausible)."""
        x = r.get(m) or {}
        if "rank" not in x:
            return "none"
        if x["plausible"] and x["plausible"][0] == r["slug"]:
            return "right"
        return "wrong" if x["plausible"] else "none"

    def e_traces(r):
        """Candidate tracing (e) finds the document only if a trace against it
        accuses the leaker (X17's --doc-id trace); the leak must keep the
        document's Signal count for (e) to try it at all."""
        x = x17.get((r["slug"], r["tool"]))
        if x is None or "trace_doc_id" not in x:  # the tool failed: no leak, no trace
            return False
        return x["trace_doc_id"].get("accused") == [
            manifest["docs"][r["slug"]]["leaker"]
        ]

    def med(xs):
        xs = [x for x in xs if x is not None]
        return None if not xs else round(st.median(xs), 4)

    def pct(xs, q):
        xs = sorted(x for x in xs if x is not None)
        return None if not xs else round(xs[min(len(xs) - 1, int(q * len(xs)))], 4)

    out = {"stored": {}, "by_tool": {}, "subsets": {}}
    for m in METHODS:
        recs = [r for r in stored_recs.values()]
        out["stored"][m] = {
            "documents": len(recs),
            "failed": sum(1 for r in recs if r.get(m) is None),
            "bytes_median": med([r.get(f"{m}_bytes") for r in recs]),
            "bytes_p90": pct([r.get(f"{m}_bytes") for r in recs], 0.9),
            "bytes_max": max((r.get(f"{m}_bytes") or 0) for r in recs),
            "seconds_median": med([r.get(f"{m}_seconds") for r in recs]),
            "seconds_max": max((r.get(f"{m}_seconds") or 0) for r in recs),
        }
    for subset, keep in (
        ("all", lambda s: True),
        ("traceable", lambda s: s in traceable),
    ):
        res = {}
        for tool in sorted({r["tool"] for r in rows}):
            rs = [r for r in rows if r["tool"] == tool and keep(r["slug"])]
            entry = {"n": len(rs)}
            for m in METHODS:
                c = [ident(r, m) for r in rs]
                xs = [r.get(m) or {} for r in rs]
                entry[m] = {
                    "right": c.count("right"),
                    "wrong": c.count("wrong"),
                    "none": c.count("none"),
                    "own_median": med([x.get("own") for x in xs]),
                    "own_p10": pct([x.get("own") for x in xs], 0.1),
                    "best_wrong_median": med([x.get("best_wrong") for x in xs]),
                    "best_wrong_max": max((x.get("best_wrong") or 0) for x in xs)
                    if xs
                    else None,
                    "fingerprint_s_median": med([x.get("fingerprint_s") for x in xs]),
                    "fingerprint_s_max": max((x.get("fingerprint_s") or 0) for x in xs)
                    if xs
                    else None,
                    "score_s_median": med([x.get("score_s") for x in xs]),
                    "errors": sum(1 for x in xs if "error" in x),
                }
            b_e = [
                "right"
                if ident(r, "layout") == "right"
                or (ident(r, "layout") == "none" and e_traces(r))
                else ("wrong" if ident(r, "layout") == "wrong" else "none")
                for r in rs
            ]
            entry["layout_then_candidates"] = {
                k: b_e.count(k) for k in ("right", "wrong", "none")
            }
            entry["candidates_alone"] = sum(1 for r in rs if e_traces(r))
            b_d = [
                "right"
                if ident(r, "layout") == "right"
                or (ident(r, "layout") == "none" and ident(r, "render") == "right")
                else (
                    "wrong"
                    if "wrong" in (ident(r, "layout"),)
                    or (ident(r, "layout") == "none" and ident(r, "render") == "wrong")
                    else "none"
                )
                for r in rs
            ]
            entry["layout_then_render"] = {
                k: b_d.count(k) for k in ("right", "wrong", "none")
            }
            entry["peak_mb_median"] = med([r.get("peak_mb") for r in rs])
            entry["peak_mb_max"] = (
                max((r.get("peak_mb") or 0) for r in rs) if rs else None
            )
            res[tool] = entry
        out["by_tool" if subset == "all" else "subsets"][subset] = res
    out["traceable_documents"] = len(traceable)
    out["plausible_threshold"] = identify.PLAUSIBLE
    (OUT / "summary.json").write_text(json.dumps(out, indent=1))

    lines = [
        "# X18 summary",
        "",
        f"Stored originals: {len(stored_recs)}; traceable subset: {len(traceable)}.",
        "",
    ]
    lines += [
        "| method | stored bytes median / p90 / max | encrypt-time seconds median / max | failed |",
        "|---|---|---|---|",
    ]
    for m in METHODS:
        s = out["stored"][m]
        lines.append(
            f"| {m} | {s['bytes_median']} / {s['bytes_p90']} / {s['bytes_max']} | "
            f"{s['seconds_median']} / {s['seconds_max']} | {s['failed']} |"
        )
    for subset in ("all", "traceable"):
        res = out["by_tool"]["all"] if subset == "all" else out["subsets"]["traceable"]
        lines += [
            "",
            f"## {subset} documents (right / wrong / none)",
            "",
            "| tool | n | (b) layout | (d) render | (b) then (e) | (e) alone | (b) then (d) | own score (b) / (d), median (p10) | best wrong (b) / (d), max | leak fingerprint s (b) / (d), median / max |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for tool, e in res.items():
            L, R = e["layout"], e["render"]
            f3 = lambda d: f"{d['right']} / {d['wrong']} / {d['none']}"  # noqa: E731
            lines.append(
                f"| {tool} | {e['n']} | {f3(L)} | {f3(R)} | {f3(e['layout_then_candidates'])} | "
                f"{e['candidates_alone']} | {f3(e['layout_then_render'])} | "
                f"{L['own_median']} ({L['own_p10']}) / {R['own_median']} ({R['own_p10']}) | "
                f"{L['best_wrong_max']} / {R['best_wrong_max']} | "
                f"{L['fingerprint_s_median']} / {L['fingerprint_s_max']}; "
                f"{R['fingerprint_s_median']} / {R['fingerprint_s_max']} |"
            )
    (OUT / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "stage",
        choices=["stored", "leaks", "summarize", "all", "stored-one", "leaks-one"],
    )
    ap.add_argument("slug", nargs="?")
    args = ap.parse_args()
    (OUT / "stored").mkdir(parents=True, exist_ok=True)
    if args.stage == "stored-one":
        stored_one(args.slug)
    elif args.stage == "leaks-one":
        leaks_one(args.slug)
    elif args.stage == "all":
        stored(args)
        leaks(args)
        summarize(args)
    else:
        {"stored": stored, "leaks": leaks, "summarize": summarize}[args.stage](args)


if __name__ == "__main__":
    main()
