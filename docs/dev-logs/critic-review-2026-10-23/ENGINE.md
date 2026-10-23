# Critic review: engine tests (`test/merge`, staged)

Scope: `engine/tests/*`, their CTest registration, `engine/python/tests/*`.

**Runs:**
- Built in a separate CMake build directory. `ctest -L fast`: 5/5 pass. `test_statistics`: pass.
- `pytest engine/python/tests`: 20 pass. `-m slow`: 2 pass (77 s).

**Probes:** run from the reviewer's scratch directory, not kept in the repository. Line numbers refer to the staged files before the fixes, which are logged in `docs/dev-logs/critic-review-2026-10-23/ENGINE-fixes.md`.
- `probe.cpp` (modes `alloc`, `ratio`, `conc`, `full`) and `noise.cpp`: C++ against the engine, N = 2048, `SmallConfig()`, `OMP_NUM_THREADS=1`.
- `conc_model.py` and `tails.py`: Imhof and χ²/F tails (system python3 with scipy).
- `config_sp.py`: a saddlepoint check.

Severity: **bug** (a check fails by chance far above F9, or is wrong), **weak** (cannot detect what it claims, or a gap), **comment** (a stale or wrong statement).

## Summary

| Id | File:line | Severity | One line |
|---|---|---|---|
| C-E1 | test_tracing.cpp:152-182 | bug | The concentrated-residual S/D check fails by chance ≈ 3.6e-5 per run, 360× F9. The 4 slots are the same in every record, so the 5 users' projections are reused 30 times. |
| C-E2 | test_config.cpp:273-307, 331-341 | bug (F9) | Symmetric delta-method windows on a ratio whose denominator is one χ²₈₆₂. Real false-failure rates are 5.7e-7 and 5.2e-7. |
| C-E3 | test_tracing.cpp:227-235, 406-415; test_bindings.py:135-138 | comment, plus a code/doc issue | Leaks of several blocks have cross-block terms with a positive mean. The a-priori estimate is 3.6% low at 2,348 values and 9.6% low at 5 blocks (measured). The derivations in the comments ignore this. |
| C-E4 | test_scheme.cpp:201-245 | weak | "copied keys decrypt … (allocators kept)": decryption never calls the key's allocator. A key without one decrypts identically. |
| C-E5 | test_bindings.py (whole file) | weak | No test that `trace_deviation`, `trace_threshold`, `decrypt_key`, `encrypt` or `encrypt_signal` reject an object with other parameters. |
| C-E6 | engine tests (all) | weak | Encode's rejection of NaN and ±inf (`!(fabs(v) <= max)`) is tested nowhere. |
| C-E7 | test_tracing.cpp:171, test_statistics.cpp:159,172, test_scheme.cpp:178 | comment (F9, marginal) | Symmetric windows on χ²_ν with ν ≤ 700 give 1.1–1.5e-7 per assertion, not ≤ 1e-7. |
| C-E8 | test_util.hpp:107-110 | comment | "a run has fewer than ten such checks": the fast tier has about 20, the slow tier about 8 more. |
| C-E9 | test_serialization.cpp:326-341 | weak | "bounded template cache": an unbounded cache passes. |
| C-E10 | test_serialization.cpp:485-497 | comment | The length/block mismatch is rejected by CheckStructure's size check. The loaders' `CheckBlockCount` is unreachable, and F10 does not list it. |
| C-E11 | test_scheme.cpp:103-117, test_bindings.py:333 | weak (minor) | "naming the index and value": only the index and a "-" are checked, never the value. |
| C-E12 | test_statistics.cpp:91-92, 125-127 | comment | Cites the closed TODO task "Rigorous accusation threshold". "independent given e1 and g" is the wrong conditioning. |
| C-E13 | test_bindings.py:216-217 | comment (nit) | slot_tail(0.5, 0.0413) is 1.8e-15, not 1.3e-15 (that is the value at 0.041). |

**No findings:**
- test_production.cpp.
- test_calibration.py.
- engine/CMakeLists.txt registration (see the note on OpenMP at the end).
- test_util.hpp's helpers (TwoSidedZ, RelStdOfSampleStd, SlotKurtosis, SlotTail, Centered). Only its comment has a finding (C-E8).

**Confirmed correct:**
- Every SlotTail number in the comments: 2.5e-12, 9e-28, 5e-9, 8e-9, 1.7e-8 for 6,560 slots.
- The untraceable-2-values derivation.
- The noise check's leaker-score bounds.
- The mean-of-offsets bound.
- The kurtosis-variance formula in test_statistics.
- The Poisson bound in test_calibration.
- The F-free windows of test_production and test_statistics' calibration check.

---

