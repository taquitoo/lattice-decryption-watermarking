# Test review log (branch `test/review`, worktree build/wt-test-review)

Started 2026-10-22. Reviewer rounds: 1 C++ engine tests; 2 engine Python tests + middleware helpers; 3 signal/payload/credential/store; 4 client/broadcast/trace/cli/corpus.
Then Alice (coverage from the tests), Bob (tests required by the specification), Charlie (comparison, missing tests, open cases for the user).

Each entry: finding id, file, what was wrong, what the fixer changed (or why it was not changed), how it was verified.

## Round 1
Reviewer report: round1-findings.md (8 findings, all in tests; engine code judged correct).

- R1-4, R1-5, R1-8 (test_tracing.cpp): NOT fixed on `test/review`. That file is rewritten on `feature/per-trace-threshold`, so the fixes went there instead (no conflict):
  - R1-4 (accusation checks at ε = 1e-6 give a 1.1e-7 false-failure probability): already resolved there, since the new checks use ε = 1e-7, which is the bound itself.
  - R1-5 (a wrong normalization of TraceScores would go unnoticed): added two checks, `|S_leaker − 1| < 1e-3` and "members' scores sum to c" (an exact identity up to e_sys/Δ). Both pass.
  - R1-8: dropped the stale section numbers (4., 9., 10., 11.).
- R1-1 (test_config), R1-2/R1-3/R1-8 (test_scheme, test_production), R1-2/R1-6/R1-7/R1-8 (test_serialization): fixers running; their logs are in fix-R1-*.md.
- R1-1 (test_config.cpp), FIXED: `CalibrateScale`'s σ_w check reused one user for all 8 records, so its 13.6% tolerance was only 5.22σ (about 1.8e-7). Each record now gets a fresh user, so the 8,192 slots are independent and the existing bound holds at 1e-7; the comment gives the distribution. Ran 6 times, all pass. Details: fix-R1-config.md. (To do at the end: CLAUDE.md on test/review could say "fresh users and records".)
- R1-8 (test_config.cpp), FIXED: dropped the stale section numbers.
- R1-2/R1-3 (test_scheme.cpp), FIXED: the key path runs on its own engine with Δ = 2^44 (σ_w ≈ 0.005). It checks all 1,024 slots (K, then zero padding) for 2 users, with a derived tail of about 5e-162 per slot. The fixer recomputed the old flake at about 2.6e-5 per check (260× the budget, not 700×). The padding comment is corrected to about 1 run in 600. Ran 6 times, all pass. Details: fix-R1-scheme.md.
- R1-8 (test_scheme.cpp, test_production.cpp), FIXED: stale numbers dropped; unused `keyRecord`/`leaker` removed; the main fixture now has 1 user instead of 6.
- Noted for later: `stat_bounds.slot_tail` truncates the variance integral at v = 10, which underestimates extremely deep tails (it gives 2e-245 instead of 5e-162). It only matters far below 1e-7; pass it to round 2's fixer. CLAUDE.md's "each builds its own fixture at Δ = 2^40" needs updating on test/review.

## Round 2
Reviewer report: round2-findings.md. 5 findings, all in the tests; no bugs in the engine or middleware. test_calibration, conftest and the pytest configuration are clean.
- R2-3 (test_bindings `test_trace_scores` was at 1.4e-7, over budget): already resolved on `feature/per-trace-threshold`, where the test now uses the per-trace threshold at ε = 1e-7. Not touched on test/review.
- R2-1, R2-2 (test_bindings key path flaky: about 6.5e-4 and 1.7e-6 per run), R2-4 (stat_bounds docstring), R2-5 (test_stat_bounds deep-tail check), plus slot_tail's truncation: one fixer running; log in fix-R2.md.
Rounds 3 and 4 merged into one final reviewer round (to save usage).
- (Round 1, late) test_serialization.cpp, FIXED:
  - R1-2: the flaky K comparison is replaced by an exact check, a·(s_new − s) = 0 for a user issued from the reloaded master key, plus a decryption check with a 1e-4 pt tolerance (more than 2,000σ of the master-key noise). This differs from test_scheme's larger-Δ engine on purpose: it proves that reloaded keys work, with no statistics.
  - R1-6: the messages now say what really fires (CheckStructure's size check) and assert its text.
  - R1-7: the check now requires the exact "expected a <tag> blob, got '<tag>'".
  - R1-8: stale numbers dropped; 1 user instead of 6.
  - 31 checks pass in each of 3 runs. Details: fix-R1-serialization.md.
- R2-1/R2-2 (test_bindings.py), FIXED: the key-path checks run on a `KEY_CONFIG` engine (N = 2048, Δ = 2^44), checking all 1,024 slots; the second engine round-trips keys from bytes and decrypts its own ciphertext.
- R2-4 (stat_bounds.py), FIXED: the docstring now states only the per-assertion budget. `slot_tail`'s truncation is harmless where it is used (relative error 1e-14 at 8–10σ, 3e-8 at 20σ); its documented valid range is t ≤ 20σ.
- R2-5 (test_stat_bounds.py), FIXED: new `test_slot_tail_in_the_deep_tail` checks against an independent reference integral at 8σ and 10σ; the self-referential assertion is removed.
- 19 fast tests pass (21 with the slow ones). Details: fix-R2.md.

## Round 3 (= rounds 3 and 4 combined, the last)
Reviewer report: round3-findings.md. 8 findings, all in the tests; test_signal, test_credential and test_cli are clean.
- Threshold-related, FIXED on `feature/per-trace-threshold` (not on test/review):
  - R3-5 (test_trace): every "only the leaker is accused" trace was at ε = 1e-6, over budget. All of them now pass ε = CHECK_FAILURE, which with the per-trace bound is exactly the false-failure probability.
  - R3-7 (test_corpus): small documents (M = 56, 82) failed far over budget under the old Gaussian threshold. Now innocents ⊆ ∅ at ε = 1e-7, "bob accused ⇔ some threshold < 1" (deterministic, since the leaker scores 1), and "bob accused" for every document with M ≥ 200.
  - R3-4 (test_broadcast): the old innocent bound is gone in the rewrite. The leaker bound built on estimated stds is dropped; `accused == ["bob"]` keeps a 7.5σ margin.
  - 47 tests pass.
- R3-1 (test_payload), R3-2 (test_store), R3-3 (test_client), R3-6 (test_trace batch release), R3-8 (test_corpus σ window): one fixer running; log in fix-R3.md.
- R3-1 (test_payload), FIXED: `match="signature check failed"`. Verified by temporarily removing `verify()`: all 4 cases then fail.
- R3-2 (test_store), FIXED: key loading is monkeypatched to raise while `user_ids()`/`user_count()` run.
- R3-3 (test_client), FIXED: uses the 612 independent per-line shifts per axis, σ_w re-measured at 0.0825, and the window is derived (about 2e-43 per side).
- R3-6 (test_trace), FIXED: every UserKey is weak-referenced and must be dead before the next batch. Verified by temporarily keeping the keys alive: the test then fails.
- R3-8 (test_corpus), FIXED: the window is 0.4–2 × σ_w, measured at 0.0825, with χ²(37) tails ≤ 1.1e-9.
- 76 tests pass. Details: fix-R3.md.
