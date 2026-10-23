# Round 2 findings: Python engine tests, conftest, stat_bounds, pytest configuration

All findings are errors in the TEST. I found no engine or middleware bugs.
- `uv run pytest -q engine/python/tests/test_bindings.py middleware/tests/test_stat_bounds.py`: 12 passed, 2 deselected (slow).
- Numbers are computed with stat_bounds.slot_tail at sigma_w = 0.0822. That is the value measured at N = 2048, Delta = 2^40 in round 1, where slot_tail(0.5) = 8.5e-7 matched a measured 6.5e-7.

## engine/python/tests/test_bindings.py
- **R2-1** test_bindings.py:84-89. Severity: bug (flaky, F9). Error in: TEST.
  - **What is wrong:** `test_key_path_is_exact` rounds 256 slots for each of 3 users, 768 slots, at sigma_w = 0.082. P(|w| > 0.5) is 8.5e-7 per slot, so the test fails with about 6.5e-4 per run: 6,500 times the budget.
  - **Fix:** use an engine with a larger scale for the key path (e.g. scale = 2.0**44: sigma_w about 0.005, so 0.5 is 100 sigma), or encrypt fewer slots and derive the bound with slot_tail.
- **R2-2** test_bindings.py:78-81. Severity: bug (F9). Error in: TEST.
  - **What is wrong:** the second-engine `decrypt_key(...)[:2] == [1, 2]` rounds 2 slots at the same sigma_w. It fails with 2 x 8.5e-7 = 1.7e-6, which is 17 times the budget.
  - **Fix:** same as R2-1. This engine can use the larger scale too.
- **R2-3** test_bindings.py:111-112. Severity: weak (F9). Error in: TEST.
  - **What is wrong:** tau = accusation_threshold(M = 3000, n = 3, 1e-6, 1) = 0.102, and the innocent std is sqrt(1.125/3000) = 0.0194. So tau is 5.27 sigma, and P(either of 2 innocents > tau) = 1.4e-7 (Gaussian; slightly more with the score's excess kurtosis). That is over budget, and there is no F9 comment.
  - **Fix:** use eps = 1e-7. tau is then 5.64 sigma, P = 1.7e-8, and the leaker scores 1 against 0.109. Add the derivation comment.

## engine/python/tests/test_calibration.py (slow)
No findings.
- **Spread tolerance:** sqrt(3/(4n)) is sound. Scores in one record share the residual and e1, so they are conditionally i.i.d. given a per-record variance A_r. The relative variance of A_r is about 2/M. With 50 records and n = 9950, the effective kurtosis is about 3.4, below the assumed 4.
- **Poisson bound:** the expected count is about 0.07. The model's Gaussian tail understates the real one by about 1.1-1.2x (excess kurtosis 10.75/M, and A_r mixing), so the real chance of exceeding k = 4 is about 4e-8, still within budget.

## middleware/tests/stat_bounds.py
- **R2-4** stat_bounds.py:5-6. Severity: comment. Error in: TEST.
  - **What is wrong:** "a test run has fewer than ten such assertions, so a run fails by chance less than once in 10^6" is false. `test_client.test_layout_carries_a_small_watermark` alone makes 16 (4 users x 2 axes x 2 bounds), and test_corpus, test_trace and test_broadcast add more.
  - **Fix:** state the per-assertion budget only, or give the real count and per-run probability.
- **Checked and correct:**
  - two_sided_z.
  - rel_std_of_std (delta method; kurtosis 1.8 for uniform values).
  - slot_tail's model and integration: Gamma(l, 1/l) density, erfc(t/(sigma*sqrt(2v))). Against a 200,000-step reference integral up to v = 40, the relative error is below 1e-11 for t/sigma = 2 to 15, so vmax = 10 and 1,500 steps are enough.
  - max_abs_bound's bisection.
  - binomial_bound: it returns the smallest k with P(X > k) <= prob.
- **Note for round 3:** rel_std_of_std assumes independent values. Slots that share a user key and a slot index across blocks are correlated (see R1-1). Callers that pool a 2-block document (e.g. the 1,224-value standard document) understate the spread slightly.

## middleware/tests/test_stat_bounds.py
- **R2-5** test_stat_bounds.py:55 (`assert slot_tail(max_abs_bound(1.0, 1000), 1.0) * 1000 <= 1e-7 * 1.001`). Severity: weak. Error in: TEST.
  - **What is wrong:** this re-asserts the bisection's own loop invariant, so it can fail only if 50 sigma is too low a starting bound. It does not test what callers rely on: slot_tail's accuracy at the 8-11 sigma where max_abs_bound operates (the simulation checks only t = 2 and 3 sigma).
  - **Fix:** compare slot_tail at e.g. t = 8 and 10 with a finer, wider reference integration (as above), or with a closed form for a known case.
- Otherwise correct: test_binomial_bound's four expectations match Binomial(10, 1/2), and the seeded simulations are deterministic.

## middleware/tests/conftest.py
No findings.
- text_document gives M = 2·pages·(lines+1) = 1224, as stated (Td 72 740, 49 x "0 -13 Td", Tm e/f per page).
- round_operands passes v.value (the operand's own unit, as rewrite_signal requires).
- The other builders do what their docstrings say.

## pyproject.toml (pytest configuration)
No findings.
- The `slow` marker is registered, and `addopts = ["-m", "not slow"]` is overridden by a later `-m slow` or `-m ""` as documented.
- The 7 slow tests are the expected ones: test_calibration x2, test_corpus reportlab-integer x3, test_stat_bounds x2.
