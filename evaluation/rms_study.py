"""Blind RMS visibility study: is a displacement's RMS alone a usable visual reference?

For each of about 30 documents (the corpus and wild files from X11's per-family subset)
one page is rendered at six uniform displacement levels, 0, 0.05, 0.1, 0.15, 0.2 and
0.25 pt RMS, every coordinate moving. The user picks, per document, the largest level a
reader would accept (read alone; the original can be opened for comparison). The
versions are shown in increasing order as A-F with the values hidden.

Displacements are seeded, no keys: `signal.split`, a draw per coordinate shaped like the
watermark (Gaussian given a chi-square_{2l}/(2l) variance, l = 8: kurtosis 3(1 + 1/l)),
the same draw at every level, normalized so the RMS over the rendered page's coordinates
is exactly the level, then `signal.inject` (chains with error feedback, C7).

Saved (raw, for any later analysis) in build/perceptual-render/rms-study/: study.json
(per document: source, family, page, seed, the levels, page features: coordinates on the
page, class shares on the page, k (units) quantiles, common line step), the renders
(f<NN>-<A-F>.png at 100% and f<NN>-<A-F>-2x.png at 200%, f<NN>-orig*.png) and
viewer.html, whose answers are exported as rms-answers.json.

    uv run python evaluation/rms_study.py
"""

from __future__ import annotations

import json
import random
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import numpy as np  # noqa: E402

import perceptual  # noqa: E402
import snapping  # noqa: E402
from common import ROOT, log  # noqa: E402

OUT = ROOT / "build" / "perceptual-render" / "rms-study"
LEVELS = [0.0, 0.05, 0.1, 0.15, 0.2, 0.25]  # pt RMS
LETTERS = "ABCDEF"
CORPUS = ["latex-article", "xelatex-cjk", "lualatex-a0", "writer-report", "chromium-page",
          "reportlab-integer", "gs-redistilled", "cairo-slides", "PIC"]  # fmt: skip
WILD_COUNT = 21
EXCLUDED_FAMILIES = {"scanner-ocr"}  # image-only scans: nothing moves
SEED = 20261112
L = 8  # width: the watermark's chi-square_{2l} variance


def wild_documents() -> list[tuple[str, str]]:
    """(file, family): WILD_COUNT families of X11's per-family subset, seeded."""
    chosen = json.loads(snapping.WILD_SUBSET.read_text())
    families = sorted(f for f in chosen if f not in EXCLUDED_FAMILIES)
    pick = random.Random(SEED).sample(families, WILD_COUNT)
    return [(chosen[f]["file"], f) for f in sorted(pick)]


def load(name: str, wild: bool) -> bytes:
    if not wild:
        return perceptual.document_pdf(name)
    sys.path.insert(0, str(ROOT / "corpus" / "wild"))
    import wildlib

    return wildlib.local_path(wildlib.data_dir(), name).read_bytes()


def draw(n: int, seed: int) -> np.ndarray:
    """Watermark-shaped standard draws: N(0, 1) times sqrt(chi2_{2l}/(2l))."""
    rng = np.random.default_rng(seed)
    return rng.standard_normal(n) * np.sqrt(rng.chisquare(2 * L, n) / (2 * L))


def features(values, cls, pages, page) -> dict:
    on = [i for i, p in enumerate(pages) if p == page]
    k = np.array([values[i].k for i in on])
    ys = sorted(
        {round(values[i].point, 3) for i in on if not perceptual._is_x(values[i])}
    )
    steps = [b - a for a, b in zip(ys, ys[1:]) if b - a > 0.5]
    common, _ = perceptual.common_steps(steps) if steps else ([], 0.0)
    shares = Counter(cls[i] for i in on)
    return {
        "coordinates_on_page": len(on),
        "coordinates_total": len(values),
        "class_shares_on_page": {c: n / len(on) for c, n in shares.items()},
        "k_quantiles": [float(q) for q in np.quantile(k, [0.1, 0.5, 0.9])]
        if len(k)
        else [],
        "common_line_steps": [float(s) for s in common[:3]],
    }


def save(doc: bytes, page: int, path: Path, dpi: int) -> None:
    import pymupdf

    pymupdf.open(stream=doc, filetype="pdf")[page].get_pixmap(dpi=dpi).save(path)


def build() -> dict:
    from ldw import signal

    OUT.mkdir(parents=True, exist_ok=True)
    docs = [(n, "corpus", None) for n in CORPUS]
    docs += [(f, "wild", fam) for f, fam in wild_documents()]
    order = list(range(len(docs)))
    random.Random(SEED + 1).shuffle(order)  # the viewer's order mixes sources
    study = {"levels": dict(zip(LETTERS, LEVELS)), "documents": []}
    for pos, di in enumerate(order):
        name, source, family = docs[di]
        fid = f"f{pos + 1:02d}"
        pdf = load(name, source == "wild")
        values = signal.signal_values(pdf)
        _v, pages, cls, _info = perceptual.classify(pdf)
        page = Counter(pages).most_common(1)[0][0]  # the page with most coordinates
        # As the client writes since C14: the baseline zeros keep their 0, so
        # the draw and the measured RMS are over the Signal values
        syntax, manifest, sig = signal.split(pdf)
        slots = signal.signal_slots(manifest)
        seed = SEED + 100 + di
        z = draw(len(sig), seed)
        on = np.array([pages[i] == page for i in slots])
        z /= np.sqrt(np.mean(z[on] ** 2))
        save(pdf, page, OUT / f"{fid}-orig.png", 96)
        save(pdf, page, OUT / f"{fid}-orig-2x.png", 192)
        for letter, level in zip(LETTERS, LEVELS):
            copy = signal.inject(syntax, manifest, list(np.array(sig) + level * z))
            # the written copy's displacement on the page (C7 rounding included)
            got = np.array([v.point for v in signal.signal_values(copy)])[slots]
            orig = np.array([v.point for v in values])[slots]
            rms = float(np.sqrt(np.mean((got - orig)[on] ** 2)))
            assert abs(rms - level) < 1e-3, (name, level, rms)
            save(copy, page, OUT / f"{fid}-{letter}.png", 96)
            save(copy, page, OUT / f"{fid}-{letter}-2x.png", 192)
        study["documents"].append({
            "id": fid, "name": name, "source": source, "family": family, "page": page,
            "seed": seed, **features(values, cls, pages, page),
        })  # fmt: skip
        log(f"rms study {fid}: {name} page {page + 1}")
    (OUT / "study.json").write_text(json.dumps(study, indent=1))
    ids = [d["id"] for d in study["documents"]]
    html = (
        (HERE / "rms_study_viewer.html").read_text().replace("__IDS__", json.dumps(ids))
    )
    (OUT / "viewer.html").write_text(html)
    return study


if __name__ == "__main__":
    build()
    print(OUT / "viewer.html")
