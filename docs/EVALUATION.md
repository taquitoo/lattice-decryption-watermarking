# Evaluation

Measurements of tracing against the paper's §6 bounds, at production parameters (N = 2^15, q ≈ 2^58, b = 2^10, σ_w = 0.05 pt). The experiments are in [`evaluation/`](../evaluation/README.md) (DECISIONS.md G1, G2). This report is from the runs of 2026-10-12: 666 s for X1–X4, then 97 s for X4–X5 once tracing scored two domains, 15 s for X6, and 532 s for X2 and X4 again once they ran on the test corpus (`corpus/`, DECISIONS.md F7) instead of `PIC.pdf`. Lattice randomness is not seeded, so a re-run gives slightly different numbers.

Throughout, the score is the normalized correlation S_j = ⟨w_leak, w_exp,j⟩ / ⟨w_leak, w_leak⟩ (DECISIONS.md A14). A user is accused when S_j exceeds `AccusationThreshold(M, n, ε, c_max)` = z · √(c_max/M), with z² = 2 ln(2n/ε) and ε = 10⁻⁶ (A15).

- **What the threshold assumes.** Innocent scores are N(0, c/M) for an averaging coalition of up to c_max users, with no other noise. It is computed before looking at the leak, and does not adapt to it.
- **What it guarantees.** Under that model, the probability of accusing any innocent user is at most ε. It guarantees nothing for coalitions larger than c_max, and it is not a proof: the measured spread is √((1 + 1/ℓ) c/M) ≈ √(1.125 c/M) (TODO.md, "Rigorous accusation threshold").
- **c_max per experiment.** X1, X2, X5 and X6 use c_max = 1. X3 uses the true coalition size, and also records what a c_max = 1 threshold does. X4 uses the number of copies combined.

## Summary

