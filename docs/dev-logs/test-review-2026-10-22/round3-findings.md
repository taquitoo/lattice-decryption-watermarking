# Round 3 (final) findings: middleware tests

All findings are errors in the TEST. I found no engine or middleware bugs.
- Fast tier in the review worktree: `uv run pytest -q middleware/tests`: 118 passed, 5 deselected.
- Reference value: sigma_w at the test parameters (N = 2048, Delta = 2^40), measured over 3 setups x 20 users x 10 records, is 0.0823 (0.0826, 0.0822, 0.0821).
- Findings that concern accusation thresholds / c_max are marked **[threshold-related]**.

## test_signal.py
No findings. Every expected value checks out: units, chains, offsets, C7 decimals, rewrite semantics, and moved == [6, 8].

## test_payload.py
- **R3-1** test_payload.py:30-41 (`test_tampering_is_detected`). Severity: weak. Error in: TEST.
  - **What is wrong:** each case asserts only `pytest.raises(ValueError)`. All four tampered regions are also covered by AES-GCM, which takes everything before C_syn as associated data, or are rejected by the parser. So the test still passes if `Payload.verify` stops checking a tampered payload; it never shows that the signature is what catches it.
  - **Example:** byte 30 is the lowest byte of the header's `scale` double. Without the signature check, the user key still loads (keys ignore Delta) and the GCM tag fails instead.
  - **Fix:** `match="signature"`. decrypt_document verifies first, so that is the expected error for every case.

## test_credential.py
No findings.

## test_store.py
- **R3-2** test_store.py:34-44 (`test_users_are_listed_without_loading_keys`). Severity: weak. Error in: TEST.
  - **What is wrong:** nothing checks the property in the name. user_ids() and user_count() could load every key and the test would still pass.
  - **Fix:** monkeypatch the engine's `load_user_key` (or `Store.user_key`) to raise, then call `user_ids()` and `user_count()`.
- Otherwise no findings: modes, symlinks, the concurrent add_user and the writable-store refusal are all sound.

## test_client.py
- **R3-3** test_client.py:55-67. Severity: comment. Error in: TEST.
  - **What is wrong:** the comment says "sigma_w = 0.0835 at these parameters"; it is 0.0823. It also says the sample std varies by "~2.5%", and `rel_std_of_std(len(shifts))` uses n = 4,740 words. But the 8 words of a line share their Td's watermark value, so each axis has only 612 independent values (12 pages x 51 positions). The real relative spread is 3.1% (Z x 3.1% = 17%); the test uses Z x 1.1% = 6%.
  - **Effect:** none. The bound stays safe because the max_abs_bound count, 8 x 4,740, is equally inflated. Computed P(failure) is about 4e-10 per check.
  - **Fix:** correct the comment, and use the number of distinct line positions for n and for the count.

## test_broadcast.py
- **R3-4** test_broadcast.py:132-139. Severity: weak (F9). Error in: TEST. Next to the threshold rewrite, though it is not a threshold check.
  - **What is wrong:** `max(abs(s) for s in others) < Z * 0.011` is a two-sided bound over 3 innocent users: 3 x 1e-7 = 3e-7.
  - **Also:** the std constants 0.010 and 0.011 come from 150 runs. Their own relative uncertainty is about 5.8%, so Z x 0.010 may be only about 5.0 true sigma, which is about 2.5e-7 for the leaker bound.
  - **Fix:** use two_sided_z(CHECK_FAILURE / 3) for the innocent bound, and add a margin for the estimated std (e.g. scale it by 1 + Z x rel_std_of_std(150)), or re-measure with more runs.
- `accused == []`: fine. The leaker needs 6.6 std to reach the threshold.

## test_trace.py
- **R3-5** test_trace.py:40, 54, 68, 76, 113, 259, 288 (every `accused == [user]` / `sorted(accused) == [...]` at the default epsilon = 1e-6). Severity: weak (F9). Error in: TEST. **[threshold-related]**
  - **What is wrong:** with n = 4 and M = 1,224 (M_op = 810), the threshold in each domain (epsilon/2) is 5.43 innocent sigma (sqrt(1.125 c/M)). So a single-leaker trace accuses one of its 3 innocents in either domain with 6 x 2.8e-8 = 1.7e-7, more with the scores' excess kurtosis. The c_max = 2 coalition trace (2 innocents) is about 1.1e-7.
  - **Scale:** this file runs about 12 such traces, so about 2e-6 per run, and none has a derivation.
  - **Fix:** pass a small epsilon in these tests (e.g. epsilon = 1e-9: innocents at about 6.5 sigma, while the leaker still scores 1 against tau of about 0.2). Or derive the bound under the new per-trace threshold.
