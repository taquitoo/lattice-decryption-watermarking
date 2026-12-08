"""Write corpus/manifest.json from the PDFs in corpus/pdf/ (DECISIONS.md F7).

    uv run python corpus/manifest.py

For each PDF: its producer and source, the features it is meant to cover,
SHA-256, size and pages, and what the Signal traversal finds in it (count,
ciphertext blocks at N = 2^15, a summary of the units k, the fraction of
whole-number positions, coarse offsets, the decimals per operator class
that copies match, the structural fingerprint). The
tests (middleware/tests/test_corpus.py) check the committed PDFs against it,
so a change in the traversal that alters what a real document yields fails
loudly. Run after corpus/generate.py, and after any intended change to the
traversal (then review the diff).
"""

from __future__ import annotations

import hashlib
import io
import json
import math
from pathlib import Path

import pikepdf

from ldw import signal

ROOT = Path(__file__).resolve().parent
SLOTS_PER_BLOCK = 2**15 // 2  # production N = 2^15

DOCUMENTS = {
    "latex-article": {
        "producer": "pdflatex",
        "source": "src/latex-article.tex",
        "features": ["two columns", "tables", "rotated box", "reused Form XObject"],
    },
    "xelatex-cjk": {
        "producer": "xelatex",
        "source": "src/xelatex-cjk.tex",
        "features": ["CJK text", "mixed scripts", "table"],
    },
    "lualatex-a0": {
        "producer": "lualatex",
        "source": "src/lualatex-a0.tex",
        "features": ["large page (A0)", "coarse offsets", "three columns", "rotation"],
    },
    "writer-report": {
        "producer": "soffice",
        "source": "src/writer-report.fodt",
        "features": ["tables", "header and footer", "several pages"],
    },
    "chromium-page": {
        "producer": "chromium",
        "source": "src/chromium-page.html",
        "features": ["CSS columns", "table", "rotated element", "CJK text"],
    },
    "reportlab-integer": {
        "producer": "reportlab",
        "source": "src/reportlab_integer.py",
        "features": ["whole-number coordinates", "several ciphertext blocks"],
    },
    "gs-redistilled": {
        "producer": "ghostscript",
        "source": "pdf/latex-article.pdf (Ghostscript pdfwrite)",
        "features": ["re-distilled copy"],
    },
    "cairo-slides": {
        "producer": "pdftocairo",
        "source": "src/cairo-slides.tex (pdflatex, then cairo's PDF backend)",
        "features": [
            "font size in Tm: Td operands in units of 8-40 pt",
            "text-line chains at every unit",
        ],
    },
    "scan": {
        "producer": "ghostscript",
        "source": "pdf/writer-report.pdf (Ghostscript pdfimage24, page 1)",
        "features": ["image only: just the image placement, too few values to trace"],
    },
}


def describe(pdf_bytes: bytes) -> dict:
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        pages = len(pdf.pages)
    values = signal.signal_values(pdf_bytes)
    positions = [v.point for v in values]
    ks = sorted({round(v.k, 9) for v in values})
    _, manifest, _ = signal.split(pdf_bytes)
    count = manifest["count"]  # M: the Signal, without baseline zeros (C14)
    return {
        "pages": pages,
        "signal_count": count,
        "baseline_zeros": len(manifest["baseline_zeros"]),
        "blocks": math.ceil(count / SLOTS_PER_BLOCK),
        "k": {"min": ks[0], "max": ks[-1], "distinct": len(ks)} if ks else None,
        "integer_fraction": (
            round(sum(abs(p - round(p)) < 1e-9 for p in positions) / len(values), 4)
            if values
            else None
        ),
        "offsets": len(manifest["offsets"]),
        # The original's decimals per operator class, which copies match (C7)
        "decimals": manifest["decimals"],
        "chained": sum(v.prev is not None for v in values),
        "fingerprint": signal.fingerprint(pdf_bytes),
    }


def main() -> None:
    generators = json.loads((ROOT / "pdf" / "generators.json").read_text())
    entries = {}
    for name, info in DOCUMENTS.items():
        data = (ROOT / "pdf" / f"{name}.pdf").read_bytes()
        entries[name] = {
            "file": f"pdf/{name}.pdf",
            "producer": generators[info["producer"]],
            "source": info["source"],
            "features": info["features"],
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            **describe(data),
        }
    manifest = {
        "format": 1,
        "fingerprint_format": signal.FINGERPRINT_FORMAT,
        "documents": entries,
    }
    out = ROOT / "manifest.json"
    out.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    for name, e in entries.items():
        print(
            f"{name:18} {e['bytes']:>9,} B {e['pages']:>4} pp "
            f"{e['signal_count']:>6} values {e['blocks']} blocks "
            f"k {e['k']} int {e['integer_fraction']} offsets {e['offsets']}"
        )


if __name__ == "__main__":
    main()
