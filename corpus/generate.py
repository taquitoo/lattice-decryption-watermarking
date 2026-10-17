"""Regenerate the test corpus (DECISIONS.md F7) inside the corpus image:

    docker compose -f docker/compose.yaml --profile corpus run --rm corpus

Each PDF is built by a real producer from a source in corpus/src/ and written
to corpus/pdf/; the producers' versions go to corpus/pdf/generators.json. Then
run `uv run python corpus/manifest.py` (dev container or host) to refresh
corpus/manifest.json, which the tests check the PDFs against.

Producers that embed dates use SOURCE_DATE_EPOCH; LibreOffice and Chromium
still embed creation times or ids, so their bytes differ between runs and the
manifest records whatever was committed.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
OUT = ROOT / "pdf"
TIMEOUT = 600  # seconds per producer run
ENV = dict(
    os.environ,
    SOURCE_DATE_EPOCH="1791763200",  # 2026-10-12, fixed for reproducibility
    FORCE_SOURCE_DATE="1",
)


def run(cmd: list[str], cwd: Path) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(
        cmd, cwd=cwd, env=ENV, check=True, timeout=TIMEOUT, stdout=subprocess.DEVNULL
    )


def tex(engine: str, name: str, work: Path) -> Path:
    shutil.copy(SRC / f"{name}.tex", work)
    try:
        run([engine, "-interaction=nonstopmode", "-halt-on-error", f"{name}.tex"], work)
    except subprocess.CalledProcessError:
        log = (work / f"{name}.log").read_text(errors="replace").splitlines()
        print("\n".join(log[-30:]), file=sys.stderr)
        raise
    return work / f"{name}.pdf"


def writer(name: str, work: Path) -> Path:
    shutil.copy(SRC / f"{name}.fodt", work)
    profile = (work / "lo-profile").as_uri()  # a fresh, writable user profile
    run(
        [
            "soffice",
            f"-env:UserInstallation={profile}",
            "--headless",
            "--convert-to",
            "pdf",
            f"{name}.fodt",
        ],
        work,
    )
    return work / f"{name}.pdf"


def chromium(name: str, work: Path) -> Path:
    shutil.copy(SRC / f"{name}.html", work)
    out = work / f"{name}.pdf"
    run(
        [
            "chromium",
            "--headless",
            "--no-sandbox",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={out}",
            (work / f"{name}.html").as_uri(),
        ],
        work,
    )
    return out


def reportlab(name: str, work: Path) -> Path:
    out = work / f"{name}.pdf"
    run([sys.executable, str(SRC / "reportlab_integer.py"), str(out)], work)
    return out


def gs(args: list[str], source: Path, out: Path, work: Path) -> Path:
    run(
        [
            "gs",
            "-q",
            "-dNOPAUSE",
            "-dBATCH",
            "-dSAFER",
            *args,
            "-o",
            str(out),
            str(source),
        ],
        work,
    )
    return out


def cairo(source: Path, out: Path, work: Path) -> Path:
    # re-render through cairo's PDF backend: text set with `1 Tf` and the font
    # size in `Tm`, so line steps are in units of the font size
    run(["pdftocairo", "-pdf", str(source), str(out)], work)
    return out


def version(cmd: list[str]) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"unknown ({e})"
    return out.strip().splitlines()[0] if out.strip() else "unknown"


def main() -> None:
    OUT.mkdir(exist_ok=True)
    Path(ENV.get("HOME", "/tmp/home")).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        built = {
            "latex-article": tex("pdflatex", "latex-article", work),
            "xelatex-cjk": tex("xelatex", "xelatex-cjk", work),
            "lualatex-a0": tex("lualatex", "lualatex-a0", work),
            "writer-report": writer("writer-report", work),
            "chromium-page": chromium("chromium-page", work),
            "reportlab-integer": reportlab("reportlab-integer", work),
        }
        built["gs-redistilled"] = gs(
            ["-sDEVICE=pdfwrite"],
            built["latex-article"],
            work / "gs-redistilled.pdf",
            work,
        )
        built["scan"] = gs(
            ["-sDEVICE=pdfimage24", "-r100", "-dFirstPage=1", "-dLastPage=1"],
            built["writer-report"],
            work / "scan.pdf",
            work,
        )
        built["cairo-slides"] = cairo(
            tex("pdflatex", "cairo-slides", work), work / "cairo-slides-cairo.pdf", work
        )
        for name, path in built.items():
            shutil.copy(path, OUT / f"{name}.pdf")
            print(f"{name}.pdf: {path.stat().st_size:,} bytes")

    import reportlab as rl

    generators = {
        "pdflatex": version(["pdflatex", "--version"]),
        "xelatex": version(["xelatex", "--version"]),
        "lualatex": version(["lualatex", "--version"]),
        "soffice": version(["soffice", "--version"]),
        "chromium": version(["chromium", "--version"]),
        "ghostscript": "Ghostscript " + version(["gs", "--version"]),
        "pdftocairo": version(["sh", "-c", "pdftocairo -v 2>&1"]),
        "reportlab": f"ReportLab {rl.Version}",
    }
    (OUT / "generators.json").write_text(json.dumps(generators, indent=2) + "\n")
    print(json.dumps(generators, indent=2))


if __name__ == "__main__":
    main()
