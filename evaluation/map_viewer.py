"""Viewer of one shaping map on the RMS study's 30 documents (same files, pages and seeds).

Each page is rendered three ways: the original, the current watermark (0.05 pt, Eq 12, on
every coordinate) and one X15 map, by number (default 8, map A: every class at 0.15 pt RMS,
regular line spacing at 0.1; judged by the user on 2026-11-13; map 9, the preliminary
version's map, adds glyph baselines at 0.05). Displacements are seeded, no keys, as in `rms_study.py`: one
watermark-shaped draw per coordinate (N(0, 1) times sqrt(chi2_{2l}/(2l)), l = 8), the
same draw for both versions, scaled per coordinate by its class's amplitude (X15's
classes, `TD` x values as their own class), not renormalized: what a real copy looks like.
Then `signal.inject` (chains with error feedback, C7). Since C14 (2026-12-07) the baseline
zeros (`Td` ty written 0) keep their 0 and draw nothing, as a client writes them, so renders
made before differ on glyph-positioned documents (the draws of the other values shift too).

Saved in build/perceptual-render/map-viewer/ (map 8; map-viewer-<n>/ for map n): study.json (per document: the measured RMS
on the page per class and overall, the class shares), the renders (f<NN>-{orig,base,map}
.png at 100% and -2x.png at 200%) and viewer.html, whose answers export as
map-answers-<n>.json.

    uv run python evaluation/map_viewer.py [--map 9] [--only f05 f17 f20]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402

import rms_study  # noqa: E402
import shaping_maps  # noqa: E402
from common import ROOT, SIGMA_W, log  # noqa: E402

BASE = ROOT / "build" / "perceptual-render"
DEFAULT_MAP = "8"  # map A, judged by the user on 2026-11-13 (map-viewer/)


def map_named(number: str) -> str:
    """The X15 map whose name starts with this number ("8", "9", ...)."""
    names = [n for n in shaping_maps.MAPS if n.split()[0] == number]
    if len(names) != 1:
        raise SystemExit(f"no X15 map numbered {number}: {list(shaping_maps.MAPS)}")
    return names[0]


def out_dir(number: str) -> Path:
    """map-viewer/ for map 8 (the first check), map-viewer-<n>/ for the others."""
    return BASE / ("map-viewer" if number == DEFAULT_MAP else f"map-viewer-{number}")


def build(number: str = DEFAULT_MAP, only: list[str] | None = None) -> dict:
    from ldw import signal

    import perceptual

    map_name = map_named(number)
    MAP = shaping_maps.MAPS[map_name]
    OUT = out_dir(number)
    OUT.mkdir(parents=True, exist_ok=True)
    prior = json.loads((rms_study.OUT / "study.json").read_text())
    study = {"map": map_name, "amplitudes": MAP, "documents": []}
    for d in prior["documents"]:
        if only and d["id"] not in only:
            continue
        fid, name, page = d["id"], d["name"], d["page"]
        done = OUT / f"{fid}.json"  # resumable: one finished document per file
        if done.exists():
            study["documents"].append(json.loads(done.read_text()))
            continue
        pdf = rms_study.load(name, d["source"] == "wild")
        values = signal.signal_values(pdf)
        _v, pages, _cls, _info = perceptual.classify(pdf)
        cls = shaping_maps.classes_of(pdf)
        # As the client writes since C14 (2026-12-07): the baseline zeros keep
        # their 0, so only the Signal values move (cls is over the whole walk)
        syntax, manifest, sig = signal.split(pdf)
        slots = signal.signal_slots(manifest)
        z = rms_study.draw(len(sig), d["seed"])
        on = np.array([p == page for p in pages])
        orig = np.array([v.point for v in values])
        rms_study.save(pdf, page, OUT / f"{fid}-orig.png", 96)
        rms_study.save(pdf, page, OUT / f"{fid}-orig-2x.png", 192)
        measured = {}
        for label, amp in (("base", np.full(len(sig), SIGMA_W)),
                           ("map", np.array([MAP[cls[i]] for i in slots]))):  # fmt: skip
            copy = signal.inject(syntax, manifest, list(np.array(sig) + amp * z))
            r = np.array([v.point for v in signal.signal_values(copy)]) - orig
            per = {c: float(np.sqrt(np.mean(r[on & (np.array(cls) == c)] ** 2)))
                   for c in sorted(set(np.array(cls)[on]))}  # fmt: skip
            measured[label] = {"page_rms": float(np.sqrt(np.mean(r[on] ** 2))),
                               "max_abs": float(np.max(np.abs(r[on]))), "per_class": per}  # fmt: skip
            rms_study.save(copy, page, OUT / f"{fid}-{label}.png", 96)
            rms_study.save(copy, page, OUT / f"{fid}-{label}-2x.png", 192)
        rec = {"id": fid, "name": name, "family": d["family"], "page": page,
               "measured": measured}  # fmt: skip
        done.write_text(json.dumps(rec, indent=1))
        study["documents"].append(rec)
        log(f"map viewer {fid}: {name} page {page + 1}, map RMS "
            f"{measured['map']['page_rms']:.3f} pt")  # fmt: skip
    (OUT / "study.json").write_text(json.dumps(study, indent=1))
    ids = [d["id"] for d in study["documents"]]
    label = "Map " + number
    html = (
        (HERE / "map_viewer.html")
        .read_text()
        .replace("__IDS__", json.dumps(ids))
        .replace("__LABEL__", label)
        .replace("__DESC__", f"{label} = X15's map {map_name!r}")
        .replace("__KEY__", f"map-viewer-answers-{number}")
    )
    (OUT / "viewer.html").write_text(html)
    return study


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--map", default=DEFAULT_MAP, help="X15 map number (default 8)")
    ap.add_argument("--only", nargs="+", help="document ids (f01 ... f30) to render")
    args = ap.parse_args()
    build(args.map, args.only)
    print(out_dir(args.map) / "viewer.html")
