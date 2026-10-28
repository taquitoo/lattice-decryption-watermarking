"""Draw and pin the wild corpus sample (DECISIONS.md F13).

    uv run python corpus/wild/sample.py            # writes corpus/wild/sample.json
    uv run python corpus/wild/sample.py --dry-run  # only print the allocation

Only needed to change the sample: the committed sample.json is what fetch.py
and run.py use. Deterministic for a given SEED and metadata.

Source: SafeDocs CC-MAIN-2021-31-PDF-UNTRUNCATED (about 7.9 million PDFs from
a 2021 Common Crawl, in 7,933 ZIP shards of 1,000 files). Steps:

1. Download the pdfinfo table (metadata/pdfinfo-20230315.csv.gz, 329 MB, into
   the data folder) and count the producer families over the whole corpus
   (one row per file; the table has one row per URL).
2. The sampling frame: FRAME_SHARDS shards drawn with SEED. Their central
   directories (read by HTTP range requests, about 70 KB each) give every
   file's size; pdfinfo gives its producer, creator and pages. Files over
   MAX_SIZE are left out (disk budget).
3. Standard sample (STANDARD files): a quota per producer family by
   water-filling on its share of the whole corpus, at least FLOOR and at most
   CAP files per family (so Word and the Adobe PDF Library, a third of the
   corpus, do not crowd out the rest), then within a family a quota per
   (pages, size) cell proportional to its count, at least one file per cell
   while the quota lasts; files drawn at random within a cell.
4. Small sample (SMALL files): the same rule applied to the standard sample,
   so small is a subset of standard.
5. Pin: each sampled file is downloaded once (into the data folder, so a
   later fetch.py is a check only) and its SHA-256 recorded.
"""

from __future__ import annotations

import csv
import hashlib
import gzip
import json
import random
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from wildlib import (  # noqa: E402
    BASE,
    FAMILIES,
    PDFINFO,
    SAMPLE,
    USER_AGENT,
    data_dir,
    download,
    family,
    log,
    open_shard,
    shard_of,
)

SEED = 20261027
SHARDS = 7933  # 0000.zip .. 7932.zip
FRAME_SHARDS = 150  # about 150,000 files
MAX_SIZE = 30 * 2**20  # bytes
STANDARD = 2000
SMALL = 200
FLOOR = 0.01  # of the sample size, per family (when it has that many files)
CAP = 0.08  # of the sample size, per family

PAGE_BUCKETS = [(1, "1"), (5, "2-5"), (20, "6-20"), (100, "21-100")]
SIZE_BUCKETS = [(100_000, "<100KB"), (1_000_000, "100KB-1MB"), (10_000_000, "1-10MB")]


def _bucket(x: int | None, buckets, last: str) -> str:
    if x is None:
        return "?"
    for top, name in buckets:
        if x <= top:
            return name
    return last


def pages_bucket(pages: int | None) -> str:
    return _bucket(pages, PAGE_BUCKETS, ">100")


def size_bucket(size: int) -> str:
    return _bucket(size, SIZE_BUCKETS, ">10MB")


def _fetch_pdfinfo(root: Path) -> Path:
    path = root / "metadata" / PDFINFO
    if not path.exists():
        log(f"downloading {PDFINFO} (329 MB)")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        req = urllib.request.Request(
            f"{BASE}/metadata/{PDFINFO}", headers={"User-Agent": USER_AGENT}
        )
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        tmp.replace(path)
    return path


def _int(text: str) -> int | None:
    try:
        return int(text)
    except ValueError:
        return None


