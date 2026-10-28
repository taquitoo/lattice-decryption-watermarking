"""Shared pieces of the wild corpus scripts (DECISIONS.md F13): where the data
lives, how a file of a remote ZIP shard is read, and the producer families.

The data (metadata tables, downloaded PDFs) never enters git: it lives in
LDW_WILD_CORPUS, by default ~/.cache/ldw/wild-corpus. The PDFs belong to their
owners (SafeDocs CC-MAIN-2021-31-PDF-UNTRUNCATED, Common Crawl terms of use,
Digital Corpora's terms of use): never commit or redistribute them; reports
carry aggregate statistics and file identifiers only.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
SAMPLE = HERE / "sample.json"
REPORTS = REPO / "build" / "wild-corpus"  # git- and docker-ignored

BASE = "https://digitalcorpora.s3.amazonaws.com/corpora/files/CC-MAIN-2021-31-PDF-UNTRUNCATED"
PDFINFO = "pdfinfo-20230315.csv.gz"  # metadata/: pdfinfo (poppler 23.03) per URL
SHARD_DIRS = 1000  # zipfiles/0000-0999/0000.zip ...: 1,000 shards per directory
USER_AGENT = "ldw-wild-corpus/1 (research; +https://github.com/)"


def data_dir() -> Path:
    """The data folder: LDW_WILD_CORPUS, or ~/.cache/ldw/wild-corpus."""
    path = os.environ.get("LDW_WILD_CORPUS")
    root = Path(path).expanduser() if path else Path.home() / ".cache/ldw/wild-corpus"
    root = root.resolve()
    # Inside the repository it must be under build/: git-ignored and outside
    # every Docker build context (docker/Dockerfile.dockerignore)
    if root.is_relative_to(REPO) and not root.is_relative_to(REPO / "build"):
        sys.exit(
            f"LDW_WILD_CORPUS={root} is inside the repository but not under "
            "build/: the PDFs must never be committed or copied into an image"
        )
    return root


def log(*args) -> None:
    print(time.strftime("%H:%M:%S"), *args, file=sys.stderr, flush=True)


def shard_of(file_name: str) -> str:
    """'0123456.pdf' -> '0123' (the ZIP holding it)."""
    return file_name[:4]


def shard_url(shard: str) -> str:
    low = int(shard) // SHARD_DIRS * SHARD_DIRS
    return f"{BASE}/zipfiles/{low:04d}-{low + SHARD_DIRS - 1:04d}/{shard}.zip"


def local_path(root: Path, file_name: str) -> Path:
    return root / "files" / shard_of(file_name) / file_name


def _request(url: str, headers: dict, attempts: int = 4) -> bytes:
    for attempt in range(attempts):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT, **headers}
            )
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == attempts - 1:
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


class _RangeFile(io.RawIOBase):
    """A remote file read by HTTP range requests (S3 supports them), so a
    ZIP's central directory and single members can be read without
    downloading the shard (1-2.8 GB each)."""

    def __init__(self, url: str):
        self.url = url
        self.pos = 0
        req = urllib.request.Request(
            url, method="HEAD", headers={"User-Agent": USER_AGENT}
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            self.size = int(r.headers["Content-Length"])

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = 0) -> int:
        base = {0: 0, 1: self.pos, 2: self.size}[whence]
        self.pos = base + offset
        return self.pos

    def readinto(self, buffer) -> int:
        if self.pos >= self.size or len(buffer) == 0:
            return 0
        end = min(self.pos + len(buffer), self.size) - 1
        data = _request(self.url, {"Range": f"bytes={self.pos}-{end}"})
        buffer[: len(data)] = data
        self.pos += len(data)
        return len(data)


def open_shard(shard: str) -> zipfile.ZipFile:
    """A remote shard as a ZipFile: listing reads only its central directory
    (about 70 KB), and ZipFile.read(name) one member (two range requests)."""
    return zipfile.ZipFile(io.BufferedReader(_RangeFile(shard_url(shard)), 1 << 16))


def load_sample(size: str) -> list[dict]:
    """The pinned files of a sample size ('small' or 'standard')."""
    sample = json.loads(SAMPLE.read_text())
    if size not in sample["sizes"]:
        sys.exit(f"unknown sample size {size!r}: {', '.join(sample['sizes'])}")
    return [f for f in sample["files"] if size in f["sizes"]]


# Producer families (DECISIONS.md F13): the program that wrote the content
# streams. Matched in order on the /Producer (first value, without iText's
# "; modified using" suffix), else on the /Creator. Order matters: PDFMaker and
# Distiller print from Word, the PDF Library sits under InDesign and Acrobat.
FAMILIES = [
    ("acrobat-pdfmaker", r"pdfmaker"),
    ("acrobat-distiller", r"distiller"),
    ("adobe-pdf-library", r"adobe pdf library"),
    ("ms-print-to-pdf", r"microsoft: print to pdf"),
    ("ms-word", r"microsoft.{0,3} ?word|^word\b"),
    ("ms-excel", r"excel"),
    ("ms-powerpoint", r"powerpoint"),
    ("ms-office-other", r"microsoft.{0,3} ?(publisher|visio|onenote|office)"),
    ("tex", r"pdf-?tex|latex|xetex|xdvipdfm|luatex|dvipdfm|\btex\b"),
    ("libreoffice", r"libreoffice|openoffice|staroffice|neooffice"),
    ("ghostscript", r"ghostscript|gpl ghostscript|aladdin"),
    ("quartz", r"quartz"),
    ("skia-chrome", r"skia"),
    ("pdfium", r"pdfium"),
    ("qt-wkhtmltopdf", r"\bqt\b|wkhtmltopdf"),
    ("itext", r"itext"),
    ("php-fpdf-tcpdf-mpdf", r"fpdf|tcpdf|mpdf|dompdf"),
    ("prince", r"prince"),
    ("ilovepdf", r"ilovepdf"),
    ("canva", r"canva"),
    ("pdfsharp", r"pdfsharp"),
    ("cairo", r"cairo"),
    ("xsl-fo", r"apache fop|antenna house|xep\b"),
    ("dtp-other", r"quarkxpress|framemaker|pagemaker|corel|affinity|scribus|^pages\b"),
    (
        "print-drivers",
        r"pdfcreator|dopdf|primopdf|bullzip|pdf printer|pscript|deskpdf|cutepdf|"
        r"pdf complete|novapdf|pdf24",
    ),
    (
        "pdf-tools",
        r"nitro|foxit|pdf-xchange|pdftron|nuance|pdf architect|sejda|sambox|"
        r"online2pdf|heights|pdfbox|qpdf|pypdf|smallpdf|sodapdf",
    ),
    ("reportlab", r"reportlab"),
    ("pdflib", r"pdflib"),
    ("aspose", r"aspose"),
    (
        "reporting",
        r"crystal|reporting services|activereports|streamserve|devexpress|"
        r"dxperience|jasperreports|birt",
    ),
    (
        "scanner-ocr",
        r"scan|epson|canon|ricoh|xerox|konica|kyocera|sharp|toshiba|brother|"
        r"lexmark|paperport|abbyy|finereader|omnipage|readiris|imagerunner|ir-adv",
    ),
    ("adobe-other", r"adobe|acrobat|photoshop|illustrator|indesign"),
]
_COMPILED = [(name, re.compile(rx)) for name, rx in FAMILIES]


def _clean(text: str) -> str:
    first = text.split("|x|")[0]
    first = re.split(r";\s*modified using", first, flags=re.IGNORECASE)[0]
    return first.strip().lower()


def family(producer: str, creator: str, exit_value: str = "0") -> str:
    """The producer family of a pdfinfo row."""
    if exit_value not in ("0", ""):
        return "pdfinfo-failed"
    for text in (_clean(producer), _clean(creator)):
        if not text:
            continue
        for name, rx in _COMPILED:
            if rx.search(text):
                return name
        return "other"
    return "unknown"


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def download(
    entries: list[dict], root: Path, jobs: int = 8, verify: bool = True
) -> dict[str, dict]:
    """Fetch each entry's PDF (keys "file", optional "sha256", "size") into
    root/files/<shard>/, reading only that member of its remote shard. A file
    already there with the right hash is kept. Returns, per file name, its
    sha256, size and whether it was downloaded, or an "error" (a hash or
    size that differs from the entry's with verify=True, or a network error).
    """
    import hashlib
    from concurrent.futures import ThreadPoolExecutor

    by_shard: dict[str, list[dict]] = {}
    for e in entries:
        by_shard.setdefault(shard_of(e["file"]), []).append(e)
    results: dict[str, dict] = {}

    def check(e: dict, data: bytes) -> dict:
        digest = hashlib.sha256(data).hexdigest()
        if verify and e.get("sha256") and digest != e["sha256"]:
            raise ValueError(f"{e['file']}: SHA-256 {digest} != pinned {e['sha256']}")
        if verify and e.get("size") is not None and len(data) != e["size"]:
            raise ValueError(f"{e['file']}: {len(data)} bytes != pinned {e['size']}")
        return {"sha256": digest, "size": len(data)}

    def one_shard(shard: str) -> None:
        todo = []
        for e in by_shard[shard]:
            path = local_path(root, e["file"])
            if path.exists():
                try:
                    results[e["file"]] = {**check(e, path.read_bytes()), "new": False}
                    continue
                except ValueError:
                    path.unlink()  # a stale or corrupt copy: fetch again
            todo.append(e)
        if not todo:
            return
        try:
            z = open_shard(shard)
        except Exception as err:  # network or a damaged shard: report, go on
            for e in todo:
                results[e["file"]] = {"error": f"{type(err).__name__}: {err}"}
            return
        with z:
            for e in todo:
                try:
                    data = z.read(e["file"])  # checks the ZIP's CRC-32 too
                    results[e["file"]] = {**check(e, data), "new": True}
                except Exception as err:
                    results[e["file"]] = {"error": f"{type(err).__name__}: {err}"}
                    continue
                _write_atomic(local_path(root, e["file"]), data)

    with ThreadPoolExecutor(jobs) as pool:
        for n, _ in enumerate(pool.map(one_shard, sorted(by_shard)), 1):
            if n % 25 == 0 or n == len(by_shard):
                log(f"shards {n}/{len(by_shard)}")
    return results