## engine/tests/test_tracing.cpp

### C-E1: the concentrated-residual check is flaky, about 3.6e-5 per run
- **Where:** test_tracing.cpp:152-182, with the independence claim in the comment at :122-128.
- **Severity:** bug (F9; flaky). **Error in:** TEST.
- **What is wrong:** the check assumes that its 150 z = S/D values (5 innocents × 30 records) are independent, with kurtosis 3, and sets `tolZC = TwoSidedZ() * RelStdOfSampleStd(150, 3)` = ±30.75%. The residual is always slots 0..3 of the record, and an innocent's z is ⟨h_r, g_j⟩/(s‖h_r‖). For slot k and component c, the direction of h_r lies in span{Re v_k, Im v_k} (v_k is a row of the embedding). So every record's h_r lies in the **same 64-dimensional subspace** (4 slots × 8 components × 2), and the 30 records reuse each user's 64 projections P g_j. The sum of z² is then Σ_i λ_i χ²₅ with A = Σ_r u_r u_rᵀ, and Σλ² ≈ 46 rather than the 30 of independent values. The leaker's coherent component, E[a·Re(a y)] = ȳ/2, adds about 5%.
- **Measured:** 2,000 independent runs of exactly this check (probe `conc`) give a std of zStdC of **0.0708 ± 0.0011**. The test assumes 0.0577, and the model predicts 0.0713.
- **Failure probability:** model averaged over 3,000 random A with Imhof's formula: P(upper) = 3.5e-5 and P(lower) = 8e-7, so **3.6e-5 per run**, 360× the F9 budget. The window is only about 4.3σ wide.
- **For comparison, the full-residual check at :171 is fine.** Measured 0.0402 ± 0.0012 over 600 runs, against 0.0408 assumed. The coherent part also makes the "nearly orthogonal h vectors" claim at :125-127 imprecise (cos ≈ 0.056 with the fixed leaker), but there it is negligible.
- **Fix (either):**
  - Concentrate each record's residual on different slots (e.g. slots 4r..4r+3), so the subspaces are orthogonal and the z's independent. Then use χ²₁₅₀ quantiles (see C-E7).
  - Or keep slots 0..3 and derive the window from Σλ²: ν_eff = 2·(5·30)²/(10·Σλ²) ≈ 49 dof, so the window is about 0.55–1.53.
  - Correct the comment at :122-128 and :173-174 either way.

### C-E3: cross-block terms bias the a-priori estimate. The comments' derivations ignore them
- **Where:** test_tracing.cpp:227-235 (estimate vs τ), :406-415 (noise prediction); test_bindings.py:135-138.
- **Severity:** comment in the tests (the tolerances absorb it). A code/doc issue outside scope, see the end.
- **What is wrong:** a leaker's slot k in different blocks shares the same σ(g_c)_k. So h = Σ_b L_bᵀ L_b g_L has cross terms ⟨L_bᵀw_b, L_b'ᵀw_b'⟩ with a **positive** mean, |y|²/4 per pair. For a slot group with B blocks, D² is inflated by (B − 1)/(2(ℓ + 1)) = (B − 1)/18. The comment at :227-229 treats D² as a ratio of single-slot sums ("relative std below sqrt(3.3/M)"). The noise prediction at :406-412 is the single-block formula from evaluation/common.py. Both are applied to `sigLeak` (2,348 values, 3 blocks). Python's `test_trace_scores` uses 3,000 values (3 blocks).
- **Measured (probe `ratio`, 150 fresh users per M):**

  | M | Blocks | Mean estimate/τ (± sd) | Predicted (1 + (B − 1)/18)^(−1/2) |
  |---|---|---|---|
  | 1,024 | 1 | 0.9997 ± 0.022 | 1 |
  | 2,048 | 2 | 0.9757 ± 0.016 | 0.973 |
  | 2,348 | 2.3 | 0.9639 ± 0.014 | 0.964 |
  | 5,120 | 5 | 0.904 ± 0.009 | 0.905 |

  The noisy D on the 3-block leak (probe `noise`, 300 runs): ratio 1.0085 ± 0.019, against 0.999 ± 0.029 on one block. The tests' 25% and 27% tolerances are therefore 14σ or more. Nothing flakes, but the stated derivations do not describe what is measured.
- **Fix:** state the cross-block term in both comments, or run these two checks on a one-block leak (the multi-block identity is already pinned by the brute force at :450-513).

## engine/tests/test_config.cpp

