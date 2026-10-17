# Test corpus

Real PDFs from real producers, made from sources this project owns, for the tests (`middleware/tests/test_corpus.py`) and the evaluation (X2, X4). Design: DECISIONS.md F7.

| PDF | Producer | Covers |
|---|---|---|
| `latex-article` | pdfLaTeX | two columns, tables, rotated box, one Form XObject drawn many times (12 pages, 1,908 values) |
| `xelatex-cjk` | XeLaTeX (xeCJK, Noto CJK) | Chinese, Japanese and Korean text, mixed scripts |
| `lualatex-a0` | LuaLaTeX | an A0 page: values beyond ±1024 pt (coarse offsets) |
| `writer-report` | LibreOffice Writer (from flat `.fodt`) | tables, header, page-numbered footer |
| `chromium-page` | Chromium print-to-PDF (HTML) | CSS columns, table, rotated element, CJK, scaled text spaces |
| `reportlab-integer` | ReportLab | whole-number coordinates only, two ciphertext blocks (17,920 values) |
| `gs-redistilled` | Ghostscript pdfwrite of `latex-article` | a re-distilled copy |
| `cairo-slides` | pdfLaTeX, then cairo's PDF backend (`pdftocairo -pdf`) | font size in `Tm`: `Td` operands in units of 8–40 pt, text-line chains at every unit (11 pages, 328 values) |
| `scan` | Ghostscript pdfimage24 of a page | image only: just the image placement (2 values) |

`manifest.json` records, for each file, the producer and version, features, SHA-256, size, pages and what the Signal traversal finds (count, blocks at N = 2^15, units k, whole-number fraction, coarse offsets, chained values, fingerprint). The tests check the committed files against it.

## Regenerating

Only after changing a source in `src/` (the tests never need the producers):

```bash
docker compose -f docker/compose.yaml --profile corpus run --rm corpus   # builds ldw-corpus (~2.5 GB) on first use
uv run python corpus/manifest.py                                         # dev container or host
```

Review the manifest diff. pdfLaTeX, XeLaTeX and ReportLab output is byte-reproducible; LuaLaTeX, LibreOffice, Chromium and Ghostscript embed dates or ids, so their bytes (and SHA-256) change while their structure does not. After an intended change to the traversal, rerun only `corpus/manifest.py`.
