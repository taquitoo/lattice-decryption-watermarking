# Evaluation

Measurements of tracing against the paper's §6 bounds, at production parameters (N = 2^15, q ≈ 2^58, b = 2^10, σ_w = 0.05 pt). The experiments are in [`evaluation/`](../evaluation/README.md) (DECISIONS.md G1, G2). This report is from the runs of 2026-10-22, after the accusation threshold became a per-trace bound (DECISIONS.md A15, revised): 1,283 s for X1–X6 and 1,936 s for X7 (772 s of key generation), on a machine running other jobs. Earlier figures that are kept below are marked with their date. Lattice randomness is not seeded, so a re-run gives slightly different numbers.

Throughout, the score is the normalized correlation S_j = ⟨w_leak, w_exp,j⟩ / ⟨w_leak, w_leak⟩ (DECISIONS.md A14). A user is accused when S_j exceeds the per-trace threshold τ = D · √(2 ln(n/ε)), ε = 10⁻⁶ (A15):
- **D = `TraceDeviation`** = s‖Lᵀw_leak‖/‖w_leak‖², computed from the leak and its record. It is the sub-Gaussian parameter of an innocent user's score, because the user offsets are MP12 discrete Gaussians with spread s.
- **What it guarantees.** The probability of accusing any innocent user is at most ε per trace, whatever the leakers did (any coalition, noise, rounding, any number of values), *given that OpenFHE's sampler meets its specification* (A15, "Assumption"; checked empirically, e.g. X7). The measurements found one deviation: in two of the offset's eight components the variance follows the trapdoor slot by slot (DECISIONS.md A15, "Slot by slot"; THREAT_MODEL.md, trust assumptions). It averages out over a leak's values (variance at most 1.0008× the assumed one on 4,096 values, 1.27× for a single slot in its worst direction), so the bound holds for every leak large enough to accuse to within a fraction of a percent, not as a strict worst case; the fix (a patched OpenFHE) is known and not applied yet (TODO.md).
- **No coalition size.** The tracer is never told c. The a-priori estimate `AccusationThreshold(M, n, ε, c)` = √(2 ln(n/ε)) · √((1 + 1/ℓ) f c/M) is recorded next to it for the predictions, with the cross-block factor f = 1 + Σ_k B_k(B_k − 1)/(2(ℓ + 1)M) (1 on one block; added 2026-10-28, X13); for a clean leak the two agree to within 1% (X3, X7, X13).
- **Until 2026-10-22** the tracer accused with that estimate's first version, √(2 ln(2n/ε)) · √(c_max/M), fixed before the leak. Where the change matters, the old results are quoted for comparison (from `build/evaluation-results-pre-per-trace/`).
- **Measured before C14** (baseline zeros out of the Signal, merged 2026-12-08): every run reported here predates it except X19's rows with baseline zeros kept. On documents without baseline zeros (TeX, most producers) nothing changes; on glyph-positioned ones (pdfium, Canva, Skia, Qt/wkhtmltopdf, PDFlib: 32 of X15's 84 documents) M is smaller and the vertical glyph shifts are gone, so their numbers move (X19 measures how). Every study was ported on 2026-12-09 and measures the current system when rerun; the numbers here are updated at the final rerun of every experiment.

## Contents