def read_pdfinfo(root: Path, frame: set[str]) -> tuple[Counter, dict[str, dict]]:
    """Family counts over the whole corpus, and the pdfinfo row of each file
    in the frame shards (cached in the data folder: the scan takes 2 min)."""
    # The cache key covers what it depends on: the frame and the families
    key = hashlib.sha256(json.dumps([SEED, FRAME_SHARDS, FAMILIES]).encode())
    cache = root / "metadata" / f"pdfinfo-frame-{key.hexdigest()[:12]}.json"
    if cache.exists():
        data = json.loads(cache.read_text())
        return Counter(data["population"]), data["rows"]
    path = _fetch_pdfinfo(root)
    csv.field_size_limit(1 << 26)
    population: Counter = Counter()
    rows: dict[str, dict] = {}
    seen: set[str] = set()
    log("reading pdfinfo")
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            name = row["file_name"]
            if name in seen:
                continue  # one row per URL: the same file again
            seen.add(name)
            fam = family(row["producer"], row["creator"], row["exit_value"])
            population[fam] += 1
            if shard_of(name) in frame:
                rows[name] = {
                    "family": fam,
                    "producer": row["producer"][:120],
                    "creator": row["creator"][:120],
                    "pages": _int(row["pages"]),
                }
    cache.write_text(json.dumps({"population": population, "rows": rows}))
    return population, rows


def central_directory(root: Path, shard: str) -> dict[str, int]:
    """File name -> size for one shard (cached)."""
    cache = root / "metadata" / "cd" / f"{shard}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    with open_shard(shard) as z:
        sizes = {i.filename: i.file_size for i in z.infolist() if not i.is_dir()}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(sizes))
    return sizes


def waterfill(
    avail: dict, weight: dict, budget: int, floor: int, cap: int | None
) -> dict:
    """Integer quotas q_k = min(avail_k, cap, max(min(floor, avail_k),
    floor(lam * weight_k))) (floor 0 if the floors alone exceed the budget),
    with lam the smallest value reaching the budget
    (or every available file if they do not reach it); the overshoot is taken
    back from the largest quotas above their floor."""
    keys = sorted(avail)
    if sum(min(floor, avail[k]) for k in keys) > budget:
        floor = 0  # more strata than files to draw: proportional only
    top = {k: min(avail[k], cap) if cap is not None else avail[k] for k in keys}

    def quotas(lam: float) -> dict:
        return {
            k: min(top[k], max(min(floor, avail[k]), int(lam * weight[k])))
            for k in keys
        }

    if sum(top.values()) <= budget:
        return top
    lo, hi = 0.0, float(budget) / min(w for w in weight.values() if w > 0) + 1
    for _ in range(100):
        mid = (lo + hi) / 2
        if sum(quotas(mid).values()) >= budget:
            hi = mid
        else:
            lo = mid
    q = quotas(hi)
    excess = sum(q.values()) - budget
    for k in sorted(keys, key=lambda k: (-q[k], k)):
        if excess <= 0:
            break
        if q[k] > min(floor, avail[k]):
            q[k] -= 1
            excess -= 1
    return q


def stratified(
    candidates: list[dict], population: Counter, budget: int, rng: random.Random
) -> list[dict]:
    by_family: dict[str, list[dict]] = defaultdict(list)
    for c in candidates:
        by_family[c["family"]].append(c)
    total = sum(population.values())
    weight = {f: population.get(f, 0) / total or 1e-9 for f in by_family}
    family_quota = waterfill(
        {f: len(v) for f, v in by_family.items()},
        weight,
        budget,
        max(1, round(FLOOR * budget)),
        max(1, round(CAP * budget)),
    )
    chosen = []
    for fam in sorted(by_family):
        cells: dict[tuple, list[dict]] = defaultdict(list)
        for c in by_family[fam]:
            cells[(pages_bucket(c["pages"]), size_bucket(c["size"]))].append(c)
        cell_quota = waterfill(
            {k: len(v) for k, v in cells.items()},
            {k: float(len(v)) for k, v in cells.items()},
            family_quota[fam],
            1,
            None,
        )
        for key in sorted(cells):
            members = sorted(cells[key], key=lambda c: c["file"])
            chosen += rng.sample(members, cell_quota[key])
    return sorted(chosen, key=lambda c: c["file"])


def dump(sample: dict) -> str:
    """sample.json's text: indented, with one line per file (a readable diff)."""
    head = {k: v for k, v in sample.items() if k != "files"}
    text = json.dumps(head, indent=1, ensure_ascii=False)[:-1].rstrip()
    rows = ",\n".join("  " + json.dumps(f, ensure_ascii=False) for f in sample["files"])
    return f'{text},\n "files": [\n{rows}\n ]\n}}\n'


