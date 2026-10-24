# Evaluation

Measurements of tracing against the paper's §6 bounds, at production parameters (N = 2^15, q ≈ 2^58, b = 2^10, σ_w = 0.05 pt). The experiments are in [`evaluation/`](../evaluation/README.md) (DECISIONS.md G1, G2). This report is from the runs of 2026-10-22, after the accusation threshold became a per-trace bound (DECISIONS.md A15, revised): 1,283 s for X1–X6 and 1,936 s for X7 (772 s of key generation), on a machine running other jobs. Earlier figures that are kept below are marked with their date. Lattice randomness is not seeded, so a re-run gives slightly different numbers.

Throughout, the score is the normalized correlation S_j = ⟨w_leak, w_exp,j⟩ / ⟨w_leak, w_leak⟩ (DECISIONS.md A14). A user is accused when S_j exceeds the per-trace threshold τ = D · √(2 ln(n/ε)), ε = 10⁻⁶ (A15):
- **D = `TraceDeviation`** = s‖Lᵀw_leak‖/‖w_leak‖², computed from the leak and its record. It is the sub-Gaussian parameter of an innocent user's score, because the user offsets are MP12 discrete Gaussians with spread s.
- **What it guarantees.** The probability of accusing any innocent user is at most ε per trace, whatever the leakers did (any coalition, noise, rounding, any number of values), *given that OpenFHE's sampler meets its specification* (A15, "Assumption"; checked empirically, e.g. X7).
- **No coalition size.** The tracer is never told c. The a-priori estimate `AccusationThreshold(M, n, ε, c)` = √(2 ln(n/ε)) · √((1 + 1/ℓ) c/M) is recorded next to it for the predictions; for a clean leak the two agree to within 1% (X3, X7).
- **Until 2026-10-22** the tracer accused with that estimate's first version, √(2 ln(2n/ε)) · √(c_max/M), fixed before the leak. Where the change matters, the old results are quoted for comparison (from `build/evaluation-results-pre-per-trace/`).

## Summary