- **R3-6** test_trace.py:262-289 (`test_trace_holds_one_batch_of_keys_at_a_time`). Severity: weak (regression undetected). Error in: TEST.
  - **What is wrong:** only the `Batch` wrapper list is weak-referenced. `_trace` builds its own `keys` list holding the same UserKey objects. If trace.py dropped `keys` from `del batch, keys`, the Batch would still be collected and the test would pass, while a whole batch of keys (2 MB each in production) stayed alive into the next load.
  - **Fix:** track the keys themselves, e.g. with a weakref-able wrapper around each UserKey, or by counting live UserKey objects through gc.get_objects().
- Checked and correct:
  - `test_rounding_to_the_original_grid_erases_the_watermark`: the 2X binomial argument, the sigma upper bound and the exact operand identity are sound.
  - Operand count: m_op = 1980²/5900 = 664.5, within 2% of 2000/3.
  - Candidate epsilon sharing and the several-documents test: alice scores 0.5 against tau 0.168; innocents are at about 8 sigma.

## test_cli.py
No findings. The ACCUSED-line checks only look at the first line, so with 2 users they cannot fail because of an innocent; the unrelated-noise trace is deterministic in effect.

## test_corpus.py
- **R3-7** test_corpus.py:106-114 (`test_a_leaked_copy_is_traced_to_its_user`, fast-tier documents with small M). Severity: bug (F9; far over budget). Error in: TEST. **[threshold-related]**
  - **What is wrong:** lualatex-a0 (M = 56) and xelatex-cjk (M = 82) are in WATERMARKED (signal_count > 50). At small M an innocent score is a heavy-tailed ratio.
  - **Monte Carlo** (2e7 draws of the slot model, Gamma(8, 1/8) variance mixture, at tau = z/sqrt(M), epsilon/2, n = 4): P(innocent > tau) = 7.5e-7 at M = 56 and 3e-7 at M = 82. The Gaussian model gives 2.8e-8.
  - **Per assertion:** with 3 innocents and 2 domains (the operand domain has an even smaller M_op), `accused == ["bob"]` fails with about 2-5e-6 per run for these two documents. latex-article and the others with M >= 300 are at about the R3-5 level.
  - **Fix:** for small-M documents, use a much smaller epsilon, or assert only `"bob" in accused`, as the scan test does (TODO "Small documents"). Or raise the WATERMARKED cut-off to an M where the Gaussian tail holds.
- **R3-8** test_corpus.py:117-141 (`test_large_operand_units_shift_by_points_not_units`). Severity: weak (F9). Error in: TEST.
  - **What is wrong (1):** the center 0.0835 is 1.5% above the measured sigma_w of 0.0823.
  - **What is wrong (2):** the window is a symmetric delta-method window. For the 44-value `unit` group the sample variance is right-skewed: a chi-square with about 37 effective degrees of freedom, from 2n/(kurtosis - 1). The upper limit 0.0835 x 1.62 = 0.135 pt is (0.135/0.0823)² = 2.69 x the variance. Wilson-Hilferty gives P = 1.5e-7, over budget.
  - The 250-value `large` group is about 7e-8, within budget.
  - **Fix:** center on the measured 0.0823. For the unit group, use a chi-square quantile bound at 1e-7 per side, or a looser upper bound (the check only needs to rule out shifts 8-40 times larger).
- Otherwise no findings: manifest pinning, split/inject, the Form XObject reuse and the scan test are sound.

## Not findings (checked)
- test_signal's rewrite_signal float test is deterministic: the digits computed for each value have no trailing zero.
- The test_payload parser cases match the 54-byte `<4sHIIqdd16s` header.
- The test_credential cases match the 6-byte magic/version layout.
