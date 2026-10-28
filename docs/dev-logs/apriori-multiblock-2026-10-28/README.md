# A-priori estimate on multi-block leaks: derivation, simulation, measurement (2026-10-28)

Branch `feature/apriori-multiblock` (worktree `build/wt-apriori`). This is step 1 of the plan for TODO.md, "A-priori estimate on multi-block leaks", option (a). It covers the derivation of the cross-block factor and a check of it by a seeded simulation, with no product code changed. The steps that follow are the production measurement (X13), the fix in `AccusationThreshold` and `evaluation/common.py`, the report, and the per-document estimate as a TODO. The finding comes from the critic review (`critic-review-2026-10-23/ENGINE.md`, C-E3 and note 1). The probes there are reproduced below.

`simulate.py` (seeded, deterministic, about 2.5 min) produces every number marked "sim".

## Model

Notation:
- S = N/2 slots per block. A document of M values fills B = M/S blocks. Slot k is covered by B_k blocks: ⌊M/S⌋ or one more, so Σ_k B_k = M.
- ℓ = 8, the width. e = σ(e1_{b,c})_k and y = σ(g_c)_k are the slot values of e1 (per block b, component c) and of an offset. For Gaussian coefficients they are independent circular complex Gaussians, because the slots are a scaled unitary transform of the coefficients. Their variances are σ_e² and σ_y².
- The watermark is w_{b,k} = −Re(Σ_c e_{b,c,k} y_{c,k})/Δ, so σ_w² = ℓσ_e²σ_y²/(2Δ²). **Every block uses the same y.**