- **No false accusation in any trace**: 0 in X1–X6 and X9 (including the concentrated-residual attack that used to accuse 6–12 of 50 innocent users per trace, X2) and 0 in X7's 119,760 innocent scores at ε = 10⁻², 10⁻³ and 10⁻⁶.
- **The bound's assumption holds as far as 10⁵ scores can see (X7):** innocent scores divided by D have standard deviation 1.001 (0.996–1.005 per case), and their tail follows N(0, 1) down to 10⁻⁴, well inside the sub-Gaussian bound 2·exp(−t²/2).
- **A single leaker is caught in any document with M ≥ 64 watermarked values** (X1). Real documents have thousands (the corpus's 12-page LaTeX article: 1,908; PIC.pdf: 4,532). Smaller leaks are reported as untraceable instead of risking innocent users.
- **The closed-form predictions match the measurements** (scores, thresholds, crossover points) to within a few percent.
- **Quantization (Eq 9).** The per-trace threshold narrows with the attacker's noise, so tracing survives a step δ up to **δ\* = σ_w √(12 (M/z² − (1 + 1/ℓ)))** ≈ σ_w √(12M)/z: 1.3 pt for the LaTeX article (crossover measured between 1 and 2 pt) and 3.7–3.9 pt for a full block (between 2 and 4 pt). With the old fixed threshold it was 0.42–0.78 pt. **Eq 9's σ_w √(12M) is still about 6× (= z) too optimistic** (7.6 and 22–23 pt), but the form √M is now right.
- **Coalitions near the bounds (X8):** every member is caught at c\*/4 (2,400 member scores, none missed) and half at c\*, as the Gaussian member model predicts to within about 1 point at every c; the members' score tail is Gaussian down to 3.5σ.
- **Collusion (Eq 10).** Half of an averaging coalition is caught at **c\* = M/(z²(1 + 1/ℓ))**: ≈ 97–103 at M = 4,096 (49% caught at c = 96) and ≈ 370–410 at M = 16,384 (90% at c = 256), without the tracer knowing c. Every member was caught up to c = 32 and 128, about c\*/3. In the paper's notation, C_B = √(2(1 + 1/ℓ)) ≈ 1.5 for the estimate.
- **Attacks on the real PDF behave as the model predicts** (X4). Rounding the operands to one decimal is traced in both domains; rounding to whole points escapes, at 0.65 pt RMS of visible damage.
- **Leaks not derived from a copy are reported (X9).** A fully re-set or re-typeset layout (also keeping the leading) is called "not derived" and accuses nobody; rounded copies stay "derived". Whenever some values moved far, the leak is also traced on the values still within 1 pt, which accused the leaker in every trace from 1% to 90% re-set values, where the absolute and operand domains saw nothing. Whole blocks moved with the copy's own operands still escape (TODO.md).
- **Rounding back to the grid of round originals removes the watermark completely** when a document's coordinates are integers (X5). **The opt-in dither (C9) now gets the leaker accused**: from A = 0.75 pt against operand rounding and from A = 1 pt against position rounding, with margins of 1.8–2.8× (it reached only 0.5× the fixed threshold). It is still visible, so it stays off by default. An invisible alternative (a rigid shift per text block) loses its trace to an attacker who snaps blocks back to the grid (X6).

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
| 65,536 | 0.050 | 1.000 | 0.0033–0.0050 | 0.015 | 0.025 | 5 of 5 | 0 |

- The leaker's score is 1 to three decimals, because e_sys/Δ is negligible next to the watermark.
- **Innocent spread.** Innocent scores spread as √((1 + 1/ℓ)/M) on average. The per-trace threshold follows each record's actual spread, so it varies more between records at small M (1.46–2.44 at M = 16) and is nearly constant at large M.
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
- **Deriving δ\*.** The noise also narrows the innocent spread, to σ_w √((σ_w²(1 + 1/ℓ) + v)/M) / (σ_w² + v), and that is the expected per-trace deviation D (`common.innocent_std`). Setting the leaker's score equal to z·D gives δ\* = σ_w √(12 (M/z² − (1 + 1/ℓ))) ≈ σ_w √(12M)/z, and the crossover lands there. A threshold fixed before the leak gave δ\* = σ_w √(12 (√M/z − 1)) instead, which grows only as M^(1/4).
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

## X9. Leaks not derived from a copy, in part or in whole

Tracing assumes the leak was derived from a recipient's copy. Since DECISIONS.md E4 the tracer classifies every value by its residual r = leaked − original:
- **moved far:** its operand residual (the chain difference (D r)_i of E3, or r_i at a chain start) exceeds T = 1 pt, or an earlier line of its text-line chain moved far;
- **restored** among the others: |r| ≤ 10⁻⁵ pt; **shifted:** the rest.

The verdict, a report only, is "derived" up to 5% moved far, "not derived" above 90%, "partly derived" in between. Whenever any value moved far, the leak is also scored on the residual masked to |r| ≤ T (the derived-only domain), with ε split in thirds. X9 (`experiments.derivation`, `run.py --only X9`, 213 s for the full run including about 15 s of key generation; in the default run) measures it through `trace_document`:
- **Document and users:** the corpus's `latex-article` (M = 1,908, 416 chain starts and values without a chain), 20 users, production parameters, ε = 10⁻⁶, one encryption.
- **Attacks on a leaker's decrypted PDF** (the leaker rotating among 3 users, 10 seeded repetitions each):
  - **re-set:** a random fraction p of the values set to new random positions, uniform over the range of the document's positions;
  - **re-typeset keeping the leading:** every chain start (and value without a chain) moved to a random position, every later line keeping the original's step from the line before (no watermark left);
  - **blocks moved, the copy's operands kept:** the same, but every later line keeps the *copy's* step, so the watermark stays in every operand but the chain starts;
  - **rounding** the operands to one decimal and to whole units (as in X4, one trace each); **none.**
- **Recorded per trace:** the verdict and the three fractions, the leaker's score / threshold in each domain that ran, which domains accused the leaker, the false accusations.

| attack | verdict | restored / shifted / moved far | leaker accused | by | leaker's margin: absolute / operands / derived-only (range) |
|---|---|---|---:|---|---|
| none | derived | 0% / 100% / 0% | 1 of 1 | absolute, operands | 6.89 / 5.70 / – |
| re-set p = 0.01 | partly derived | 0% / 87.4% / 12.6% | 10 of 10 | derived-only | −0.01 / −0.06 / 6.77 (6.59–6.87) |
| re-set p = 0.05 | partly derived | 0% / 59.1% / 40.9% | 10 of 10 | derived-only | −0.06 / −0.04 / 6.64 (6.58–6.71) |
| re-set p = 0.1 | partly derived | 0% / 44.8% / 55.2% | 10 of 10 | derived-only | 0.09 / 0.12 / 6.41 (5.90–6.60) |
| re-set p = 0.3 | partly derived | 0% / 22.8% / 77.2% | 10 of 10 | derived-only | 0.08 / 0.06 / 5.55 (5.24–5.85) |
| re-set p = 0.5 | partly derived | 0% / 14.0% / 86.0% | 10 of 10 | derived-only | −0.11 / −0.07 / 4.57 (3.69–4.92) |
| re-set p = 0.7 | not derived | 0% / 7.2% / 92.8% | 10 of 10 | derived-only | −0.01 / 0.10 / 3.07 (2.02–3.83) |
| re-set p = 0.9 | not derived | 0% / 2.4% / 97.6% | 10 of 10 | derived-only | −0.01 / −0.01 / 1.42 (1.15–1.83) |
| re-set p = 1.0 | not derived | 0% / 0.0% / 100% | 0 of 10 | – | −0.03 / 0.03 / 0.03 (ran in 9) |
| re-typeset keeping the leading | not derived | 0% / 0.3% / 99.7% | 0 of 10 | – | −0.05 / −0.09 / −0.20 (ran in 3) |
| blocks moved, the copy's operands kept | not derived | 0% / 0.1% / 99.9% | 0 of 10 | – | −0.01 / −0.02 / −0.03 (ran in 5) |
| operands rounded to 1 decimal | derived | 0.9% / 99.1% / 0% | 1 of 1 | absolute, operands | 3.24 / 5.41 / – |
| operands rounded to whole units | derived | 1.2% / 98.8% / 0% | 0 of 1 | – | 0.16 / 0.62 / – |

Margins are means over the repetitions; a margin above 1 accuses. Figure: `docs/evaluation/x9-derivation.png`. The design went through two earlier variants, whose X9 tables are in `docs/dev-logs/non-derived-report-2026-10-24.md` (DECISIONS.md E4, "How it was decided").

![X9](evaluation/x9-derivation.png)

- **A few re-set values hide the leaker from the absolute and operand domains.** A re-set value lands hundreds of points from its original, so ‖r‖² is made of the re-set values and the leaker's score there falls to ≈ 0 from p = 1% on (margins between −0.32 and 0.43 in all 80 re-set traces, like an innocent user's).
- **The derived-only domain restores the trace:** the leaker was accused in all 80 traces from 1% to 90% re-set values, by that domain alone, with margins from 6.8 down to 1.4. The margin falls faster than the √(kept values) of a clean leak because re-set values that land within 1 pt of their original by chance stay in the mask with residuals up to 1 pt, much larger than the watermark: at p = 0.9 a couple of them weigh about as much as the 190 kept values (190 × 0.05² ≈ 0.5). In the first run of the experiment 2 of 10 traces missed at p = 0.9 (margins down to 0.88); here the lowest was 1.15 (TODO.md, "Derived-only domain: chance values and moved blocks").
- **The verdict measures how much of the layout moved, not how many values were edited.** A re-set line moves every later line of its chain, which is placed relative to it: 1% of the values re-set at random moved 12.6% of the layout, and from p = 0.7 on the verdict is "not derived" while the leaker is still accused (the CLI then says the accusation rests on the values that were derived). Tracing does not depend on the verdict.
- **Re-typesetting is reported as not derived**, also when it keeps the leading (every chain start moves, so every chain does), and nobody is accused. The derived-only domain ran in a few of these traces on values that happened to land within 1 pt, and accused nobody.
- **Whole blocks moved with the copy's own operands escape.** The watermark is still in every operand but the chain starts, yet the chain starts' operand residuals of hundreds of points drown the operand domain as well. Masking the operand domain the same way would trace it; not done (TODO.md).
- **Rounding is not mistaken for re-typesetting.** Rounding an operand moves it by at most 0.5 pt, so nothing is moved far and both rounded copies are "derived", although at whole units the errors accumulate along the chains to more than 1 pt in absolute position on about 10% of the values (which the first variant called moved). At one decimal the leak is traced as in X4; at whole units it escapes as in X4 (operand margin 0.62).
- **No false accusation** in the 103 traces (largest innocent margin 0.56 in any domain), as the per-trace bound requires: whether the domain runs and its mask depend only on the leak (E4).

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

