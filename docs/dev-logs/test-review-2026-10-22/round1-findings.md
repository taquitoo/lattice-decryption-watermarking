# Round 1 findings: C++ engine tests

All findings are errors in the TEST. I found no engine bugs. Fast tier built and run in build/review: 5/5 pass.
Measured to confirm: at SmallConfig, sigma_w = 0.0822. Over 1.23e7 slots, P(|slot| > 0.5) = 6.5e-7, against 8.4e-7 from the chi^2_{2l}-mixture model, so the model's tails match.

## test_util.hpp
No findings.

## test_config.cpp
- **R1-1** test_config.cpp:46-59. Severity: weak (F9). Error in: TEST.
  - **What is wrong:** `rTest = RelStdOfSampleStd(slots * kRecords, kurt)` treats the 8 records x 1024 slots as 8192 independent values. They are not: all 8 records use the same `calUser`. Given g, slot k is Gaussian with a variance V_k = sum_i |g_i(zeta_k)|^2 that is fixed across records (Var V_k / E[V_k]^2 = 1/l).
  - **Correct value:** relative variance of the sample variance = 2(1+1/l)/(nR) + 1/(nl). The test uses (2+3/l)/(nR). With n = 1024, R = 8, l = 8: rTest is 0.00996, not 0.00851, and the combined r is 0.0261, not 0.0255. The 13.6% tolerance is therefore 5.22 sigma, a false-failure probability of about 1.8e-7, above the 1e-7 budget.
  - **Fix (either):** draw a fresh `UserKeyGen` per record, which makes the slots independent and the existing formula correct; or use rTest = 0.5*sqrt((2(1+1/l)/R + 1/l)/n).

## test_scheme.cpp
- **R1-2** test_scheme.cpp:27-37 (and test_serialization.cpp:79-83, same pattern). Severity: bug (flaky, F9). Error in: TEST.
  - **What is wrong:** the "recovers K exactly" checks round 32 slots at sigma_w = 0.082 (heavy-tailed). Per slot, P(|w| > 0.5) is about 8e-7, measured and modelled. So each 32-slot check fails with about 2.5e-5. The fast tier runs three such checks (two users in scheme, `newUser` in serialization), about 7e-5 per run: roughly 700x the F9 budget, and the check has no derivation.
  - **Fix:** run the key-path checks with a larger Delta, e.g. a key-path engine with `scale = 2^44` (sigma_w about 0.005, so 0.5 is 100 sigma). Or decrypt the key ciphertext with the master key `UserSecretKey{msk.s}`. The first keeps the user path tested.
- **R1-3** test_scheme.cpp:29-31. Severity: comment. Error in: TEST.
  - **What is wrong:** the comment says the padding slots exceed 0.5 "1 run in ~40". The 2 x 1024 padding slots exceed it with about 2048 x 8e-7 = 1.7e-3, i.e. 1 run in about 600.
  - **Why it matters:** the comment also implies that the 32 key slots are safe, which R1-2 shows they are not.
  - **Fix:** correct the comment along with R1-2.

## test_tracing.cpp
- **R1-4** test_tracing.cpp:64, 106-107. Severity: weak (F9). Error in: TEST.
  - **What is wrong:** the coalition check uses tau = AccusationThreshold(M = 2348, n = 6, eps = 1e-6, cMax = 3) = 0.204. Innocent scores for c = 3 have std sqrt((1+1/l)·3/M) = 0.0379, so tau is 5.38 sigma.
  - **Failure probability:** P(one of 3 innocents > tau) = 3 x 3.66e-8 = 1.1e-7 (Gaussian). With the score's excess kurtosis (summand kurtosis about 13.75 over M terms, Edgeworth factor about 1.13) it is about 1.2e-7: over budget, and there is no F9 comment.
  - **Fix:** use eps = 1e-7. Then tau is 5.75 sigma for innocents, P is about 1.3e-8, and members stay more than 20 sigma above tau. Add the derivation comment.
- **R1-5** test_tracing.cpp:85-107. Severity: weak (regression not detected). Error in: TEST.
  - **What is wrong:** the TraceScores checks only compare scores with tau = 0.204. If TraceScores normalized by <w_exp,j, w_exp,j> instead of <w_leak, w_leak>, both checks would still pass: a single leaker scores about 1, coalition members about 1/3 > 0.204, and innocents shrink. The score's definition (S = 1 for a leaker, member scores summing to c) is never checked.
  - **Fix:** add `|single[leaker] - 1| < 1e-3` and `|colluded[0] + colluded[2] + colluded[4] - 3| < 1e-3`. The latter is an exact identity up to e_sys/Delta, about 1e-6.

## test_serialization.cpp
- **R1-6** test_serialization.cpp:89-93 and 113-122. Severity: comment / weak. Error in: TEST.
  - **What is wrong:** the messages say "its polynomials are still rejected" and "wrong width is rejected (shape)". Probed: every one of these blobs is rejected by CheckStructure's size check ("its size does not match its shape (131825 bytes, expected 262897)"). AdoptPoly's ring check and AdoptMatrix's shape check are never reached.
  - **Why it matters:** the checks pass for a reason other than the one they state, and `ThrowsInvalid` cannot tell which guard fired.
  - **Fix (either):** reword the messages ("rejected by the structure check") and assert on "does not match its shape" with `rejectedWith`; or, if the polynomial and shape guards are meant to be tested, build a blob of the right size that reaches them.
  - The same applies to lines 187-195: the 0x7fff... size is caught by CheckStructure, not by the bad_alloc/length_error translation in LoadTagged that the hostile-size test was written for. That path is untested; this is a note for the coverage agent.
- **R1-7** test_serialization.cpp:250-251, 260. Severity: weak. Error in: TEST.
  - **What is wrong:** the message says "rejects another type's blob, naming both", but `rejectedWith("expected a", ...)` checks only the prefix. Neither the expected tag nor the received one is checked (the actual message is "expected a ldw.PublicKey blob, got 'ldw.UserSecretKey'").
  - **Fix:** check that the message contains both TypeTag strings, or drop "naming both".

## test_production.cpp
No findings. The 10% sigma_w bound (0.6% sampling, one record, plus 1% calibration) is more than 5 sigma, and the other checks are sound.

## test_statistics.cpp
No findings that affect correctness. Leakers rotate r % 24, so users 0-5 lead twice, and the same fixed-user correlation as R1-1 inflates the sampling std of sigma_w by about 1%. That is negligible next to the 1% calibration term.

## engine/CMakeLists.txt (registration)
No findings. All six areas are registered. statistics is `slow` with a 600 s timeout, the rest are `fast` with 60 s; measured 11.8 s for the five fast tests on a loaded machine.

## Several files: stale comments and dead fixtures
- **R1-8** Severity: comment. Error in: TEST.
  - **What is wrong:** section numbers left over from the old monolithic test refer to nothing:
    - test_config.cpp:8 ("10."), :34 ("11.")
    - test_scheme.cpp:19 ("2."), :39 ("3."), :64 ("7."), :82 ("5.")
    - test_tracing.cpp:34 ("4."), :59 ("9.")
    - test_serialization.cpp:41 ("8."), :100 ("12.")
    - test_production.cpp:7 ("6.")
    - test_statistics.cpp:50 ("1."), :61 ("2."), :75 ("3."): these are local and harmless.
  - **Dead fixtures:**
    - test_scheme.cpp:12-15 generates 6 users but uses only users[0] and users[1]; `keyRecord` (:26) is unused.
    - test_serialization.cpp:14-17 generates 6 users but uses only users[1].
  - **Fix:** drop the stale numbers and generate only the users each test uses.
