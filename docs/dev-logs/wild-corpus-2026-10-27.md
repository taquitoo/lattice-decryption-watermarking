# Wild corpus: development log (2026-10-27, `feature/wild-corpus`)

How the wild corpus (DECISIONS.md F13) was built and first run: the source, the sample, the runner, the checks that had to change after the first runs, and the triage of every failure. The results are in EVALUATION.md, "Wild corpus survey"; how to run it is in `corpus/wild/README.md`. Where this log and those documents disagree, they are right.

The work was done in two sessions (the first was stopped while it was changing the text check and the per-file averaging in `run.py`; the second resumed from the worktree as it was).

## Source and terms

SafeDocs CC-MAIN-2021-31-PDF-UNTRUNCATED (Digital Corpora): about 7.9 million unique PDFs found by Common Crawl in July–August 2021, refetched untruncated, in 7,933 ZIP shards of 1,000 files, with a pdfinfo table per URL (`metadata/pdfinfo-20230315.csv.gz`, 329 MB). Agreed with the user: Common Crawl's and Digital Corpora's terms of use, research use locally, never commit or redistribute a PDF, reports with aggregate statistics and file identifiers only.

## Decisions taken along the way

1. **Range reads instead of shard downloads.** The design said "download the needed shards, extract, delete the archives". A shard is 1–2.8 GB for about 13 sampled files, so the frame's 150 shards would have been about 250 GB of transfer. `wildlib.py` reads each shard's ZIP central directory (about 70 KB) and only the sampled members with HTTP range requests; nothing but the PDFs is stored, and size, CRC-32 and SHA-256 are checked. Recorded in F13 (alternatives).
2. **Sampling frame of 150 shards.** The pdfinfo table gives producer, creator and pages per URL but not file sizes; sizes come from the central directories, so the frame is a seeded random set of 150 shards (about 149,000 files), not the whole corpus. Family counts for weighting come from the whole pdfinfo table.
3. **Families, caps and cells.** 35 producer families by regular expression on /Producer, else /Creator (`wildlib.FAMILIES`), including `pdfinfo-failed`, `unknown` and `other`. Quotas by water-filling on the corpus share, at least 1% and at most 8% of the sample, so Word and the Adobe PDF Library (a third of the corpus) do not crowd out the rest; within a family, (pages, size) cells proportional to their counts. `small` is drawn from `standard` by the same rule.
4. **The creator is not pinned.** `sample.json` first held pdfinfo's /Creator per file. Dozens of its 651 distinct values in the sample were names of companies, institutions or people rather than software, so the second session dropped the field from `sample.json` (it is still used to assign the family when /Producer is empty). /Producer stays: it is software for almost every file, and the design asked for it.
5. **Per-file averages in the survey.** Pooling values over a family let one file decide a row (a PDFlib file with 1.1 million values made `pdflib` 99% chained). Shares of values (k = 1, chained, producer decimals) are now averaged per file; counts of files and the M quantiles are unchanged.

## The text check

The robustness mode compares the original's and the copy's text (PyMuPDF, whitespace removed). The first `small` run had 3 text failures, the `standard` run 1 more. Each was traced to MuPDF's extraction, not to `ldw`; in each case the drawn glyphs are the same (checked with `page.get_texttrace()`, which lists every glyph drawn):

- **Duplicate glyphs (2 small, 9 standard files).** A TeX plot with 3,000 `*` markers: MuPDF extracts 2,625 from the original and 2,651 from the copy, because it drops a glyph drawn again at nearly the same place (fake bold, overprinting), and 0.05 pt shifts change which markers overlap. Accepted when the texts are equal with runs of one character collapsed (`text_check` note "equal up to repeated glyphs").
- **A glyph past the page edge (1 file, a 204-page PDFlib book).** One `t` sits at x = 453.6 pt on a 453.5 pt wide page; shifted right it leaves the media box and MuPDF's default extraction clips it. Fixed by extracting every glyph (flags without `TEXT_MEDIABOX_CLIP`, `clip=INFINITE_RECT()`), not by an allowance.
- **Right-to-left order (1 standard file, Arabic, 575 pages).** The same characters per page, with pieces of some lines in another order: MuPDF orders a line's characters by position, and pieces drawn at nearly equal positions swap when one moves by 0.05 pt. Accepted when every page has the same multiset of characters (note "same glyphs per page, reading order differs").

The allowances are weaker than exact equality but still catch a lost, added or changed glyph. They are documented in TESTS.md ("Wild corpus") and the README.