### C-E2: the calibration windows are 5–7× over the F9 budget
- **Where:** test_config.cpp:273-307 ("calibrated Delta gives sigma_w = 0.05 pt within the derived bound") and :331-341 ("CalibrateScale ignores config.scale").
- **Severity:** bug (F9). **Error in:** TEST.
- **What is wrong:** both checks put a symmetric delta-method window, ±Z·√(r_cal² + r_test²) = ±13.6% and ±Z·√2·r_cal = ±18.1%, on a ratio of sample standard deviations. The denominator is one calibration, a single record of 1,024 slots. Its sample variance is close to χ²_ν/ν with ν = 2n/(κ − 1) ≈ 862, and its lower tail, inverted, gives the ratio a heavy upper tail.
- **Exact rates (`tails.py`, F distributions with the matched ν):**
  - Calibration check: P(ratio > 1.136) = **7.2e-7**, P(ratio < 0.864) = 1.3e-9.
  - The ignores-scale check: **5.2e-7** (upper tail).
  - A saddlepoint computed with the real Gamma(8, 1/8)·χ²₁ slot distribution (`config_sp.py`) confirms the first: 5.7e-7.
  - The Eq 13 check at :308-329 has no ratio of two estimates and is within budget: 5e-8.
- **Fix:** use the F quantiles at 5e-8 per side. The ratio must lie in [0.877, 1.152] for the calibration check and [0.834, 1.200] for ignores-scale (ν_test = 2·8192/2.375, ν_cal = 2·1024/2.375). A log-ratio window is not enough: it still gives 1.5e-7.

## engine/tests/test_scheme.cpp

### C-E4: the allocator checks cannot see a key that lost its allocator
- **Where:** test_scheme.cpp:201-217 ("copied keys decrypt like the original (allocators kept)") and :218-245 ("keys and ciphertexts stay usable after their engine is destroyed").
- **Severity:** weak (a regression would not be detected). **Error in:** TEST.
- **What is wrong:**
  - Decryption computes `ct.c0 * usk.s_i`, and `Matrix::Mult` allocates with the **left** operand's allocator. So the key's allocator is never invoked.
  - `assigned{users[1].s_i}; assigned = users[0];` keeps its own allocator, the one from its construction: `operator=` only fails to copy one into a matrix that has none.
  - In the orphan check, `orphanCt->c0 * orphanKey->s_i` exercises only the ciphertext's allocator.
- **Probe `alloc`:** a `UserSecretKey` whose matrix was default-constructed and then assigned (no allocator) decrypts **identically** to the original. Only `noAlloc.s_i - msk.s` throws `bad_function_call`.
- **Fix:** exercise the key's allocator with the key on the left (`copied.s_i - msk.s`, `orphanKey->s_i - orphanKey->s_i`). Add a negative control: a default-constructed-then-assigned key makes that operation throw.

### C-E11: the no-wrap message's value is never checked
- **Where:** test_scheme.cpp:103-117; also test_bindings.py:333 (`match=r"value\[2\] = -"`).
- **Severity:** weak (minor).
- **What is wrong:** the message says "naming the index and value", but the checks match only `value[2] = -` and `value[0] = `. A message that printed the bound, or garbage, in place of the value would pass.
- **Fix:** match the value, e.g. `"value[0] = " + Sci(bound + 1)`, or reword the message.

## engine/tests/test_util.hpp

### C-E8: the per-run statement is wrong
- **Where:** test_util.hpp:107-110.
- **Severity:** comment.
- **What is wrong:** "kCheckFailure per check (a run has fewer than ten such checks)" is false. The fast tier has about 20 statistical checks: config 3, scheme 6, tracing 10, production 1. `test_statistics` adds 8. R2-4 fixed the same sentence in `stat_bounds.py` only.
- **Fix:** state the per-check budget only, as stat_bounds.py does now.

## engine/tests/test_tracing.cpp, test_statistics.cpp, test_scheme.cpp

### C-E7: symmetric windows on χ² statistics are slightly over 1e-7
- **Where and rates (exact χ² tails, `tails.py`):**
  - test_tracing.cpp:171: full S/D, ν = 300, **1.25e-7**.
  - The C-E1 window under its own model, before the reuse problem: 1.49e-7.
  - test_statistics.cpp:159 and :172: innocent spread and S/D, ν = 690, **1.11e-7** each.
  - test_scheme.cpp:178: s std, ν = 16,384, 1.0e-7.
- **Severity:** comment / weak (marginal, ≤ 1.5× the budget). Almost all of the probability is in the upper tail.
- **Fix:** take the window from χ²_ν quantiles at 5e-8 per side, e.g. a helper `ChiSquareStdWindow(nu)`.

## engine/tests/test_statistics.cpp

