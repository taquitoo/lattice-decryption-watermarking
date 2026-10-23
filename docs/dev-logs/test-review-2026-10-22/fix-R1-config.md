# fix-R1-config (engine/tests/test_config.cpp only)

## R1-1: confirmed
I re-derived it. Given g, slot k's variance V_k = |ĝ_k|²-weighted is fixed across records, and its relative variance over k is 1/l (χ²_{2l}). The sample variance over n = 1024 slots × R = 8 records then has a relative variance of 2(1+1/l)/(nR) + 1/(nl), not (2+3/l)/(nR).
- rTest: 0.00851 (as the code computed it) → 0.00996 (correct). rCal = 0.0241.
- Combined: 0.0261, so the 13.60% tolerance is only 5.22σ (≈1.8e-7 > the 1e-7 budget).

CalibrateScale (engine.cpp:343-346) uses one user and one record. That gives (2+3/l)/n = (kurt-1)/n, which matches RelStdOfSampleStd(n, kurt), so rCal was already right.

Change: `UserKeyGen` moved inside the record loop, so each of the 8 records has its own user (and its own e1). All 8192 slots are now independent with kurtosis 3(1+1/l), so `RelStdOfSampleStd(slots*kRecords, kurt)` is exact. Bound: z = TwoSidedZ() = 5.33 × sqrt(0.0241² + 0.00851²) = ±13.6% (unchanged numerically, now correctly 1e-7). Comment rewritten to give this distribution and why reusing one user fails. The old remark "the old fixed 10% ... failed about once in 200 runs" was dropped.

## R1-8: confirmed
"// 10. Config validation" → "// Config validation"; "// 11. CalibrateScale: ..." → "// CalibrateScale: ...".

## Verification
- clang-format -i (repo .clang-format).
- Built target test_config in build/fix-config, ran 6×, all PASS. σ_w: 0.0516, 0.0495, 0.0499, 0.0526 (tolerance 13.60%).
- Runtime: 0.6 s with OMP_NUM_THREADS=1 (7 extra KeyGens at N = 2048 are cheap). It took 3-6 s with default threads under the machine's current load (load avg 17).
- No shared helper change needed. CLAUDE.md's test_config line ("8 fresh records ... about ±14%") stays accurate. "Fresh records" could now say "fresh users and records", which is optional.
