# fix-R2 (worktree build/wt-test-review, uncommitted)

## R2-1 / R2-2: engine/python/tests/test_bindings.py (agree)
- Checked with an exact tail integral at sigma_w = 0.0816: test_key_path_is_exact fails about 5.7e-4 per run (768 slots), and the second engine's [:2] check about 1.5e-6.
- Before: both key-path checks ran on SMALL_CONFIG (Delta 2^40). After: a new `KEY_CONFIG = {"N": 2048, "scale": 2**44}` with the same comment as test_scheme.cpp (chi^2_16/16 variance mixture, P(|slot| > 0.5) ~ 5e-162).
  - test_bytes_round_trip: the second engine is `Engine(**KEY_CONFIG)`. It loads the user key and the public key from bytes and decrypts a ciphertext it encrypted itself, because ciphertexts don't load across Delta.
  - test_key_path_is_exact: runs on a KEY_CONFIG engine with the fixture's keys (keys work across Delta) and now checks all 1,024 slots, padding included.
- test_trace_scores was not touched.

## R2-4: middleware/tests/stat_bounds.py (agree)
- The module docstring's "fewer than ten assertions ... < 1e-6 per run" is replaced with the per-assertion budget. A run's failure probability is at most 1e-7 times its count of such assertions.
- Truncation: compared with a reference integral, the relative error is 1e-14 at 8 and 10 sigma, 3e-8 at 20 sigma and 1% at 30 sigma (2e-245 instead of 5e-162 at 100 sigma). The callers work at about 5 sigma (test_trace, slot_tail(0.25, 0.05)) and 8-11 sigma (max_abs_bound in test_client). The bisection's first midpoint, 25 sigma, has a tail far below p either way. So no caller is affected, and I left the range unchanged. The slot_tail docstring now states that it is valid for t <= 20 sigma (relative error < 1e-7), gives the reason (the integrand peaks at v ~ t/(2 sigma sqrt(2l))) and says where the callers sit.

## R2-5: middleware/tests/test_stat_bounds.py (agree)
- New fast test `test_slot_tail_in_the_deep_tail`. It compares slot_tail at 8 and 10 sigma with an independent reference, `_reference_tail` (100,000 steps over v in (0, 100], 7x finer and 10x wider), at rel 1e-6. It also checks `1000 * _reference_tail(max_abs_bound(1.0, 1000)) == approx(1e-7, rel=1e-4)`, so the bound is validated by the reference and not by slot_tail itself.
- The self-referential line 55 assertion was removed from the slow simulation test. The new test takes < 0.8 s.

## Verification
- pre-commit on the three files: passes.
- `uv run pytest -q engine/python/tests/test_bindings.py middleware/tests/test_stat_bounds.py middleware/tests/test_client.py`: 19 passed, 2 deselected (9.5 s). With `-m ""` (slow stat tests too): 21 passed.
