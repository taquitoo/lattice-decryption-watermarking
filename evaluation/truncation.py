"""Partial leaks (DECISIONS.md D18): a small design study cited by D18.

A leak whose content streams are intact but which lost or gained content has
no stored document's walk count (D16, C14: M plus the baseline zeros); D18
aligns it with the stored documents by slot shapes and traces it on the
agreeing aligned values. Two parts:

    uv run python evaluation/truncation.py trace        # A: production, corpus + PIC.pdf
    uv run python evaluation/truncation.py candidates   # B: k in a realistic store
    uv run python evaluation/truncation.py summarize    # tables -> summary.json/.md

A (trace): a production store (N = 2^15) with 5 users and every corpus PDF
plus PIC.pdf encrypted; the leaker's copy of each is cut by 10, 25, 50 and
75% of its pages from the end, by its last text block (the last BT ... ET of
its last page with text), by one middle page, and extended by one page of
another corpus document (from the leaker's own copy of it) in its middle; each variant is traced with the
default epsilon (1e-6). Recorded: traced or not, the leaker's margin (best
domain score over its threshold), the candidates k and the traces run, false
accusations, the aligned values, time.

B (candidates, key-free): the slot shapes and Signals of X17's 159 originals
(build/evaluation/x17/docs/<slug>/original.pdf) form the store; every X17
leak and six partial versions of every X17 leaker copy (the cuts above but
the inserted page) are scored against all of them. Recorded per leak: the
originals with its walk count (D16's candidates, in the "fingerprint" field
of the output: if the leak's own document is among them it takes D16's
route; otherwise D18's second round aligns it with the rest), and every other original's
agreement
above 0, so the candidates (agreement >= M_min for 5 users at 1e-6) and their
number k can be read off. A stored document that cannot reach M_min (fewer
than M_min of its slots have a leak slot with the same token within AGREE_PT,
an upper bound on any agreement) is skipped without aligning: exact,
it cannot be a candidate, but its agreement (below M_min) is not recorded.

Every process runs alone, with its address space capped at TRUNC_MEM_GB
(default 3.5) GB: X17's outlined leaks (gs-nooutputfonts) can exhaust the
memory of a 7 GB machine on main's signal.read, which keeps every parsed
operator, so they are skipped (recorded), and any other leak that hits the
cap is recorded as skipped too. Output in build/evaluation/truncation/
(git-ignored; TRUNC_BUILD sets another build folder, e.g. the main
checkout's when run from a worktree); wild-corpus files and anything derived from them stay under
build/ (F13), and the output holds identifiers and aggregates only.
"""

from __future__ import annotations

import argparse
import bisect
import io
import json
import math
import os
import resource
import statistics
import sys
import time
import warnings
from collections import Counter
from pathlib import Path

import pikepdf

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / "middleware"))

from ldw import (  # noqa: E402
    NoAccusation,
    Payload,
    Store,
    align,
    decrypt_document,
    encrypt_document,
    signal,
    trace_document,
)

# The build folder: TRUNC_BUILD, e.g. the main checkout's from a worktree
BUILD = Path(os.environ.get("TRUNC_BUILD", REPO / "build"))
OUT = BUILD / "evaluation" / "truncation"
X17 = BUILD / "evaluation" / "x17"
USERS = [f"u{i}" for i in range(5)]
EPSILON = 1e-6
WIDTH = 8
CUTS = (0.10, 0.25, 0.50, 0.75)
SKIP_TOOLS = {"gs-nooutputfonts"}  # outlined text: memory (see above)


def log(*args) -> None:
    print(time.strftime("%H:%M:%S"), *args, file=sys.stderr, flush=True)


def cap_memory() -> None:
    limit = int(float(os.environ.get("TRUNC_MEM_GB", "3.5")) * 2**30)
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


# ------------------------------------------------------------ edits ---


def _save(pdf: pikepdf.Pdf) -> bytes:
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue()


def page_count(data: bytes) -> int:
    with pikepdf.open(io.BytesIO(data)) as pdf:
        return len(pdf.pages)


def drop_pages(data: bytes, indices) -> bytes:
    with pikepdf.open(io.BytesIO(data)) as pdf:
        for i in sorted(indices, reverse=True):
            del pdf.pages[i]
        return _save(pdf)