def main() -> None:
    root = data_dir()
    rng = random.Random(SEED)
    frame = sorted(f"{s:04d}" for s in rng.sample(range(SHARDS), FRAME_SHARDS))
    population, rows = read_pdfinfo(root, set(frame))
    log(f"reading {len(frame)} central directories")
    with ThreadPoolExecutor(8) as pool:
        directories = dict(
            zip(frame, pool.map(lambda s: central_directory(root, s), frame))
        )
    candidates = []
    skipped = Counter()
    for shard in frame:
        for name, size in directories[shard].items():
            if not name.endswith(".pdf") or size == 0:
                skipped["empty or not a .pdf entry"] += 1
                continue
            if size > MAX_SIZE:
                skipped[f"over {MAX_SIZE >> 20} MB"] += 1
                continue
            meta = rows.get(name) or {
                "family": "no-metadata",
                "producer": "",
                "creator": "",
                "pages": None,
            }
            candidates.append({"file": name, "shard": shard, "size": size, **meta})
    log(f"frame: {len(candidates)} files, skipped {dict(skipped)}")

    standard = stratified(candidates, population, STANDARD, rng)
    small = {c["file"] for c in stratified(standard, population, SMALL, rng)}
    for name, rows_ in (
        ("standard", standard),
        ("small", small_rows := [c for c in standard if c["file"] in small]),
    ):
        log(
            f"{name}: {len(rows_)} files, {sum(c['size'] for c in rows_) / 1e9:.2f} GB, "
            f"families {dict(Counter(c['family'] for c in rows_).most_common())}"
        )
    if "--dry-run" in sys.argv:
        return
    log(f"pinning {len(standard)} files (downloading each once)")
    pinned = download(standard, root, verify=False)
    failed = {f: r["error"] for f, r in pinned.items() if "error" in r}
    if failed:
        log(f"{len(failed)} downloads failed, left out: {failed}")

    files = []
    for c in standard:
        if c["file"] in failed:
            continue
        files.append(
            {
                "file": c["file"],
                "shard": c["shard"],
                "sha256": pinned[c["file"]]["sha256"],
                "size": c["size"],
                "family": c["family"],
                # The creator is used for the family only, not pinned: it is
                # often an organization's or a person's name, not software
                "producer": c["producer"],
                "pages": c["pages"],
                "sizes": ["small", "standard"] if c["file"] in small else ["standard"],
            }
        )
    sample = {
        "source": "SafeDocs CC-MAIN-2021-31-PDF-UNTRUNCATED (Digital Corpora)",
        "url": BASE,
        "terms": (
            "Common Crawl terms of use and Digital Corpora's terms of use; the "
            "files remain their owners'. Research use, local only: never commit "
            "or redistribute a PDF (corpus/wild/README.md)."
        ),
        "generated": time.strftime("%Y-%m-%d"),
        "method": {
            "seed": SEED,
            "frame_shards": frame,
            "max_size": MAX_SIZE,
            "floor": FLOOR,
            "cap": CAP,
            "page_buckets": [b for _, b in PAGE_BUCKETS] + [">100", "?"],
            "size_buckets": [b for _, b in SIZE_BUCKETS] + [">10MB"],
            "frame_files": len(candidates),
            "frame_skipped": dict(skipped),
        },
        "population": dict(population.most_common()),
        "sizes": {
            "small": sum("small" in f["sizes"] for f in files),
            "standard": len(files),
        },
        "bytes": {
            "small": sum(f["size"] for f in files if "small" in f["sizes"]),
            "standard": sum(f["size"] for f in files),
        },
        "files": files,
    }
    SAMPLE.write_text(dump(sample))
    log(
        f"wrote {SAMPLE}: {sample['sizes']} files, "
        f"{sample['bytes']['standard'] / 1e9:.2f} GB standard"
    )


if __name__ == "__main__":
    main()
