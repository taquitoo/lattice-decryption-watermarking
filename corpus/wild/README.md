# Wild corpus

A pinned, stratified sample of real-world PDFs from the web, for what the committed corpus (`corpus/`, DECISIONS.md F7) and the module tests cannot show: whether the Signal traversal survives the PDFs people actually publish, and what those PDFs look like (Signal counts, units, written precision, predictability). Design: DECISIONS.md F13. Results: EVALUATION.md, "Wild corpus survey"; tests: TESTS.md, "Wild corpus".

It is a third test asset. `standard` is run by hand; `small` runs weekly in CI (`.github/workflows/wild.yml`, `scripts/ci.sh wild`, F11), fetched fresh on every run and never cached or uploaded. It is not part of pytest's tiers (F8).

The data folder (3.7 GB with `standard`) lives outside the repository: delete `~/.cache/ldw/wild-corpus` when the project ends (TODO.md, "Project wrap-up").

## Source and terms

[SafeDocs CC-MAIN-2021-31-PDF-UNTRUNCATED](https://downloads.digitalcorpora.org/corpora/files/CC-MAIN-2021-31-PDF-UNTRUNCATED/) (Digital Corpora): about 7.9 million unique PDFs found by Common Crawl in July–August 2021, refetched untruncated, in 7,933 ZIP shards of 1,000 files (`zipfiles/0000-0999/0000.zip` …), with metadata tables (`metadata/pdfinfo-20230315.csv.gz`: producer, creator, pages per URL).

- Use is subject to the [Common Crawl terms of use](https://commoncrawl.org/terms-of-use/full/) and Digital Corpora's terms of use. The files remain their owners'.
- **Never commit, publish or redistribute any of these PDFs**, nor anything extracted from their content. They are used locally, for research.
- Reports (`build/wild-corpus/`) and committed documents contain aggregate statistics and file identifiers (`0123456.pdf`, SHA-256) only.

## Files

| File | What |
|---|---|
| `sample.json` | The pinned sample: per file its shard, name, SHA-256, size, pdfinfo producer, producer family (from the producer, else the creator, which is not pinned), pages, and the sample sizes it belongs to (`small` ≈ 200 ⊂ `standard` ≈ 2,000); the method and the corpus-wide family counts. |
| `sample.py` | Draws and pins the sample (only to change it). |
| `fetch.py` | Downloads a sample into the data folder and verifies every file. |
| `run.py` | The runner: robustness and survey modes, each file in its own limited subprocess. |
| `wildlib.py` | Shared code: data folder, remote ZIP reading, producer families. |

## Data folder

`$LDW_WILD_CORPUS`, by default `~/.cache/ldw/wild-corpus` (in the dev container, `~/.cache` is the persistent `ldw-cache` volume). It holds `metadata/` (the pdfinfo table and caches, only for `sample.py`) and `files/<shard>/<name>.pdf`. A folder inside the repository is refused unless it is under `build/` (git-ignored and outside every Docker build context). Disk: about 0.13 GB for `small`, 3.7 GB for `standard`, plus 0.33 GB of metadata if `sample.py` is rerun.

Shard archives are never downloaded: `fetch.py` reads each shard's ZIP central directory and only the sampled members with HTTP range requests, and checks size, CRC-32 and SHA-256.

## Running

```bash
uv run python corpus/wild/fetch.py --sample small          # ~0.13 GB; --sample standard: ~3.7 GB
uv run python corpus/wild/run.py --sample small            # both modes; ~5 min with 3 jobs (standard: ~1.5 h)
uv run python corpus/wild/run.py --sample standard --jobs 4
uv run python corpus/wild/run.py --only 0123456.pdf        # one file, e.g. to triage a failure
```

`run.py` writes `build/wild-corpus/<sample>-<mode>.json` (per file and aggregates) and `.md` (tables). Options: `--mode robustness|survey|both`, `--timeout` (s per file, default 600), `--memory-mb` (address-space limit, default 3072), `--limit N`, `--export-subset` (per family, the ok file with the largest single-block M: candidates for running the X experiments later).

- **robustness:** split → inject the Signal plus seeded Gaussian noise of 0.05 pt, written as the client writes it (the original's decimals per operator class with error feedback, C7) → extract. Each value must come back within half its written step, the fingerprint must be identical for the original, the Syntax PDF and the copy, and the text (PyMuPDF, every glyph including those past the page edge, whitespace ignored) and page count unchanged; two extraction artifacts pass with a `text_check` note (a duplicate glyph MuPDF drops or keeps; right-to-left pieces in another order, the same glyphs per page; TESTS.md, "Wild corpus"). Each file is `ok`, `unsupported` (not a PDF, encrypted with a user password, nothing to watermark) or `failure` (stage and error: an exception, a mismatch, the time or memory limit, a crash; a worker that ran into the memory limit is reported as such whatever its error says).
- **survey:** Signal count M and blocks at N = 2^15, operand units k, the decimals the producer wrote, `evaluation/exposure.py`'s predictability measures; aggregated per producer family, with the share too small to trace (the a-priori estimate of A15 for 100 users, ε = 10⁻⁶) and corpus-weighted totals.

## Changing the sample

```bash
uv run python corpus/wild/sample.py --dry-run   # the allocation only
uv run python corpus/wild/sample.py             # rewrites sample.json (downloads the standard sample to pin it)
```

The method (seed, 150 frame shards, families, caps, size limit) is in `sample.py`'s docstring and recorded in `sample.json`. Changing the families or the seed changes the sample: review the diff and rerun both modes.