def drop_last_text_block(data: bytes) -> bytes | None:
    """The last BT ... ET block of the last page that has one, removed (on a
    page with a single content stream); None if there is none."""
    with pikepdf.open(io.BytesIO(data)) as pdf:
        for page in reversed(pdf.pages):
            ins = list(pikepdf.parse_content_stream(page))
            ops = [str(i.operator) for i in ins]
            if "ET" not in ops:
                continue
            end = len(ops) - 1 - ops[::-1].index("ET")
            if "BT" not in ops[:end]:
                continue
            start = end - ops[end::-1].index("BT")
            page.obj.Contents = pdf.make_stream(
                pikepdf.unparse_content_stream(ins[:start] + ins[end + 1 :])
            )
            return _save(pdf)
    return None


def insert_page(data: bytes, donor: bytes) -> bytes:
    """The donor's first page inserted in the middle of data."""
    with pikepdf.open(io.BytesIO(data)) as pdf, pikepdf.open(io.BytesIO(donor)) as d:
        n = len(pdf.pages)
        if n // 2 >= n:
            pdf.pages.append(d.pages[0])
        else:
            pdf.pages.insert(n // 2, d.pages[0])
        return _save(pdf)


def variants(copy: bytes, donor: bytes | None = None):
    """(name, pages removed or None, edited bytes) for every partial version
    of a copy that exists for its page count."""
    n = page_count(copy)
    for frac in CUTS:
        k = math.floor(frac * n)
        if 0 < k < n:
            yield f"cut-{round(frac * 100)}%", k, drop_pages(copy, range(n - k, n))
    block = drop_last_text_block(copy)
    if block is not None:
        yield "last-text-block", None, block
    if n >= 3:
        yield "middle-page-deleted", 1, drop_pages(copy, [n // 2])
    if donor is not None:
        yield "page-inserted", None, insert_page(copy, donor)


def growth(k: int, n: int = len(USERS), epsilon: float = EPSILON) -> float:
    """Threshold factor of tracing at epsilon/k instead of epsilon (each
    domain at half): sqrt(ln(2kn/eps) / ln(2n/eps))."""
    return math.sqrt(math.log(2 * k * n / epsilon) / math.log(2 * n / epsilon))


# ------------------------------------------------------------ part A ---


def documents() -> list[tuple[str, Path]]:
    docs = [(p.stem, p) for p in sorted((REPO / "corpus" / "pdf").glob("*.pdf"))]
    return docs + [("PIC", REPO / "docs" / "PIC.pdf")]


def prepare_store() -> tuple[Store, dict]:
    path = OUT / "store"
    index_path = OUT / "documents.json"
    if index_path.is_file():
        return Store(path), json.loads(index_path.read_text())
    store = Store.create(path, {})  # production parameters
    for u in USERS:
        store.add_user(u)
    index = {}
    for i, (name, pdf) in enumerate(documents()):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            payload = encrypt_document(store, pdf.read_bytes(), pdf.name)
        leaker = USERS[i % len(USERS)]
        copy = decrypt_document(
            Payload.from_bytes(payload.to_bytes()), store.credential(leaker)
        )
        (OUT / "copies").mkdir(parents=True, exist_ok=True)
        (OUT / "copies" / f"{name}.pdf").write_bytes(copy)
        (OUT / "payloads").mkdir(parents=True, exist_ok=True)
        (OUT / "payloads" / f"{name}.ldw").write_bytes(payload.to_bytes())
        index[name] = {
            "doc_id": payload.doc_id.hex,
            "leaker": leaker,
            "M": signal.count(pdf.read_bytes()),
            "pages": page_count(pdf.read_bytes()),
            "warnings": [str(w.message)[:80] for w in caught] or None,
        }
        log(f"encrypted {name}: M = {index[name]['M']}, leaker {leaker}")
    index_path.write_text(json.dumps(index, indent=1))
    return store, index


def margin(result, user: str) -> float | None:
    if user not in result.scores:
        return None
    best = result.scores[user] / result.threshold
    if result.operand_scores is not None:
        best = max(best, result.operand_scores[user] / result.operand_threshold)
    return best


def run_trace(args) -> None:
    cap_memory()
    OUT.mkdir(parents=True, exist_ok=True)
    store, index = prepare_store()
    path = OUT / "trace.jsonl"
    done = set()
    if path.is_file():
        for line in path.read_text().splitlines():
            r = json.loads(line)
            done.add((r["doc"], r["variant"]))
    names = list(index)
    with path.open("a") as out:
        for i, name in enumerate(names):
            info = index[name]
            copy = (OUT / "copies" / f"{name}.pdf").read_bytes()
            # the inserted page comes from the leaker's own copy of the next
            # document: a leaker holds only their own copies
            donor_name = names[(i + 1) % len(names)]
            donor = decrypt_document(
                Payload.from_bytes(
                    (OUT / "payloads" / f"{donor_name}.ldw").read_bytes()
                ),
                store.credential(info["leaker"]),
            )
            todo = [("intact", None, copy), *variants(copy, donor)]
            for variant, removed, leak in todo:
                if (name, variant) in done:
                    continue
                row = {
                    "doc": name,
                    "variant": variant,
                    "pages": info["pages"],
                    "pages_removed": removed,
                    "M": info["M"],
                    "leak_values": signal.count(leak),
                    "leaker": info["leaker"],
                }
                if variant == "page-inserted":
                    row["donor"] = donor_name
                start = time.time()
                try:
                    result = trace_document(store, leak, epsilon=EPSILON)
                except (ValueError, MemoryError) as e:
                    row.update(status="error", error=str(e)[:200])
                else:
                    if isinstance(result, NoAccusation):
                        traced = len(result.results)
                        row.update(
                            status="no-accusation",
                            k=len(result.candidates),
                            traces=traced,
                            route="aligned"
                            if any(
                                r.aligned is not None for r in result.results.values()
                            )
                            else "count",
                            accused=[],
                            false_accusations=0,
                            aligned=max(
                                (r.aligned or 0) for r in result.results.values()
                            ),
                            right_document_candidate=info["doc_id"]
                            in result.candidates,
                            margin=(
                                margin(result.results[info["doc_id"]], info["leaker"])
                                if info["doc_id"] in result.results
                                else None
                            ),
                        )
                    else:
                        k = len(result.candidates)
                        row.update(
                            status="traced"
                            if info["leaker"] in result.accused
                            else "not-traced",
                            k=k,
                            traces=len(result.identification.traced)
                            if result.identification is not None
                            else k,
                            right_document=result.doc_id == info["doc_id"],
                            traced_via=None
                            if result.doc_id == info["doc_id"]
                            else next(
                                (
                                    n
                                    for n, d in index.items()
                                    if d["doc_id"] == result.doc_id
                                ),
                                result.doc_id,
                            ),
                            accused=result.accused,
                            false_accusations=len(
                                [u for u in result.accused if u != info["leaker"]]
                            ),
                            aligned=result.aligned,
                            margin=margin(result, info["leaker"]),
                            threshold=result.threshold,
                            operand_threshold=result.operand_threshold,
                            untraceable=result.untraceable,
                        )
                row["seconds"] = round(time.time() - start, 2)
                out.write(json.dumps(row) + "\n")
                out.flush()
                log(name, variant, row["status"], row.get("margin"), row["seconds"])


# ------------------------------------------------------------ part B ---


def x17_documents() -> dict:
    return json.loads((X17 / "manifest.json").read_text())["docs"]


def load_originals(docs: dict) -> tuple[dict, list[dict]]:
    """slug -> (shapes, values, manifest, walk count, token targets: the
    Signal values, offsets added, by token; baseline zeros, C14, left out)."""
    originals, skipped = {}, []
    for slug in sorted(docs):
        pdf = (X17 / docs[slug]["dir"] / "original.pdf").read_bytes()
        try:
            shapes = signal.shapes(pdf)
            _, manifest, values = signal.split(pdf)
            walk = signal.walk_count(manifest)
        except MemoryError:
            skipped.append({"slug": slug, "reason": "memory"})
            continue
        offsets = signal.manifest_offsets(manifest)
        targets: dict[str, list[float]] = {}
        flat = [t for s in shapes["streams"] for t in s["tokens"]]
        for k, w in enumerate(signal.signal_slots(manifest)):
            targets.setdefault(flat[w], []).append(values[k] + offsets[k])
        originals[slug] = (shapes, values, manifest, walk, targets)
    log(f"{len(originals)} originals loaded, {len(skipped)} skipped")
    return originals, skipped


def upper_bound(targets: dict, leak_values: dict) -> int:
    """Stored slots with a leak slot of the same token within AGREE_PT: at
    least the agreement, whatever the alignment."""
    n = 0
    for t, ts in targets.items():
        vs = leak_values.get(t)
        if not vs:
            continue
        for x in ts:
            k = bisect.bisect_left(vs, x - align.AGREE_PT)
            n += k < len(vs) and vs[k] <= x + align.AGREE_PT
    return n


def score_leak(leak: bytes, originals: dict, m_min: float) -> dict:
    layout = signal.read(leak)
    # D16's route: the originals with the leak's walk count are traced
    # first; if none accuses, the leak is aligned with the rest (D18's
    # second round), so their scores are recorded too
    matches = [s for s, o in originals.items() if o[3] == len(layout.positions)]
    shapes = signal.shapes(leak)
    leak_values: dict[str, list[float]] = {}
    flat = (t for s in shapes["streams"] for t in s["tokens"])
    for t, v in zip(flat, layout.positions):
        leak_values.setdefault(t, []).append(v)
    for vs in leak_values.values():
        vs.sort()
    scores = {}
    for slug, (stored, values, manifest, _, targets) in originals.items():
        if slug in matches or upper_bound(targets, leak_values) < m_min:
            continue
        good = align.agreeing(
            align.align(stored, shapes), layout.positions, values, manifest
        )
        if good:
            scores[slug] = len(good)
    return {"values": len(layout.positions), "fingerprint": matches, "scores": scores}


def m_min_of(n: int, epsilon: float, width: int) -> float:
    """M_min, the tracing floor (D5, D18): (1 + 1/l) 2 ln(n / epsilon), as
    ldw.trace.tracing_floor computes it from a store's engine."""
    return (1 + 1 / width) * 2 * math.log(n / epsilon)


def run_candidates(args) -> None:
    cap_memory()
    OUT.mkdir(parents=True, exist_ok=True)
    docs = x17_documents()
    m_min = m_min_of(len(USERS), EPSILON, WIDTH)
    originals, skipped = load_originals(docs)
    (OUT / "originals-skipped.json").write_text(json.dumps(skipped, indent=1))
    path = OUT / "candidates.jsonl"
    done = set()
    if path.is_file():
        for line in path.read_text().splitlines():
            r = json.loads(line)
            done.add((r["doc"], r["leak"]))
    with path.open("a") as out:
        for slug in sorted(docs):
            d = X17 / docs[slug]["dir"]
            leaks = []
            for f in sorted((d / "leaks").glob("*.pdf")):
                leaks.append((f"tool:{f.stem}", f))
            copy = d / f"copy-{docs[slug]['leaker']}.pdf"
            leaks.append(("copy", copy))
            for name, f in leaks:
                if name == "copy":
                    todo = [(name, None)]
                    try:
                        todo += [
                            (f"cut:{v}", data)
                            for v, _, data in variants(f.read_bytes())
                        ]
                    except (MemoryError, pikepdf.PdfError) as e:
                        out.write(
                            json.dumps(
                                {
                                    "doc": slug,
                                    "leak": "cut:*",
                                    "status": "skipped",
                                    "reason": type(e).__name__,
                                }
                            )
                            + "\n"
                        )
                else:
                    todo = [(name, None)]
                for leak_name, data in todo:
                    if (slug, leak_name) in done:
                        continue
                    row = {"doc": slug, "leak": leak_name}
                    if leak_name.removeprefix("tool:") in SKIP_TOOLS:
                        row.update(status="skipped", reason="outlined (memory)")
                    else:
                        start = time.time()
                        try:
                            leak = data if data is not None else f.read_bytes()
                            row.update(
                                status="ok", **score_leak(leak, originals, m_min)
                            )
                        except MemoryError:
                            row.update(status="skipped", reason="memory cap")
                        except (pikepdf.PdfError, ValueError) as e:
                            row.update(status="error", reason=str(e)[:120])
                        row["seconds"] = round(time.time() - start, 2)
                    out.write(json.dumps(row) + "\n")
                    out.flush()
                    log(slug, leak_name, row["status"], row.get("seconds"))


# ------------------------------------------------------------ summary ---


def _q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))] if xs else None