### C-E12: a stale reference and wrong conditioning in the comments
- **Severity:** comment.
- **What is wrong:**
  - :91-92 cites `TODO.md "Rigorous accusation threshold"`, a task now closed and folded into Completed (TODO.md:288).
  - :125-127 says "slots are independent given e1 and g". Given e1 and g, the slots are deterministic. They are independent unconditionally, or given g alone. Records r and r + 24 share a leaker, which adds a negligible correlation (about 0.4% of the count's variance).
- **Fix:** cite A15, and say "independent across slots".

## engine/tests/test_serialization.cpp

### C-E9: the cache bound is not tested
- **Where:** :326-341.
- **Severity:** weak.
- **What is wrong:** "20 shapes load twice through the bounded template cache" passes just as well with an unbounded cache, or with eviction removed. The check shows only that loads stay correct across the clear at 16.
- **Fix:** reword it as "loads stay correct after the cache is cleared". Testing the bound itself needs an accessor or a memory measurement.

### C-E10: the length/block mismatch never reaches the code the message implies
- **Where:** :485-497.
- **Severity:** comment.
- **What is wrong:** the blob declares N/2 values but holds 3 blocks. CheckStructure builds its template for the declared length (1 block), so the blob is rejected as "its size does not match its shape". The `CheckBlockCount` calls after `LoadTagged` in `DeserializeSignalCiphertext` and `DeserializeSignalRecord` (serialization.cpp:491, 521) are unreachable through the loaders. The same pattern as R1-6.
- **Fix:** assert `rejectedWith("does not match its shape", …)`, and add those two calls to F10's list of unreachable code.

## engine/python/tests/test_bindings.py

### C-E5: parameter checks on several methods are untested
- **Severity:** weak (a regression would not be detected). **Error in:** TEST.
- **What is wrong:** module.cpp checks every handle with `Use()`. The tests exercise mismatches only for:
  - `user_keygen`, `decrypt_signal`, `expected_watermark` and `trace_scores`;
  - the loaders.

  Nothing passes a record or ciphertext from another engine to `trace_deviation`, `trace_threshold` or `decrypt_key`, or a public key from another base to `encrypt` or `encrypt_signal`. A record's Δ enters TraceDeviation through `/ m_config.scale`. A dropped `Use(record, …)`, as could happen when a method is added (these two were added in the A15 revision), would silently mis-scale the accusation threshold.
- **Fix:** parametrize one test over every method that takes a handle, with an object from `Engine(**SMALL_CONFIG, base=2048)` and one from another scale, and assert the named error.

### C-E13: a slot_tail number in a comment
- **Where:** :216-217.
- **Severity:** nit.
- **What is wrong:** σ_w at scale 2^41 is 0.0413. slot_tail(0.5, 0.0413) = 1.8e-15; the 1.3e-15 in the comment is the value at 0.041. Within budget either way.

## All engine tests

### C-E6: NaN and infinity reaching Encode are not tested
- **Severity:** weak.
- **What is wrong:** `Encode` rejects with `!(std::fabs(v) <= maxAbs)` precisely so that NaN fails. No test passes NaN or ±inf to `Encrypt` or `encrypt`, in C++, in Python, or through the middleware: test_signal's NaN cases concern PDF operands. A refactor to `fabs(v) > maxAbs` would let NaN reach `llround` (undefined behaviour) unnoticed.
- **Fix:** add NaN, +inf and −inf to test_scheme's input validation and to test_bindings' `test_input_limits_raise_value_error`.

---

## Outside the test scope (for the caller)

1. **The a-priori `AccusationThreshold` is biased for multi-block documents (code/doc).** engine.hpp, A15 and the Python docstring call it the expected per-trace threshold of a clean average. Measured (C-E3), its value is low by a factor (1 + (B − 1)/18)^(−1/2): 2.7% at 2 blocks, 9.6% at 5, about 13% at 7.

   The same factor widens the innocent spread √((1 + 1/ℓ)c/M) stated in A14/A15 and used by evaluation/common.py. Predictions such as c\* = M/(z²(1 + 1/ℓ)) are therefore optimistic for documents above N/2 values: at production, more than 16,384 values.

   The per-trace `TraceThreshold` is exact and unaffected. The A15 text already gives the closed form with cross terms; only the a-priori estimate and the A14 spread model omit them.
2. **F10's unreachable list** omits the loaders' `CheckBlockCount` calls (C-E10).
3. **OpenMP oversubscription in the fast tier.** `test_tracing` takes 5.0 s with default threads and 0.75 s with `OMP_NUM_THREADS=1`. The fast tier takes 8.7 s against about 2.2 s. An `ENVIRONMENT OMP_NUM_THREADS=1` property in CTest would fix it. This is efficiency work: per the project's rule it belongs in TODO.md, not in this review's fixes.
