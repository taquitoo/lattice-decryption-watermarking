# Evaluation

Measurements of tracing against the paper's §6 bounds, at production parameters (N = 2^15, q ≈ 2^58, b = 2^10, σ_w = 0.05 pt). The experiments are in [`evaluation/`](../evaluation/README.md) (DECISIONS.md G1, G2). This report is from the run of 2026-10-12, which took 666 s on the development machine. Lattice randomness is not seeded, so a re-run gives slightly different numbers.

Throughout, the score is the normalized correlation S_j = ⟨w_leak, w_exp,j⟩ / ⟨w_leak, w_leak⟩ (DECISIONS.md A14). A user is accused when S_j exceeds `AccusationThreshold(M, n, ε, c_max)` = z · √(c_max/M), with z² = 2 ln(2n/ε) and ε = 10⁻⁶ (A15).

- **What the threshold assumes.** Innocent scores are N(0, c/M) for an averaging coalition of up to c_max users, with no other noise. It is computed before looking at the leak, and does not adapt to it.
- **What it guarantees.** Under that model, the probability of accusing any innocent user is at most ε. It guarantees nothing for coalitions larger than c_max, and it is not a proof: the measured spread is √((1 + 1/ℓ) c/M) ≈ √(1.125 c/M) (TODO.md, "Rigorous accusation threshold").
- **c_max per experiment.** X1 and X2 use c_max = 1. X3 uses the true coalition size, and also records what a c_max = 1 threshold does. X4 uses the number of copies combined.

## Summary

- **No false accusation in any of the 428 traces** (21,180 innocent scores), including coalitions of up to 256 users and every attack. Given the measured spread, the whole run was expected to produce about 2·10⁻⁵ false accusations, so this cannot tell a rate of ε apart from one 10× larger. See "False accusations against ε" below.
- **A single leaker is caught in any document with M ≥ 64 watermarked values.** Real documents have thousands (PIC.pdf: 4,532).
- **The closed-form predictions match the measurements** (scores, crossover points) to within a few percent.
- **Quantization (Eq 9).** The threshold does not adapt to noise, so tracing survives a step δ only up to **δ\* = σ_w √(12 (√M/z − 1))**. That is 0.55 pt for PIC.pdf and 0.78 pt for a full block (measured: caught at 0.5 and 0.7 pt, missed at 0.6 and 0.8 pt). **Eq 9's σ_w √(12M) is 20–30× too optimistic** (11.7 pt and 22.2 pt). δ\* grows only as M^(1/4), and a quantization of about 1 pt is enough to escape this tracer.
- **Collusion (Eq 10).** With c_max = c, half of an averaging coalition is caught at **c\* = M/z²**: ≈ 100 at M = 4,096 (58% caught at c = 96) and ≈ 410 at M = 16,384 (94% caught at c = 256). In the paper's notation, A15 has C_B = √2, and c\* is Eq 27 without its factor 4.
  - **Underestimating c_max accuses innocent users.** With c_max = 1 against a coalition of c ≥ 8, 2–33% of innocent users were accused, as predicted.
- **Attacks on the real PDF behave as the model predicts** (X4). Rounding the operands accumulates along text-line chains. Rounding to one decimal is still traced; rounding to whole points escapes this tracer, at 1.3 pt RMS of visible damage.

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
| PIC.pdf | 4,532 | 0.090 | 11.7 pt | 0.55 pt | 0.5 pt | 0.6 pt |
| synthetic, 1 block | 16,384 | 0.047 | 22.2 pt | 0.78 pt | 0.7 pt | 0.8 pt |

- **The three attacks are indistinguishable.** Rounding acts exactly as independent noise of variance δ²/12, also on the aligned grid, because neither dataset's values are multiples of δ.
- **The leaker's score follows σ_w² / (σ_w² + δ²/12)** (column `predicted_guilty` in the results) to within a few percent.
- **Deriving δ\*.** The threshold is fixed at τ = z/√M. Setting the leaker's score equal to it gives δ\* = σ_w √(12 (1/τ − 1)) = σ_w √(12 (√M/z − 1)), and the crossover lands exactly there.
- **The noise also narrows the innocent spread**, to σ_w √((1.125 σ_w² + v)/M) / (σ_w² + v). At δ = 1 pt it is 5.8× below the threshold's assumption, so the threshold becomes very conservative exactly when the leaker's score drops. A threshold computed from the leak itself would follow the narrower spread and survive much larger δ: about σ_w √(12M)/z, see "Rigorous accusation threshold" in TODO.md. This is the main cost of the a-priori threshold.
- **Eq 9 is wrong in form, not only in constant.** It equates the noise's standard deviation with the signal, which gives δ\* ∝ √M. Against a fixed threshold, δ\* ∝ M^(1/4).
  - For the paper's example (M = 10⁵, n = 10⁴, ε = 10⁻⁶), the corrected δ\* is **1.16 pt, not 54 pt**.
  - A quantization step of 1–2 pt moves lines and words by up to 0.5–1 pt: noticeable on close inspection, but far from "physically illegible".
- **Whole points.** At δ = 1 pt the leaker's score drops to 0.03, below both thresholds (0.090 and 0.047).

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

