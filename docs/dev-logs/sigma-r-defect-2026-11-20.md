# The offset covariance defect against the trapdoor width σ_R (2026-11-20)

DECISIONS.md A29 ("Why", fifth bullet, and the first alternative) says the per-slot covariance defect of offset components 0 and 1 follows R z's share of a slot's variance, which scales with σ_R². Drawing R at OpenFHE's SIGMA ≈ 4.578 instead of 3.19 would then give about (4.578/3.19)² = 2.06 times the defect. That figure was inferred from the 2026-10-28 offset probe (`apriori-multiblock-2026-10-28/`, step 2b), which ran only at 3.19. This log measures it at both widths.

**Verdict: the claim holds.** At 4.578, R z's share of a slot's variance is 2.06× larger (12.2% against 5.9%). The defect's amplitude is 2.08× larger (95% interval 2.06–2.09). The mechanism is unchanged: the regression slopes stay at 1 and the conjugate cross term stays at −1. The ratio is 0.9% above 2.06. Two causes account for it: the realized trapdoors (+0.3%) and a slightly larger excess over the linear model at 4.578 (+0.6%, within its noise). "About doubles" holds for amplitudes: the covariance deviation and the excess of the largest eigenvalue. Squared measures grow about 4.3×. These include the Frobenius defect and T's excess over the null in `analyze_probe.py`.

## Method

- **Probe:** `sigma_r_probe.cpp` (in `sigma-r-defect-2026-11-20/`) is `offset_probe.cpp` from the 2026-10-28 log with one change. It does not call `engine.Setup()`. It repeats Setup's steps with `RLWETrapdoorUtility<DCRTPoly>::TrapdoorGen(params, σ_R, base, false)`, where σ_R is a command-line argument. s and e0 are still drawn at 3.19, and they cancel out of g = s_i − s anyway. Offsets come from the engine's unchanged `UserKeyGen`. The engine and the `PKEConfig` defaults are untouched. The probe also writes the 3 × 3 per-slot sums Σ y yᴴ of components 0–2 for each batch of 20 users (`batches.bin`). `build.sh` compiles it on the host against the system-wide OpenFHE 1.5.1 with build/host's Release flags, together with the engine sources of `main` at `611da7e`. The 2026-10-28 run also drew R at `PKEConfig::sigma` = 3.19 (checked in git), so the 3.19 runs repeat it.
- **Runs:** production ring (N = 2¹⁵, 16,384 slots, ℓ = 8, base 2¹⁰), 400 users per trapdoor as in the log. Four independent trapdoors at σ_R = 3.19 and four at 4.578. The eight processes ran in parallel with `OMP_NUM_THREADS=1`, about 11 min each.
- **Analysis:**
  - The log's own `analyze_probe.py` and `regress_probe.py`, unchanged, for the comparison with the logged numbers (`logs/logged_scripts.txt`).
  - `defect.py` (`logs/defect.txt`, `data/defect.json`):
    - **share:** R z's share of a slot's variance, mean_k N c² ee_k / (N s²), as `regress_probe.py` defines it.
    - **Dsq**, the model-free defect: mean over slots of ‖C_k⁽⁰¹⁾ − I‖²_F, the squared Frobenius deviation of the normalized 2 × 2 covariance of components (0, 1). It is estimated from cross products of independent batches, Σ_{a≠b} D_a D̄_b / (n(n − 1)). This is unbiased for the true per-slot deviation, so the per-user sampling noise, which would otherwise dominate (1/U per entry), drops out. It is jackknifed over batches. √Dsq is the RMS defect amplitude.
    - **pred:** the same quantity predicted from the trapdoor alone by the logged linear model (diagonal slope 1, C01 = er − conj(er)).
    - **slopes:** `regress_probe.py`'s fits.
    - **eig:** the largest eigenvalue of the fitted (0, 1) block per slot.
  - Ratios 4.578 / 3.19 come with 95% intervals: the delta method on the log, the standard errors over the four trapdoors per width (which include both the trapdoor realization and the user sampling), and t with 6 df (2.447).
  - `side_regress.py` (`logs/side_regress.txt`) is a side check on the diagonal residual.

OpenFHE's randomness cannot be seeded, so every number below is one draw. The intervals carry the uncertainty.

## Reproduction at 3.19 (agrees with the log)

| quantity | log (1 trapdoor) | now, 4 trapdoors (range) |
|---|---|---|
| R z's share (ee mean) | ≈ 6% | 5.93–5.97% |
| T probe/null | 1.028 | 1.0275–1.0293 |
| Q probe/null | 1.0015 | 0.9989–1.0020 |
| slope C00 on ee | 0.999 ± 0.017 | 0.999–1.044 (± 0.017) |
| slope C11 on rr | 0.992 ± 0.017 | 1.004–1.022 (± 0.017) |
| control C22 on ee | 0.002 ± 0.016 | −0.015–0.008 (± 0.016) |
| C01 fit a, b | 1.000, −1.022 (± 0.016) | a 1.007–1.019, b −1.004 to −1.027 (± 0.016) |
| fitted block's largest eigenvalue: mean / 99th pct / max | 1.033 / 1.129 / 1.266 | 1.033 / 1.129–1.132 / 1.21–1.26 |

All of these agree within their errors. The slope C00 of trapdoor 4 (1.044) is 2.6 standard errors from 1. Pooled over the four trapdoors, the C00 slope is 1.017 ± 0.009, so the diagonal is perhaps 1–2% steeper than 1, at both widths (below).

## At 4.578, and the ratios