- [Claims and evidence](#claims-and-evidence): what is claimed, where it is measured, and whether it holds.
- [Summary](#summary): the conclusions of every experiment in one list.
- **Experiments** (X1, X2, …; DECISIONS.md G2. There is no X9 or X14 here: X9 is on an unmerged branch, and X14 was the first name of the robustness harness, which is a shared module and not an experiment (G9)):
  - [X1. Separation as the document grows](#x1-separation-as-the-document-grows): how the leaker's score separates from innocent users' as the number of Signal values M grows.
  - [X2. Quantization and noise](#x2-quantization-and-noise-eq-9): rounding a copy to a coarser grid or adding noise, against the predicted limit δ\* (Eq 9). Includes rounding whole-number originals back to their grid.
  - [X3. Averaging coalitions](#x3-averaging-coalitions-eq-10): leaks averaged from c copies, against the collusion bounds (Eq 10).
  - [X3b. Averaging coalitions that add noise](#x3b-averaging-coalitions-that-add-noise): leaks averaged from c copies plus noise no larger than the watermark.
  - [X4. Attacks on a real PDF](#x4-attacks-on-a-real-pdf-the-corpuss-latex-article): the corpus's LaTeX article through the real pipeline, its operands rounded to fewer decimals or copies averaged, scored in both domains.
  - [X5. Rounding round originals, and the dither](#x5-rounding-back-to-the-grid-of-round-originals-and-the-dither): whole-number documents rounded back to their grid, and what the dither (C9) keeps.
  - [X6. An invisible offset?](#x6-can-an-invisible-offset-do-the-same): whether a per-block offset that keeps alignments survives snapping (it does not).
  - [X7. Calibration](#x7-calibration-false-accusations-over-10⁵-innocent-scores): the per-trace threshold's false accusations over 10⁵ innocent scores (1,000 users).
  - [X8. Coalitions near both bounds](#x8-coalitions-near-both-bounds-c4-and-c): coalitions near c\*/4 (every member caught) and c\* (about half caught).
  - [X10. Written precision](#x10-written-precision-fewer-decimals): candidate rules for the decimals a copy writes (C7), measured on the corpus and PIC.pdf; the rule adopted and its limits.
  - [X11. Blind regularity snapping](#x11-blind-regularity-snapping): the informed leaker who snaps the layout back to its regularity (alignment, steps, grids) or drowns the watermark in a coherent drift; corpus, PIC.pdf and one wild file per producer family.
  - [X12. Detectability](#x12-detectability-recognizing-a-protected-copy): whether a single file reveals that it is a protected copy (value and file-structure features, corpus and wild sample).
  - [X13. Documents of several blocks](#x13-the-a-priori-estimate-on-documents-of-several-blocks): the a-priori threshold estimate with the cross-block factor f, on 1 to 5 blocks.
  - [X15. Perceptual shaping maps](#x15-perceptual-shaping-maps-against-rounding): ten maps of a public scale per value, against rounding a copy to whole points (both domains), on 84 documents; the map of the opt-in feature (C13) and the render checks behind it.
  - [X16. Performance](#x16-performance): the time of every operation, the sizes, and the document pipeline against the same PDF handling without the scheme.
  - [X17. Re-distilled leaks](#x17-re-distilled-leaks): copies re-saved by nine PDF tools (159 documents): whether they are traced, whether the watermark survives in the glyph positions, and which identification checks survive.
  - [X19. Watermark size](#x19-watermark-size): the plain watermark and `map9` from 0.05 down to 0.005 pt, against rounding, noise, drift, blind snapping and coalitions (84 documents), and the cost of keeping baseline zeros (C14).
- **Other measurements:**
  - [Exposure](#exposure-how-predictable-real-layouts-are): how many of a document's values an attacker can predict without any key.
  - [Wild corpus survey](#wild-corpus-survey): sizes, units, decimals and predictability of 2,000 web PDFs by producer family.
  - [Scale: 5,000 users](#scale-5000-users): key generation, storage, tracing time and memory with a large store.
  - [The operand domain's threshold](#the-operand-domains-threshold): why the rescaled engine bound applies to chain differences.
  - [False accusations against ε](#false-accusations-against-ε): the bound against the measured rates.
  - [Security estimate](#security-estimate): the lattice estimator on every instance at production parameters.
- [Reproducing](#reproducing): the commands that regenerate every number and figure.

## Claims and evidence

What the project claims about the implementation, where each claim is measured, and how it stands (drawn up in the project review of 2026-11-12 from the sections below; a claim's status changes only with its evidence).

| # | Claim | Evidence | Status |
|---|---|---|---|
| 1 | Every recipient decrypts the same payload to a correct, personally watermarked PDF | `test_client.py`, `test_corpus.py` (nine real PDFs; TESTS.md); the wild corpus survey (the Signal walk exact on 1,974 of 2,000 web PDFs) | Holds. Limit: memory on very large content streams |
| 2 | The watermark has the size Eq 12 asks for (σ_w = 0.05 pt) | `test_production`, `test_statistics` (TESTS.md); PIC.pdf: σ = 0.050 pt (x), 0.052 pt (y), largest shift 0.19 pt | Holds |
| 3 | The watermark is invisible | The render study and the user's judgements (DECISIONS.md G9) | **Not established by this report.** A methodical study is to be designed (TODO.md, "A methodical visibility study") |
| 4 | A single leaker is identified | X1 (from M = 64 values), X4, X17 | Holds for leaks that keep the watermark's statistics (see 10) and the content streams' structure: **a copy re-saved by a tool that rewrites the streams (cairo, Ghostscript, MuPDF's convert, a print to PDF) is mostly not traced** (through the merged pipeline, 2026-12-15: 7–26 of 159 per tool, mostly by alignment, `mutool clean -s` 123, printing and outlining none), although the watermark survives in its glyph positions (X17) |
| 5 | No innocent user is accused, whatever the leakers do | The per-trace bound (A15); X7 (119,760 innocent scores); no false accusation in any experiment | Holds given the sampler assumption, which has one measured deviation (the introduction above; THREAT_MODEL.md) |
| 6 | Tracing survives quantization up to δ\* | X2, X4 | Holds with the corrected δ\* (Eq 9 is about 6× too optimistic) |
| 7 | Averaging coalitions are caught: every member up to c\*/4, half at c\* | X3, X3b, X8, X13 | Holds for coalitions that combine their copies; c\* levels off on long documents (X13). **A coalition of ℓ + 1 = 9 recipients removes the watermark completely from its keys and the payload alone** (found 2026-12-09, verified at N = 2,048 and 2^15: PAPER_CORRECTIONS item 31, `docs/dev-logs/coalition-recovery-2026-12-09/`); 2 to 8 members: rough estimate only (8 within reach, 7 not; TODO.md, "Coalitions"). **With noise no larger than the watermark the ceiling falls to about √M/(zρ)** (X3b: ≈ 19 at M = 4,096, ≈ 40 at 16,384 for a leak less displaced than one copy) |
| 8 | Publishing copies does not reveal the user's key | Written precision (C7) and signed payloads (D8); "Security estimate" | Holds by estimate; key recovery from unrounded values is not demonstrated at a small N (TODO.md) |
| 9 | The scheme is secure at 128 bits | "Security estimate" (A22) | Holds against outsiders by estimate; the analysis for users is not written (TODO.md, "Apply the paper corrections"); coalitions of ℓ + 1 recipients recover each ciphertext's e₁ (row 7) |
| 10 | Tracing resists a leaker who knows the scheme | X5, X6, X11, X15 | **Does not hold** on small or regular documents (X11), nor on whole-number documents under rounding without shaping (X5); with the opt-in shaping (C13) the leaker survives rounding to 1 pt on 64 of 84 documents (X15), at a visible cost |
| 11 | A protected copy cannot be told from an unprotected file | X12 | **Does not hold**; not a goal (the user, 2026-10-28) |
| 12 | The cost is practical | X16; "Scale: 5,000 users" | Measured: see X16 for what it costs over handling the same PDF without the scheme |

## Summary

- **No false accusation in any trace**: 0 in X1–X6 (including the concentrated-residual attack that used to accuse 6–12 of 50 innocent users per trace, X2) and 0 in X7's 119,760 innocent scores at ε = 10⁻², 10⁻³ and 10⁻⁶.
- **The bound's assumption holds as far as 10⁵ scores can see (X7):** innocent scores divided by D have standard deviation 1.001 (0.996–1.005 per case), and their tail follows N(0, 1) down to 10⁻⁴, well inside the sub-Gaussian bound 2·exp(−t²/2).
- **A single leaker is caught in any document with M ≥ 64 watermarked values** (X1). Real documents have thousands (the corpus's 12-page LaTeX article: 1,908; PIC.pdf: 4,532). Smaller leaks are reported as untraceable instead of risking innocent users.
- **The closed-form predictions match the measurements** (scores, thresholds, crossover points) to within a few percent.
- **Quantization (Eq 9).** The per-trace threshold narrows with the attacker's noise, so tracing survives a step δ up to **δ\* = σ_w √(12 (M/z² − (1 + 1/ℓ)))** ≈ σ_w √(12M)/z: 1.3 pt for the LaTeX article (crossover measured between 1 and 2 pt) and 3.7–3.9 pt for a full block (between 2 and 4 pt). With the old fixed threshold it was 0.42–0.78 pt. **Eq 9's σ_w √(12M) is still about 6× (= z) too optimistic** (7.6 and 22–23 pt), but the form √M is now right.
- **Coalitions near the bounds (X8):** every member is caught at c\*/4 (2,400 member scores, none missed) and half at c\*, as the Gaussian member model predicts to within about 1 point at every c; the members' score tail is Gaussian down to 3.5σ.
- **Collusion (Eq 10).** Half of an averaging coalition is caught at **c\* = M/(z²(1 + 1/ℓ) f)** (f = 1 on one block; X13): ≈ 97–103 at M = 4,096 (49% caught at c = 96) and ≈ 370–410 at M = 16,384 (90% at c = 256), without the tracer knowing c. Every member was caught up to c = 32 and 128, about c\*/3. In the paper's notation, C_B = √(2(1 + 1/ℓ)) ≈ 1.5 for the estimate.
- **Collusion with noise (X3b, 2026-12-09): the c\* bounds hold only for plain averaging.** A coalition that adds noise of RMS ρσ_w to its average is caught only up to c ≈ √M/(zρ) (half the members): at ρ = 0.5, whose leak is less displaced than one copy, ≈ 19 at M = 4,096 and ≈ 40 at M = 16,384 (plain averaging: ≈ 96 and ≈ 366). Every point as predicted; no false accusation.
- **Attacks on the real PDF behave as the model predicts** (X4). Rounding the operands to one decimal is traced in both domains; rounding to whole points escapes, at 0.65 pt RMS of visible damage.
- **Rounding back to the grid of round originals removes the watermark completely** when a document's coordinates are integers (X5). **The opt-in dither (C9) now gets the leaker accused**: from A = 0.75 pt against operand rounding and from A = 1 pt against position rounding, with margins of 1.8–2.8× (it reached only 0.5× the fixed threshold). It is still visible, so it stays off by default. An invisible alternative (a rigid shift per text block) loses its trace to an attacker who snaps blocks back to the grid (X6).
- **Written precision (X10, 2026-10-27).** Writing the document's own decimals with error feedback costs at most 0.6% of σ_w on every document whose producer writes decimals, leaves tracing unchanged, and removes the "more decimals than the producer" giveaway on all of them. Whole-number documents cannot be matched (the watermark needs 2–3 decimals), and no rule restores the originals' exact zeros. Implemented the same day (C7: per class, steps between the former C7 step and 0.001 pt): at most 5·10⁻⁴ pt added on every corpus document, leaker margins unchanged.
- **Blind snapping (X11, 2026-10-28; step snapping fixed 2026-11-09): the watermark does not survive an informed leaker on small or regular documents.** With only their own copy, an attacker who snaps the layout back to its regularity removes tracing at 0.03–0.10 pt RMS of displacement on every corpus document of a few hundred values, mostly leaving a layout *more* regular than the copy, and erases whole-number originals; a smooth, coherent drift of at most 0.1–0.2 pt added after snapping does the same on every corpus document up to about 2,000 values; long TeX documents need 0.13 pt (latex-article) and 0.8 pt (PIC.pdf). In the wild, 31 of 34 producer families' leakers escaped, 10 of them below 0.2 pt. No false accusation in 6,763 attacked traces.
- **Real web PDFs (wild corpus, 2026-10-27):** the Signal walk returned every value exactly in all 1,974 of 2,000 sampled web PDFs that it could process; 5 were damaged and 5 needed more than 6 GB of memory, the one limitation found. About 12% of web PDFs are too small to trace (mostly scans); 31% of values are written with 0–2 decimals, which a copy (at least 3 at k = 1) cannot match ("Wild corpus survey").
- **Documents of several blocks (X13, 2026-10-28): the a-priori model needed the cross-block factor.** Every block is decrypted with the same offset, so innocent scores spread by √f more, f = 1 + (B − 1)/18 for B full blocks. Measured at production on 1 to 5 blocks: the per-trace deviation matches the closed form with f to within 0.1% (without f it was 2.8% off at 2 blocks and 10.6% at 5), for clean leaks, 16-member coalitions and noisy leaks; the corrected estimate matches τ to 0.1%; members' spread follows √f too. c\* and c\*/4 shrink by f (18% at 5 blocks) and level off for long documents (DECISIONS.md A28: per-block keys would lift the ceiling, not adopted); δ\* does not move. Accusations were always right: the per-trace threshold had the cross terms.
- **Perceptual shaping (X15, 2026-11-12 to 15): a larger watermark where the layout hides it survives rounding.** With `map9` (0.15 pt RMS on most coordinates, regular line spacing 0.1, baselines of glyph-positioned lines 0.05) the leaker is caught in every record after every position or operand is rounded to 1 pt on 64 of 84 documents (41 with the plain watermark), keeping 97% of the clean margin, with no clean leaker lost and no false accusation. Uniform 0.2 catches 77 but moves line spacing visibly. Implemented opt-in (C13).
- **Re-distilled leaks (X17, 2026-11-20): re-saving a copy with an ordinary PDF tool defeats today's tracer, but not the watermark.** Every tool that rewrites the content streams (`pdftocairo`, Ghostscript, `mutool convert`, Firefox's print) leaves 0–2 of 136 traceable documents traced, `mutool clean -s` about half; yet on the glyph positions the leaker correlates at a median of 0.90–1.00 and is the top user on 122–134 documents, innocents at most 0.37. Only outlining the text (Ghostscript `-dNoOutputFonts`, on request) removes every position. No false accusation. Page count with page sizes is the identification check that survives (all but printing); XMP DocumentID survives nothing. **Through the merged pipeline (D16, D18 with its second round; rerun 2026-12-15):** 716 of 1,589 leaks accused, all the right user, no false accusation; alignment adds partial tracing of the rewriting tools (`mutool convert` 26, Ghostscript 16, `pdftocairo` 7 of 159; `mutool clean -s` 123), printing and outlining are still never traced.
- **Detectability (X12, 2026-10-28): every copy is recognizable from one file.** qpdf's re-serialization alone flags 100% of copies at 0.8–1.9% false alarms on 1,966 web PDFs; the Signal values alone, with every cosmetic tell fixed, still detect 92% at 1% false alarms (AUC 0.997), from about 30 values on. The values are noise where producers write repeats, grids and zeros; leaving zeros unwatermarked lowers detection only to 83%.

## X1. Separation as the document grows

![X1](evaluation/x1-separation.png)

One leaker and 50 innocent users, 5 fresh encryptions per size, accused with the per-trace threshold. The layouts are synthetic; the scores do not depend on the values.

| M | σ_w measured | leaker | innocent σ (measured, range) | largest innocent | threshold (range) | leaker caught | false accusations |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 16 | 0.031–0.052 | 1.000 | 0.24–0.46 | 1.41 | 1.46–2.44 | 0 of 5 | 0 |
| 64 | 0.046–0.053 | 1.000 | 0.13–0.16 | 0.38 | 0.77–0.86 | 5 of 5 | 0 |
| 256 | 0.049–0.054 | 1.000 | 0.057–0.085 | 0.25 | 0.38–0.44 | 5 of 5 | 0 |
| 1,024 | 0.049–0.051 | 1.000 | 0.025–0.038 | 0.11 | 0.19–0.20 | 5 of 5 | 0 |
| 4,096 | 0.050–0.051 | 1.000 | 0.015–0.016 | 0.035 | 0.097–0.099 | 5 of 5 | 0 |
| 16,384 | 0.050–0.051 | 1.000 | 0.0072–0.0097 | 0.024 | 0.049 | 5 of 5 | 0 |
| 65,536 (4 blocks) | 0.050 | 1.000 | 0.0033–0.0054 | 0.014 | 0.0265–0.0267 | 5 of 5 | 0 |

- The leaker's score is 1 to three decimals, because e_sys/Δ is negligible next to the watermark.
- **Innocent spread.** Innocent scores spread as √((1 + 1/ℓ) f/M) on average, with the cross-block factor f = 1 + (B − 1)/18 for B full blocks (1.17 at M = 65,536; X13). *Re-measured 2026-10-28:* the M = 65,536 row came from the run of 2026-10-22, the day before the per-trace deviation got its cross-block terms (c031353); its threshold, 0.025, was the single-block value, about 8% too low. The rerun on `feature/apriori-multiblock` gives 0.0265–0.0267, as predicted with f; the other rows did not change beyond run-to-run variation and are kept from the first run. The per-trace threshold follows each record's actual spread, so it varies more between records at small M (1.46–2.44 at M = 16) and is nearly constant at large M.
- **Where the leaker is caught.** From M = 64 on, in every trace. The threshold reaches 1 at M ≈ (1 + 1/ℓ) · 2 ln(n/ε): about 37 values for these 51 users, about 52 for 10⁴ users. At M = 16 the threshold is above 1, so the leak is reported as untraceable and nobody is accused.

## X2. Quantization and noise (Eq 9)

![X2](evaluation/x2-quantization.png)

The leaker's copy is attacked before it leaks, on every Signal value (absolute positions in points). There are three attacks, all with the same noise variance δ²/12:
- rounding to a grid of step δ with a random offset per value (Eq 9's model: the grid is unrelated to the originals);
- rounding to multiples of δ;
- Gaussian noise.

The setup is 50 innocent users, 3 encryptions per dataset, accused with the per-trace threshold. The plot shows the leaker's score divided by the threshold; the leaker is caught above 1.

| dataset | M | threshold (no attack) | δ\* Eq 9 | δ\* per trace | δ\* fixed threshold (until 2026-10-22) | measured crossover (unrelated grid, noise) |
|---|---:|---:|---:|---:|---:|---|
| corpus `latex-article` (pdfLaTeX, 12 pages) | 1,908 | 0.144 | 7.6 pt | 1.26 pt | 0.42 pt | caught at 1 pt, missed at 2 pt |
| corpus `reportlab-integer` (whole numbers, 2 blocks) | 17,920 | 0.047 | 23.2 pt | 3.89 pt | 0.78 pt | caught at 2 pt, at the threshold at 4 pt |
| synthetic, 1 block | 16,384 | 0.049 | 22.2 pt | 3.72 pt | 0.76 pt | caught at 2 pt, at the threshold at 4 pt, missed at 6 pt |

- **Rounding acts as independent noise of variance δ²/12** on the article and the synthetic block, also on the aligned grid, because their values are not multiples of δ (1% of the article's positions are whole numbers).
- **On the whole-number document, the aligned grid is the originals' grid**, and it behaves completely differently (next section). Every value is an even number of points, hence a multiple of 0.2, 0.4, 1 and 2: at δ = 1 and 2 the copy is restored exactly (erased); at δ = 0.2–0.5 only the values whose watermark exceeds δ/2 keep anything.
- **The leaker's score follows σ_w² / (σ_w² + δ²/12)** (column `predicted_guilty` in the results) to within a few percent.
- **Deriving δ\*.** The noise also narrows the innocent spread, to σ_w √((σ_w²(1 + 1/ℓ) + v)/M) / (σ_w² + v), and that is the expected per-trace deviation D (`common.innocent_std`). Setting the leaker's score equal to z·D gives δ\* = σ_w √(12 (M/z² − (1 + 1/ℓ))) ≈ σ_w √(12M)/z, and the crossover lands there. A threshold fixed before the leak gave δ\* = σ_w √(12 (√M/z − 1)) instead, which grows only as M^(1/4). Over several blocks, 1 + 1/ℓ carries the cross-block factor f, which moves δ\* by under 0.01% (X13).
- **Eq 9 is right in form but not in constant.** It equates the noise's standard deviation with the signal, σ_w √(12M), whereas the leaker's score must clear z standard deviations of the innocent spread, which divides it by z ≈ 6.
  - For the paper's example (M = 10⁵, n = 10⁴, ε = 10⁻⁶), δ\* is **≈ 8 pt, not 54 pt** (1.16 pt with the fixed threshold).
  - A quantization of 2–4 pt moves lines and words by up to 1–2 pt: clearly visible, but tracing in long documents now survives it.
- **The paper's own PDF**, in a run before the corpus (M = 4,532, fixed threshold 0.090): δ\* was 0.55 pt; per trace it is ≈ 2.1 pt.

### Concentrated residuals: rounding whole-number originals to the grid

| `reportlab-integer`, aligned grid | leaker's score | threshold | largest innocent | innocent users accused (of 50) |
|---|---:|---:|---:|---:|
| δ = 0.2 pt | 0.60–0.62 | 0.056–0.058 | 0.028 | 0, 0, 0 |
| δ = 0.4 pt | 0.55–0.56 | 0.32–0.48 | 0.14–0.19 | 0, 0, 0 (fixed threshold 0.045: 12, 6, 11) |
| δ = 0.5 pt | 0.51–0.52 (one copy erased) | 0.83 | 0.18–0.36 | 0, 0 |
| δ = 1, 2 pt | erased (copy = original) | | | |

- **Why.** Rounding x + w to multiples of δ when x is a multiple of δ gives back x unless |w| > δ/2, so the residual is zero except on the few values where the watermark was that large. An innocent score then becomes a ratio of a few terms, much wider than √(1/M) with M = 17,920.
- **What changed.** The fixed threshold took M as the document's number of values and accused 6–12 innocent users per trace at δ = 0.4. The per-trace threshold sees that the residual sits on a few values and rises to 0.32–0.48. Nobody innocent is accused, and the leaker (0.55) is still caught at δ = 0.4. At δ = 0.5 too few values survive, and the threshold (0.83) exceeds the leaker's score: the leak is traced as nobody, which is the honest answer.

## X3. Averaging coalitions (Eq 10)

![X3](evaluation/x3-collusion.png)

c users average their copies (w_leak = (1/c) Σ w_k). The 50 users outside the coalition and every member are scored, with 2 encryptions per point. The tracer uses the per-trace threshold and is not told c; the a-priori estimate for c is recorded next to it.

| M | c | members caught | threshold (per trace) | a-priori estimate | false accusations | c\* |
|---:|---:|---:|---:|---:|---:|---:|
| 4,096 | 1–4 | 100% | 0.10–0.20 | 0.10–0.20 | 0 | ≈ 103 |
| 4,096 | 8–32 | 100% | 0.28–0.56 | 0.28–0.57 | 0 | |
| 4,096 | 64 | 90% | 0.80 | 0.81 | 0 | |
| 4,096 | 96 | 49% | 0.99 | 1.00 | 0 | ≈ 97 |
| 4,096 | 128 | 24% | 1.16 | 1.16 | 0 | |
| 4,096 | 192 | 4% | 1.41 | 1.43 | 0 | |
| 4,096 | 256 | 1% | 1.65 | 1.66 | 0 | ≈ 93 |
| 16,384 | 1–128 | 100% | 0.05–0.58 | 0.05–0.58 | 0 | ≈ 410 |
| 16,384 | 192 | 99% | 0.71 | 0.71 | 0 | |
| 16,384 | 256 | 90% | 0.83 | 0.83 | 0 | ≈ 373 |

- **Where the coalition escapes.** Every member's expected score is 1 (A14), and the threshold grows as √c, so the members' mean score meets it at c\* = M/(z²(1 + 1/ℓ)), z² = 2 ln(n/ε), where about half the members are caught. c\* depends on n = 50 + c, which is why it drifts with c. Measured and predicted c\* agree. Each member's score spreads around 1 by about √((1 + 1/ℓ)(c − 1)/M), so every member is caught only up to about c\*/4 (DECISIONS.md A14, "Guilty users"). Here every member was caught up to c = 32 at M = 4,096 and c = 128 at M = 16,384. X8 measures both bounds densely.
- **Innocent users were never accused**, with up to 256 colluders, although the tracer was not told c. With the old threshold the operator had to declare c_max: with c_max = 1 against a coalition of c ≥ 8, 2–33% of innocent users were accused (run of 2026-10-12). That failure mode is gone.
- **The per-trace threshold equals the a-priori estimate for a clean average** to within 1–2%, so the estimate is a reliable planning tool for choosing M against an expected coalition size.
- **Comparison with Eq 10 (= Eq 27).** Eq 10 has the same form, c_max < M / (4 C_B² ln(2n/ε)).
  - In the paper's normalization (S̄_j = S_j σ_w²/c), the threshold is τ̄ ≈ σ_w² √(2(1 + 1/ℓ) ln(n/ε) / (M c)), so **C_B = √(2(1 + 1/ℓ)) ≈ 1.5** (with ln(n/ε) for the one-sided tail).
  - The factor 4 of Eq 27 asks for every member, not half of them.
  - For the paper's example (M = 10⁵, n = 10⁴, ε = 10⁻⁶): **c\* ≈ 1,930** (half the coalition caught), and Eq 27 gives **≈ 480**. The paper's "on the order of 10³" sits between the two.
- **ℓ enters, weakly,** through the innocent spread's 1 + 1/ℓ (the spread of the per-slot energy of e1). This contradicts §6.3's statement that "ℓ does not factor into this spatial collusion bound".

## X3b. Averaging coalitions that add noise

c users average their copies and add Gaussian noise of RMS ρσ_w (ρ = 0, 0.5, 1, 2; one noise draw per encryption and ρ, shared by every c). Otherwise as X3: 50 innocent users, 3 encryptions per point, the per-trace threshold. Run 2026-12-09 (`run.py --only X3b`, 10 min; `docs/evaluation/data/X3b.json.gz`).

| M | ρ | leak RMS (pt) | every member caught up to | half caught at (predicted) |
|---:|---:|---:|---:|---:|
| 1,024 | 0 | 0.050 → 0.006 | 12 | ≈ 24 (25) |
| | 0.5 | 0.055 → 0.026 | 6 | ≈ 9 (8) |
| | 1 | 0.070 → 0.051 | 3 | ≈ 5 (4) |
| | 2 | 0.111 → 0.100 | 1 | ≈ 2.5 (2) |
| 4,096 | 0 | 0.050 → 0.006 | 48 | > 64 (96) |
| | 0.5 | 0.056 → 0.026 | 12 | ≈ 19 (19) |
| | 1 | 0.070 → 0.050 | 6 | ≈ 10 (10) |
| | 2 | 0.112 → 0.101 | 3 | ≈ 5 (5) |
| 16,384 | 0 | 0.050 → 0.006 | ≥ 64 | > 64 (366) |
| | 0.5 | 0.056 → 0.026 | 24 | ≈ 40 (40) |
| | 1 | 0.071 → 0.050 | 12 | ≈ 20 (20) |
| | 2 | 0.112 → 0.100 | 6 | ≈ 11 (10) |

Leak RMS: the leak's displacement from the original at c = 1 → c = 64. "Every member caught up to": the largest c measured with 100% (the next c had 71–96%). Predicted: `common.guilty_mean` against z × `innocent_std` with the noise.

- **A little noise collapses the ceiling from linear to square-root in M.** A member's expected score is (1/c)/(1/c + ρ²) and the threshold z√(((1 + 1/ℓ)/c + ρ²)/M)/(1/c + ρ²), so half the members are caught up to c ≈ √M/(zρ) once ρ²c ≫ 1, against c\* ∝ M for plain averaging. The predictions hold at every point.
- **The noise costs the coalition nothing visible.** At ρ = 0.5 every coalition of c ≥ 2 leaks a layout *less* displaced than a single copy (σ_w√(1/c + 0.25) < σ_w), yet the ceiling falls from ≈ 96 to ≈ 19 at M = 4,096 and from ≈ 366 to ≈ 40 at M = 16,384. At ρ = 1 the leak is displaced like one copy (0.050 pt RMS).
- **This is the classical limit of any additive watermark:** O(√(M/ln n)) colluders defeat it by averaging plus noise (Ergün, Kilian, Kumar, Eurocrypt 1999). The c\* bounds of X3, X8 and X13 hold only for coalitions that do not add noise.
- **Innocent users were never accused:** 0 of 21,600 innocent scores over 432 traces.

## X4. Attacks on a real PDF (the corpus's LaTeX article)

The whole pipeline runs at production parameters with 20 users on `latex-article` (pdfLaTeX, 12 pages, M = 1,908). The leaker's decrypted PDF is attacked as a file, then traced with `trace_document`. The tracer scores two domains with ε/2 each (DECISIONS.md E3):
- the absolute positions;
- the PDF's own operands (differences along text-line chains), with the per-trace bound of the residual the engine scores in that domain (see "The operand domain's threshold" below).

| attack | accused | leaker: absolute (threshold) | leaker: operands (threshold) | false accusations | layout shift, RMS / max |
|---|---|---|---|---:|---:|
| none | the leaker | 1.000 (0.145) | 1.000 (0.179) | 0 | 0.050 / 0.25 pt |
| operands rounded to 3 decimals | the leaker | 0.999 (0.145) | 1.000 (0.179) | 0 | 0.050 / 0.25 pt |
| operands rounded to 2 decimals | the leaker | 0.950 (0.141) | 0.996 (0.178) | 0 | 0.051 / 0.24 pt |
| operands rounded to 1 decimal | the leaker | 0.166 (0.057) | 0.848 (0.159) | 0 | 0.11 / 0.40 pt |
| operands rounded to 0 decimals | nobody | 0.001 (0.010) | 0.034 (0.046) | 0 | 0.65 / 2.7 pt |
| 2 copies averaged | both | 0.998, 1.002 (0.204) | 1.012, 0.988 (0.249) | 0 | 0.035 / 0.13 pt |
| 3 copies averaged | all 3 | 1.016, 1.000, 0.984 (0.250) | 1.025, 0.998, 0.977 (0.307) | 0 | 0.028 / 0.12 pt |

(Shifts from the run of 2026-10-12; the attacks are deterministic given the copy.)

Rerun 2026-10-27 after C7's revision (copies now written with the article's own 3 decimals and error feedback): the same picture. None 1.000 / 1.000 (thresholds 0.146 / 0.180); 3 decimals leave the copy unchanged (it already has 3); 2 decimals 0.967 / 0.999; 1 decimal 0.188 (0.062) / 0.822 (0.155); whole units 0.002 (0.010) / 0.027 (0.046), nobody accused; both averages accuse every member; no false accusation. X5 rerun the same day (3 records per width) reproduces its table's caught counts exactly: operand rounding 1/3 at A = 0.5 and 3/3 from 0.75 pt, position rounding 3/3 from 1 pt, nothing at A ≤ 0.25, no false accusation.

- **Averaging** works through real PDFs exactly as at the value level. It even makes the layout *more* accurate (σ_w/√c), and still names every member.
- **Rounding the operands hurts the absolute domain more than rounding absolute positions does** (X2). A `Td` operand is a relative move, so its rounding error accumulates down each text block (C8), and the absolute residual becomes a random walk.
  - At one decimal, the leaker's absolute score falls to 0.17, but the per-trace threshold falls with the noise to 0.057 (2.9×). In the operand domain the same rounding is only independent noise per operand, and the leaker scores 0.85, 5.3× its threshold.
  - At whole units, the leaker's operand score (0.034) is 0.74× its per-trace threshold (0.046; the fixed threshold was 0.172): close, but not accused. The attacker's copy is visibly damaged: lines moved by 0.65 pt RMS, up to 2.7 pt.
  - With `PIC.pdf` (M = 4,532, a run of 2026-10-07 before the corpus, fixed threshold), the same attacks gave the same picture: traced at one decimal (operand score 7.8× its threshold), missed at whole units (0.078 against 0.110, at 1.3 pt RMS).
- **Grids.** The LaTeX article stores almost no integer coordinates (1%), so rounding to whole units does not restore its original layout. Documents whose coordinates are round numbers are the case of X5, and of the aligned grid on `reportlab-integer` in X2.

## X5. Rounding back to the grid of round originals, and the dither

![X5](evaluation/x5-dither.png)

Many generators write integer coordinates (`72 740 Td`, `0 -13 Td`). Rounding a copy of such a document back to whole units restores the clean original exactly, since |w| < 0.5 pt. The watermark is not degraded but removed, and the δ ≈ 1 pt this needs is far below Eq 9's assumption of a grid unrelated to the originals.

The opt-in dither (DECISIONS.md C9) adds a secret offset d ~ U(−A/2, A/2) to every coordinate before encryption, the same for all users. The published layout is then no longer on any grid the attacker knows; the store keeps the dithered layout as the original.

The setup is a generated 40-page document with integer coordinates only (M = 4,960), 20 users, and 3 encryptions per width A, through the whole pipeline. There are two attacks on the leaker's PDF:
- its operands rounded to whole units;
- its absolute positions rounded to whole points, with the differences written back.

| A (pt) | operands rounded: caught | positions rounded: caught | margin, operands attack (absolute / operands domain) | margin, positions attack (absolute / operands domain) | shift RMS / max (pt) |
|---:|---|---|---|---|---:|
| 0 | erased (copy = original) | erased | — | — | 0.051 / 0.24 |
| 0.25 | 0 / 3 | 0 / 3 | ≤ 0.12 / ≤ 0.12 | ≤ 0.12 / ≤ 0.12 | 0.088 / 0.30 |
| 0.5 | 1 / 3 | 0 / 3 | 0.27–0.37 / 0.64–1.08 | ≤ 0.08 / ≤ 0.16 | 0.15 / 0.41 |
| 0.75 | 3 / 3 | 0 / 3 | ≤ 0.55 / 2.37–2.64 | ≤ 0.33 / ≤ 0.23 | 0.22 / 0.55 |
| 1 | 3 / 3 | 3 / 3 | 0.25–0.31 / 2.43–2.83 | 1.85–2.20 / 1.46–1.98 | 0.29 / 0.65 |
| 1.5 | 3 / 3 | 3 / 3 | 0.12–0.34 / 2.57–2.73 | 2.42–2.70 / 1.93–2.30 | 0.44 / 0.89 |
| 2 | 3 / 3 | 3 / 3 | 0.31–0.53 / 2.58–2.65 | 1.82–2.19 / 1.57–1.96 | 0.58 / 1.12 |

The margin is the leaker's score divided by the per-trace threshold. Without an attack the leaker is caught with margins of about 11 (absolute) and 9 (operands) at every A. No innocent user was accused in any run.

- **Without the dither, rounding to the grid removes the watermark completely.** The attacked copy is identical to the original, and the tracer reports that the copy carries no watermark.
- **With the dither, the leaker is accused.** The width needed follows subtractive-dither theory: only once A covers a whole grid cell is the rounding error independent of the watermark, and the attack then behaves like X2's unrelated grid at δ = 1 pt, which the per-trace threshold survives at this M (δ\* ≈ 2 pt).
  - Against operand rounding, the operand-domain dither d_i − d_{i−1} (triangular, width 2A) suffices from A = 0.75 pt.
  - Against rounding absolute positions, the dither itself must cover the cell: A ≥ 1 pt.
  - Margins are 1.8–2.8×. With the fixed threshold (run of 2026-10-12) the best margin levelled off at about 0.5, and nobody was accused.
- **The price is paid by every copy.** With A = 1 pt, coordinates move by 0.29 pt RMS and up to about 0.65 pt from their original positions: six times the watermark's σ_w, and beyond Eq 12's 0.15 pt envelope.
  - The dither moves whole lines and text blocks (`Td`, `Tm`, `cm` translations). Glyph spacing within a line (kerning, `TJ`) is untouched, so the kerning argument behind Eq 12 does not apply directly.
  - Lines and margins still become visibly less regular at A = 1 pt.
- **So the dither stays opt-in and off by default** (DECISIONS.md C9, decided 2026-10-07 because the shift is visible). It now turns a complete erasure into an accusation, at a visible cost.

## X6. Can an invisible offset do the same?

The dither of X5 is visible because every line moves independently, breaking alignment. An offset that keeps each text block's internal alignment, one rigid shift d ~ U(−0.5, 0.5) pt per block, is invisible. X6 tests whether it still protects integer coordinates.

- **Layout:** 80 blocks of 50 integer coordinates (M = 4,000), at production parameters, with 20 users.
- **Attacks:**
  - rounding every value to the integer grid;
  - snapping each block back onto the grid after estimating its common offset (the circular mean of its fractional parts), which is as invisible to a reader as the offset itself.

| offset | shift RMS (pt) | rounding to the grid | snapping blocks to the grid |
|---|---:|---|---|
| none | 0.050 | erased (copy = original) | erased |
| per value, A = 1 pt (X5's dither, visible) | 0.29 | 2.08× threshold | 1.29× |
| per block, rigid, A = 1 pt (invisible) | 0.29 | 1.89× | **−0.03×** (no trace) |

The leaker's score is given as a multiple of the per-trace threshold. The largest innocent score was at most 0.38× the threshold, and nobody innocent was accused. (With the fixed threshold, 2026-10-12: 0.27×, 0.18×, 0.35× and 0.003×.)

- **The invisible offset only stops a naive attacker.** An attacker who knows the layout is regular undoes it without visible change, and the copy loses its watermark again. The per-value dither keeps the leaker accused after both attacks, because it breaks the alignment that makes it visible.
- **This is general.** Rounding to a grid is one case of *predicting* the original layout and snapping the copy onto the prediction. Any offset that preserves the layout's regularity can be estimated and removed the same way; only an offset that breaks the regularity (and is therefore visible) survives. The watermark can only survive on coordinates whose originals the attacker cannot predict to within its size (TODO.md, "Resist rounding to round originals without visible cost").

## X7. Calibration: false accusations over 10⁵ innocent scores

![X7](evaluation/x7-calibration.png)

`run.py --only X7` (not in the default run; 1,936 s on 2026-10-22, of which 772 s generated the keys). The setup (DECISIONS.md G3):
- 1,000 users in an on-disk store, reused across records;
- 40 fresh records each at M = 256 and M = 4,096 with a single leaker, and 40 at M = 4,096 with 4-user averaging coalitions;
- 119,760 innocent scores in all, each normalized by its trace's `TraceDeviation` D (z), and also by the a-priori spread √((1 + 1/ℓ) c/M) (z_apriori).

| case | std of z | std of z_apriori | largest \|z\| | false accusations at ε = 10⁻² / 10⁻³ / 10⁻⁶ | per-trace τ / a-priori estimate |
|---|---:|---:|---:|---|---:|
| M = 256, c = 1 | 0.996 | 1.005 | 4.17 | 0 / 0 / 0 | 1.008 |
| M = 4,096, c = 1 | 1.005 | 1.006 | 4.64 | 0 / 0 / 0 | 1.001 |
| M = 4,096, c = 4 | 1.001 | 1.000 | 4.04 | 0 / 0 / 0 | 0.998 |

The per-trace thresholds were z = 4.80, 5.26 and 6.44 deviations D (n = 1,000; one-sided).

| \|z\| above | measured | N(0, 1) | sub-Gaussian bound 2·exp(−t²/2) |
|---:|---:|---:|---:|
| 2 | 4.55·10⁻² | 4.55·10⁻² | 0.27 |
| 3 | 2.71·10⁻³ | 2.70·10⁻³ | 2.2·10⁻² |
| 4 | 5.0·10⁻⁵ (6 scores) | 6.3·10⁻⁵ | 6.7·10⁻⁴ |
| 4.5 | 1.7·10⁻⁵ (2 scores) | 6.8·10⁻⁶ | 8.0·10⁻⁵ |
| 5 | 0 | 5.7·10⁻⁷ | 7.5·10⁻⁶ |

- **The deviation is exact, in every case:** z has unit variance to within the sampling error, for single leakers and coalitions alike and at M = 256 as at 4,096. This is the measurable side of A15's assumption that the sampler meets its specification. A sampler spread larger than `OffsetSigma` by 1% would show here as a std of 1.01.
- **The tail is Gaussian down to 10⁻⁴**, an order of magnitude inside the bound the threshold uses. The bound is therefore conservative: at ε = 10⁻² the expected count of false accusations was 0.03 per case (Gaussian), well below the 0.4 the bound allows, and 0 were observed.
- **The a-priori normalization also gives unit variance (z_apriori)**: the 1 + 1/ℓ correction of the estimate is right, and for these clean leaks the estimate and the per-trace threshold agree to within 1%.
- **A smaller version runs in the slow test tier** (`engine/python/tests/test_calibration.py`: N = 2048, 200 users, 75 records). It checks the a-priori spread, that z = S/D has unit variance, and the per-trace false accusations at ε = 10⁻² against a Poisson bound, each with a false-failure probability of 10⁻⁷.
- *Before 2026-10-22* X7 calibrated the fixed threshold: its innocent spread was 1.056–1.064 × the assumed √(c/M) (the missing 1 + 1/ℓ), and one innocent user was accused at ε = 10⁻² (M = 256).

## X8. Coalitions near both bounds (c\*/4 and c\*)

![X8](evaluation/x8-coalition-bounds.png)

`run.py --only X8` (not in the default full run; in the default `--quick` run, so the nightly smoke test covers it). 799 s on 2026-10-22. It measures how many members of an averaging coalition the per-trace threshold accuses near the two sizes A14 derives:
- **c\*** = M/(z²(1 + 1/ℓ)), z² = 2 ln(n/ε): the threshold for a clean c-copy average reaches the members' mean score 1, so about half the members are caught;
- **c\*/4**: the threshold is about 1/2, and every member should clear it by about z member deviations (Eq 26/27's margin).

X3 samples c on a doubling grid; X8 samples it densely around both bounds.

**Method.**
- **Setup:** production parameters, ε = 10⁻⁶. One pool of n = 200 users is scored in every trace, so z, c\* and c\*/4 are the same for every c.
- **Sizes:** c\* ≈ 23.8 and c\*/4 ≈ 6.0 at M = 1,024; c\* ≈ 95.2 and c\*/4 ≈ 23.8 at M = 4,096. c = round(f·c\*) for 16 factors from 0.15 to 1.5, dense around 0.25 and 1.
- **Records:** 100 per M, each a fresh synthetic layout with the pool shuffled (seeded). The first c users of that order average their copies, so coalitions are nested within a record and independent across records.
- **Tracer:** never told c.
- **Scoring shortcut (accepted by the user):** each user's expected watermark is computed once per record, and every coalition is scored from it with the formula `trace_scores` uses. This takes 13 minutes instead of about 3 hours. On the first record of each M it is checked against the engine path, and must agree (see the docstring of `experiments.coalition_bounds`).

| M | c (c/c\*) | threshold | members caught: predicted / measured | worst trace | ≥ 1 member accused | member std: measured / predicted |
|---:|---|---:|---:|---:|---:|---:|
| 1,024 | 6 (0.25) | 0.50 | 1.000 / 1.000 | 1.000 | 100 of 100 | 0.072 / 0.074 |
| 1,024 | 14 (0.59) | 0.77 | 0.973 / 0.966 | | 100 of 100 | 0.121 / 0.120 |
| 1,024 | 24 (1.0) | 1.00 | 0.489 / 0.495 | 0.33 | 100 of 100 | 0.157 / 0.159 |
| 1,024 | 36 (1.5) | 1.23 | 0.125 / 0.118 | | 100 of 100 | 0.195 / 0.196 |
| 4,096 | 24 (0.25) | 0.50 | 1.000 / 1.000 | 1.000 | 100 of 100 | 0.081 / 0.080 |
| 4,096 | 57 (0.60) | 0.77 | 0.966 / 0.963 | | 100 of 100 | 0.124 / 0.124 |
| 4,096 | 95 (1.0) | 1.00 | 0.505 / 0.509 | 0.40 | 100 of 100 | 0.160 / 0.161 |
| 4,096 | 143 (1.5) | 1.22 | 0.132 / 0.132 | | 100 of 100 | 0.197 / 0.198 |

- **The member model holds everywhere.** At all 32 points the measured fraction caught matches the Gaussian member model, N(1, (1 + 1/ℓ)(c − 1)/M) against each trace's threshold, to within about 1 percentage point. The members' spread matches √((1 + 1/ℓ)(c − 1)/M) to within 2–4%.
- **c\*/4: every member caught in every trace.** At M = 4,096, 2,400 member scores were all accused: the per-member miss rate is below 0.13% at 95% confidence (below 0.5% at M = 1,024, from 600 scores). The lowest member scored 2.85 predicted deviations above the threshold (3.63 at M = 1,024). In practice every member was still caught up to c = 38 (1.6 × c\*/4) at M = 4,096 and c = 8 (1.3 × c\*/4) at M = 1,024.
- **The miss rate at c\*/4 can only be bounded, not observed.** The model predicts about 10⁻¹⁰ per member, which no affordable run can see (the user chose to report the bound, 2026-10-22). As supporting evidence, X8 checks the members' score distribution itself, as X7 does for innocent users. The lower tail of z = (S − 1)/√((1 + 1/ℓ)(c − 1)/M), over all member scores, against N(0, 1):

  | z below | M = 1,024 (27,000 scores) | M = 4,096 (107,600 scores) | N(0, 1) |
  |---:|---:|---:|---:|
  | −1 | 1.63·10⁻¹ | 1.60·10⁻¹ | 1.59·10⁻¹ |
  | −2 | 2.33·10⁻² | 2.21·10⁻² | 2.28·10⁻² |
  | −3 | 1.56·10⁻³ | 8.4·10⁻⁴ | 1.35·10⁻³ |
  | −3.5 | 2.6·10⁻⁴ (7 scores) | 8.4·10⁻⁵ (9 scores) | 2.3·10⁻⁴ |
  | −4 | 0 | 0 | 3.2·10⁻⁵ |

  The tail is Gaussian as far as it can be seen (`docs/evaluation/x8-member-tail.png`). At M = 4,096 it is slightly lighter than the model, so the model's miss rate is if anything pessimistic.
- **c\*: half the coalition**, 49.5% and 50.9% (model 48.9% and 50.5%). In the worst single trace 33–40% of the members were caught.
- **At least one member was accused in every one of the 3,200 traces.** Below c\* this is guaranteed: an exact average's member scores sum to c, measured to within 8·10⁻⁶. Above c\*, where the threshold exceeds 1 (908 traces), it still happened every time, because the members' spread puts some above the threshold. That is not a guarantee.
- **No false accusation** among the 505,400 innocent scores.

## X10. Written precision: fewer decimals

![X10](evaluation/x10-precision.png)

`run.py --only X10` (not in the default full run; in the default `--quick` run). 918 s on 2026-10-27, its 20 users kept in `build/evaluation/X10-store`. It measures the candidate rules of TODO.md, "Written precision: fewer decimals", on the nine corpus PDFs and PIC.pdf through the real pipeline (`encrypt_document`, `decrypt_document`, `trace_document`; DECISIONS.md G5). The full tables per document × rule, the chain-depth breakdown and the cap statistics are in `docs/dev-logs/precision-measurement-2026-10-27.md`.

**Method.**
- **One decrypted copy per record, rewritten under every rule** from the same decrypted positions with the public API (`signal_values`, `rewrite_signal`, `format_operand`; C10), so the rules differ only in their rounding. In the run below R0 was the client's copy itself (checked byte for byte); since C7's revision R0 is written by `inject` with a legacy manifest, and the client's copy is checked against the implemented rule instead (below). 6 records per document, 15 when M < 500; 20 users.
- **Rules.** R0 today (C7, step in [10⁻⁶, 10⁻⁵) pt); R1 3 decimals of the operand unit, no feedback; R2 3 decimals with error feedback (each chained `Td` difference from the previous position as it will be read back); R3 the original's own maximum decimals D, with feedback, never a step coarser than 0.01 pt (the cap) nor finer than C7's; R4 as R3 per operator class (`Td`/`TD`, `Tm`, `cm`).
- **Checked on every record:** rewriting then extracting returns the intended positions, and with feedback each is within half a step of its target.

Added error (RMS, pt) · share of operands written with more decimals than the original's maximum. D is that maximum; σ_w = 0.05 pt.

| document (M, k) | D | R0 | R1 | R2 | R3 | R4 |
|---|---:|---|---|---|---|---|
| `latex-article` (1,908, 1) | 3 | 1.1·10⁻⁶ · 100% | 1.1·10⁻³ · 0% | 2.9·10⁻⁴ · 0% | 2.9·10⁻⁴ · 0% | 2.9·10⁻⁴ · 0% |
| `xelatex-cjk` (82, 1) | 3 | 1.1·10⁻⁶ · 100% | 7.9·10⁻⁴ · 0% | 2.9·10⁻⁴ · 0% | 2.9·10⁻⁴ · 0% | 5.1·10⁻⁴ · 0% |
| `lualatex-a0` (56, 1) | 3 | 2.8·10⁻⁷ · 100% | 3.0·10⁻⁴ · 0% | 3.0·10⁻⁴ · 0% | 3.0·10⁻⁴ · 0% | 3.0·10⁻⁴ · 0% |
| `writer-report` (324, 1) | 3 | 2.9·10⁻⁷ · 100% | 2.9·10⁻⁴ · 0% | 2.9·10⁻⁴ · 0% | 2.9·10⁻⁴ · 0% | 2.9·10⁻⁴ · 0% |
| `chromium-page` (310, 0.24–1) | 7 | 4.8·10⁻⁶ · 0% | 4.6·10⁻⁴ · 0% | 2.1·10⁻⁴ · 0% | 2.1·10⁻⁶ · 0% | 2.2·10⁻⁶ · 0% |
| `reportlab-integer` (17,920, 1) | 0 | 2.9·10⁻⁷ · 100% | 2.9·10⁻⁴ · 99% | 2.9·10⁻⁴ · 99% | 2.9·10⁻³ · 92% | 2.9·10⁻³ · 92% |
| `gs-redistilled` (846, 0.1–1) | 5 | 3.7·10⁻⁷ · 66% | 3.3·10⁻⁴ · 0% | 2.5·10⁻⁴ · 0% | 2.5·10⁻⁶ · 0% | 1.6·10⁻³ · 0% |
| `cairo-slides` (328, 1–40) | 6 | 5.8·10⁻⁶ · 46% | 0.012 · 0% | 5.0·10⁻³ · 0% | 4.8·10⁻⁶ · 0% | 7.2·10⁻⁵ · 0% |
| `scan` (2, 1) | 0 | 2.7·10⁻⁷ · 100% | 2.9·10⁻⁴ · 100% | 2.9·10⁻⁴ · 100% | 3.0·10⁻³ · 97% | 3.0·10⁻³ · 97% |
| `PIC` (4,532, 1) | 3 | 1.3·10⁻⁶ · 100% | 1.3·10⁻³ · 0% | 2.9·10⁻⁴ · 0% | 2.9·10⁻⁴ · 0% | 2.9·10⁻⁴ · 0% |

- **For the 3-decimal producers with k = 1 (TeX engines, LibreOffice, PIC.pdf), R2 = R3 = R4:** 2.9·10⁻⁴ pt RMS and 5.0·10⁻⁴ pt max (0.6% of σ_w), and the operands above the producer's maximum fall from 100% to 0%. This reproduces the single-PDF measurement of 2026-10-09 on PIC.pdf.
- **Error feedback is what makes fewer decimals free.** Without it (R1) the error grows as √depth along text-line chains: 2.2·10⁻³ pt at depth ≥ 50 on PIC.pdf, and on `cairo-slides` (k = 8–40) 0.012 pt RMS (24% of σ_w), max 0.057 pt, leaker score 0.944. With it, every position carries one rounding at any depth.
- **Large units:** fixed 3 decimals with feedback (R2) cost 10% of σ_w on `cairo-slides` (max 0.020 pt); matching (R3) writes cairo's own 6 decimals, 4.8·10⁻⁶ pt.
- **Whole-number documents cannot be matched:** `reportlab-integer` and `scan` write no decimals, and the watermark needs 2–3. The cap overrides the match on 100% of their values, and 92–100% of the operands stay above the original's maximum under every rule.
- **Per operator class:** document-wide matching (R3) still leaves classes above their own maximum (xelatex-cjk `cm` 100%, gs-redistilled `Tm` 90% and `cm` 100%, cairo-slides `cm` 99%, chromium-page `cm` 30%). R4 removes them, except on classes the original writes as whole numbers, where the cap forces 1–2 decimals (gs-redistilled: 29% of the values, 1.6·10⁻³ pt RMS).
- **Tracing is insensitive to every rule:** leaker margins move by less than 0.5% in both domains, except R1 on cairo-slides (−2.4%). There was no false accusation in 1,938 trace results. Untraceable leaks (scan, M = 2, and 3 of 15 lualatex-a0 records, M = 56) are untraceable under every rule.
- **No rule restores the zeros.** The originals write 17–39% of their Signal operands as exact zeros (TeX's `0 -11.955 Td`, cairo, Ghostscript). Every copy, today's and every rule's, has 0–4%, because a watermarked zero is no longer zero. Matching the decimals does not remove this giveaway.

### Implemented: R4 with a 0.001 pt cap (2026-10-27)

The user chose per-class matching with error feedback, a coarsest step of 0.001 pt and C7's former step as the finest (DECISIONS.md C7); `inject` writes it. The full X10 was rerun with that rule as an extra variant ("R4 cap 0.001", `experiments.IMPLEMENTED`; 1,213 s, 20 new users), and on every one of the 114 records the client's copy equals it byte for byte. Added error RMS / max (pt) · operands above their class's maximum, against R0 (the former rule) in the same run:

| document | implemented | R0 (former) |
|---|---|---|
| `latex-article`, `lualatex-a0`, `writer-report`, `PIC` | 2.8–2.9·10⁻⁴ / 5.0·10⁻⁴ · 0% | 2.9·10⁻⁷–1.4·10⁻⁶ · 100% |
| `xelatex-cjk` | 2.9·10⁻⁴ / 5.0·10⁻⁴ · `Td` 0%, `cm` 93% (whole numbers) | 9.7·10⁻⁷ · 100% |
| `chromium-page` | 2.2·10⁻⁶ / 4.9·10⁻⁶ · 0% (the C7 step binds on 98% of the values) | 4.7·10⁻⁶ · `cm` 32% |
| `reportlab-integer` | 2.9·10⁻⁴ / 5.0·10⁻⁴ · 99% (whole numbers: 3 decimals) | 2.9·10⁻⁷ · 100% |
| `gs-redistilled` | 1.6·10⁻⁴ / 5.0·10⁻⁴ · `Td`, `Tm` 0%, `cm` 100% (whole numbers) | 3.8·10⁻⁷ · 66% |
| `cairo-slides` | 7.2·10⁻⁵ / 5.0·10⁻⁴ · 0% | 6.1·10⁻⁶ · 47% |
| `scan` | 2.7·10⁻⁴ / 4.8·10⁻⁴ · 100% | 2.7·10⁻⁷ · 100% |

- **The added error is at most 0.6% of σ_w** (5·10⁻⁴ pt max) on every document, and the leaker's margin is within 0.01% of R0's in both domains on every document; all leakers caught as under R0 (the scan, M = 2, never), and no false accusation in any trace of the run.
- **Against R4 at the 0.01 pt cap** the 0.001 pt cap costs nothing on the documents that write decimals and is 10× more accurate where a class is whole numbers (reportlab-integer 2.9·10⁻⁴ instead of 2.9·10⁻³ pt, scan 2.7·10⁻⁴ instead of 2.4·10⁻³ pt, gs-redistilled 1.6·10⁻⁴ instead of 1.6·10⁻³ pt), at the price of one more decimal there (99% instead of 92% above the maximum on reportlab-integer: detectable either way).
- **Zeros:** the implemented copies have 0% exact zeros on every document, against the originals' 17–39% (TODO.md, "The protection is still detectable").

### Limits of matching

![X10 limits](evaluation/x10-limits.png)

- **The cap matters only where the original has fewer decimals than the watermark needs.** Every producer that writes decimals writes at least 3 (step ≤ 0.001 pt at k ≤ 1), so on eight of the ten documents the cap never overrides R3 at any value from 0.001 to 0.05 pt. On the whole-number documents it overrides 100%. There, caps of 0.001–0.005 pt write 3 decimals (2.9·10⁻⁴ pt, 99% detectable), and caps of 0.01–0.05 pt write 2 (2.9·10⁻³ pt, 6% of σ_w, 92% detectable). At 2 decimals, the 8% of values whose watermark is under half a step (|w| < 0.005 pt) round back to the original and lose it.
- **At k = 1 the cap has only decades:** 0.001, 0.002 and 0.005 pt all give 3 decimals; 0.01, 0.02 and 0.05 pt all give 2. Intermediate caps act only on units that are not powers of ten. For 3 decimals with a cap on `cairo-slides`, the error is 1.9·10⁻⁴, 5.0·10⁻⁴, 1.6·10⁻³, 2.9·10⁻³ and 5.0·10⁻³ pt at caps 0.001, 0.005, 0.01, 0.02 and 0.05, raising the decimals of 87%, 87%, 51%, 20% and 0% of the values. That stays within cairo's own 6 decimals, so it is undetectable at every cap.
- **The finest limit binds only on Chromium** (up to 7 decimals at k = 0.24–1, below C7's step on 100% of its values). Matching in full down to the 10⁻⁹ pt floor changes nothing measurable: error 2.1·10⁻⁸ vs 2.1·10⁻⁶ pt, leaker score 1.000000 both, 0% above the maximum both. Neither histogram resembles Chromium's (56% whole numbers): the copies have 5 decimals (C7) or 7 decimals (full match) on 90% of their operands. Matching in full would give up two of C7's three decades above the key-recovery floor for no gain.

## X11. Blind regularity snapping

![X11](evaluation/x11-tradeoff.png)

`run.py --only X11` (not in the default full run; in the default `--quick` run). 1,354 s on 2026-11-09 for the corpus and PIC.pdf (after anchoring step snapping's absolute lines, below), the wild stage (`snapping.py --wild`) 1,775 s the same day; its 20 users kept in `build/evaluation/X11-store` (DECISIONS.md G6). The attacker holds only their own decrypted copy: no keys, no original, no other copy. They predict the original from the layout's own regularity and snap the copy onto the prediction, then publish it; the copy is traced as any leak.

**Method.**
- **Copies** from the real pipeline (encrypt with the store, decrypt as one of 20 users, the leaker rotating), 3 records per document, 5 below M = 500, at production parameters. Every attack writes the decrypted PDF with `signal.rewrite_signal` (C10) at the copy's own decimals per class, with error feedback along chains, as the client writes; the read-back is checked.
- **Attacks** (`evaluation/snapping.py`; 169 configurations): *zero* (operands within t of 0 set to 0); *step* (the steps between successive values of a sequence, i.e. a text-line chain or successive absolute lines, clustered per class, axis and unit and set to their cluster's median, rounded to the copy's decimals; absolute lines (not chained in the PDF) are placed by a least-squares fit of each run's offset and each step cluster's value to the copy's own positions, so a run of thousands of lines carries no drift: before 2026-11-09 each was placed from its snapped predecessor, which accumulated the medians' rounding errors over the document, 6.8 pt on `reportlab-integer`); *align* (absolute positions clustered per axis: line and block starts, shared baselines); *grid* (values within t of a whole, half or tenth point, or of a grid inferred from the copy); *repeat* (instructions at near-equal (x, y) on many pages: running heads, footers); *prog* (runs of near-constant steps fitted to a progression); *metric* (a run's start predicted from the previous run's start plus its advance width from `/Widths` or `/W`, Tf, Tc, Tw, Tz and `TJ` kerning, with the producer's constant gap learned from the copy); *drift* (step snapping followed by a smooth displacement of at most d = 0.05–0.3 pt, the same function of the position on every page, or the displacement alone: coherent noise that keeps alignments and repeated positions shared; not part of the combined pipelines, whose later stages would partly undo it); and four *combined* pipelines C1–C4 from cautious to aggressive. Gaps 0.01–0.5 pt, minimum groups 2–5. Clustering is a median shift (a group is about two gaps wide); TODO.md's single linkage is kept as a variant (`*-link`): dense values chain into one wide cluster and its median moves whole groups by tenths of a point.
- **Scored** with `trace_document`'s formulas from cached expected watermarks (G6), checked against `trace_document` itself on 72 attacked copies (the clean copy and C3 on every record, except two C3 copies of `reportlab-integer` that equal the original): identical scores, thresholds and accusations.
- **The attacker's cost, on coordinates only** (no rendering, the user's decision): displacement from the copy and from the original (RMS, max), and the *relative* error: the distances between neighbouring values of each sequence against the original's. The copy's own relative error is σ_w√2 ≈ 0.070 pt.
- **Watermark accounting:** with w the true watermark and r the residual the attack leaves, a = ⟨r, w⟩/⟨w, w⟩ is the watermark amplitude kept and ‖r − a w‖²/‖w‖² the noise added; the leaker's score is about a/(a² + noise).

**Where tracing stops** (the frontier of the figure: the cheapest attack, by displacement from the copy, whose leaker margin averaged over the records falls below 1; margins are score/threshold, absolute/operand domain):

| document (M) | clean margin | attack | displacement from the copy, RMS / max (pt) | relative error left (copy: 0.070) | margin | caught | kept / noise |
|---|---:|---|---|---:|---|---|---|
| `lualatex-a0` (56) | 1.28 | align xy, g = 0.15, m = 3 | 0.032 / 0.12 | 0.056 | 0.995 / – | 3 of 5 | 0.64 / 0.27 |
| `xelatex-cjk` (82) | 1.51 / 1.25 | align xy, g = 0.5, m = 2 | 0.047 / 0.20 | 0.057 | 0.86 / 0.72 | 0 of 5 | 0.54 / 0.68 |
| `reportlab-integer` (17,920) | 21.9 | grid absolute, 1 pt, t = 0.3 | 0.050 / 0.23 | 0 | erased | 0 of 3 | 0 / 0 |
| `writer-report` (324) | 2.93 | step xy, g = 0.1, m = 5 | 0.051 / 0.16 | 0.034 | 0.73 / – | 1 of 5 | 0.14 / 0.34 |
| `cairo-slides` (328) | 2.90 / 2.38 | align xy, g = 0.5, m = 2 | 0.069 / 0.45 | 0.086 | 0.89 / 0.61 | 2 of 5 | 0.38 / 1.45 |
| `chromium-page` (310) | 2.89 / 2.40 | drift xy, d = 0.1 | 0.091 / 0.32 | 0.054 | 0.57 / 0.76 | 0 of 5 | 0.31 / 2.61 |
| `gs-redistilled` (846) | 4.70 / 4.04 | step xy, g = 0.5, m = 2 | 0.104 / 0.81 | 0.077 | 0.63 / 0.96 | 2 of 3 | 0.24 / 3.6 |
| `latex-article` (1,908) | 6.96 / 5.63 | C3 | 0.128 / 0.73 | 0.046 | 0.39 / 0.91 | 1 of 3 | 0.13 / 5.9 |
| `PIC` (4,532) | 10.8 / 8.92 | C4 | 0.82 / 4.7 | 0.344 | −0.08 / 0.50 | 0 of 3 | −0.12 / 262 |

At ≤ 0.34 pt every PIC record was caught (C3: 0.51 / 1.69, by the operand domain). Without the drift, the cheapest escape on `chromium-page` is C4 at 0.16 pt. Full tables per attack and document: `docs/dev-logs/x11-snapping-2026-10-28.md` (the first run) and `docs/dev-logs/x11-step-snap-2026-11-09.md` (this one).

- **No false accusation** in any of the 6,253 attacked traces of the corpus run, nor in the 510 of the wild stage.
- **On documents of a few hundred values, a blind attacker removes tracing at 0.03–0.10 pt RMS of displacement from the copy** (one to two σ_w), and on four of the six the layout they publish is *more* regular than the copy: its relative error is 0.034–0.057 pt against the copy's 0.070 (0.077 on `gs-redistilled` and 0.086 on `cairo-slides`; `x11-relative.png`). By these coordinate measures the attacked copy is closer to the original's relative layout than the copy itself (renders were not compared). Alignment snapping alone suffices on the smallest documents; step snapping restores LibreOffice's absolute lines (0.03 pt from the original, below the copy's 0.05) and removes the watermark from them; a coherent drift is the cheapest escape on Chromium's page.
- **Whole-number originals are erased blindly**: rounding the absolute positions within 0.3 pt of a whole point restores `reportlab-integer` exactly (X5, without knowing the grid in advance: the copy's fractional parts show it), C3 erases it, and step snapping alone brings it within 0.002 pt of the original. The inferred grid at t = 0.2 restored 99% of the values but left the few with |w| > 0.2 pt, and the per-trace threshold still caught the leaker on them (margin 1.52, 3 of 3).
- **Large TeX documents resist cheap snapping.** On `latex-article` the frontier crosses 1 only at 0.13 pt RMS (C3, 1 record of 3 still caught by the operand domain), on PIC.pdf at 0.82 pt RMS with lines moved by up to 4.7 pt (C4), which no longer preserves the layout. The reason: pdfTeX writes positions on its own fine grid, so a 11.9552 pt leading is written as 11.955 and 11.956 in turn and no cluster median restores the steps (0–6% of the snapped steps exact). Snapping then *adds* noise instead of removing the watermark, and the per-trace threshold, which follows the noise, keeps the leaker accused in the operand domain. The October estimate (PIC.pdf, Gaussian stand-in, single linkage on line steps: score 1.000 → 0.015 at 0.28 pt) is reproduced only in the absolute domain: single-linkage step snapping drops PIC's absolute margin to 1.09 at 0.28 pt RMS, but its operand margin stays 5.2.
- **Coherent drift drowns the watermark without making the layout irregular.** A smooth displacement of at most d pt after step snapping (the same function of the position on every page, so alignments and repeated positions stay shared) got every document but PIC.pdf unaccused at d = 0.2 (0.13–0.19 pt RMS), and the small LibreOffice, Chromium and LuaLaTeX documents at d = 0.1 (0.07–0.09 pt). The drift alone, which keeps the whole watermark, escaped only on `lualatex-a0`. On PIC.pdf it left the leaker at 2.2× the threshold even at d = 0.3. Its relative error at d = 0.2 is 0.09–0.19 pt, above the copy's, but coherent.
- **Why tracing fails: drowning on most documents, removal on the absolute-line producers.** At the escapes the attacker keeps 13–64% of the watermark's amplitude and adds 0.27–5.9 times its energy as noise (262 times on PIC); on `writer-report` and `reportlab-integer` the predictable values are restored (kept 0.14 and 0, noise 0.34 and 0). The noise is coherent: whole groups move together, so a reader sees a regular layout. Exact restoration happens only for exact zeros (all snapped zeros), alignments (0–65% of the snapped positions, depending on whether the producer writes them exactly alike) whole-number grids (100%) and the steps of whole-number absolute lines (up to 72%); the attack surface is large (77–100% of each original's values are a zero, a repeated step, a shared position, on a half point, or a repeated pair), but the attacks restore exactly only 0–49% of it (100% on the whole-number document's grid).
- **Single attacks.** At ≤ 0.05 pt of displacement, alignment snapping costs the most margin on most documents (to 0.44–0.73× its clean value), repeated elements and alignment on `reportlab-integer` (0.30×), the drift on `lualatex-a0` (0.66×); step snapping 0.56–0.91× (before 2026-11-09 it seemed to raise `reportlab-integer`'s margin, because the accumulated drift damaged that layout); zero restore and the progression fit cost 10–55%; metric reconstruction predicts run starts in cairo, Chromium and the wild Word, Skia and Canva files, but the producers' gaps between runs vary from run to run, so it snaps few values (margins down by at most 31%). Its prediction is good to a few hundredths of a point, not to the written precision, so it restored only 2 values exactly.

**Wild stage** (34 web PDFs, one per producer family, M = 5,186–16,342, 15 attacks with the corpus's middle parameters, 1 record each; rerun on 2026-11-09 with the anchored step snapping; file ids and aggregates only): the clean margins are 11.8–20.9. Some attack got the leaker unaccused in 31 of the 34 files; the cheapest did so below 0.2 pt RMS for 10 families: Excel (0.05 pt: step snapping alone restores its absolute lines), print drivers, reporting tools, PDFium, Word, Acrobat PDFMaker, iText, ReportLab, PDFsharp and LibreOffice; at 0.21–0.5 pt for 12, and only at 0.75–5.7 pt (lines moved by up to several points) for 9, among them TeX (2.4 pt), scanner OCR, Ghostscript, Qt/wkhtmltopdf and PDFlib. Acrobat Distiller, Microsoft Office's other producers and the `dtp-other` file kept the leaker accused under every attack. Against the first run (2026-10-28: 32 of 34, 7 below 0.2 pt) the fix moved costs both ways: down where step snapping now restores absolute lines (reporting tools 0.60 → 0.06, Quartz 1.09 → 0.24, XSL-FO 1.89 → 0.26 pt), up where the former drift had drowned the watermark (PDFlib 0.23 → 5.7, Qt/wkhtmltopdf 0.51 → 3.3 pt; Distiller and the other Office producers no longer escape, Ghostscript now does, at 1.8 pt). The coherent drift is not among the wild attacks, and on the corpus it escapes at 0.1–0.2 pt; with one record, fixed parameters and no drift these costs are upper bounds.

**Conclusions.**
- **The scheme does not resist an informed leaker** who snaps the layout back to its regularity, or hides the watermark under a coherent drift after removing its predictable part, on documents of a few hundred values and on whole-number or regular producers' output, at a cost of one to two σ_w of displacement. It resists careless leakers (rounding, noise, averaging: X2–X4) everywhere, and snapping or drift on long TeX documents only at a visible cost (PIC.pdf: 0.8 pt; the 1,908-value article: 0.13 pt with one record of three still caught).
- **The per-trace threshold held** under every attack: neither snapping nor drift ever made an innocent user look guilty.
- **What would help (Phase 3, TODO.md):** a structure-preserving watermark (shift whole lines or blocks coherently, so there is nothing regular to restore; costs M; checked and rejected on 2026-11-09, DECISIONS.md C12), watermarking only unpredictable values or weighting them (TeX's fine grid is what saved the long documents), and watermarking levels by document size (exempt predictable values only where M allows).

## X12. Detectability: recognizing a protected copy

![X12 AUC per family](evaluation/x12-auc.png)

`run.py --only X12` (in no default run, not even `--quick`; DECISIONS.md G7). Run of 2026-10-28 on main after C7's revision: the wild part took 14,966 s with 2 workers on a machine running other jobs (resumable, `build/evaluation/X12-wild.jsonl`), the corpus part 33 s, the analysis 88 s. The question: with only their copy and the /Producer it names, can a leaker tell that a document is protected, and which tells could the broadcaster remove?

**Method** (`evaluation/detectability.py`).
- **Features of one file**, 25 in three groups, each classed *cosmetic* (removable at no cost to tracing), *costly* (removable only by leaving values unwatermarked, a smaller M) or *inherent* (the watermark itself):
  - *structure*: qpdf's binary comment `%¿÷¢þ` on line 2, objects renumbered 1…n in file order, two different /ID halves, a missing /ID, indirect /Length, content streams at zlib's default level, Flate as the only filter;
  - *syntax* (first 50 pages): pages already in pikepdf's tokenization (one operator per line, `[ (a) -3 (b) ] TJ`), number spelling (`.5`, `1.`, `+1`, trailing zeros), lowercase hex strings, operators per line;
  - *values* (the Signal, `signal_values`): exact zeros, whole numbers, values on a 0.1 pt grid, the most decimals, the share written with the class's most decimals, trailing zeros, the non-uniformity of the last digit (total variation from uniform), distinct values per operand, the most common value's share, unchained anchors repeated exactly (running heads, aligned blocks; the proxy for cross-page consistency), the median absolute deviation inside alignment clusters (values within 0.15 pt).
- **Data.** The wild `standard` sample (corpus/wild, F13): 1,966 files processed (16 unsupported, 11 known to exceed the limits skipped, 5 damaged, 2 over 2.5 GB or 600 s), 34 producer families. Each file's features, and those of three simulated copies written exactly as the client writes (`split`, `inject` of the Signal plus seeded 0.05 pt Gaussian noise): *matched* (today's rule, C7), *legacy* (a format-1 manifest: the rule before 2026-10-27, about 6 decimals) and *exempt* (matched, with the original's exact zeros left at zero). The corpus's nine PDFs and PIC.pdf through the real pipeline (3 users, production parameters), and the same decrypted values written with a legacy manifest.
- **Detectors.** Per feature, a threshold: AUC within each family (originals against the copies of the same files). Combined: a ridge logistic regression on family-relative features (each value's rank among the other originals of its family, never the copy's own original), 5-fold cross-validated by file, for five tiers: all features; structure and syntax; values; values without the cosmetic ones; inherent values only. False-alarm rates are set on the 1,966 originals' scores.

**The simulation is faithful.** On every corpus document the real copies' value features match the simulated copy's (zero share 0–0.4% both, last-digit non-uniformity 0.026 vs 0.031 on latex-article, cluster spread 0.026–0.036 pt both, the same most decimals), and the real copies score above every wild original of their family (p = 0) in the "all", "values" and "values, cosmetic fixed" tiers, as the simulated ones do.

**Detection** (AUC, and copies detected at 1% / 10% false alarms on the wild originals):

| tier | matched (today) | legacy (before C7's revision) | exempt (zeros left unwatermarked) |
|---|---|---|---|
| all features | 1.000 · 100% / 100% | 1.000 · 100% / 100% | 1.000 · 100% / 100% |
| structure + syntax | 1.000 · 100% / 100% | 1.000 · 100% / 100% | 1.000 · 100% / 100% |
| values | 0.998 · 96% / 99.9% | 0.9996 · 99.5% / 100% | 0.981 · 83% / 92% |
| values, cosmetic fixed | 0.997 · 92% / 99.8% | 0.999 · 96% / 100% | 0.970 · 83% / 92% |
| inherent values only | 0.981 · 75% / 94% | 0.986 · 85% / 95% | 0.944 · 74% / 89% |

- **The file structure alone gives every copy away.** One byte string is enough: qpdf's binary comment is on 100% of copies and on 0.76% of web originals (files that went through qpdf: 25% of the Chrome family's, 9% of TeX's; PIC.pdf itself, linearized by qpdf, has it). Pages in pikepdf's exact tokenization: 100% of copies, 1.1% of originals (scanner and unknown producers). Either rule: 100% detected at 1.9% false alarms. Against the original, re-serialization also renumbers objects (68% of files), changes /ID (63% get two different halves, 13% gain one), drops indirect lengths (22%), collapses incremental updates (42%), drops linearization (27%) and changes the version (2.5%). It keeps the Info and XMP metadata (Producer, ModDate) unchanged in every file, and the size within 0.01% (median).
- **The values give every copy away too, with nothing cosmetic left.** Fixing every cosmetic tell (structure, syntax, the most decimals, trailing zeros) still detects 92% of copies at 1% false alarms (AUC 0.997). The strongest single tells, per-family AUC: the spread inside alignment clusters 0.97 (0 pt in originals, 0.03 pt median in copies), the most common value's share 0.97 (14% → 0.7%), repeated anchors 0.96 (66% → 0.8%), distinct values 0.96 (44% → 99%), the last digit's non-uniformity 0.89 (0.62 → 0.07: producers write on grids, copies are noise), 0.1 pt grid 0.87 (7% → 0%), exact zeros 0.84 (6% of the values in the median original, 21–58% on average in TeX, cairo, Chrome, scans, PDFlib and files without a producer; 0% in copies).
- **C7's revision bought little against a combined detector.** The most decimals no longer separates (AUC 0.51, was 0.74 with legacy copies, whose 6 decimals stand out), but the other value tells were already decisive: legacy copies are detected at 99.5% and matched ones at 96% (values, 1% false alarms).
- **Leaving exact zeros unwatermarked removes that tell exactly** (zero share AUC 0.50) and lowers detection from 92% to 83% (values without cosmetics) and the inherent tier's AUC from 0.98 to 0.94, at the cost of the zeros' share of M (median 6%, up to 56% in scans and 53% in files without a producer). The regularity tells remain; families still below AUC 0.9 with zeros exempt and cosmetics fixed are only scans with OCR (0.86) and files without a producer (0.83), whose values are mostly zeros or grid points.
- **Size barely protects.** On Signal prefixes (the first m values, walk order), the values detect 71% of copies at 1% false alarms from 10 values, 99% from 30, and stay at 97–100% up to 1,000 (the inherent tier: 54%, 93%, 87–98%). The drop at 3,000 (76%, 514 files) most likely reflects which files are that long, a few families compared only with their own long originals, rather than size: whole documents binned by M show no drop. Whole documents binned by M give an AUC of 0.993–1.000 in every bin, including M < 30.
- **On the corpus,** every real copy is above every wild original of its family in the "all", "values" and "values, cosmetic fixed" tiers. With the inherent features only, the TeX copies (latex-article, xelatex-cjk, lualatex-a0, PIC) and the scan rank among the top 3–13% of their family's originals (only 32 TeX files), so a 1% false-alarm threshold flags none of latex-article's, PIC's or the scan's and a third of the small TeX documents'; the other producers' copies are all flagged at 1% false alarms.
- **Not measured, stated:** two colluders comparing their copies see every watermarked value differ (all of them, by about σ_w√2 = 0.07 pt), whatever the formatting.

![X12 size](evaluation/x12-size.png)

**Cosmetic tells and their fixes** (TODO.md, "The protection is still detectable"): preserve the original's file structure (rewrite only the content streams' bytes, keep object numbers, order, header, /ID, lengths, filters, compression level, linearization and incremental sections); rewrite numbers in place inside the original's token stream (keeping its whitespace, spelling and hex case); mimic the producer's number formatter (trailing zeros, `.5`). They cost nothing in tracing, but with values alone still detecting 92–96% of copies, they would only stop the cheapest detector. **Inherent tells**: the noise itself (cluster spread, the lost repeats and grids, uniform last digits, decimals on whole-number originals). They can only be reduced by leaving predictable values unwatermarked, which shrinks M and does not remove the jitter of the values that carry the watermark.

## X13. The a-priori estimate on documents of several blocks

`run.py --only X13` (named only, about 1 h; in `--quick`; DECISIONS.md G8). Run of 2026-10-28 on `feature/apriori-multiblock`, 3,564 s. A document of more than N/2 = 16,384 values spans several ciphertext blocks, all decrypted with the same user offset g, so a leaker's watermark at slot k is correlated across the blocks covering it. The per-trace threshold always accounted for this (A15). The a-priori model did not (A14: the critic review's C-E3): its innocent spread lacked the factor f = 1 + Σ_k B_k(B_k − 1)/(2(ℓ + 1)M), derived and simulated in `docs/dev-logs/apriori-multiblock-2026-10-28/`. X13 measures it at production on synthetic layouts of B = 1 (control), 1.5, 2, 3 and 5 blocks, 100 records each, with a pool of 128 users (12,700 innocent scores per B and case). Each record traces four leaks: a clean leak (rotating leaker), the same plus Gaussian noise of variance 4σ_w², the same rounded to a 1 pt grid, and an exact average of 16 users.

**The per-trace deviation D against the closed form** (mean over 100 records of D / prediction; record-to-record sd 0.3–0.6%):

| B | M | f | clean, with f | without f | noise 4σ_w², with f | without f | 1 pt grid, with f | without f | 16-user average, with f | without f |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 16,384 | 1.000 | 1.0009 | 1.0009 | 1.0021 | 1.0021 | 1.0022 | 1.0022 | 0.9998 | 0.9998 |
| 1.5 | 24,576 | 1.037 | 0.9993 | 1.0177 | 1.0018 | 1.0059 | 1.0022 | 1.0028 | 1.0001 | 1.0185 |
| 2 | 32,768 | 1.056 | 1.0004 | 1.0278 | 1.0021 | 1.0082 | 1.0022 | 1.0031 | 0.9997 | 1.0271 |
| 3 | 49,152 | 1.111 | 1.0007 | 1.0548 | 1.0022 | 1.0143 | 1.0020 | 1.0038 | 1.0004 | 1.0545 |
| 5 | 81,920 | 1.222 | 1.0004 | 1.1060 | 1.0022 | 1.0263 | 1.0021 | 1.0057 | 1.0002 | 1.1057 |

- **The factor is right**, for clean leaks and coalitions alike, to within 0.1% from 1 to 5 blocks; without it the model is off by √f (10.6% at 5 blocks). The noisy cases sit 0.2% high at every B, including B = 1 (the realized noise variance against its nominal value), and f matters less there because it multiplies only the watermark's part: at 1 pt rounding the single-block model is still within 0.6%.
- **The a-priori estimate** (`AccusationThreshold`) over the per-trace τ, clean leak: before the correction 0.9992, 0.9826, 0.9730, 0.9481, 0.9042 (= f^(−1/2) to within 0.001); after it 0.9992, 1.0007, 0.9996, 0.9993, 0.9996. (The run used the engine built before the correction; the corrected estimate is exactly the old one times √f, and a `--quick` run with the corrected engine gives 1.0013 at 1.5 blocks.)
- **Innocent S/D** has standard deviation 0.990–1.017 in all 20 cases (window ± 0.033 at 5.33σ), and no innocent user was accused anywhere.

**Coalition members' spread around 1** (16-user averages, 1,600 member scores per B):

| B | measured | predicted with f √((1 + 1/ℓ)(c − 1) f/M) | A14 without f | measured / with f |
|---:|---:|---:|---:|---:|
| 1 | 0.0318 | 0.0321 | 0.0321 | 0.991 |
| 1.5 | 0.0263 | 0.0267 | 0.0262 | 0.986 |
| 2 | 0.0236 | 0.0233 | 0.0227 | 1.014 |
| 3 | 0.0196 | 0.0195 | 0.0185 | 1.001 |
| 5 | 0.0159 | 0.0159 | 0.0144 | 0.999 |

The members' spread carries the same factor: at 5 blocks A14's model was 10% low, the corrected one is exact.

**What changes in the planning numbers** (production, ε = 10⁻⁶, n = 3): c\* = M/(z²(1 + 1/ℓ) f) is 925 instead of 976 at 2 blocks, 1,318 instead of 1,465 at 3 and 1,997 instead of 2,441 at 5; c\*/4 likewise. For long documents c\* levels off at 2(ℓ + 1)(N/2)/(z²(1 + 1/ℓ)) ≈ 8,800 (6,300 at n = 1,000), because innocent scores are linear in an offset of fixed dimension; 1.6% of the wild sample's files exceed 5 blocks and 0.4% exceed 18. δ\* changes by less than 0.01%. A prototype (`evaluation/perblock.py`) shows that one key per group of blocks lifts the ceiling as derived; it is not adopted (DECISIONS.md A28).

## X15. Perceptual shaping maps against rounding

`evaluation/shaping_maps.py` (not in `run.py`; DECISIONS.md G11). Run of 2026-11-12, about 70 min with 8 workers; maps 8 (2026-11-12) and 9–10 (2026-11-15) added on the saved records. A map gives each class of coordinate (`ldw.shaping.classify`, the same classifier: identical classes on all 84 documents) an amplitude in pt RMS, and every value the public scale κ = amplitude / 0.05 (C13). 84 documents: the corpus with PIC.pdf and X5's whole-number report (10, "local"), X11's wild file per producer family (34), and 40 wild files stratified by the share of positions on a whole point (none, below 5%, 5–30%, 30% or more; from the population run of `grid_population.py`), each with at least 50 values. Paired: each of 5 records is encrypted once and decrypted by one leaker (rotating among 20 users), and every map is applied to that same copy; each shaped copy is traced clean, with every position rounded to 1 pt, and with every operand rounded to one unit, in both domains (E3) at ε = 10⁻⁶. "Caught after rounding": the leaker accused in every record against both roundings.

| map | caught after rounding | median margin after rounding | median clean margin (% of no map) | clean leaker lost | 99.7% displacement (pt) |
|---|---:|---:|---:|---:|---:|
| 1 no map (0.05) | 41/84 | 1.15 | 100% | 0 | 0.16 |
| 2 uniform 0.15 | 69/84 | 3.21 | 100% | 0 | 0.48 |
| 3 uniform 0.2 | 77/84 | 3.83 | 100% | 0 | 0.64 |
| 4 the user's v2 (0.05–0.3 by class) | 71/84 | 3.05 | 80% | 3 | 0.66 |
| 5 four classes at 0.2 | 65/84 | 2.78 | 75% | 4 | 0.58 |
| 6 two classes at 0.2 | 54/84 | 1.67 | 68% | 2 | 0.38 |
| 7 four classes at 0.15 | 58/84 | 2.34 | 78% | 3 | 0.44 |
| 8 A: 0.15, line spacing 0.1 | 65/84 | 2.87 | 99% | 0 | 0.48 |
| **9 A, glyph baselines 0.05 (`map9`)** | **64/84** | **2.81** | **97%** | **0** | **0.47** |
| 10 A, glyph baselines 0.1 | 64/84 | 2.83 | 98% | 0 | 0.47 |

- **No false accusation** in any trace (84 documents × 5 records × 10 maps × 3 attacks, both domains).
- **Rounding erases the plain watermark only where positions sit on the grid, but enlarging helps everywhere:** off the grid, rounding to 1 pt adds about 0.29 pt RMS of noise, and an amplitude a keeps about a/√(a² + 1/12) of the clean margin (7618240.pdf: 0.89 predicted, 0.74 measured without a map; 2.41 against 2.59 at uniform 0.15). So the maps 5–7, which enlarge only the classes with the most whole-point coordinates, were chosen on a wrong premise; and uneven maps cost clean margin (√(M_eff/M)) and, on small documents, the clean leaker (`xelatex-cjk`, 82 values: lost by map 6).
- **By group, map 9** (caught after rounding): local 4/10, wild families 34/34, no whole point 6/10, low 7/10, medium 9/10, high 4/10.
- **Visibility (the user's checks).** Per class (2026-11-10, `evaluation/perceptual.py`): every class unnoticeable read alone at 0.2 pt RMS except regular line spacing (0.1 acceptable). Blind, by RMS alone (2026-11-12, 30 documents, 0–0.25 pt): answers bimodal, following how finely the producer positions text (characters per positioned unit, Spearman +0.72), not RMS. Map 8 on the same 30 documents (2026-11-13, `map_viewer.py`): 27 acceptable; the 3 rejected (pdfium, Canva, Skia/Chrome) position every glyph, whose baselines then jitter; four of the six files that had rejected even 0.05 pt in the blind study accepted it, so that study's strict answers came from its framing. Map 9 keeps those baselines at 0.05 (its visual check is pending, TODO.md). Graphics (technical drawings, table rules, chart lines) show the shift most.
- **The glyph rule** (map 9, `glyph-y`): a line of at least 3 positions whose median x step is below one leading. On the 30 render documents it flags 99–100% of the baselines inside a line on the three rejected ones, and parts of documents accepted at 0.15 (print drivers 88%, Chromium 73%, PIC.pdf's formulas 31%). Its cost: one document (a 210-value one at a margin near 1); on the three rejected documents the rounding margin falls 4–18% (pdfium 7.46 → 6.15) and the clean margin about 20%.
- **At production through the CLI pipeline** (PIC.pdf, 5 users, 2026-11-15): clean margin 11.11 without a map and 10.41 with `map9`; operands rounded to whole units 3.54 and 5.02; only the leaker accused.
- The raw data (per coordinate, record, map and attack) and the report are in that worktree's `build/evaluation/X15/` and `X15-report.txt`; not frozen yet.

## X16. Performance

`evaluation/performance.py` (DECISIONS.md G10; run of 2026-11-12, 208 s): the time of every operation and the size of every object at production parameters, and the whole pipeline on four documents next to the same PDF handling without the lattice scheme. Every time is a median in milliseconds with its 10% and 90% quantiles in brackets, over 30 repetitions (5 for a trace). Machine: 12 logical cores under WSL2, where timings are noisy; read the figures to about 10–20%.

**Engine operations**, on one full block (16,384 values), through the Python bindings:

| operation | 1 OpenMP thread | default (12 threads) |
|---|---:|---:|
| Setup | 124 (106–137) | 208 (189–275) |
| UserKeyGen | 1.09e+03 (987–1.14e+03) | 902 (868–957) |
| Encrypt (K, one block) | 65.1 (55.4–72.5) | 89 (81.1–102) |
| EncryptSignal (16,384 values) | 61.8 (55–69.7) | 85.3 (81–92.8) |
| DecryptKey | 8.52 (6.68–11.3) | 13.1 (11.9–14.5) |
| DecryptSignal (one block) | 7.66 (6.61–10.3) | 12.4 (11.2–14.8) |
| ExpectedWatermark (one block) | 10.7 (8.53–15.7) | 15.5 (14.3–16.4) |
| TraceScores, per user | 13.5 (10.2–15.2) | 16.3 (14.6–18.6) |
| TraceThreshold | 46.2 (35.6–54.5) | 62.5 (55.8–74.7) |
| user key to bytes | 1.31 (1.09–1.62) | 1.05 (0.958–1.28) |
| user key from bytes | 2.08 (1.76–3.63) | 1.85 (1.7–2.58) |

**Sizes:**

| object | size |
|---|---:|
| public key | 2.36 MB |
| master key (s and the trapdoor) | 5.24 MB |
| user key | 2.10 MB |
| ciphertext block (c_key) | 2.36 MB |
| Signal ciphertext, one block | 2.36 MB |
| encryption record, one block | 2.10 MB |

**Documents**, through `ldw.encrypt_document`, `decrypt_document` and `trace_document` with default threads and a store of 5 users:

| document | PDF | M | payload | payload / PDF | encrypt | decrypt | trace (5 users) | split + inject alone | AES-GCM of the PDF |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `xelatex-cjk` | 94 kB | 82 | 4.81 MB | 51× | 248 (228–318) | 87.3 (78.7–100) | 300 (287–351) | 11 (9.22–15.8) | 0.04 |
| `writer-report` | 33 kB | 324 | 4.75 MB | 144× | 275 (252–413) | 108 (93.2–121) | 235 (225–262) | 51.6 (35–82.6) | 0.03 |
| `latex-article` | 176 kB | 1,908 | 4.89 MB | 28× | 418 (358–512) | 169 (137–223) | 780 (415–846) | 186 (122–232) | 0.06 |
| PIC.pdf | 486 kB | 4,532 | 5.20 MB | 11× | 670 (577–812) | 323 (267–407) | 427 (375–455) | 474 (407–631) | 0.19 |

- **Key generation dominates provisioning:** about 1 s per user, the only operation that gains from threads (0.9 s against 1.1 s). Every other operation is slower with 12 threads than with one, by 20–70% (OpenMP's overhead on small work; TODO.md, "Benchmark and tune OpenMP threading").
- **Decryption is the cheap side:** 8–13 ms per block for the client, against 60–90 ms to encrypt one.
- **The payload has a floor of about 4.7 MB** whatever the document: one 2.36 MB block for K and one per 16,384 Signal values. That is 11× the PDF for PIC.pdf and 144× for a 33 kB report; every document here fits one Signal block.
- **What the scheme adds to handling the PDF:** `split` + `inject` alone (parsing and rewriting the content streams with pikepdf, no cryptography) take 11 ms to 0.47 s on these documents and grow with the document; the lattice operations add a roughly constant 0.2–0.3 s to encrypt and 0.1 s to decrypt. For PIC.pdf the PDF handling is the larger part.
- **Tracing** costs about 15 ms per user and domain on top of reading the leak, so it scales with the store, not the document ("Scale: 5,000 users": 110 s for 5,000 users). Its figures here are from 5 repetitions and spread widely (`latex-article`: 415–846 ms).
- **A smaller ring, N = 2^13** (`performance.py --ring 8192`, 2026-12-09; Δ = 1.455·10¹³ from `calibrate_scale`, σ_w = 0.05 pt; asked by Fable review 2, §1.3; production parameters unchanged). Everything in a block scales with N: public key, ciphertext block 0.59 MB (2.36), user key 0.53 MB (2.10), master key 1.31 MB (5.24). One thread: KeyGen 306 ms (1,091), Setup 34 ms (125), Encrypt 17 ms (62), Decrypt 1.7 ms (7.7), `ExpectedWatermark` 2.4 ms (10.7), scoring one user 2.6 ms (13.5). The payload floor falls to about 1.2 MB: 1.28 / 1.21 / 1.36 MB for `xelatex-cjk`, `writer-report` and `latex-article` (4.81 / 4.75 / 4.89 MB), so the 33 kB report costs 37× its size instead of 144×. A block holds 4,096 values, so PIC.pdf (4,532) needs two: 2.25 MB (5.20), and its encrypt and trace become slower (1.06 s and 1.26 s against 0.67 s and 0.43 s), the cost of a second block. What the smaller ring gives up is the collusion ceiling of long documents (about 1,600 colluders instead of 6,300 at n = 1,000, computed, not measured) and 5% of c\* for documents that spill into a second block (the cross-block factor); its security stays 2× above the 128-bit minimum (N ≥ 4,096). Caveat: the N = 2^15 row above predates C14, so its document counts M include baseline zeros (82 against 67 on `xelatex-cjk`); sizes and engine times compare directly.
- **Not measured here:** other ring sizes than 2^15 and 2^13, documents of several blocks at production, and memory (see "Scale" and TODO.md, "Hostile inputs", for the Signal walk's memory).

## X17. Re-distilled leaks

`evaluation/redistill.py` (not in `run.py`; TODO.md, "Re-distilled leaks are not traced", step 1). Run of 2026-11-20, host only, one process at a time under a 3.5 GB memory cap (the 7 GB WSL machine crashed twice with parallel jobs). The question: a leaker who re-saves their copy with an ordinary PDF tool rewrites its content streams. Is the leak still traced, and if not, is the watermark still in it?

- **Leaks.** 159 documents: the 9 corpus PDFs and 150 wild PDFs, a seeded sample of the wild corpus's processable files up to 20 MB. One store at N = 2^15 with 4 users, through the `ldw` CLI. Each document's leaker is chosen by seed, and their copy goes through 9 tools in a pinned Debian 12 image (`docker/redistill.Dockerfile`):
  - two controls that do not rewrite the streams: `mutool clean` and a plain `qpdf` re-save;
  - `qpdf --qdf --normalize-content=y`, `mutool clean -s`, `mutool convert -F pdf`, `pdftocairo -pdf`;
  - Ghostscript `pdfwrite` with its defaults, and with `-dNoOutputFonts`, which turns text into outlines;
  - Firefox's print to PDF, scripted through pdf.js.
  - Versions: poppler 22.12.0, Ghostscript 10.00.0, qpdf 11.3.0, MuPDF 1.21.1, Firefox ESR 153.7.0. Chromium was dropped: headless Chromium has no PDF viewer and prints a blank page.
- **Measured per leak:** `ldw trace` with automatic identification and with `--doc-id` (the document named); the text kept, and whether any page was turned into an image; and the watermark left in the glyph positions. For the last, the leak's glyphs are matched to the original's by page, character and position, and a per-page affine map is removed. The leak's displacement from the original is then correlated (Pearson) with each user's own copy's displacement. This correlation is a measurement prototype, not a tracer with a false-accusation bound. Where a tool re-encoded the characters (41 leaks, 31 of them from `mutool convert`), glyphs are matched by position alone.
- **Traceable subset.** The tables count the 136 documents whose unmodified copy `ldw trace` traces. The other 23 have too few values or no text. On those small documents the prototype correlation of innocent users also spreads widely (up to 0.92 on 94 glyphs), since all glyphs of a text line share one Signal value.

| tool | traced today (automatic / `--doc-id`) | text kept ≥ 95% | leaker r, median (p10) | best innocent r, median / max | leaker first with r ≥ 0.5 |
|---|---|---|---|---|---|
| none (the clean copy) | 136 / 136 | 100% | 1.00 (1.00) | 0.05 / 0.37 | 134/134 |
| `mutool clean`, `qpdf`, `qpdf` normalize | 136 / 136 | 100% | 1.00 | the same | 134/134 |
| `mutool clean -s` | **63 / 65** | 99% | 1.00 (1.00) | 0.06 / 0.37 | 134/134 |
| `mutool convert` | **0 / 0** | 97% | 0.93 (0.60) | 0.05 / 0.29 | 122/125 |
| `pdftocairo` | **0 / 1** | 92.5% | 0.90 (0.59) | 0.05 / 0.28 | 126/128 |
| Ghostscript `pdfwrite` | **1 / 2** | 98.5% | 1.00 (0.998) | 0.05 / 0.37 | 127/133 |
| Ghostscript `-dNoOutputFonts` | **0 / 0** | 0% | – | – | 0 |
| Firefox print | **0 / 0** | 89% | 0.99 (0.95) | 0.05 / 0.34 | 124/124 |

- **Every tool that rewrites the streams defeats today's tracer.** The only partial exception is `mutool clean -s`, which traces about half the time. Naming the document with `--doc-id` barely helps, because the leak's values no longer line up with the stored slots: the leak's value count over the stored count has a median of 0.96 (cairo) to 1.13 (Ghostscript), and 75 of the 159 `clean -s` leaks differ.
- **The watermark is still in the glyph positions.** On every tool that keeps the text, the leaker has the highest correlation, at r ≥ 0.5, on 122–134 documents. Innocent users sit at 0.05 at the median and never above 0.37. `pdftocairo` is the noisiest: it rewrites positions with about 0.1 pt RMS of error, more than the watermark. Fable's figures on `latex-article` are reproduced (`clean -s` 1.00, `pdftocairo` 0.60). Tracing from positions (step 3) is therefore worth building.
- **No default tool rasterized or outlined the text.** No page gained a page-covering image. Text is turned into outlines only when asked for (`-dNoOutputFonts`), and then on every document. That leaves no text position to read; the watermark may survive in the outlines' path coordinates, which nothing measures. The text that `pdftocairo` and Firefox lose is the invisible OCR layer of scanned pages (6 and 7 documents), which carries its watermark away with it.
- **No false accusation** in any trace. Where the structure collapsed, D5's structure hash matched an *unrelated* stored document 16 times (15 outlined leaks, 1 `clean -s`). In each case that was a tiny document whose few Signal values happened to have the same shape. The trace against it accused nobody.
- **Memory.** On outlined leaks of large documents, main's `ldw trace` ran out of memory at the 3.5 GB cap 8 times. Outlining multiplies the operators, e.g. 45,440 → 8.4 million on `reportlab-integer`, and the trace kept every parsed instruction. Since then the branch `feature/redistilled-identification` streams the document: 152 MB on that leak (TODO.md, "Memory of tracing foreign leaks"). Even on unmodified copies the trace's peak was 2.1 GB on one wild document with 145,000 values. The estimate in "Scale: 5,000 users" does not cover large content streams.

**Which cheap identification checks survive** (on all 159; survived / documents where the value exists):

| tool | D5 structure hash | page count | page sizes (0.01 pt) | Info Title | XMP DocumentID | Producer changed |
|---|---|---|---|---|---|---|
| `mutool clean`, `qpdf`, `qpdf` normalize | 159/159 | 159 | 159 | 84/84 | 75/75 | 0 |
| `mutool clean -s` | 81/159 | 159 | 159 | 84/84 | 75/75 | 0 |
| `mutool convert` | 1/150 | 150/150 | 150/150 | 0/79 | 0/70 | 143/150 |
| `pdftocairo` | 3/159 | 159 | 159 | 0/84 | 0/75 | 158/159 |
| Ghostscript `pdfwrite` | 1/159 | 158/159 | 156/159 | 83/84 | 0/75 | 158/159 |
| Ghostscript `-dNoOutputFonts` | 0/158 | 158 | 158 | 84/84 | 0/75 | 157/158 |
| Firefox print | 0/156 | 155/156 | **60/156** | 0/83 | 0/73 | 156/156 |

- **Page count and page sizes** survive everything except printing, which re-paginates onto Letter paper. Together they single out the document on their own in 55% of the 159 and never leave more than 10 candidates. Page count alone is unique for only 19%. The sample is stratified across producers, so a real broadcaster with recurring templates would see more collisions.
- **Info Title** is missing from 47% of documents and survives only Ghostscript, whose leaks the layout fingerprint already identifies. **XMP DocumentID** survives no rewriting tool: it is gone exactly when it would be needed. Neither adds value, so the metadata hint stays unimplemented (TODO.md, the user's rule of 2026-11-20).
- **A changed Producer** reliably marks a re-distilled file.
- The raw data, the leaks and `REPORT.md` are in `build/evaluation/x17/`. The leaks are derived from wild PDFs, so they are never committed (F13). The leak set is reused to compare the identification methods (D16, D17) on the branch.

**Through the merged pipeline (rerun 2026-12-15).** The tables above are from 2026-11-20, before D16 and D18. `evaluation/x17_pipeline.py` traces the same 1,589 leaks (159 documents through the 9 tools and the clean copy; Firefox printed 158) once each with `ldw trace` against X17's store (4 users), default options (no `--doc-id`, no `--identify`), ε = 10⁻⁶: D16's same-count candidates, then D18's alignment round (β = 0.1). Raw results and `summary.md` frozen as `x17-pipeline-2026-12-15`; the previous run (2026-12-09, merged pipeline before D18's second round) is in `build/evaluation/archive/x17-pipeline-pre-beta-2026-12-09/`.

| tool | leaks | accused (all the right user) | false accusations | own document a candidate | ranked first | no accusation | error |
|---|---|---|---|---|---|---|---|
| none, `mutool clean`, `qpdf`, `qpdf` normalize (each) | 159 | 136 | 0 | 159 | 153 | 23 | 0 |
| `mutool clean -s` | 159 | **123** | 0 | 143 | 137 | 24 | 12 |
| `mutool convert` | 159 | **26** | 0 | 49 | 43 | 63 | 70 |
| `pdftocairo` | 159 | **7** | 0 | 42 | 23 | 76 | 76 |
| Ghostscript `pdfwrite` | 159 | **16** | 0 | 41 | 25 | 106 | 37 |
| Ghostscript `-dNoOutputFonts` | 159 | **0** | 0 | 16 | 7 | 120 | 39 |
| Firefox print | 158 | **0** | 0 | 11 | 5 | 51 | 107 |
| **all** | 1,589 | **716** | **0** | 938 | 852 | 532 | 341 |

- **716 of 1,589 leaks accused, every one the right user; no false accusation.** By label: 608 "structure" (D5's fingerprint: the controls, 63 `clean -s`, 1 Ghostscript), 104 "aligned" (D18: 58 `clean -s`, 26 `convert`, 14 Ghostscript, 6 `pdftocairo`) and 4 "values" (the review's four leaks whose structure changed while their values still line up: `cairo-slides` through `clean -s` and `pdftocairo`, `chromium-page` through `clean -s`, a wild document through Ghostscript). Against the table above, alignment lifts `clean -s` from 63 to 123 and makes `convert`, `pdftocairo` and Ghostscript `pdfwrite` partly traceable; printing and outlining are still never traced. Errors: 316 leaks match no stored document by structure, count or alignment (the re-distilled error), 15 align only on values that carry no watermark, 10 cannot be read as a PDF.
- **Against 2026-12-09** (before the second round: 710 accused, 925 own document a candidate, 6 crashes): `clean -s` +5 and `convert` +1 accused, every other tool unchanged; the 6 crashes on outlined leaks (4 in pikepdf, 2 `std::bad_alloc`) and the one `MemoryError` are gone.
- **Time:** median 0.53 s per leak, at most 505 s (an outlined leak, no accusation), 88.8 min in all (2026-12-09: median 0.49 s, at most 340 s, 75.1 min). Peak memory 1,155 MB, on a `clean -s` leak of a wild document.

## X19. Watermark size

`evaluation/size_study.py` (not in `run.py`). Run of 2026-12-07 (about 5 CPU hours, 3 workers), and an added pass on 2026-12-08 (`--fixed-tolerances`, about 3 CPU hours). The question: how small can σ_w be and still serve? Nothing justifies 0.05 pt from first principles (TODO.md, "Justify σ_w = 0.05 pt better"). X15's 84 documents, records, store and leakers (5 records, 20 users, ε = 10⁻⁶, both domains): no encryption runs; each copy is rebuilt from the record's expected watermarks, scaled by a public factor f to every value (exactly the copy a scale Δ/f would give), and written as the client writes it (C7). At f = 1 the plain copy and its traces reproduce X15's exactly. Sizes f = 1, 0.8, 0.6, 0.4, 0.2, 0.1 (0.05 to 0.005 pt RMS), for the plain watermark and for `map9` with every amplitude times f; and at f = 1 both again with baseline zeros kept (C14). Attacks on each copy: rounding every position to 0.01–1 pt or every operand to 0.01–1 unit; Gaussian noise of 0.01–0.1 pt; X11's blind snapping attacks and coherent drift; coalitions averaging 2, 4 and 8 copies. Re-distillation (X17) is not included: such leaks are not traced at any size yet. Cells: documents with the leaker accused in all 5 records; raw per-user scores in `build/evaluation/X19/` (and `fixed/`), measures frozen as `X19-measures`.

**No false accusation** in any trace of either pass (84 documents × 5 records; 14 copies × 27 attacks, then 10 copies × 11 snapping attacks; both domains).

**What the size does not change:** the clean leak (median margin 7.13 at every size, every leaker accused down to 0.005 pt) and coalitions (97%, 93% and 84% of the members of coalitions of 2, 4 and 8 accused at every size). Both follow from the per-trace threshold: the leaker's score against everyone else's depends on M, not on the amplitude, while the written step (≤ 0.001 pt, C7) stays small against the watermark.

**What it changes: every displacement the leaker adds** (plain watermark):

| attack | 0.05 | 0.04 | 0.03 | 0.02 | 0.01 | 0.005 |
|---|---:|---:|---:|---:|---:|---:|
| positions rounded to 0.01 pt | 84 | 84 | 84 | 84 | 84 | 83 |
| positions rounded to 0.1 pt | 82 | 82 | 80 | 75 | 56 | 39 |
| positions rounded to 1 pt | 43 | 38 | 27 | 14 | 0 | 0 |
| noise 0.025 pt | 84 | 83 | 81 | 80 | 68 | 47 |
| noise 0.05 pt | 81 | 80 | 78 | 67 | 47 | 38 |
| noise 0.1 pt | 73 | 69 | 59 | 48 | 38 | 5 |
| drift 0.1 pt | 76 | 71 | 66 | 54 | 41 | 26 |
| X11 metric snapping | 83 | 83 | 82 | 80 | 78 | 76 |
| X11 C1 light | 80 | 77 | 76 | 70 | 63 | 59 |
| X11 C2 medium | 46 | 42 | 33 | 22 | 11 | 7 |
| X11 C3 strong | 28 | 21 | 13 | 5 | 0 | 2 |

- **Snapping at today's tolerances.** The first run scaled X11's tolerances with the size, as an attacker reading the public σ_w would; a smaller tolerance snaps less, and those attacks came out *weaker* as the watermark shrank (C3: 28 documents at 0.05 pt, 43 at 0.005 pt). An attacker need not scale them, so the table gives the added pass, with the 0.05 pt tolerances on every smaller copy; the scaled results stay in the raw data.
- **Which documents fail first:** the large wild per-family files (M ≈ 10,000–16,000) hold at almost every size; the small ones and those whose positions sit on whole points fail first.
- **Reading it against visibility:** what matters is the displacement a leaker can add unseen. If 0.05 pt is about the visible limit, a leaker can add 0.05 pt of noise for free: the watermark holds on 81 documents at 0.05 pt, 78 at 0.03, 67 at 0.02 and 47 at 0.01. Re-saving tools write 2–3 decimals (rounding to 0.01 pt or finer): harmless at every size. The visual judgement of the sizes is still to be made (TODO.md).
- **`map9`** follows the same pattern from its larger start (1 pt rounding: 64 documents at f = 1, 44 at f = 0.4, 4 at f = 0.1). Scaled to the plain watermark's RMS (f = 0.4, 0.057 pt) it resists rounding to 1 pt like the plain one (44 documents against 43), so most of shaping's gain comes from its larger amplitude.
- **Baseline zeros kept (C14, at f = 1):** 32 of the 84 documents have them, 43–48% of the Signal on pdfium, Canva, Skia, Qt/wkhtmltopdf and PDFlib. Clean margins shrink as √(1 − share) (Canva 17.2 → 12.4); rounding and coalitions almost unchanged (losses only on two small documents, M = 186 and 310); against font-metric snapping the glyph-positioned documents lose most (plain: pdfium's leaker escapes C2 in 4 of 5 records; `map9`: Qt/wkhtmltopdf's escapes metric snapping and C2 in all 5). Details in DECISIONS.md C14.
- **Limits:** the copies come from X15's records, encrypted before C14 (the baseline-zero copies are simulated on them); the size is simulated by a public scale, exact for the watermark but not for the coarse offsets of a larger Δ (C3: the no-wrap bound halves at half the size); visibility is not measured here.

## Exposure: how predictable real layouts are

`evaluation/exposure.py` (2026-10-12; no keys, no engine) measures, for each corpus document, how many Signal values an attacker could predict without any key, and so restore by snapping a copy (TODO.md, "Resist rounding to round originals without visible cost"). It also measures how many decimals the producer wrote against what the client writes after decryption (TODO.md, "The protection is still detectable from the content streams").

| document (producer) | M | on whole points | on tenths | x shared with another value | line step = the most common step | predictable (any of the three) | decimals written: producer → client |
|---|---:|---:|---:|---:|---:|---:|---|
| `latex-article` (pdfTeX) | 1,908 | 1% | 2% | 49% | 22% | 72% | ≤ 3 → 6 |
| `xelatex-cjk` (XeTeX) | 82 | 2% | 2% | 29% | 18% | 50% | ≤ 3 → 6 |
| `lualatex-a0` (LuaTeX) | 56 | 9% | 9% | 39% | 0% | 45% | ≤ 3 → 6 |
| `writer-report` (LibreOffice) | 324 | 25% | 50% | 50% | 0% | 50% | 2–3 → 6 |
| `chromium-page` (Chromium) | 310 | 35% | 35% | 35% | 19% | 63% | 0–7 → 5–6 |
| `reportlab-integer` (ReportLab) | 17,920 | 100% | 100% | 50% | 0% | 100% | 0 → 6 |
| `gs-redistilled` (Ghostscript) | 846 | 34% | 34% | 48% | 2% | 67% | ≤ 5 → 6 |
| `cairo-slides` (cairo) | 328 | 39% | 39% | 50% | 18% | 68% | ≤ 6 (median 4) → ≤ 7 (median 6) |

The definitions:
- *on whole points / tenths*: the absolute position is a multiple of 1 or 0.1 pt, to within 10⁻⁶ pt;
- *x shared*: an x position (line or block start) that another value repeats exactly;
- *line step*: a chained `Td` y operand equal to the document's most common one;
- *client decimals*: the copy written with a stand-in 0.05 pt watermark (C7's step of 10⁻⁶–10⁻⁵ pt).

- **Most values are predictable in every producer's output.** Even LaTeX, whose positions are almost never round, repeats its line starts (49% of the article's values share an x) and its leading (22%). Half to all of the other producers' values sit on a grid or repeat. Snapping these back (TODO.md, "Experiments: blind regularity snapping") would leave the watermark on the remaining 0–55% of M; the dither (X5, X6) or a structure-preserving design is needed to protect more. X11 (2026-10-28) measured the snapping itself on real copies: exact restoration reaches only part of this surface (0–49% of it, all of it on whole-number grids), but the coherent noise snapping adds removes tracing anyway on small and regular documents.
- **The written precision gives the protection away for every producer.** Copies carry 6 decimals where the producer wrote at most 3 (TeX engines), 2–3 (LibreOffice) or none (ReportLab). Chromium's own output already has up to 7 decimals, so only there do copies blend in. Cairo writes `Td` operands in units of the font size with up to 6 decimals (median 4); copies write 7 at k ≥ 10, so they stand out only by one decimal there (added 2026-10-17 with `cairo-slides`, the corpus's large operand units). This is the measurement the "Written precision: fewer decimals" decision asked for.
- **Since C7's revision (2026-10-27) copies match the producer per operator class** (rerun of `exposure.py` the same day, client decimals as max / median): TeX engines 3 / 3 (were 6), LibreOffice 3 / 3, Ghostscript 5 / 4, cairo 6 / 6, all within the producer's own maximum; Chromium 5 / 5 (its 6–7 decimals at k < 1 are finer than the C7 step and are clamped to it); ReportLab 3 / 3 where it writes none (the 0.001 pt step). The "decimals written" column above is the former rule.

## Wild corpus survey

`corpus/wild/run.py` (2026-10-27; DECISIONS.md F13; no keys, no engine) on the `standard` sample: 2,000 web PDFs from SafeDocs CC-MAIN-2021-31, stratified by producer family (35 families, 1–8% of the sample each), 3.68 GB, each file in its own subprocess (3 GB address space, 600 s). 95 min with 3 jobs, median 1.0 s per file; the 11 files that hit a limit were run again with 6 GB and 1,800 s, one at a time (75 min). The `small` sample (200 files, 5 min) gave 198 ok and 2 unsupported. Per-file results and tables (identifiers and aggregates only; the PDFs are never committed): `build/wild-corpus/standard-both-merged.{json,md}` holds the counts below (saved 2026-11-03: the first run, `standard-both.{json,md}`, with the 11 limit files replaced by their 6 GB retry, `standard-retry-6g.json`, and 7813380.pdf, a text-check failure in the first run, rechecked under the current text check, `standard-recheck-7813380.json`: ok, reading order only); the survey table is from the first run.

**Robustness** (split → inject the Signal plus 0.05 pt of noise with the C7 step → extract; values within their written rounding, the same fingerprint, the same text and pages):

| Outcome | Files | What |
|---|---:|---|
| ok | 1,974 | every check passed; 10 with a `text_check` note (9 duplicate glyphs MuPDF drops or keeps, 1 Arabic text whose pieces MuPDF orders differently); 6 of them only with 6 GB and one job (below) |
| unsupported | 16 | 10 not a PDF (HTML pages served for a PDF URL), 3 encrypted with a user password, 3 with nothing to watermark (M = 0) |
| failure: damaged file | 5 | no trailer and no pages (pikepdf and MuPDF both give up; pdfinfo failed too) |
| failure: memory limit | 5 | files of 5–28 MB that need more than 6 GB |

- **No wrong result.** Every one of the 1,974 files that ran through came back exactly: 17.2 million values, each within its written rounding bound (the worst at 0.9999988 of it), the fingerprint identical for the original, the Syntax PDF and the copy, the text unchanged. No traversal error on any producer, including Word, InDesign, scanners, print drivers, PHP libraries and files with up to 1.1 million values (70 blocks).
- **Memory is the one limitation found** (TODO.md, "Hostile inputs"): `signal.py` keeps every content stream parsed as Python objects, about 57 bytes of resident memory per decoded content byte on the file measured below. A 5.4 MB, 988-page Chromium file (78 MB of decoded content) peaks at 4.4 GB in `split` alone and needs over 6 GB with `inject`. With 6 GB, 6 of the 11 limit failures passed, at 2.4–5.2 GB peak and 5–16 min each (one of them was the 600 s timeout, a 17.8 MB XSL-FO file); 5 (5–28 MB) still did not. The broadcaster's `encrypt` and the tracer's `trace` both run this walk.
- **The text check needed two allowances** for MuPDF's extraction, not for anything `ldw` changes: a glyph drawn twice at one place (fake bold, overprinted plot markers) is extracted once, and a 0.05 pt shift can make two copies overlap or stop overlapping; and a line's characters are ordered by position, so right-to-left pieces at nearly equal positions can swap. A third artifact, a glyph just past the page edge that MuPDF clips, is avoided by extracting without the media-box clip.

**Survey** (per producer family in `standard-both.md`; shares of values are averaged per file, so one large file does not decide a row; the files that hit a limit in the first run are not in it):

| | sample (1,972 files with a Signal count) | weighted to the corpus's family shares |
|---|---|---|
| M median (p10–p90) | 616 (18–13,208) | 680 (24–11,518) |
| too small to trace (M ≤ 43: A15's a-priori estimate for n = 100, ε = 10⁻⁶) | 14% | 12% |
| more than one block at N = 2¹⁵ | 8.3% | 7.3% |
| more than 5 / 18 blocks (counted 2026-10-28 from `standard-both.json`, X13) | 1.6% / 0.4% | |

- **Most documents are traceable, but one in eight is not.** The untraceable ones are scans with an OCR layer or none (54% of `scanner-ocr`), files without a producer (47% of `unknown`), and short PHP-generated forms and invoices (26%, median M = 108). This is the population the encrypt-time warning would flag (TODO.md, "Warn when a document is too small").
- **Operators:** of the 15.9 million values surveyed, `Td` 45%, `Tm` 31%, `cm` 20%, `TD` 4%. 19% of a file's values are chained on average (C8); far more in browsers and wkhtmltopdf (56–77%), Canva (74%) and TeX (59%).
- **Units:** 73% of a file's values have k = 1 on average, but 22% of files have values with k > 5 (91% of Adobe PDF Library files: the font size in `Tm`, as in the corpus's `cairo-slides`), up to k = 1,219. 12% of files have values beyond ±1024 pt that get a coarse offset (C3).
- **Written precision (the C7 giveaway):** over files, a value's decimals are 0: 24%, 1: 6%, 2: 27%, 3: 15%, 4: 12%, 5: 2%, 6 or more: 14%; the median file's producer wrote at most 4. Word (the largest family) writes 2 decimals for 73% of its values; Microsoft Print to PDF (98% at 6+) and Acrobat PDFMaker (83%) write 6. Copies before C7's revision wrote 6 decimals, so only those two families hid them; copies now write each class's own decimals, at least 3 at k = 1 (MAX_WRITE_STEP), so families writing 0–2 decimals (Word among them) still stand out; X12 measures every tell of a copy.
- **Predictability** (`evaluation/exposure.py`): the median file has 50% of its values predictable (on whole points or tenths, a shared x, the common leading) and 8% on whole points, as in the committed corpus; scans (53% whole points), ReportLab (72%) and files without a producer (100%) are the most exposed to snapping.

## Scale: 5,000 users

`evaluation/scale.py` (manual, not in `run.py`; 2026-10-12): a store of 5,000 users at production parameters, 9.8 GiB of keys generated by 4 spawned processes in 1,290 s (about 1 s per key per process), then one leaked copy of the corpus's LaTeX article (M = 1,908, two tracing domains) traced in a fresh process per batch size. The keys were deleted afterwards.

| batch size | time per trace | peak memory | leaker accused |
|---:|---:|---:|---|
| 16 | 114 s | 153 MB | yes, alone |
| 64 | 109 s | 441 MB | yes, alone |
| 256 | 110 s | 1,595 MB | yes, alone |

- **Time grows with the users, not with the batch size:** about 22 ms per user (an `ExpectedWatermark` per domain plus loading the key), so about 220 s for 10,000 users.
- **Memory grows with the batch, not with the users:** about 100 MB + 6 MB × batch_size. A key is 2 MB on disk, but while it loads its credential bytes, its blob and the loaded object coexist. The default batch of 64 keeps a trace under 0.5 GB for any number of users.

## The operand domain's threshold

In the operand domain the scores are ⟨D r, D w_j⟩ / ⟨D r, D r⟩ = ⟨DᵀD r, w_j⟩ / ‖D r‖². The engine scores the residual DᵀD r and the tracer rescales by ‖DᵀD r‖²/‖D r‖². `TraceDeviation(v)` is the sub-Gaussian parameter of the engine's score of *any* vector v, so the operand threshold is `TraceThreshold(DᵀD r)` times the same factor. That accounts for the chain structure exactly. Until 2026-10-22 the fixed threshold needed an effective count M_op = tr(DᵀD)²/tr((DᵀD)²) ≈ 2M/3 instead.

## False accusations against ε

- **The bound is a bound, not a calibration**: P(any innocent accused) ≤ ε per trace, given that the sampler meets its specification (A15; the one measured deviation, per slot, is at the top of this report). X7 shows the normalized innocent scores to be N(0, 1) as far as 10⁵ scores can see, an order of magnitude inside the sub-Gaussian tail the threshold uses. So the true rate is somewhat below ε (for Gaussian scores, about ε/(z√(2π)) ≈ ε/15 at ε = 10⁻⁶).
- **No false accusation was observed** in X1–X6 or in X7 at any ε, which is what both the bound and the Gaussian model predict.
- **What the first threshold got wrong** (runs of 2026-10-12): it assumed a spread of √(c/M), 6% too small; it broke for concentrated residuals (29 false accusations in 3 traces, X2) and small documents (the corpus scan); and it broke for a c_max below the true coalition size (X3). None of these applies to the per-trace bound.

## Security estimate

The scheme's hardness assumptions at production parameters, with the lattice estimator (Albrecht et al., commit `53da598`) in the official SageMath image; script `evaluation/security_estimate.py` (DECISIONS.md A22). q = 288230376147582977 ≈ 2^58, σ = 3.19, ℓ = 8.

| assumption | LWE instance | at production | margin: dimension where the rough estimate first falls below… |
|---|---|---|---|
| public key (Module-LWE in s) | n = 7N = 229,376 (a₀ = 1 folds s₀ into the error), m = N, σ_s = 3.19, σ_e = 4.51 | out of range (∞) | N/2^7 = 256: still 216 bits; N/2^8: 25 bits |
| encryption (Ring-LWE in u) | n = N = 32,768, m = 9N | out of range | N/8 = 4,096: 239 bits; N/16 = 2,048: 93 bits |
| MP12 trapdoor (Ring-LWE in rᵢ, eᵢ) | n = N, m = N | out of range | N/8: 239 bits; N/16: 93 bits |
| key from published copies, 10⁻⁶ pt rounding (C7) | n = 8N = 262,144, σ_s = 2.72e7, σ_e = 2^18; m = n | out of range | 8N/2^8 = 1,024: 192 bits; 8N/2^9: 80 bits |
| the same, m ≥ 4n (the attacker's best) | m = 2n: 1,024 at 124 bits | out of range | **8N/2^7 = 2,048: 233 bits; 8N/2^8: 92 bits** |
| the same at the 10⁻⁹ pt floor | σ_e = 2^8; m = n | out of range | 8N/2^7 = 2,048: 253 bits; 8N/2^8: 103 bits |
| the floor, m ≥ 4n | m = 2n: 2,048 at 134 bits | out of range | **8N/2^7 = 2,048: 130 bits; 8N/2^8: 47 bits** |
| shaped copies' floor, 5 × 10⁻⁸ pt (C13, κ ≤ 20) | σ_e = 2^13.7; m = n | out of range | 8N/2^8 = 1,024: 143 bits; 8N/2^9: 56 bits |
| the shaped floor, m ≥ 4n | m = 2n: 2,048 at 201 bits | out of range | **8N/2^7 = 2,048: 179 bits; 8N/2^8: 68 bits** |

- "Out of range" means the estimator finds no attack with a block size below the lattice dimension (it returns ∞). To quantify the margin, each instance was re-estimated with its dimensions halved until the cost became finite.
- **The binding constraint is encryption and the trapdoor**, as in any RLWE scheme with q ≈ 2^58: the Homomorphic Encryption Standard allows log q ≈ 54–109 at N = 2,048–4,096 for 128 bits, matching the 93 / 239-bit pair. N = 2^15 is 8× more than 128-bit security needs at this modulus; N was chosen for packing (16,384 coordinates per ciphertext) and the 64-bit modulus, not for security. At N = 2^15 the HE Standard allows log q up to 881 for 128 bits, against our 58. The encryption instance counts 9N samples (c0's 8 polynomials and c1); since a₀ = 1, the first is u + e1₀, which only puts u in normal form (its width already equals the error's), so 8N are effective. That was not rerun; since the leak instances stop getting cheaper at m = 4n, 8N instead of 9N should not change the figures.
- **Leaked copies do not endanger the key** while the written rounding stays at or above the 10⁻⁹ pt floor (`signal.MIN_SAFE_STEP`): every leak instance is far out of range at production, with any number of equations. **The number of equations matters** (rerun of 2026-11-20, `docs/evaluation/data/security-2026-11-20.json.gz`, image pinned by digest): with m = n the estimator swaps secret and error, so it attacks an error of the key's size (2^24.7) instead of the rounding; from m = 2n it uses the normal form, where the unknown has the rounding's size, and the cost falls until m = 4n, beyond which it no longer changes (8n gives the same figures). The rows "m ≥ 4n" are therefore the attacker's best case and the ones to quote: the margin is 8N/2^7 = 2,048 for every rounding, one halving less than the m = n rows showed at 10⁻⁶ pt, and only 2 bits above 128 at the 10⁻⁹ pt floor. Reaching m = 4n takes 64 full blocks of one user's copies (a block publishes N/2 real equations), about 230 PIC-sized documents. A shaped copy (C13) exposes the raw value at the class step divided by κ ≤ 20, i.e. at 5 × 10⁻⁸ pt, between the two other floors. The model otherwise favours the attacker (every equation published exactly up to rounding) but is heuristic: the rounding error is deterministic (LWR-like) and treated as Gaussian, and the estimate is the rough core-SVP one. Below an error of about 1 per coefficient (steps under ~4 × 10⁻¹² pt, or the raw doubles of `decrypt_signal`), the equations solve by linear algebra, which no estimate covers.
- **Colluders can average their keys**: (1/c) Σ s_i = s + ḡ with ḡ of standard deviation σ_g/√c, a valid key whose decryptions carry exactly the averaged watermark. This is the averaging attack of §6.3, traced as in X3, not a new one. Pooling keys is: ℓ + 1 = 9 recipients recover e1 and the clean document (PAPER_CORRECTIONS item 31).

## Reproducing

```bash
uv run python evaluation/run.py       # X1–X6, ~20 min at production parameters
uv run python evaluation/run.py --only X7   # the calibration, ~35–50 min (keys kept in build/evaluation/X7-store)
uv run python evaluation/run.py --only X8   # coalitions near c*/4 and c*, ~15 min
uv run python evaluation/run.py --only X10  # written precision on the corpus and PIC.pdf, ~15–20 min (users kept in build/evaluation/X10-store)
uv run python evaluation/run.py --only X11  # blind snapping on the corpus and PIC.pdf, ~35 min (users kept in build/evaluation/X11-store)
uv run python evaluation/run.py --only X13  # the a-priori estimate on 1 to 5 blocks, ~1 h
uv run python evaluation/run.py --only X16  # performance, ~10 min, on a quiet machine
uv run python evaluation/snapping.py --wild --subset build/wild-corpus/standard-subset.json  # X11 on the wild subset, ~40 min
X17_MEM_GB=3.5 uv run python evaluation/redistill.py all --jobs 1   # X17, re-distilled leaks: several hours, the ldw-redistill image (docker/redistill.Dockerfile); measure-anychar adds the position-only matches
uv run python evaluation/scale.py     # manual: 5,000 users, ~10 GB of keys, deleted afterwards
uv run python evaluation/figures.py   # regenerates docs/evaluation/*.png
# security estimate (SageMath in Docker; see evaluation/security_estimate.py)
git clone https://github.com/malb/lattice-estimator build/lattice-estimator
git -C build/lattice-estimator checkout 53da5982597709ba0fdf94ea37a84d822310fd84
docker run --rm -v "$PWD":/repo:ro sagemath/sagemath:latest \
    "sage -python /repo/evaluation/security_estimate.py" > build/evaluation/security.log
```

The results land in `build/evaluation/*.json` (git-ignored): one record per trace, including the predictions next to each measurement and the false accusations. `scripts/freeze_results.py` keeps a compressed copy of a finished run in `docs/evaluation/data/` with a manifest (size, hash, date, note), and `figures.py` reads it when there is no local result. Frozen today: X1–X7 (the run of 2026-10-22), X10 (result file of 2026-10-28) and X16. **The raw results of X8, X11, X12 and X13 were lost** with removed worktrees before results were kept in git, so their figures cannot be redrawn until they are rerun (X13's are in `docs/dev-logs/apriori-multiblock-2026-10-28/X13.json`); a rerun of everything from one commit is planned (TODO.md, "Evaluation: results, rerun and missing viewpoints").