- **Where the coalition escapes.** Every member's expected score is 1 (A14), and the threshold grows as √c, so the members' mean score meets it at c\* = M/z² = M/(2 ln(2n/ε)), where about half the members are caught. c\* depends on n = 50 + c, which is why it drifts with c. Measured and predicted c\* agree.
- **Innocent users were never accused with the right c_max**, also with 256 colluders. The largest innocent score stays below the threshold by a factor of 1.6 or more.
- **Underestimating c_max breaks the false-accusation bound.** With c_max = 1, the threshold z/√M stays fixed while innocent scores spread as √(1.125 c/M), and from c = 8 on 2–33% of innocent users are accused. The prediction (dashed lines; 50 · P(N(0, 1.125 c/M) > τ) per trace) matches the measurement. c_max is a promise the tracer has to make in advance; the threshold cannot detect that it was broken.
- **Comparison with Eq 10 (= Eq 27).** Eq 10 has the same form, c_max < M / (4 C_B² ln(2n/ε)).
  - In the paper's normalization (S̄_j = S_j σ_w²/c), A15's threshold is τ̄ = σ_w² √(2 ln(2n/ε) / (M c)), so **C_B = √2**. It is √(2 · 1.125) ≈ 1.5 with the measured innocent spread.
  - The factor 4 of Eq 27 asks for every member, not half of them.
  - For the paper's example (M = 10⁵, n = 10⁴, ε = 10⁻⁶): **c\* ≈ 2,100** (half the coalition caught). Eq 27 with C_B = √2 gives **c_max ≈ 530**, and ≈ 470 with C_B = 1.5. The paper's "on the order of 10³" sits between the two.
- **ℓ enters, weakly,** through the innocent spread's 1 + 1/ℓ (the spread of the per-slot energy of e1). This contradicts §6.3's statement that "ℓ does not factor into this spatial collusion bound". The a-priori threshold ignores it.

## X4. Attacks on the real PDF (PIC.pdf)

The whole pipeline runs at production parameters with 20 users. The leaker's decrypted PDF is attacked as a file, then traced with `trace_document`, with c_max = the number of copies combined.

| attack | accused | leaker's score(s) | threshold | false accusations | layout shift, RMS / max |
|---|---|---|---:|---:|---:|
| none | the leaker | 1.000 | 0.088 | 0 | 0.050 / 0.20 pt |
| operands rounded to 3 decimals | the leaker | 0.999 | 0.088 | 0 | 0.050 / 0.20 pt |
| operands rounded to 2 decimals | the leaker | 0.931 | 0.088 | 0 | 0.052 / 0.20 pt |
| operands rounded to 1 decimal | the leaker | 0.140 | 0.088 | 0 | 0.13 / 0.57 pt |
| operands rounded to 0 decimals | nobody | 0.002 | 0.088 | 0 | 1.3 / 5.6 pt |
| 2 copies averaged (c_max = 2) | both | 0.997, 1.003 | 0.124 | 0 | 0.035 / 0.17 pt |
| 3 copies averaged (c_max = 3) | all 3 | 1.023, 0.985, 0.992 | 0.152 | 0 | 0.029 / 0.12 pt |

- **Averaging** works through real PDFs exactly as at the value level. It even makes the layout *more* accurate (σ_w/√c), and still names every member.
- **Rounding the operands** is harsher than rounding absolute positions (X2), for both sides: a `Td` operand is a relative move, so rounding it to 0.1 pt leaves a per-line error that accumulates down each text block (C8).
  - At one decimal, the RMS shift is 0.13 pt. Rounding absolute positions to 0.1 pt would give √(σ_w² + 0.1²/12) ≈ 0.058 pt.
  - The leaker's score drops to 0.14, still 1.6× the threshold.
  - Rounding to whole points erases the watermark as far as this tracer can see, but only by moving text by 1.3 pt RMS and up to 5.6 pt: visibly broken typesetting.
- **Grids.** PIC.pdf (LaTeX) stores almost no integer coordinates (0.04%), so the aligned-grid attack does not apply to it. Documents from generators that write integer coordinates are the open case.

## False accusations against ε

The threshold assumes an innocent spread of √(c/M); √(1.125 c/M) is measured (X1, X3). Its effective z is therefore z/√1.125, 6% lower than claimed:

| per trace, n = 51, ε = 10⁻⁶ | P(any innocent accused) |
|---|---:|
| as the threshold assumes (Gaussian, √(c/M)) | 3.2·10⁻⁸ |
| with the measured spread (Gaussian, √(1.125 c/M)) | 2.6·10⁻⁷ |
| Chernoff tail with the measured spread (what a proof along A15's lines could claim) | 7.8·10⁻⁶ |

- **If the scores are Gaussian**, the bound still holds with the measured spread (2.6·10⁻⁷ < ε), thanks to the slack between the Chernoff tail and the true Gaussian tail.
- **As a proof it does not**: the Chernoff form with the measured spread exceeds ε by about 8×. In general the overshoot is up to (2n/ε)^0.11.
- **The run cannot tell these apart.** With the measured spread, its 21,180 innocent scores were expected to produce about 2·10⁻⁵ false accusations in total, and 0 were observed. A calibration at ε = 10⁻² and 10⁻³ over many more scores would show whether the threshold holds.
- **c_max matters much more than the 6%.** A wrong c_max turns the bound into tens of percent of innocent users accused (X3).

## Reproducing

```bash
uv run python evaluation/run.py       # ~11 min at production parameters
uv run python evaluation/figures.py   # regenerates docs/evaluation/*.png
```

The results land in `build/evaluation/*.json`: one record per trace, including the predictions next to each measurement and the false accusations.