- **29 false accusations in 651 traces (30,439 innocent scores), all from one attack: rounding a document with whole-number coordinates to multiples of 0.4 pt** (X2). That rounding erases the watermark everywhere except on the few values where |w| > 0.2 pt, so the residual is concentrated on a handful of values while the threshold assumes it is spread over all M. Innocent scores then have a heavy-tailed, much wider distribution, and 6–12 of 50 innocent users were accused in each of the 3 traces. Every other trace had no false accusation, as expected (about 2·10⁻⁵ predicted in total). See "Concentrated residuals" below; it is a decision for the user (TODO.md).
- **The calibration (X7, 119,760 innocent scores with 1,000 users) confirms the threshold's known gap and shows no worse one:** innocent scores spread as √((1 + 1/ℓ) c/M) (measured 1.056–1.064 × the assumed spread, model 1.061), and their tail follows that model down to about 10⁻⁴. At ε = 10⁻² one innocent user was accused in 40 traces at M = 256 (the bound allows 0.4 expected; the model predicts 0.06); none at ε = 10⁻³ or 10⁻⁶.
- **No false accusation otherwise**, including coalitions of up to 256 users and every other attack. Given the measured spread, those runs cannot tell a rate of ε apart from one 10× larger. See "False accusations against ε" below.
- **A single leaker is caught in any document with M ≥ 64 watermarked values.** Real documents have thousands (the corpus's 12-page LaTeX article: 1,908; PIC.pdf: 4,532).
- **The closed-form predictions match the measurements** (scores, crossover points) to within a few percent.
- **Quantization (Eq 9).** The threshold does not adapt to noise, so tracing survives a step δ only up to **δ\* = σ_w √(12 (√M/z − 1))**. That is 0.43 pt for the corpus's LaTeX article (M = 1,908) and 0.78–0.79 pt for a full block (measured: caught at 0.4 and 0.7 pt, missed at 0.5 and 0.8 pt). **Eq 9's σ_w √(12M) is 18–30× too optimistic** (7.6 pt and 22–23 pt). δ\* grows only as M^(1/4), and a quantization of about 1 pt is enough to escape this tracer.
- **Collusion (Eq 10).** With c_max = c, half of an averaging coalition is caught at **c\* = M/z²**: ≈ 100 at M = 4,096 (58% caught at c = 96) and ≈ 410 at M = 16,384 (94% caught at c = 256). In the paper's notation, A15 has C_B = √2, and c\* is Eq 27 without its factor 4.
  - **Underestimating c_max accuses innocent users.** With c_max = 1 against a coalition of c ≥ 8, 2–33% of innocent users were accused, as predicted.
- **Attacks on the real PDF behave as the model predicts** (X4). Rounding the operands accumulates along text-line chains in the absolute domain, so the tracer also scores the operand domain (DECISIONS.md E3). Rounding to one decimal is traced in both domains. Rounding to whole points escapes this tracer, at 0.65 pt RMS of visible damage.
- **Rounding back to the grid of round originals removes the watermark completely** when a document's coordinates are integers (X5). The opt-in dither (C9) keeps the watermark in the copy, but **with this threshold it never gets the leaker accused**: at A ≥ 0.75 pt the leaker's best score reaches only 0.5× the threshold for a 4,960-value document. Under the per-trace bound, the same experiment caught the leaker from A = 1 pt. The dither is also visible, so it is off by default. An invisible alternative (a rigid shift per text block) loses even its trace to an attacker who snaps blocks back to the grid (X6).

## X1. Separation as the document grows

![X1](evaluation/x1-separation.png)

One leaker and 50 innocent users, 5 fresh encryptions per size, threshold with c_max = 1. The layouts are synthetic; the scores do not depend on the values.

| M | σ_w measured | leaker | innocent σ (measured / model) | largest innocent | threshold | leaker caught | false accusations |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 16 | 0.041 | 1.000 | 0.324 / 0.265 | 1.021 | 1.518 | 0 of 5 | 0 |
| 64 | 0.047 | 1.000 | 0.143 / 0.133 | 0.418 | 0.759 | 5 of 5 | 0 |
| 256 | 0.050 | 1.000 | 0.065 / 0.066 | 0.222 | 0.380 | 5 of 5 | 0 |
| 1,024 | 0.051 | 1.000 | 0.033 / 0.033 | 0.077 | 0.190 | 5 of 5 | 0 |
| 4,096 | 0.050 | 1.000 | 0.016 / 0.017 | 0.051 | 0.095 | 5 of 5 | 0 |
| 16,384 | 0.050 | 1.000 | 0.0081 / 0.0083 | 0.025 | 0.047 | 5 of 5 | 0 |
| 65,536 | 0.050 | 1.000 | 0.0044 / 0.0041 | 0.014 | 0.024 | 5 of 5 | 0 |

- The leaker's score is 1 to three decimals, because e_sys/Δ is negligible next to the watermark.
- **Innocent spread.** Innocent scores spread as √((1 + 1/ℓ)/M) (the model column), 6% wider than the √(1/M) the threshold assumes. At M = 16 the sample is too small for the model. The threshold is then above 1, so nobody is accused, which is the correct outcome at ε = 10⁻⁶.
- **Where the leaker is caught.** From M = 64 on, in every trace (threshold 0.76). The threshold reaches 1 at M = z² = 2 ln(2n/ε): about 37 values for these 51 users, about 47 for 10⁴ users.

## X2. Quantization and noise (Eq 9)

![X2](evaluation/x2-quantization.png)

The leaker's copy is attacked before it leaks, on every Signal value (absolute positions in points). There are three attacks, all with the same noise variance δ²/12:
- rounding to a grid of step δ with a random offset per value (Eq 9's model: the grid is unrelated to the originals);
- rounding to multiples of δ;
- Gaussian noise.

The setup is 50 innocent users, 3 encryptions per dataset, and a threshold with c_max = 1. The plot shows the leaker's score divided by the threshold; the leaker is caught above 1.

| dataset | M | threshold | δ\* Eq 9 | δ\* corrected | last δ caught (all 3 runs, all attacks) | first δ missed (all 3 runs, all attacks) |
|---|---:|---:|---:|---:|---:|---:|
| corpus `latex-article` (pdfLaTeX, 12 pages) | 1,908 | 0.139 | 7.6 pt | 0.43 pt | 0.4 pt | 0.5 pt |
| corpus `reportlab-integer` (whole numbers, 2 blocks) | 17,920 | 0.045 | 23.2 pt | 0.79 pt | 0.7 pt (unrelated grid, noise) | 1 pt |
| synthetic, 1 block | 16,384 | 0.047 | 22.2 pt | 0.78 pt | 0.7 pt | 0.8 pt |

- **On the article and the synthetic block, the three attacks are indistinguishable.** Rounding acts exactly as independent noise of variance δ²/12, also on the aligned grid, because their values are not multiples of δ (1% of the article's positions are whole numbers).
- **On the whole-number document, the aligned grid is the originals' grid**, and it behaves completely differently (next section). Every value is an even number of points, hence a multiple of 0.2, 0.4, 1 and 2: at δ = 0.5, 1 and 2 the copy is restored exactly (erased); at δ = 0.2 and 0.4 only the values whose watermark exceeds δ/2 keep anything.
- **The leaker's score follows σ_w² / (σ_w² + δ²/12)** (column `predicted_guilty` in the results) to within a few percent.
- **The paper's own PDF**, in the run before the corpus (M = 4,532, threshold 0.090): δ\* = 0.55 pt, caught at 0.5 pt and missed at 0.6 pt in every run, against Eq 9's 11.7 pt.
- **Deriving δ\*.** The threshold is fixed at τ = z/√M. Setting the leaker's score equal to it gives δ\* = σ_w √(12 (1/τ − 1)) = σ_w √(12 (√M/z − 1)), and the crossover lands exactly there.
- **The noise also narrows the innocent spread**, to σ_w √((1.125 σ_w² + v)/M) / (σ_w² + v). At δ = 1 pt it is 5.8× below the threshold's assumption, so the threshold becomes very conservative exactly when the leaker's score drops. A threshold computed from the leak itself would follow the narrower spread and survive much larger δ: about σ_w √(12M)/z, see "Rigorous accusation threshold" in TODO.md. This is the main cost of the a-priori threshold.
- **Eq 9 is wrong in form, not only in constant.** It equates the noise's standard deviation with the signal, which gives δ\* ∝ √M. Against a fixed threshold, δ\* ∝ M^(1/4).
  - For the paper's example (M = 10⁵, n = 10⁴, ε = 10⁻⁶), the corrected δ\* is **1.16 pt, not 54 pt**.
  - A quantization step of 1–2 pt moves lines and words by up to 0.5–1 pt: noticeable on close inspection, but far from "physically illegible".
- **Whole points.** At δ = 1 pt on an unrelated grid the leaker's score drops to 0.03, below every threshold (0.139, 0.045 and 0.047).

### Concentrated residuals: rounding whole-number originals to 0.4 pt accuses innocent users

| `reportlab-integer`, aligned grid | leaker's score | largest innocent | threshold | innocent users accused (of 50) |
|---|---:|---:|---:|---:|
| δ = 0.2 pt | 0.60–0.62 | 0.025 | 0.045 | 0, 0, 0 |
| δ = 0.4 pt | 0.53–0.54 | 0.11–0.18 | 0.045 | 12, 6, 11 |
| δ = 0.5, 1, 2 pt | erased (copy = original) | | | |

- **Why.** Rounding x + w to multiples of 0.4 pt when x is a multiple of 0.4 gives back x unless |w| > 0.2 pt (4σ_w), so the residual is zero except on the few values (about 1 in 16,000) where the watermark was that large, where it is ±0.4 pt. The leaker still scores high on those values, but an innocent score becomes a ratio of a few terms, heavy-tailed and far wider than the √(1/M) with M = 17,920 the threshold assumes. At δ = 0.2 pt about 4.5% of the values survive (|w| > 0.1 pt), which is still enough for the Gaussian model.
- **What it means.** `AccusationThreshold` takes M as the document's number of values, but what matters is how many values the residual actually carries: its effective count, e.g. ‖r‖⁴/Σ r_k⁴. Any attack that erases most of the watermark but not all of it (rounding to the originals' grid, editing part of the document back to the original) can make innocent users cross the threshold. This is the same small-M failure as the image-only scan in the corpus (TODO.md, "Small documents"), reached by an attack instead of by the document. A threshold that uses the effective count, a Student-t quantile, or the per-trace bound ("Rigorous accusation threshold") would cover it; choosing one is a decision for the user (TODO.md, "Concentrated residuals").

## X3. Averaging coalitions (Eq 10)

![X3](evaluation/x3-collusion.png)

c users average their copies (w_leak = (1/c) Σ w_k). The 50 users outside the coalition and every member are scored, with 2 encryptions per point. The tracer uses c_max = c. The dashed lines show the innocent users that a c_max = 1 threshold would have accused.

| M | c | members caught | threshold (c_max = c) | lowest member score | largest innocent | false accusations | c_max = 1: innocents accused (measured / predicted) | c\* |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 4,096 | 1–4 | 100% | 0.10–0.19 | 0.97 | 0.075 | 0 | 0 / 0.2 of 100 | ≈ 110 |
| 4,096 | 8–32 | 100% | 0.27–0.54 | 0.72 | 0.26 | 0 | 3–13 / 2–15 of 100 | |
| 4,096 | 64 | 98% | 0.78 | 0.71 | 0.34 | 0 | 16 / 23 of 100 | |
| 4,096 | 96 | 58% | 0.96 | 0.62 | 0.34 | 0 | 25 / 27 of 100 | ≈ 105 |
| 4,096 | 128 | 25% | 1.11 | 0.54 | 0.36 | 0 | 30 / 30 of 100 | |
| 4,096 | 256 | 1% | 1.59 | 0.16 | 0.72 | 0 | 32 / 35 of 100 | |
| 16,384 | 1–128 | 100% | 0.05–0.56 | 0.71 | 0.23 | 0 | 0–26 / 0–30 of 100 | ≈ 440 |
| 16,384 | 192 | 100% | 0.69 | 0.72 | 0.26 | 0 | 28 / 33 of 100 | |
| 16,384 | 256 | 94% | 0.80 | 0.61 | 0.30 | 0 | 33 / 35 of 100 | ≈ 405 |

- **Where the coalition escapes.** Every member's expected score is 1 (A14), and the threshold grows as √c, so the members' mean score meets it at c\* = M/z² = M/(2 ln(2n/ε)), where about half the members are caught. c\* depends on n = 50 + c, which is why it drifts with c. Measured and predicted c\* agree. Each member's score spreads around 1 by about √((1 + 1/ℓ)(c − 1)/M), so every member is caught only up to about c\*/4 (DECISIONS.md A14, "Guilty users"); here every member was caught up to c = 32 at M = 4,096.
- **Innocent users were never accused with the right c_max**, also with 256 colluders. The largest innocent score stays below the threshold by a factor of 1.6 or more.
- **Underestimating c_max breaks the false-accusation bound.** With c_max = 1, the threshold z/√M stays fixed while innocent scores spread as √(1.125 c/M), and from c = 8 on 2–33% of innocent users are accused. The prediction (dashed lines; 50 · P(N(0, 1.125 c/M) > τ) per trace) matches the measurement. c_max is a promise the tracer has to make in advance; the threshold cannot detect that it was broken.
- **Comparison with Eq 10 (= Eq 27).** Eq 10 has the same form, c_max < M / (4 C_B² ln(2n/ε)).
  - In the paper's normalization (S̄_j = S_j σ_w²/c), A15's threshold is τ̄ = σ_w² √(2 ln(2n/ε) / (M c)), so **C_B = √2**. It is √(2 · 1.125) ≈ 1.5 with the measured innocent spread.
  - The factor 4 of Eq 27 asks for every member, not half of them.
  - For the paper's example (M = 10⁵, n = 10⁴, ε = 10⁻⁶): **c\* ≈ 2,100** (half the coalition caught). Eq 27 with C_B = √2 gives **c_max ≈ 530**, and ≈ 470 with C_B = 1.5. The paper's "on the order of 10³" sits between the two.
- **ℓ enters, weakly,** through the innocent spread's 1 + 1/ℓ (the spread of the per-slot energy of e1). This contradicts §6.3's statement that "ℓ does not factor into this spatial collusion bound". The a-priori threshold ignores it.

## X4. Attacks on a real PDF (the corpus's LaTeX article)

The whole pipeline runs at production parameters with 20 users on `latex-article` (pdfLaTeX, 12 pages, M = 1,908). The leaker's decrypted PDF is attacked as a file, then traced with `trace_document`, with c_max = the number of copies combined. The tracer scores two domains with ε/2 each (DECISIONS.md E3):
- the absolute positions;
- the PDF's own operands (differences along text-line chains), with a threshold for M_op = tr(DᵀD)²/tr((DᵀD)²) values (≈ 2M/3; see "The operand domain's threshold" below).

| attack | accused | leaker: absolute (threshold) | leaker: operands (threshold) | false accusations | layout shift, RMS / max |
|---|---|---|---|---:|---:|
| none | the leaker | 1.000 (0.138) | 1.000 (0.172) | 0 | 0.050 / 0.25 pt |
| operands rounded to 3 decimals | the leaker | 0.999 (0.138) | 1.000 (0.172) | 0 | 0.050 / 0.25 pt |
| operands rounded to 2 decimals | the leaker | 0.945 (0.138) | 0.998 (0.172) | 0 | 0.051 / 0.24 pt |
| operands rounded to 1 decimal | the leaker | 0.209 (0.138) | 0.848 (0.172) | 0 | 0.11 / 0.40 pt |
| operands rounded to 0 decimals | nobody | 0.001 (0.138) | 0.024 (0.172) | 0 | 0.65 / 2.7 pt |
| 2 copies averaged (c_max = 2) | both | 0.991, 1.009 (0.195) | 1.024, 0.976 (0.243) | 0 | 0.035 / 0.13 pt |
| 3 copies averaged (c_max = 3) | all 3 | 0.991, 1.026, 0.983 (0.239) | 1.035, 0.996, 0.969 (0.298) | 0 | 0.028 / 0.12 pt |

- **Averaging** works through real PDFs exactly as at the value level. It even makes the layout *more* accurate (σ_w/√c), and still names every member.
- **Rounding the operands hurts the absolute domain more than rounding absolute positions does** (X2). A `Td` operand is a relative move, so its rounding error accumulates down each text block (C8), and the absolute residual becomes a random walk.
  - At one decimal, the leaker's absolute score falls to 0.21, 1.5× its threshold. In the operand domain the same rounding is only independent noise per operand, and the leaker scores 0.85, 4.9× its threshold.
  - At whole units, the leaker's operand score (0.024) is below the threshold (0.172) and close to the largest innocent one (0.014). The fixed threshold does not narrow with the noise (X2). The attacker's copy is visibly damaged: lines moved by 0.65 pt RMS, up to 2.7 pt.
  - With `PIC.pdf` (M = 4,532, the run before the corpus), the same attacks gave the same picture: traced at one decimal (operand score 7.8× its threshold), missed at whole units (0.078 against 0.110, at 1.3 pt RMS).
- **Grids.** The LaTeX article stores almost no integer coordinates (1%), so rounding to whole units does not restore its original layout. Documents whose coordinates are round numbers are the case of X5, and of the aligned grid on `reportlab-integer` in X2.

## X5. Rounding back to the grid of round originals, and the dither

![X5](evaluation/x5-dither.png)

Many generators write integer coordinates (`72 740 Td`, `0 -13 Td`). Rounding a copy of such a document back to whole units restores the clean original exactly, since |w| < 0.5 pt. The watermark is not degraded but removed, and the δ ≈ 1 pt this needs is far below Eq 9's assumption of a grid unrelated to the originals.

The opt-in dither (DECISIONS.md C9) adds a secret offset d ~ U(−A/2, A/2) to every coordinate before encryption, the same for all users. The published layout is then no longer on any grid the attacker knows; the store keeps the dithered layout as the original.

The setup is a generated 40-page document with integer coordinates only (M = 4,960), 20 users, and 3 encryptions per width A, through the whole pipeline with c_max = 1. There are two attacks on the leaker's PDF:
- its operands rounded to whole units;
- its absolute positions rounded to whole points, with the differences written back.

| A (pt) | operands rounded: caught | positions rounded: caught | margin, operands attack (absolute / operands domain) | margin, positions attack (absolute / operands domain) | shift RMS / max (pt) |
|---:|---|---|---|---|---:|
| 0 | erased (copy = original) | erased | — | — | 0.050 / 0.23 |
| 0.25 | 0 / 3 | 0 / 3 | 0.06–0.22 / 0.10–0.16 | 0.06–0.22 / 0.10–0.16 | 0.088 / 0.34 |
| 0.5 | 0 / 3 | 0 / 3 | 0.03–0.04 / 0.21–0.29 | ≤ 0.07 / ≤ 0.09 | 0.15 / 0.43 |
| 0.75 | 0 / 3 | 0 / 3 | 0.01–0.02 / 0.50–0.57 | ≤ 0.06 / ≤ 0.06 | 0.22 / 0.55 |
| 1 | 0 / 3 | 0 / 3 | 0.01–0.02 / 0.52–0.55 | 0.33–0.40 / 0.27–0.33 | 0.29 / 0.64 |
| 1.5 | 0 / 3 | 0 / 3 | 0.01 / 0.50–0.54 | 0.37–0.39 / 0.30–0.35 | 0.44 / 0.90 |
| 2 | 0 / 3 | 0 / 3 | 0.01–0.03 / 0.49–0.55 | 0.32–0.38 / 0.25–0.29 | 0.58 / 1.15 |

The margin is the leaker's score divided by the threshold. Without an attack the leaker is caught with margins of 11.7 (absolute) and 9.5 (operands) at every A. No innocent user was accused in any run.

- **Without the dither, rounding to the grid removes the watermark completely.** The attacked copy is identical to the original, and the tracer reports that the copy carries no watermark.
- **The dither keeps the watermark, but not enough for this threshold.** The width needed follows subtractive-dither theory: only once A covers a whole grid cell is the rounding error independent of the watermark, and the attack then behaves like X2's unrelated grid at δ = 1 pt.
  - Against operand rounding, the operand-domain dither d_i − d_{i−1} (triangular, width 2A) suffices from A = 0.75 pt.
  - Against rounding absolute positions, the dither itself must cover the cell: A ≥ 1 pt.
  - But δ = 1 pt is beyond δ\* for this M (X2: about 0.55 pt). The leaker's best margin levels off at about 0.5, and nobody is accused.
  - The margin grows as √M. Catching the leaker would take about 4× more values for operand rounding (≈ 18,000 for this layout) and 7× more for position rounding.
  - With the per-trace bound (not adopted; TODO.md, "Rigorous accusation threshold"), the same experiment caught both attacks from A = 1 pt with margins 1.9–2.9×, because that threshold narrows with the attacker's noise.
- **The price is paid by every copy.** With A = 1 pt, coordinates move by 0.29 pt RMS and up to about 0.6 pt from their original positions: six times the watermark's σ_w, and beyond Eq 12's 0.15 pt envelope.
  - The dither moves whole lines and text blocks (`Td`, `Tm`, `cm` translations). Glyph spacing within a line (kerning, `TJ`) is untouched, so the kerning argument behind Eq 12 does not apply directly.
  - Lines and margins still become visibly less regular at A = 1 pt.
- **So the dither stays opt-in and off by default** (DECISIONS.md C9, decided 2026-10-07 because the shift is visible). With the a-priori threshold it turns a complete erasure into a weak, sub-threshold trace; it becomes effective only for very long documents or with a threshold that adapts to the leak.

## X6. Can an invisible offset do the same?

The dither of X5 is visible because every line moves independently, breaking alignment. An offset that keeps each text block's internal alignment, one rigid shift d ~ U(−0.5, 0.5) pt per block, is invisible. X6 tests whether it still protects integer coordinates.

- **Layout:** 80 blocks of 50 integer coordinates (M = 4,000), at production parameters, with 20 users and c_max = 1.
- **Attacks:**
  - rounding every value to the integer grid;
  - snapping each block back onto the grid after estimating its common offset (the circular mean of its fractional parts), which is as invisible to a reader as the offset itself.

| offset | shift RMS (pt) | rounding to the grid | snapping blocks to the grid |
|---|---:|---|---|
| none | 0.052 | erased (copy = original) | erased |
| per value, A = 1 pt (X5's dither, visible) | 0.29 | 0.27× threshold | 0.18× |
| per block, rigid, A = 1 pt (invisible) | 0.29 | 0.35× | **0.003×** (no trace) |

The largest innocent score was at most 0.06× the threshold in every case, and nobody was accused.

- **The invisible offset only stops a naive attacker.** An attacker who knows the layout is regular undoes it without visible change, and the copy loses its watermark again. The per-value dither keeps a trace after both attacks (3–6× the largest innocent score), but with `AccusationThreshold` no variant reaches the threshold at this M (X5).
- **This is general.** Rounding to a grid is one case of *predicting* the original layout and snapping the copy onto the prediction. Any offset that preserves the layout's regularity can be estimated and removed the same way; only an offset that breaks the regularity (and is therefore visible) survives. The watermark can only survive on coordinates whose originals the attacker cannot predict to within its size (TODO.md, "Resist rounding to round originals without visible cost").

## X7. Calibration: false accusations over 10⁵ innocent scores

![X7](evaluation/x7-calibration.png)

`run.py --only X7` (not in the default run; 2,485 s on 2026-10-12, of which 805 s generated the keys). The setup (DECISIONS.md G3):
- 1,000 users in an on-disk store, reused across records;
- 40 fresh records each at M = 256 and M = 4,096 with a single leaker, and 40 at M = 4,096 with 4-user averaging coalitions (c_max = 4);
- 119,760 innocent scores in all, each normalized by the spread the threshold assumes, √(c/M).

| case | innocent std / √(c/M) | largest \|z\| | false accusations at ε = 10⁻² / 10⁻³ / 10⁻⁶ | expected at ε = 10⁻² (assumed / measured-spread model) |
|---|---:|---:|---|---:|
| M = 256, c = 1 | 1.064 | 5.16 | 1 / 0 / 0 | 0.016 / 0.064 |
| M = 4,096, c = 1 | 1.063 | 4.82 | 0 / 0 / 0 | 0.016 / 0.064 |
| M = 4,096, c = 4 | 1.056 | 4.21 | 0 / 0 / 0 | 0.016 / 0.064 |

The model √(1 + 1/ℓ) = 1.061. The thresholds were z = 4.94, 5.39 and 6.54 standard deviations of the assumed spread (n = 1,000).

| \|z\| above | measured | assumed N(0, 1) | model N(0, 1 + 1/ℓ) |
|---:|---:|---:|---:|
| 2 | 5.97·10⁻² | 4.55·10⁻² | 5.93·10⁻² |
| 3 | 4.83·10⁻³ | 2.70·10⁻³ | 4.68·10⁻³ |
| 4 | 1.34·10⁻⁴ | 6.33·10⁻⁵ | 1.62·10⁻⁴ |
| 4.5 | 3.3·10⁻⁵ (4 scores) | 6.8·10⁻⁶ | 2.2·10⁻⁵ |
| 5 | 8·10⁻⁶ (1 score) | 5.7·10⁻⁷ | 2.4·10⁻⁶ |

- **The spread is √((1 + 1/ℓ) c/M), in every case**, for single leakers and coalitions alike: the 6% excess documented in A15's TODO is real and the only systematic one. The tail follows the model to 10⁻⁴; beyond, the counts (4 and 1 scores) are too few to tell the model from a slightly heavier tail. The single score above 5 came from M = 256, where the Student-t effect of a finite M is expected to start showing (TODO.md, "Small documents").
- **False accusations:** the one at ε = 10⁻² (M = 256) is compatible with the bound (ε per trace allows 0.4 in 40 traces) and somewhat above the model's 0.06 (a Poisson chance of 6%). Nothing was accused at ε = 10⁻³ or 10⁻⁶, as expected.
- **What this settles:** with residuals spread over all values, `AccusationThreshold` errs by the factor 1 + 1/ℓ in the variance and by nothing else that 10⁵ scores can see. At ε = 10⁻⁶ the bound still holds in practice (see "False accusations against ε" below). Small documents and concentrated residuals remain the open problems (X2, TODO.md).
- **A smaller version runs in the slow test tier** (`engine/python/tests/test_calibration.py`: N = 2048, 200 users, 75 records). It checks the spread against the model and the false accusations at ε = 10⁻² against a Poisson bound, each with a false-failure probability of 10⁻⁷.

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

- **Most values are predictable in every producer's output.** Even LaTeX, whose positions are almost never round, repeats its line starts (49% of the article's values share an x) and its leading (22%). Half to all of the other producers' values sit on a grid or repeat. Snapping these back (TODO.md, "Experiments: blind regularity snapping") would leave the watermark on the remaining 0–55% of M; the dither (X5, X6) or a structure-preserving design is needed to protect more.
- **The written precision gives the protection away for every producer.** Copies carry 6 decimals where the producer wrote at most 3 (TeX engines), 2–3 (LibreOffice) or none (ReportLab). Chromium's own output already has up to 7 decimals, so only there do copies blend in. Cairo writes `Td` operands in units of the font size with up to 6 decimals (median 4); copies write 7 at k ≥ 10, so they stand out only by one decimal there (added 2026-10-17 with `cairo-slides`, the corpus's large operand units). This is the measurement the "Written precision: fewer decimals" decision asked for.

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

`AccusationThreshold` takes the number of independent values M. In the operand domain, the scores are ⟨D r, D w_j⟩ / ⟨D r, D r⟩, and with i.i.d. watermark values an innocent score spreads as √(c/M_op), where M_op = tr(DᵀD)² / tr((DᵀD)²). Long chains give M_op ≈ 2M/3 (DᵀD is tridiagonal with 2 on the diagonal). Using M itself would underestimate the operand-domain spread by about √1.5 and multiply the false-accusation probability by about 500 (n = 20, ε = 10⁻⁶). The tracer therefore passes ⌊M_op⌋, and a unit test checks the spread on simulated chains.

## False accusations against ε

The threshold assumes an innocent spread of √(c/M); √(1.125 c/M) is measured (X1, X3). Its effective z is therefore z/√1.125, 6% lower than claimed:

| per trace, n = 51, ε = 10⁻⁶ | P(any innocent accused) |
|---|---:|
| as the threshold assumes (Gaussian, √(c/M)) | 3.2·10⁻⁸ |
| with the measured spread (Gaussian, √(1.125 c/M)) | 2.6·10⁻⁷ |
| Chernoff tail with the measured spread (what a proof along A15's lines could claim) | 7.8·10⁻⁶ |

- **If the scores are Gaussian**, the bound still holds with the measured spread (2.6·10⁻⁷ < ε), thanks to the slack between the Chernoff tail and the true Gaussian tail.
- **As a proof it does not**: the Chernoff form with the measured spread exceeds ε by about 8×. In general the overshoot is up to (2n/ε)^0.11.
- **X1–X6 cannot tell these apart.** With the measured spread, their innocent scores (30,439, less the 150 of the three concentrated-residual traces) were expected to produce about 2·10⁻⁵ false accusations in total, and 0 were observed. X7 measured the tail directly over 119,760 scores: it follows the 1 + 1/ℓ model to about 10⁻⁴.
- **The model's assumption is the weak point, not the 6%.** It holds for residuals spread over all M values; concentrated residuals (X2, the 0.4 pt aligned grid) and small documents (the corpus scan, M = 2) break it outright, and a wrong c_max does too (X3).

## Security estimate

The scheme's hardness assumptions at production parameters, with the lattice estimator (Albrecht et al., commit `53da598`) in the official SageMath image; script `evaluation/security_estimate.py` (DECISIONS.md A22). q = 288230376147582977 ≈ 2^58, σ = 3.19, ℓ = 8.

| assumption | LWE instance | at production | margin: dimension where the rough estimate first falls below… |
|---|---|---|---|
| public key (Module-LWE in s) | n = 7N = 229,376 (a₀ = 1 folds s₀ into the error), m = N, σ_s = 3.19, σ_e = 4.51 | out of range (∞) | N/2^7 = 256: still 216 bits; N/2^8: 25 bits |
| encryption (Ring-LWE in u) | n = N = 32,768, m = 9N | out of range | N/8 = 4,096: 239 bits; N/16 = 2,048: 93 bits |
| MP12 trapdoor (Ring-LWE in rᵢ, eᵢ) | n = N, m = N | out of range | N/8: 239 bits; N/16: 93 bits |
| key from published copies, 10⁻⁶ pt rounding (C7) | n = m = 8N = 262,144, σ_s = 2.72e7, σ_e = 2^18 | out of range | 8N/2^8 = 1,024: 192 bits; 8N/2^9: 80 bits |
| the same at the 10⁻⁹ pt floor | σ_e = 2^8 | out of range | 8N/2^7 = 2,048: 253 bits; 8N/2^8: 103 bits |

- "Out of range" means the estimator finds no attack with a block size below the lattice dimension (it returns ∞). To quantify the margin, each instance was re-estimated with its dimensions halved until the cost became finite.
- **The binding constraint is encryption and the trapdoor**, as in any RLWE scheme with q ≈ 2^58: the Homomorphic Encryption Standard allows log q ≈ 54–109 at N = 2,048–4,096 for 128 bits, matching the 93 / 239-bit pair. N = 2^15 is 8× more than 128-bit security needs at this modulus; N was chosen for packing (16,384 coordinates per ciphertext) and the 64-bit modulus, not for security.
- **Leaked copies do not endanger the key** while the written rounding stays at or above the 10⁻⁹ pt floor (`signal.MIN_SAFE_STEP`): both leak instances are far out of range. The model is generous to the attacker (as many equations as unknowns, all published exactly up to rounding, rounding treated as Gaussian noise). Below an error of about 1 per coefficient (steps under ~4 × 10⁻¹² pt, or the raw doubles of `decrypt_signal`), the equations solve by linear algebra, which no estimate covers.
- **Colluders can average their keys**: (1/c) Σ s_i = s + ḡ with ḡ of standard deviation σ_g/√c, a valid key whose decryptions carry exactly the averaged watermark. This is the averaging attack of §6.3, traced as in X3, not a new one.

## Reproducing

```bash
uv run python evaluation/run.py       # X1–X6, ~20 min at production parameters
uv run python evaluation/run.py --only X7   # the calibration, ~45 min (keys kept in build/evaluation/X7-store)
uv run python evaluation/scale.py     # manual: 5,000 users, ~10 GB of keys, deleted afterwards
uv run python evaluation/figures.py   # regenerates docs/evaluation/*.png
# security estimate (SageMath in Docker; see evaluation/security_estimate.py)
git clone https://github.com/malb/lattice-estimator build/lattice-estimator
git -C build/lattice-estimator checkout 53da5982597709ba0fdf94ea37a84d822310fd84
docker run --rm -v "$PWD":/repo:ro sagemath/sagemath:latest \
    "sage -python /repo/evaluation/security_estimate.py" > build/evaluation/security.log
```

The results land in `build/evaluation/*.json`: one record per trace, including the predictions next to each measurement and the false accusations.