In the operand domain the scores are ⟨D r, D w_j⟩ / ⟨D r, D r⟩ = ⟨DᵀD r, w_j⟩ / ‖D r‖². The engine scores the residual DᵀD r and the tracer rescales by ‖DᵀD r‖²/‖D r‖². `TraceDeviation(v)` is the sub-Gaussian parameter of the engine's score of *any* vector v, so the operand threshold is `TraceThreshold(DᵀD r)` times the same factor. That accounts for the chain structure exactly. Until 2026-10-22 the fixed threshold needed an effective count M_op = tr(DᵀD)²/tr((DᵀD)²) ≈ 2M/3 instead.

## False accusations against ε

- **The bound is a bound, not a calibration**: P(any innocent accused) ≤ ε per trace, given that the sampler meets its specification (A15). X7 shows the normalized innocent scores to be N(0, 1) as far as 10⁵ scores can see, an order of magnitude inside the sub-Gaussian tail the threshold uses. So the true rate is somewhat below ε (for Gaussian scores, about ε/(z√(2π)) ≈ ε/15 at ε = 10⁻⁶).
- **No false accusation was observed** in X1–X6, X9 or in X7 at any ε, which is what both the bound and the Gaussian model predict.
- **What the first threshold got wrong** (runs of 2026-10-12): it assumed a spread of √(c/M), 6% too small; it broke for concentrated residuals (29 false accusations in 3 traces, X2) and small documents (the corpus scan); and it broke for a c_max below the true coalition size (X3). None of these applies to the per-trace bound.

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
uv run python evaluation/run.py       # X1–X6 and X9, ~20 min at production parameters
uv run python evaluation/run.py --only X7   # the calibration, ~35–50 min (keys kept in build/evaluation/X7-store)
uv run python evaluation/run.py --only X8   # coalitions near c*/4 and c*, ~15 min
uv run python evaluation/run.py --only X9   # derivation verdicts, re-sets and re-typesetting, ~3.5 min
uv run python evaluation/scale.py     # manual: 5,000 users, ~10 GB of keys, deleted afterwards
uv run python evaluation/figures.py   # regenerates docs/evaluation/*.png
# security estimate (SageMath in Docker; see evaluation/security_estimate.py)
git clone https://github.com/malb/lattice-estimator build/lattice-estimator
git -C build/lattice-estimator checkout 53da5982597709ba0fdf94ea37a84d822310fd84
docker run --rm -v "$PWD":/repo:ro sagemath/sagemath:latest \
    "sage -python /repo/evaluation/security_estimate.py" > build/evaluation/security.log
```

The results land in `build/evaluation/*.json`: one record per trace, including the predictions next to each measurement and the false accusations.