Given the record and the leak, an innocent score's numerator is −(1/Δ) Re Σ_{c,k} y'_{c,k} A_{c,k}, with A_{c,k} = Σ_b e_{b,c,k} w_{b,k} (this is `TraceDeviation`'s closed form). So D² = σ_y²/(2Δ²) · Σ|A_{c,k}|² / ‖w‖⁴.

## The cross-block factor

E|A_{c,k}|² = Σ_{b,b'} E[e_{b,c,k} ē_{b',c,k} w_{b,k} w_{b',k}]:
- **Same block (b = b').** Isserlis for circular Gaussians, with X = Σ_c e_c y_c, gives E[|e_c|²(Re X)²] = σ_e⁴(Y + |y_c|²)/(2Δ²), where Y = Σ_c|y_c|². Summed over c and averaged over y, this is σ_e⁴σ_y² ℓ(ℓ + 1)/(2Δ²).
- **Different blocks (b ≠ b').** The e's are independent across blocks. E[e_{b,c} w_b] = −σ_e² ȳ_c/(2Δ²) does **not** vanish, because w_b contains e_{b,c}. Each ordered pair therefore contributes σ_e⁴|y_c|²/(4Δ²), and Σ_c E gives σ_e⁴σ_y² ℓ/(4Δ²).
- **Ratio** of a pair to a diagonal term: (ℓ/4)/(ℓ(ℓ + 1)/2) = **1/(2(ℓ + 1))**, which is 1/18 at ℓ = 8. The reviewer's 1/18 is this.

Slot k contributes B_k diagonal terms and B_k(B_k − 1) ordered pairs. ‖w‖² has no cross terms. So

  **D² = (1 + 1/ℓ) f / M (in units of the clean single-leaker case), with f = 1 + Σ_k B_k(B_k − 1) / (2(ℓ + 1) M).**

Over full blocks this is f = 1 + (B − 1)/(2(ℓ + 1)). The single-block model gives D² ∝ (ℓ + 1)/(ℓM) = (1 + 1/ℓ)/M, so f = 1 for B = 1, as it should. This is the factor already used in test_tracing (`crossFactor`) and in Python's `test_trace_scores`.

### Coalitions and noise

- **An exact average of c copies.** Ȳ = mean of the members' y is again circular Gaussian, with variance σ_y²/c. Every term above scales the same way, so the innocent spread is √((1 + 1/ℓ) c f / M), with the **same f**.
- **Added noise of variance v.** Independent noise adds σ_e² v per (b, c, k) on the diagonal. It adds nothing across blocks, because the noise is independent of e and y. So f multiplies only the watermark part:
  D = σ_w √((σ_w²(1 + 1/ℓ) f / c + v)/M) / (σ_w²/c + v).
  This is `evaluation/common.py`'s `innocent_std` with f inserted.

### Members' spread (A14)

A member's score, to first order, is S_m ≈ 1 + n_m − n̄ + X_m − (2/c) Σ_{pairs} x. Here:
- x = ⟨w^m, w^m'⟩/(Mσ_w²) is the inner product of two members' watermarks. Its variance is (1 + 1/ℓ) f / M: the same pairwise ratio 1/(2(ℓ + 1)) appears, by the same computation over the two users' independent y's.
- n_m = ‖w^m‖²/(Mσ_w²) − 1 is the fluctuation of a member's own norm. Its variance is ((2 + 3/ℓ) + 2(1 + 1/ℓ)(f − 1))/M: the slot kurtosis 3(1 + 1/ℓ), plus covariance σ_w⁴/ℓ between blocks at the same slot, which share y.

Collecting the terms:

  Var S_m ≈ (1 + 1/ℓ)/M · [(c − 3 + 2/c) f + (1 − 1/c)(k_n + 2(f − 1))], with k_n = (2 + 3/ℓ)/(1 + 1/ℓ) = 2.11.

- At f = 1 this is (1 + 1/ℓ)(c − 0.9 − 0.1/c)/M. That is why A14's (c − 1) works.
- For c ≫ 1 the member spread grows by about √f, like the innocent spread.

## Consequences for the planning numbers

- **τ (the a-priori estimate) is low by √f.** The corrected estimate is z √((1 + 1/ℓ) c_max f / M).
- **c\* and c\*/4 shrink by 1/f, not 1/√f.** c\* = M/(z²(1 + 1/ℓ) f).
  - TODO.md's "c\* about 2.7% too large at 2 blocks and 9.6% at 5" took the threshold's deficit for c\*'s. The correct figures are 5.3% and 18.2% fewer members.
- **δ\* (quantization) is essentially unchanged, not 1/√f.** δ\* = σ_w √(12(M/z² − (1 + 1/ℓ) f)), and f multiplies only the watermark's term (1 + 1/ℓ), next to M/z² ≈ 500–30,000. The change is below 0.01% in every case below. The plan's "δ\* by about 1/√f" was wrong.
- **Collusion resistance saturates with document length.** For full blocks, f ≈ (B − 1)/18 for large B, so c\* = BS/(z²(1 + 1/ℓ)(1 + (B − 1)/18)) tends to 2(ℓ + 1) S/(z²(1 + 1/ℓ)). That is ≈ 8,800 at n = 3 and ≈ 6,300 at n = 1,000 (ε = 10⁻⁶, S = 16,384), however long the document.
  - The cause: all blocks share one offset, so the effective number of independent watermark dimensions is bounded by 2(ℓ + 1)·S rather than growing with M.
  - This is real, not only a bias of the estimate. The per-trace `TraceDeviation` has the same cross terms, so the tracer itself loses the gain, not just the prediction.
  - Option (c) of the TODO (a per-block offset, i.e. a new key per block) is the only way past it. It is worth recording, but it is a scheme change.

## Simulation (`simulate.py`)

### 1. The reviewer's probes (N = 2048, S = 1,024; 150 records each)

| M | B | f | estimate/τ sim | (1/f)^½ | reviewer measured | innocent S/D std sim |
|---|---|---|---|---|---|---|
| 1,024 | 1 | 1.0000 | 1.0030 | 1.0000 | 0.9997 | 0.981 |
| 2,048 | 2 | 1.0556 | 0.9741 | 0.9733 | 0.9757 | 0.999 |
| 2,348 | 2.29 | 1.0769 | 0.9638 | 0.9637 | 0.9639 | 0.996 |
| 5,120 | 5 | 1.2222 | 0.9042 | 0.9045 | 0.904 | 0.965 |

The S/D std (1 by construction) checks that the simulated D is the innocent spread. With 1,500 scores per row, its own sampling std is about 0.02, more where the records are few.

### 2. Production slot count (S = 16,384; 12 records per row)

D/pred is the mean simulated D over the prediction with f. The last column is what the single-block model gives instead.

| B | M | f | clean, c = 1 | coalition, c = 8 | noise v = 4σ_w² | single-block model, clean |
|---|---|---|---|---|---|---|
| 1 | 16,384 | 1.0000 | 0.9995 | 1.0007 | 0.9990 | 1.0005 |
| 1.5 | 24,576 | 1.0370 | 0.9989 | 1.0000 | 0.9978 | 0.9830 |
| 2 | 32,768 | 1.0556 | 0.9997 | 1.0004 | 0.9998 | 0.9737 |
| 3 | 49,152 | 1.1111 | 1.0006 | 0.9994 | 0.9994 | 0.9481 |
| 5 | 81,920 | 1.2222 | 1.0004 | 0.9998 | 1.0000 | 0.9042 |

- The prediction with f is within 0.1% everywhere, including coalitions and noise.
- With noise v = 4σ_w², the single-block model's error drops to 2.4% at B = 5 (not shown in the table: 0.9765), as the formula says, since f multiplies only the watermark part.
- Member std over its prediction at c = 8 is 1.09, 1.04, 0.93, 1.02 and 0.94. These come from 96 correlated scores per row, so they are only a loose check. Section 3 is the real one.

### 3. Members' spread (N = 2048; 150 records)

| M | c | sim | predicted (above) | A14 √((1 + 1/ℓ)(c − 1)/M) |
|---|---|---|---|---|
| 1,024 | 2 | 0.0343 | 0.0341 | 0.0331 |
| 1,024 | 4 | 0.0627 | 0.0582 | 0.0574 |
| 1,024 | 16 | 0.1305 | 0.1288 | 0.1284 |
| 1,024 | 32 | 0.1834 | 0.1849 | 0.1845 |
| 3,072 (B = 3) | 2 | 0.0187 | 0.0207 | 0.0191 |
| 3,072 | 4 | 0.0346 | 0.0354 | 0.0331 |
| 3,072 | 16 | 0.0786 | 0.0784 | 0.0741 |
| 3,072 | 32 | 0.1134 | 0.1125 | 0.1065 |

- At B = 3 and c ≥ 16, A14 is low by about 6% (√f = 1.054), and the prediction with f matches within 1%.
- The small-c rows scatter by a few percent. Members' scores within a record are correlated (they sum to c), so these rows have fewer effective samples than they appear to. The first-order formula is also only approximate there.
- For step 3, the simplest corrected member model is √((1 + 1/ℓ)(c − 1) f / M). It differs from the full expression by under 2% for c ≥ 4.

## Prediction table at production (S = 16,384, ε = 10⁻⁶)

z² = 2 ln(n/ε). "c\*" is the uncorrected value → the corrected one.

| B | M | f | τ / estimate | c\* (n = 3) | c\*/4 (n = 3) | c\* (n = 1,000) | δ\* (n = 3), pt |
|---|---|---|---|---|---|---|---|
| 1 | 16,384 | 1.0000 | 1.000 | 488 → 488 | 122 | 351 → 351 | 4.055 → 4.055 |
| 1.5 | 24,576 | 1.0370 | 1.018 | 732 → 706 (−3.6%) | 177 | 527 → 508 | 4.968 → 4.968 |
| 2 | 32,768 | 1.0556 | 1.027 | 976 → 925 (−5.3%) | 231 | 703 → 666 | 5.738 → 5.738 |
| 3 | 49,152 | 1.1111 | 1.054 | 1,465 → 1,318 (−10.0%) | 330 | 1,054 → 949 | 7.029 → 7.028 |
| 5 | 81,920 | 1.2222 | 1.106 | 2,441 → 1,997 (−18.2%) | 499 | 1,757 → 1,437 | 9.075 → 9.075 |
| 10 | 163,840 | 1.5000 | 1.225 | 4,882 → 3,255 (−33%) | 814 | 3,514 → 2,343 | 12.835 → 12.835 |
| 20 | 327,680 | 2.0556 | 1.434 | 9,765 → 4,751 (−51%) | 1,188 | 7,028 → 3,419 | 18.153 → 18.152 |
| limit | ∞ | | | → 8,788 | → 2,197 | → 6,325 | |

## Open points for the next steps

- **Step 2 (X13, production engine):** measure D/pred, innocent S/D and members' spread at B = 2, 3, 5. Measure with the real MP12 offsets, whose components may be correlated with each other: the derivation needs only E|y_c|² for f, but the members' norm term depends on more than that.
- **Step 3:** `AccusationThreshold(M, …)` can compute B_k from M and S, so the API does not change. common.py gets f in `innocent_std`, `c_star`, `c_every`, `delta_per_trace`, `member_std`. The saturation of c\* belongs in DECISIONS (A14/A15), THREAT_MODEL (collusion bound) and PAPER_CORRECTIONS (Eq 27 assumes independent blocks).
- **For the user:** the saturation makes option (c), per-block offsets, more relevant than the TODO assumed. Documents above about 5 blocks (82k values) lose a fifth of their collusion resistance, and above 20 blocks half of it.

## Step 2: X13 at production

`evaluation/multiblock.py` (`run.py --only X13`; DECISIONS.md G8), run overnight on 2026-10-28 (3,564 s): B = 1, 1.5, 2, 3, 5 blocks, 100 records each, 128 users, four leaks per record (clean, Gaussian noise 4σ_w², rounding to 1 pt, a 16-user average). Results in EVALUATION.md, X13; the raw output is `X13.json` next to this file. In short: the per-trace deviation matches the prediction with f to within 0.1% in every case (without f: 2.8% off at 2 blocks, 10.6% at 5), the estimate over τ went from f^(−1/2) to 1.000 ± 0.001, innocent S/D has std 0.990–1.017, and the members' spread follows √f as derived in "Members' spread" above (measured/predicted 0.986–1.014).

- The run used the engine built before the correction (loaded at its start); its `estimate_over_tau` was the single-block estimate, f^(−1/2) as predicted. `X13.json` was converted to the current format (the corrected estimate is exactly the old one times √f); a `--quick` run with the corrected engine gives 1.0013 at 1.5 blocks.
- The noisy cases sit 0.2% above the prediction at every B, B = 1 included: the realized noise variance against its nominal value, not a cross-block effect.

## Step 2b: offset probe (are the components of an offset uncorrelated, slot by slot?)

Run overnight on 2026-10-28 (the user asked for a direct check; decision: measure and document only).

- `offset_probe.cpp` (built against the engine as described in its header; run as `build/offset_probe 400 build/offset-probe2`, about 13 min): at production, for 400 users, the per-slot l × l covariance of y_c = σ(g_c)_k, and the trapdoor's per-slot energies.
- `analyze_probe.py`: against the null (independent circular Gaussians, same U, seeded).
- `regress_probe.py`: regresses the deviation on R's energies.
- `effect_probe.py`: the effect on an innocent score's variance for leaks on random slots, and the white-box worst case.
- `gadget_probe.cpp`: the gadget sampler's digit covariance Σ_z (two samples per syndrome).

**Results (400 users):**
- Pooled over slots, exact: per-component variance / (N s²) within 0.1%, pooled cross-component correlations below 10⁻³ (null max ≈ 1.3·10⁻³), pseudo-covariance as the null (Q/null = 1.0015). Every earlier check (per-component std, S/D, X7) sees only pooled quantities.
- Slot by slot, components 0 and 1 are not spherical. The per-slot excess T is 1.028× the null's, all of it in the (0, 1) block; components 2–7 are exact (control slope 0.002 ± 0.016).
- The deviation follows the trapdoor exactly. In units of R z's share of a slot's variance (≈ 6% on average):
  - Var y0 − 1 = 0.999 (± 0.017) × (ee_k − mean ee), Var y1 − 1 = 0.992 (± 0.017) × (rr_k − mean rr);
  - E[y0 conj(y1)] = 1.000 × er_k − 1.022 × conj(er_k) (± 0.016), with ee_k = Σ_j |σ(e_j)_k|², rr_k likewise, er_k = Σ_j σ(e_j)_k conj σ(r_j)_k.

  So OpenFHE's perturbation (ZSampleSigmaP → ZSampleSigma2x2) removes R z's covariance only on average over slots on the diagonal, and with the conjugate on the off-diagonal. The output is not the spherical D_{Λ⊥, s} MP12 specifies.
- The gadget sampler is not the cause: Σ_z / c² = I within 0.5% (`gadget_probe`, 327,680 samples). OpenFHE's `GaussSampGqArbBase` has `l[0] = sqrt(base * (1 + 1 / k) + 1)` with `size_t k` (integer division; dgsampling-impl.h:78 and :154), which is a bug against GM18's Algorithm 3 but did not show in Σ_z.
- `ZSampleF` alone (`zsamplef_probe.cpp`, N = 2048, f = s²(1 + 0.2 Re x), 1,000 samples): each slot's variance follows f's slot value with slope 0.51 ± 0.01, not 1. So the ring sampler honours about half of a non-constant covariance, a second lead next to the conjugated cross term `vb += r · eᵀ` in `ZSampleSigmaP` (the covariance of components (0, 1) needs e_k conj(r_k)). How the two combine into the measured slope 1 on the offsets' diagonal is not worked out; the convention ZSampleF expects for f should be checked against the paper it implements before reporting upstream.
- Effect on tracing (`effect_probe.py`; e1 independent of R, leak weights Gaussian):

  | slots the leak uses | variance ratio, mean | max over 2,000 leaks |
  |---|---|---|
  | 1 | 1.0039 | 1.052 |
  | 4 | 0.9995 | 1.041 |
  | 16 | 1.0021 | 1.019 |
  | 256 | 0.9999 | 1.0034 |
  | 4,096 | 1.0000 | 1.0008 |
  | 16,384 | 1.0000 | 1.0002 (200 leaks) |

  The per-slot block's largest eigenvalue: mean 1.033, 99th percentile 1.129, max 1.266. A leak entirely in the worst direction of the worst slot would see D 1.125× too small; nobody without R and e1 can aim there, and a one-slot leak is untraceable (threshold ≫ 1).
- Implications: A15's bound holds for realistic leaks to a fraction of a percent, but it is not a strict worst-case bound with this sampler; and the offsets leak some information about R's per-slot energies to a coalition (their differences' covariance). Options and recommendation: TODO.md, "OpenFHE sampler: per-slot covariance of the first two offset components".