def summarize(args) -> None:
    out: dict = {}
    m_min = m_min_of(len(USERS), EPSILON, WIDTH)
    out["m_min"] = round(m_min, 1)
    path = OUT / "trace.jsonl"
    if path.is_file():
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        table = {}
        for r in rows:
            v = table.setdefault(
                r["variant"],
                {
                    "leaks": 0,
                    "traced": 0,
                    "false_accusations": 0,
                    "margins": [],
                    "k": [],
                    "traces": [],
                    "seconds": [],
                    "not_traced": [],
                },
            )
            v["leaks"] += 1
            v["traced"] += r["status"] == "traced"
            v["false_accusations"] += r.get("false_accusations", 0)
            if r.get("margin") is not None:
                v["margins"].append(r["margin"])
            if r["status"] != "traced":
                v["not_traced"].append(f"{r['doc']} ({r['status']}, M={r['M']})")
            elif r.get("traced_via"):
                v["not_traced"].append(f"{r['doc']} traced via {r['traced_via']}")
            v["k"].append(r.get("k"))
            v["traces"].append(r.get("traces"))
            v["seconds"].append(r["seconds"])
        for v in table.values():
            m = v.pop("margins")
            v["margin_min"] = round(min(m), 2) if m else None
            v["margin_median"] = round(statistics.median(m), 2) if m else None
            ks = [k for k in v.pop("k") if k is not None]
            v["k_max"] = max(ks) if ks else None
            ts = [t for t in v.pop("traces") if t is not None]
            v["traces_max"] = max(ts) if ts else None
            s = v.pop("seconds")
            v["seconds_median"] = round(statistics.median(s), 2)
        out["trace"] = table
        out["trace_rows"] = rows
    path = OUT / "candidates.jsonl"
    if path.is_file():
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        kinds: dict = {}
        for r in rows:
            kind = r["leak"].split(":")[0] if ":" in r["leak"] else r["leak"]
            label = r["leak"] if kind == "cut" else kind
            k = kinds.setdefault(
                label,
                {
                    "leaks": 0,
                    "skipped": 0,
                    "error": 0,
                    "fingerprint": 0,
                    "second_round": 0,
                    "k": Counter(),
                    "right_in_candidates": 0,
                    "right_first": 0,
                },
            )
            k["leaks"] += 1
            if r["status"] != "ok":
                k[r["status"] if r["status"] == "error" else "skipped"] += 1
                continue
            if r["doc"] in r["fingerprint"]:
                k["fingerprint"] += 1  # traced in the same-count round
                continue
            # The same-count round (if any) traces other documents only: the
            # alignment round's candidates decide (D18, sequential)
            k["second_round"] += bool(r["fingerprint"])
            cands = sorted(
                ((s, d) for d, s in r["scores"].items() if s >= m_min), reverse=True
            )
            k["k"][len(cands)] += 1
            if any(d == r["doc"] for _, d in cands):
                k["right_in_candidates"] += 1
            if cands and cands[0][1] == r["doc"]:
                k["right_first"] += 1
        for k in kinds.values():
            dist = k["k"]
            k["k"] = {str(a): b for a, b in sorted(dist.items())}
            ks = [a for a, b in dist.items() for _ in range(b)]
            k["k_median"] = _q(ks, 0.5)
            k["k_p90"] = _q(ks, 0.9)
            k["k_max"] = max(ks) if ks else None
            k["growth_at_k_max"] = round(growth(k["k_max"]), 3) if ks else None
        out["candidates"] = kinds
        out["skipped"] = [
            {"doc": r["doc"], "leak": r["leak"], "reason": r.get("reason")}
            for r in rows
            if r["status"] == "skipped"
        ]
        out["growth"] = {
            str(k): round(growth(k), 3) for k in (1, 2, 5, 10, 20, 50, 159)
        }
    (OUT / "summary.json").write_text(json.dumps(out, indent=1))
    (OUT / "summary.md").write_text(markdown(out))
    print(markdown(out))


