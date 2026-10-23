# Critic review (engine tests): fixes

The fixes for the findings in `ENGINE.md` (same directory), C-E1 to C-E13. All of them are in `engine/tests/*` and `engine/python/tests/test_bindings.py`. No engine code was changed. C-E6 was first deferred, then taken on once the user approved testing NaN and ±inf.

Mutation and probe runs were done on scratch copies (a copy of `engine/` in a separate build directory, and a launcher that puts a mutated `_native` first on `sys.path`, as F10's coverage launcher does). The worktree's engine sources were never changed.

## New helpers (`engine/tests/test_util.hpp`)

- `UpperGammaQ(a, x)`: the regularized upper incomplete gamma (series and Lentz continued fraction).
- `IncompleteBeta(a, b, x)`: the regularized incomplete beta (Lentz continued fraction).
- `InvertCdf`: inverts a CDF by bisection.
- `Window {lo, hi, Contains}`.
- `ChiSquareStdWindow(nu, pSide = 5e-8)`: the window for sqrt(χ²_ν/ν) with exact quantiles on each side.
- `FStdWindow(nu1, nu2, pSide = 5e-8)`: the same for sqrt(F(ν1, ν2)).
- `CurrentRssKb()`: reads `/proc/self/statm`.

**Checked against scipy** (`stats.chi2.ppf/isf`, `stats.f.ppf/isf`, `gamma.sf`, `beta.cdf`). All agree to every printed digit (6 or more):

| Distribution | Window |
|---|---|
| χ²₁₅₀ | 0.707890 to 1.319499 |
| χ²₂₈₄ | 0.784355 to 1.230035 |
| χ²₃₀₀ | 0.789959 to 1.223659 |
| χ²₆₈₀ | 0.858733 to 1.147256 |
| χ²₁₆₃₈₄ | 0.970699 to 1.029549 |
| F(6898, 862) | 0.877051 to 1.151984 |
| F(862, 862) | 0.833646 to 1.199550 |

## Per finding

### C-E1: test_tracing's concentrated residual (bug). **Agree, fixed.**
- **Change:** record r now keeps slots 4r..4r+3 of its leak (30 records × 4 = slots 0..119), instead of slots 0..3 every time.
- **Derivation:** slot k of a decoded watermark depends on g only through g(ζ^(5^k)). For different k these evaluations are orthogonal projections of the coefficient vector (rows of the full DFT over the N primitive 2N-th roots). So the 30 records' h vectors are exactly orthogonal, and the 150 innocent z's are independent N(0, 1): Σz² ~ χ²₁₅₀. Window `ChiSquareStdWindow(150)` = 0.708 to 1.319, 5e-8 per side. The comment says why the old design failed (reused projections, ~4e-5 per run).
- **Verification:** 300 independent runs of `test_tracing` (OMP_NUM_THREADS=1). zStdC: mean 0.9994, sd 0.0598 ± 0.0024, against 0.0577 predicted by χ²₁₅₀. Before the fix, the critic measured 0.0708.

### C-E2: test_config's calibration windows (bug, F9). **Agree, fixed.**
- **Change:**
  - "calibrated Delta gives sigma_w = 0.05 pt": `FStdWindow(8·ν_cal, ν_cal)` = 0.877 to 1.152.
  - "CalibrateScale ignores config.scale": `FStdWindow(ν_cal, ν_cal)` = 0.834 to 1.200, with ν_cal = 2·1024/(κ − 1) and κ = 3(1 + 1/ℓ).
  - Both now print their window.
- **Derivation, in the comment:**
  - A mean of n independent squared slots of kurtosis κ is moment-matched to χ²_ν/ν with ν = 2n/(κ − 1).
  - (calSigma/0.05)² is then F(ν_test, ν_cal), and the ratio of two calibrations squared is F(ν_cal, ν_cal).
  - The critic's saddlepoint with the exact slot distribution gives 5.7e-7 where the F approximation gives 7.2e-7 (old window, upper tail). So the F approximation errs on the safe side.
  - The Eq 13 check (no ratio of two estimates, 5e-8 per the critic) is unchanged.
- **Verification:** the config test passes. Values seen: 1.0098 and 0.972, well inside the windows.

### C-E3: cross-block terms (comment). **Agree, fixed in the tests.** The doc/code part is for the caller (below).
- **Change, in test_tracing:**
  - A `crossFactor(length)` lambda: f = 1 + Σ_k B_k(B_k − 1)/(2(ℓ + 1)M), where B_k is the number of values at slot k.
  - The a-priori check is now |estimate·√f/τ − 1| < 5.33·√(3.3/M). That is 20% at M = 2,348, down from an underived 25%.
  - The noise check's prediction multiplies the leak's term by f: σ√((σ²(1 + 1/ℓ)f + v)/M)/(σ² + v). The noise has no cross-block terms because it is independent of g.
  - The per-trace comment derives the mean cosine 1/(2(ℓ + 1)) = 1/18: slot k of h is Re(y_k)·conj(e1_k), and E[Re(y)·conj(e1)] = σ²g/2.
- **Change, in Python `test_trace_scores`:** the same f (1.108 for 3,000 values in 3 blocks), with rel = 5.33·√(3.3/M).
- **Verification:** 300 runs, at f = 1.0769 (M = 2,348):

  | Quantity | Measured | Predicted | Old prediction |
  |---|---|---|---|
  | estimate/τ | 0.9645 ± 0.0147 (sd) | 0.9637 | 1 |
  | D_noisy/predicted | 0.9997 ± 0.0187 | 1 | the critic's 1.0085 |

  The 20% tolerance is 13.6 sd of the measured spread.

### C-E4: allocator checks (weak). **Agree, fixed.**
- **Change:**
  - "copied keys keep their allocator" now computes `copied.s_i - msk.s` and `assigned.s_i - msk.s`, with the key on the left, and compares them with `users[0].s_i - msk.s`. It still compares decryptions too.
  - A negative control: a default-constructed matrix assigned from the key gives a key whose `s_i - s` throws `std::bad_function_call`.
  - The orphan check adds `orphanKey->s_i - orphanKey->s_i`, which is the key's own allocator after its engine is gone.
  - The comment explains that the engine never calls a key's allocator: `Mult` uses the left operand's, and `ExpectedWatermark` builds g element by element.
- **Mutation:** `copied` and `orphanKey` built from an allocator-less (default-constructed, then assigned) matrix.
  - The new checks fail: 2 FAIL.
  - The old checks, under the same mutation, still pass. This confirms the blind spot.
  - The mutation was reverted.

### C-E5: parameter checks per method (weak). **Agree, fixed.**
- **Change, in `test_bindings.py`:**
  - Module fixtures `foreign` (objects of `Engine(**SMALL_CONFIG, base=2048)`) and `own_objects`.
  - The table `OBJECT_ARGUMENTS` lists all 16 (method, argument) pairs: user_keygen ×2, encrypt, decrypt_key ×2, encrypt_signal, decrypt_signal ×2, expected_watermark ×3, trace_scores ×3, trace_deviation and trace_threshold.
  - Two parametrized tests over it:
    - `test_every_method_rejects_an_object_of_another_engine`: the call succeeds with the engine's own objects, and with one foreign object it fails with `"<name> was made with base 2048, this engine uses 1024"`.
    - `test_only_ciphertexts_and_records_depend_on_the_scale`: an engine at 2^41 accepts every key argument, with data made by itself, and rejects each ciphertext or record argument with `"<name> was made with scale"`.
- **Mutation:** in a scratch copy of `module.cpp`, `Use(record, "record")` was dropped from `TraceDeviation`, and `Use(ct, "ciphertext")` from `DecryptKey`. The module was built separately and loaded first.
  - The new tests fail: 4 FAILED, two per mutated method and test.
  - The old `test_bindings.py` passes all 20 against the mutant.
  - The worktree's `module.cpp` was never touched.

### C-E6: NaN and ±inf in Encrypt. **Approved by the user mid-task. Tests added.**
- **Change:**
  - `test_scheme`: NaN, +inf and −inf, through `Encrypt` (at index 1, message contains "value[1] = ") and through `EncryptSignal`, are rejected with `invalid_argument`.
  - `test_bindings.test_input_limits_raise_value_error`: the same through `encrypt` and `encrypt_signal` (ValueError naming the index).
- **The current message** is "Encode: value[1] = nan is outside the no-wrap range [...]". It does not say "not finite", so the tests match only the index (see "Code edit needed").

### C-E7: symmetric windows on χ² statistics (marginal F9). **Agree, fixed.** Every flagged check now uses exact χ² quantiles at 5e-8 per side.
- **test_tracing, full residual:**
  - The leaker now rotates through the 6 users (r mod 6), so leak vectors from the same leaker come only in groups of 5.
  - Σλ² per user ≤ 50 + 5·5·4/18² + 50·49·1e-3 = 52.8. The 1e-3 is 20 times the fluctuation estimate ℓ/(2(N/2)(ℓ + 1)²) = 5e-5 for E[cos²].
  - Satterthwaite then gives ν = 2·300²/(2·6·52.8) = 284, and the window is `ChiSquareStdWindow(284)`.
  - Measured over 300 runs: sd 0.0418, against 0.0420 for χ²₂₈₄.
- **test_statistics, innocent spread (check 2):**
  - spread/model = A·B. B is the D_r²-weighted std of the z's: ν ≥ 680 by the same argument, with records r and r + 24 sharing a leaker, and E[cos²] ~ 3e-6 at 16,384 slots, bounded by 1e-4.
  - A = √(mean D_r²)/model lies within z(5e-8)·√(3.3/M/30).
  - Window: `ChiSquareStdWindow(680, 2.5e-8)` widened by A's term, 0.843 to 1.167.
  - Check 3 (zStd): `ChiSquareStdWindow(680)`. The maximum-z union bound is unchanged.
- **test_scheme, s std:** `ChiSquareStdWindow(l·N)`.
- **Not changed:**
  - test_tracing's offsets check (ν = 12,288 per component, at kCheckFailure/ℓ). The critic lists it as fine; with the square root the χ² skew is negligible there.
  - test_statistics' σ_w check (ν ~ 10⁶).

### C-E8: test_util.hpp's "fewer than ten such checks" (comment). **Agree, fixed.** It now states only the per-check budget.

### C-E9: template cache bound untested (weak). **Agree, fixed.**
- **Change:**
  - The 20-shape check is reworded: "load twice, correctly across the template cache's clears".
  - New check: 64 distinct shapes of a 10-block record. Lengths are 9·(N/2) + 1 + i on the same 10 blocks, so each template is 1.3 MB. Resident memory (`CurrentRssKb`) must grow by less than 48 MB. A bounded cache holds at most 16 × 1.3 = 21 MB, plus ~8 MB of transients per load. An unbounded one holds 84 MB.
- **Verification:**
  - Bounded: 18–19 MB over 10 runs, with default OpenMP threads and with 1 thread.
  - Mutation (`m_structures.size() >= 1000000` in a scratch copy of `serialization.cpp`): 86 MB, FAIL. The mutation was reverted (it lived only in the scratch copy).
  - Cost: about +0.28 s for `test_serialization` (0.23 to 0.51 s with 1 thread).

### C-E10: the length/block mismatch on load (comment). **Agree, fixed on the test side.** The check now asserts `rejectedWith("does not match its shape", …)` for both loaders, and the comment says that `CheckBlockCount` cannot be reached this way. DECISIONS.md F10 needs the doc edit below.

### C-E11: the no-wrap message's value (weak, minor). **Agree, fixed.**
- C++ matches `"value[2] = " + Sci(-(bound + 1)) + " is outside"`, the same for value[0], and adds a third case (`3·bound` at index 1). Sci uses the same default 6-digit stream format as the engine.
- Python matches `f"value[2] = {bad:g} is outside"` through `encrypt`, and value[0] through `encrypt_signal`.

### C-E12: test_statistics' comments. **Agree, fixed.**
- The closed-TODO reference is replaced by A14/A15.
- The tail comment now says the slots are independent of each other: each depends on e1 and g only through their evaluations at its own root. The shared leaker of records r and r + 24 adds about 0.4% to the count's variance.

### C-E13: the slot_tail number. **Agree, fixed.** The comment now says σ_w = 0.0413 and slot_tail = 1.8e-15.

## Test runs (host, Release, `build/fix-engine`)
- `ctest -L fast`, three times: 5/5 each, about 9–13 s with default OpenMP threads. With OMP_NUM_THREADS=1, 2.6 s: config 0.42, scheme 0.15, tracing 0.78, serialization 0.51, production 0.69.
- `ctest -L slow`: 1/1 (statistics, 25 s). The new windows printed: innocent ratio window 0.843 to 1.167 (measured 0.973); z window 0.859 to 1.147 (measured 0.976).
- `pytest engine/python/tests`: 52 passed. Before: 20, plus 32 parametrized cases.
- `pytest -m slow engine/python/tests`: 2 passed (59–68 s).
- 300 extra parallel runs of `test_tracing` for the distributions above: 0 failures.
- pre-commit (clang-format, ruff, ruff-format) on the changed files: clean after formatting.

## Outside the tests (for the caller)

### Code edit needed (C-E6)
- `engine/src/engine.cpp` `Encode`: give a value that is not finite its own message, for example `"Encode: value[i] = nan is not finite"`. Keep the check `!(std::fabs(v) <= maxAbs)`, or check `!std::isfinite(v)` first.
- Then tighten the new tests to match "not finite":
  - `test_scheme`, the "Encrypt and EncryptSignal reject NaN, +inf and -inf" check: `names({1.0, bad}, "not finite")`.
  - `test_bindings.test_input_limits_raise_value_error`: `match="value\\[1\\] = .* not finite"`.

### A-priori estimate bias (ENGINE.md, outside scope 1)
- Unchanged in the code and docs. For documents over N/2 values, `AccusationThreshold` and the √((1 + 1/ℓ)c/M) spread model are low by f^(−1/2), with f = 1 + Σ_k B_k(B_k − 1)/(2(ℓ + 1)M): 2.7% at 2 blocks, 9.6% at 5. The tests now account for it.
- A decision for the user: correct the estimate (and evaluation/common.py), or document the bias in A15.

## Doc edits needed

### docs/DECISIONS.md
1. **F10, "Unreachable code, kept":** after "…shape checks cannot be reached through the public loaders", add: "; the same holds for the `CheckBlockCount` calls after `LoadTagged` in `DeserializeSignalCiphertext` and `DeserializeSignalRecord` (`CheckStructure` builds its template for the declared length, so a blob whose block count disagrees is rejected by its size first)".
2. **F9, the helpers list:**
   - Add: "and exact χ² and F quantile windows for a sample standard deviation or a ratio of two (`ChiSquareStdWindow`, `FStdWindow`, at 5·10⁻⁸ per side: the symmetric delta-method window puts 1.1–1.5·10⁻⁷ in the upper tail for ν ≤ 700, and 5–7·10⁻⁷ for a ratio over one calibration)".
   - Add: "Where the same users are scored in several records, the dependence through their shared offsets is accounted for (an effective ν, or disjoint slots)".

### CLAUDE.md
1. **C++ intro sentence:** "The fast ones take about 8 s in total run one after another (`tracing` about 5 s)". On this host it is now about 9–13 s with default OpenMP threads (`tracing` 5–8 s), and 2.6 s with `OMP_NUM_THREADS=1`. Suggested: "about 10 s in total run one after another with default OpenMP threads (`tracing` about 6 s; 2.6 s with `OMP_NUM_THREADS=1`, TODO.md)".
2. **`test_config`:** "within the derived bound (about ±14%)" becomes "within the F-distribution window (0.877 to 1.152)".
3. **`test_scheme`:**
   - "`Encrypt` input limits and the no-wrap message" becomes "`Encrypt` input limits, the no-wrap message (index and value) and NaN/±inf rejected".
   - "copied keys and keys outliving their engine" becomes "copied keys keep their allocator (key-side arithmetic, with an allocator-less negative control), and keys outliving their engine".
4. **`test_tracing`:**
   - "over 30 records innocent S/`TraceDeviation` has std 1 for a leak, a random and a concentrated residual" becomes "… for a leak (rotating leaker), a random and a concentrated residual (disjoint slots per record), with χ² windows".
   - "the a-priori `AccusationThreshold` (closed form) is within 25% of it on a clean leak" becomes "the a-priori `AccusationThreshold` (closed form) matches it on a clean leak up to the cross-block factor f = 1 + Σ_k B_k(B_k − 1)/(2(ℓ + 1)M), within 20%".
5. **`test_serialization`:** "20 shapes load through the bounded template cache" becomes "20 shapes load correctly across the template cache's clears, and 64 shapes of 1.3 MB keep resident memory under 48 MB (the cache is bounded); a length/block-count mismatch is rejected by its size".
6. **Python `test_bindings.py` description:** "mismatched parameters named" becomes "every method's object arguments checked against another base and another scale (parametrized), mismatched parameters named, NaN/±inf rejected". The fast pytest count grows by 32 (218 becomes about 250, depending on the middleware fixer's changes).
7. **Statistical checks paragraph, the helpers:** add `ChiSquareStdWindow`, `FStdWindow` to `engine/tests/test_util.hpp`'s list.

### docs/TODO.md
1. Under "Review and improve the tests" (or the efficiency list), add: "**OpenMP oversubscription in the fast C++ tier (efficiency, later):** `test_tracing` takes 5.0–8 s with the default OpenMP threads and 0.75 s with `OMP_NUM_THREADS=1`, and the fast tier about 9–13 s against 2.6 s. Option: `set_tests_properties(... ENVIRONMENT OMP_NUM_THREADS=1)` in `engine/CMakeLists.txt`."
2. "**C++ statistics helpers untested** (case 8)": add `UpperGammaQ`, `IncompleteBeta`, `ChiSquareStdWindow`, `FStdWindow` to the list. They were checked once against scipy (`docs/dev-logs/critic-review-2026-10-23/ENGINE-fixes.md`), but there is no test of their own.
3. "**Open decisions from the coverage pass**": NaN/±inf in `Encrypt` is now decided and tested. It moves to Completed once the engine's message says "not finite" (the code edit above).
4. A new open decision: the a-priori `AccusationThreshold` bias for multi-block documents (above).