## Runs

| Run | Files | Limits | Time | Result |
|---|---:|---|---|---|
| `small`, first session (before the text fixes) | 200 | 3 GB, 300 s | 5 min | 195 ok, 2 unsupported, 3 text failures |
| `small`, final | 200 | 3 GB, 600 s | 5 min | 198 ok, 2 unsupported |
| `standard` | 2,000 | 3 GB, 600 s, 3 jobs | 95 min | 1,967 ok, 16 unsupported, 17 failures |
| the 4 text cases and one damaged file again, after the final text check | 5 | 3 GB, 600 s | 4 min | the text cases ok, the damaged file and the memory case unchanged |
| the 11 limit failures again | 11 | 6 GB, 1,800 s, 1 job | 75 min | 6 ok (2.4–5.2 GB peak, 5–16 min each), 5 still over the memory limit |

All 2,000 files were fetched once (3.68 GB; `fetch.py --sample standard` verified them again: 0 downloaded, 0 failed). Reports are in `build/wild-corpus/` (`small-both`, `standard-both`, `standard-retry-6g`, logs).

## Triage of the failures (`standard`)

| Cause | Files | Example | Kind |
|---|---:|---|---|
| no trailer, no pages: pikepdf fails to open, MuPDF repairs to 0 pages (one cannot be opened at all), pdfinfo failed | 5 | `1988991.pdf` (580 bytes) | broken file |
| memory: `MemoryError`/`bad_alloc` in `split`, or the worker killed at the limit | 9 | `4308053.pdf` | `ldw` limitation (memory) |
| memory, reported by qpdf as "errors while decoding content stream" | 1 | `1758017.pdf` | `ldw` limitation (memory); the runner now reports it as memory |
| time limit (600 s) | 1 | `2998716.pdf` (17.8 MB, XSL-FO) | contention: ok in 416 s alone with 6 GB (2.4 GB peak) |
| text order (Arabic) | 1 | `7813380.pdf` | MuPDF extraction; ok with the final check |

- **Unsupported (16):** 10 HTML pages served for a PDF URL (`not a PDF`), 3 encrypted with a user password, 3 with M = 0.
- **The memory limitation.** `1758017.pdf` (Chromium, 5.4 MB, 988 pages) decodes to 78 MB of content streams; `split` alone peaks at 4.4 GB of resident memory (3 min), about 57 bytes per decoded byte, and with `inject` it exceeded 6 GB. Of the 10 memory failures, 5 passed with 6 GB (peaks 3.0–5.2 GB; one is a single-page Word file of 18 MB with M = 364 that peaks at 4.3 GB) and 5 (5–28 MB) did not. The cause is `signal._walk` keeping every stream parsed at once as Python lists of pikepdf objects (and `inject` a second copy). It affects `encrypt` and `trace` on such files. Not fixed (efficiency work is deferred; product code was out of scope); recorded in TODO.md, "Hostile inputs (residual)". No minimal reproduction was added as a test: it would have to allocate gigabytes to fail, which a test tier cannot afford.
- **No `ldw` bug found.** Every file that ran to the end came back exactly: values within their written rounding (17.2 million values in 1,974 files, the worst at 0.9999988 of its bound), the same fingerprint for original, Syntax and copy, the same text. No xfail test was added because there is no failure to reproduce.

## Survey highlights

See EVALUATION.md, "Wild corpus survey". In short: median M 680 weighted to the corpus (p10 24, p90 11,518); 12% of documents too small to trace by the a-priori estimate (n = 100, ε = 10⁻⁶), mostly scans and short PHP-generated documents; 7% need more than one block; 22% of files have operand units k > 5; the median producer writes at most 4 decimals (Word 2), the client 6.

## Left open

TODO.md, "Wild corpus: next steps": a weekly CI job on `small` (after checking that downloading from Digital Corpora in CI is acceptable), the lattice pipeline and X experiments on one document per family (`run.py --export-subset`), the written-precision options per family.

## After the written-precision merge (2026-10-28)
The branch was rebased onto C7's revision (copies write the original's decimals per operator class, with error feedback). The robustness check now expects every value within half its matched step (no accumulation along chains). `small` rerun: 198 ok, 2 unsupported, as before. Since `small` came out the same, the `standard` rerun is deferred (TODO.md, "Wild corpus: next steps") and will be combined with other passes over it; the `standard` figures above are from the former rule (6 decimals, no feedback). The same day, `small` was added to CI weekly (`wild.yml`).