def markdown(s: dict) -> str:
    lines = [f"M_min = {s['m_min']} (5 users, epsilon = 1e-6)", ""]
    if "trace" in s:
        lines += [
            "| variant | leaks | traced | false acc. | margin min | margin median "
            "| k max | traces max | s median | not traced, or traced via another document |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for name, v in s["trace"].items():
            lines.append(
                f"| {name} | {v['leaks']} | {v['traced']} | {v['false_accusations']} "
                f"| {v['margin_min']} | {v['margin_median']} | {v['k_max']} "
                f"| {v['traces_max']} | {v['seconds_median']} "
                f"| {'; '.join(v['not_traced'])} |"
            )
        lines.append("")
    if "candidates" in s:
        lines += [
            "| leak | leaks | skipped | errors | own count (same-count round) "
            "| second round (another document's count) | k distribution "
            "| median | p90 | max | right doc a candidate | right doc first "
            "| growth at max |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for name, k in s["candidates"].items():
            lines.append(
                f"| {name} | {k['leaks']} | {k['skipped']} | {k['error']} "
                f"| {k['fingerprint']} | {k['second_round']} | {k['k']} "
                f"| {k['k_median']} | {k['k_p90']} "
                f"| {k['k_max']} | {k['right_in_candidates']} | {k['right_first']} "
                f"| {k['growth_at_k_max']} |"
            )
        lines += ["", f"Threshold growth by k: {s['growth']}"]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="stage", required=True)
    sub.add_parser("trace").set_defaults(func=run_trace)
    sub.add_parser("candidates").set_defaults(func=run_candidates)
    sub.add_parser("summarize").set_defaults(func=summarize)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