| quantity | σ_R = 3.19 (mean ± se, 4 trapdoors) | σ_R = 4.578 | ratio [95%] | claim |
|---|---|---|---|---|
| share, ee | 0.05949 ± 0.00008 | 0.1224 ± 0.0003 | 2.057 [2.045, 2.069] | 2.0595 |
| share, rr | 0.05956 ± 0.00010 | 0.1227 ± 0.0002 | 2.060 [2.047, 2.073] | 2.0595 |
| Dsq (0, 1) block | 4.264e-3 ± 0.025e-3 | 18.41e-3 ± 0.06e-3 | 4.317 [4.247, 4.388] | 4.24 |
| √Dsq (RMS amplitude) | 0.0653 | 0.1357 | **2.078 [2.061, 2.095]** | 2.06 |
| √Dsq, diagonal only | | | 2.104 [2.067, 2.142] | 2.06 |
| √Dsq, C01 only | | | 2.058 [2.037, 2.079] | 2.06 |
| √pred (from the trapdoors) | | | 2.065 [2.058, 2.073] | 2.06 |
| Dsq / pred | 1.210 ± 0.006 | 1.224 ± 0.002 | 1.012 [0.998, 1.026] | 1 |
| T − null (`analyze_probe.py`) | 0.0044 | 0.0187 | ≈ 4.2 | 4.24 |
| eigenvalue excess (mean − 1) | 0.0329 | 0.0681 | 2.07 | 2.06 |
| eigenvalue 99th pct | 1.130 | 1.271 | excess 2.08× | |
| eigenvalue max over slots | 1.233 ± 0.012 | 1.53 ± 0.03 | excess ≈ 2.3× (extremes, noisy) | |

- **Per run at 4.578:**
  - Slope of C00 on ee is 1.02–1.06, slope of C11 on rr is 1.01–1.03 (± 0.010).
  - The control slope of C22 is −0.010 to +0.001 (± 0.008).
  - The C01 fit gives a 0.993–1.004 and b −1.027 to −1.035 (± 0.008).
  - T/null is 1.115–1.120, Q/null 1.000–1.003.
  - Components 2–7 stay exact at both widths: the batch estimate for C22 and for the C02 and C12 entries is 0 within its error.
- The mechanism found on 2026-10-28 is therefore the same at 4.578. The perturbation removes R z's per-slot covariance only on average over slots, and its cross term has the conjugate sign. The defect is R z's share times a factor that does not depend on σ_R.
- **The 0.9% above 2.06.**
  - The realized trapdoors account for +0.3%: the ratio of √pred is 2.065, not 2.0595.
  - The rest is the measured excess over the linear model, Dsq/pred, which went from 1.210 to 1.224. On the amplitude that is +0.6%, but its interval [0.998, 1.026] (on the squared ratio) includes 1. It may be a small σ_R⁴ term. The side regression finds a coefficient on |er_k|² in C00 that is about 1.1–1.5 ± 0.2 at 4.578 and is not resolved at 3.19 (± 0.7). That term grows with σ_R⁴, but it is small.
- **For tracing:** with R at 4.578, the white-box worst case (a leak entirely in the worst direction of the worst slot) would have its variance up to about 1.5× the assumed one, so D up to about 1.24× too small. At 3.19 the figures are 1.23–1.27× and 1.11–1.13×. The mean excess is 6.8% instead of 3.3%.

## A side finding: the linear model leaves part of the diagonal defect unexplained

The model-free diagonal defect is 1.51–1.63 times what the fitted linear model (slope × (ee_k − mean)) predicts, at both widths. The off-diagonal defect is 1.03–1.05 times its prediction. The cross-batch estimator measures only per-slot structure that all users share, so the unexplained part is a fixed per-slot pattern of the trapdoor. It is not sampling noise, and it scales with σ_R² like the rest, since the ratio is the same at both widths. It is not explained by rr_k, |er_k|², Re er_k², or ee at the mirrored slot (S − 1 − k), the neighbouring slot (k xor 1), the half-shifted slot or the bit-reversed slot (all slopes ≤ 0.02 ± 0.01). It does not change the verdict. It does mean that the per-slot defect is about 1.1× (√1.21) larger in RMS than the 2026-10-28 regression alone suggests. That regression measured the part along ee_k, which is what its slopes report. The fitted eigenvalues above use only that part. The TODO item "OpenFHE sampler: per-slot covariance of the first two offset components" is where to follow it up.

## Files

Kept in `docs/dev-logs/sigma-r-defect-2026-11-20/` (saved from the git-ignored `build/sigma-r-probe/` on 2026-12-07):

- `sigma_r_probe.cpp`, `build.sh`: the probe and its host build (`build.sh` writes the binary to `build/sigma-r-probe/`). Run: `sigma_r_probe <users> <out> <sigma_R> [batch=20]`, as `sigma_r_probe 400 build/sigma-r-probe/data/sR3.19_t1 3.19`; about 11 min per run at production.
- `defect.py`, `side_regress.py`: the analysis (`python3 defect.py <folder of runs>`, which writes `defect.json` there). The 2026-10-28 scripts it was compared with (`offset_probe.cpp`, `analyze_probe.py`, `regress_probe.py`) are unchanged in `apriori-multiblock-2026-10-28/`.
- `defect.json`: every number above.
- `logs/`: the eight run logs, `logged_scripts.txt` (the 2026-10-28 scripts on every run), `defect.txt`, `side_regress.txt`.

The raw data (per run `slot_cov.bin`, `trapdoor_slots.bin`, `batches.bin`, `meta.txt`, `meta_probe.txt`; 78 MB each, 621 MB in all) is not kept; rerunning the probe regenerates it, with new draws since OpenFHE cannot be seeded.
