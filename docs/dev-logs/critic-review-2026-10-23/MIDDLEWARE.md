# Critic review: middleware tests (worktree build/wt-merge, branch test/merge, staged)

Scope: middleware/tests/* and the pytest configuration. Every finding below was confirmed by reading the code, by a computation, or by a probe or mutation run. The probe scripts (probe_*.py, and mut/ for the store mutation) were run from the reviewer's scratch directory and are not kept in the repository. Line numbers refer to the staged files before the fixes, which are logged in `docs/dev-logs/test-merge-2026-10-23.md`, "Critic review (middleware) fixes".

Baseline: `uv run pytest -q middleware/tests` gives 182 passed and 8 deselected in 15 s. Every fast test takes under 0.75 s, so the tiers are right.

Numbers used throughout:
- The standard document has 1,224 values. At N = 2048 a block holds 1,024 slots, so it is **2 blocks**: c_sig is 296 KB and c_key 148 KB.
- The per-trace threshold is τ = D·√(2 ln(n/ε)) (A15). D is the exact standard deviation of an innocent score when the sampler spread equals s. So the realistic chance that one innocent crosses τ in one domain is Q(√(2 ln(n/ε))), not ε/n.

---

## test_payload.py

### C-M1 — test_payload.py:244 — bug (flaky, F9) — error in the TEST
- **What is wrong:** `assert b"%PDF" not in blob` looks for a 4-byte pattern in about 445 KB of ciphertext.
  - The c_key and c_sig bodies are uint64 coefficients below q ≈ 2^58: bytes 0–6 of each word are close to uniform, and byte 7 is 0–3.
  - About 222,000 windows can therefore hold "%PDF", each with probability 2^-32.
- **Failure probability:**
  - probe_clear.py measured the byte distribution per position in three real payloads. The expected number of matches, i.e. the chance per run, is **5.5–6.3e-5**. That is about 600× the F9 budget, and the largest single chance-failure source in the suite.
  - `b"/Font"` on line 246 is about 2e-7 per run, also over budget.
  - The other patterns (9 bytes or more) are below 1e-16.
- **Fix:** use only long patterns, which carry the same information:
  - the Syntax PDF's first 64 bytes (`syntax[:64]`), or `b"%PDF-1."` plus the bytes that follow it in the Syntax;
  - `b"/Type /Font"`, or simply `b"/BaseFont /Helvetica"`.

  Keep each pattern at 8 bytes or more: an 8-byte pattern has chance about 445e3 × 2^-64 ≈ 2e-14.

## test_corpus.py

### C-M2 — test_corpus.py:112-125 (`test_a_leaked_copy_is_traced_to_its_user[lualatex-a0]`) — bug (F9) — error in the TEST
- **What is wrong:** `assert ("bob" in result.accused) == (min(thresholds) < 1)` is called "deterministic". It is not.
  - Bob's score is 1 + δ, and the assertion fails whenever τ falls between 1 and 1 + δ.
  - lualatex-a0 (M = 56, no chains) has τ close to 1. probe_corpus_identity.py, 300 runs at SMALL_CONFIG, n = 4, ε = 1e-7:
    - min τ = 0.848 ± 0.077, and 2.3% of runs have τ > 1;
    - the density of τ at 1 is about 0.74 (Gaussian fit) to 1.1 (empirical);
    - E|S_bob − 1| = 5.9e-7.
  - So P(failure) ≈ density × E|δ| ≈ **4–7e-7 per run**, 4–7× the budget.
  - xelatex-cjk (τ = 0.71 ± 0.06) and every document with M ≥ 200 are far from 1 and are fine.
- **Also wrong:** the comment says the leaker scores 1 "up to e_sys / Delta". The deviation comes from the C7 write rounding (see C-M10).
- **Fix:** test the identity outside a guard band:
  - assert `abs(result.scores["bob"] - 1) < 1e-4`, and the same for `operand_scores` when present;
  - then assert `"bob" in accused` if `min(th) < 1 - 1e-4`, and `"bob" not in accused` if `min(th) > 1 + 1e-4`.

  A run lands inside the band with probability about 2e-4, and is then simply not checked.

## test_broadcast.py

### C-M3 — test_broadcast.py:245-260 (`test_dither_offsets_are_fresh_and_not_stored`) — weak (cannot fail) — error in the TEST
- **What is wrong:** the test looks for the dither offsets d by recomputing them as `original − clean`, packs them as f64, and searches the stored files for those bytes.
  - (clean + d) − clean is not d bit for bit: with clean = 72 or 740, the low bits of d are lost to rounding.
  - So the bytes searched for are never the bytes a leaking implementation would store.
- **Probe:** probe_dither.py stores the exact d as f64. In 1,000 of 1,000 trials the test's pattern is **not found**. A regression that writes d to the store (for example a `dither.bin`, or d in meta.json) passes the test.
- **Fix (either):**
  - monkeypatch `random.SystemRandom.uniform` in `ldw.broadcast` to record the exact d it returns, then search every stored file for those exact f64 bytes and for their `repr()` text;
  - or use a document whose first Signal values are 0, where (0 + d) − 0 = d exactly.

### C-M11 — test_broadcast.py:194-196 and 213-218 — comment — error in the TEST
- **Line 194-196:** "the standard one (M = 1,224) leaves the leaker only 1.36 +- 0.125 times its threshold (20 runs)" disagrees with DECISIONS.md A15/C9 and the merge log: 1.34 ± 0.16 over 150 runs, min 0.97, 1 miss. That measurement is the stronger reason for the larger document; cite it.
- **Line 217:** "7.6 std even if the std estimated from 200 runs is 5% low (F9)". 5% is one standard error of a 200-run standard deviation (rel_std_of_std(200) ≈ 5%). An F9 allowance is Z of them, 27%, which gives 1.32 / (0.165 × 1.27) ≈ 6.3 std. The conclusion still holds; restate it with that number.

## test_store.py

### C-M4 — test_store.py:128-154 (`test_modes_do_not_follow_the_umask`); also test_cli.py:104-109 — weak (regression undetected, D6) — error in the TEST
- **What is wrong:** umask 000, 022 and 077 never remove owner bits. `open(…, 0o600)` and `mkdir(…, 0o700)` already yield 0600 and 0700 under all three.
  - So removing the `os.fchmod(fd, 0o600)` in `_write_private`, or the `os.chmod(path, 0o700)` in `_mkdir_private`, leaves every parametrization green.
  - Those two calls are the only reason the D6 text can say "whatever the umask".
- **Mutation (mut/):**
  - with both calls removed, umask000, 022 and 077 and `test_secrets_are_private` **pass**;
  - an added `umask277` case **fails** (PermissionError while writing users/ann.key);
  - unmutated, the umask277 case passes.
- The CLI's `add-user -o` test uses the same `_write_private`, only under umask 022.
- **Fix:** add 0o277 (or 0o200 and 0o377) to the parametrization.

## test_trace.py

### C-M5 — test_trace.py:127-136 (`test_candidate_traces_share_epsilon`) and 139-153 (`test_no_accusation_lists_the_candidates_tried`) — weak (F9, no derivation) — error in the TEST
- **What is wrong:** these assertions run at the default ε = 1e-6 and have no F9 comment.
  - `shared = trace_document(s, leak, epsilon=1e-6)` raises "against 2 stored documents" if anyone is accused in the wrong candidate's trace: ≤ 5e-7 by the A15 bound.
  - `isinstance(result, NoAccusation)` and `named.accused == []` each fail if any user is accused: ≤ 1e-6 each.
- **Realistic size:** under the Gaussian score model (spread exactly s; probe_eps.py) these are 3.4e-8, 6.9e-8 and 7.0e-8. They are inside the budget only because the bound is slack, which no comment states, and A15 warns that the slack shrinks if the sampler spread is above s.
- **Superseded claim:** the round-3 review's "deterministic in effect" (said of the CLI's unrelated-noise trace) held under the old fixed threshold. With the per-trace threshold, D scales with the residual, so the noise no longer makes an innocent crossing negligible.
- **Fix:**
  - pass `epsilon=CHECK_FAILURE` to the NoAccusation trace and to the named trace;
  - in the share test, use `epsilon=2 * CHECK_FAILURE` for `shared` and `CHECK_FAILURE` for `alone`, and adjust the `shared.epsilon` assertion to match.

### C-M7 — test_trace.py:391-411 (`test_accused_users_are_listed_best_first`) — weak — error in the TEST
- **What is wrong:**
  - `assert result.accused == sorted(result.accused, key=…)` and `set(result.accused) <= {…}` both pass when `accused == []`, so the test passes if nobody is accused.
  - The margin it recomputes gives the same order as sorting by absolute score. probe_order.py, 5 runs: the scores are alice 1.33–1.35, bob 0.71–0.79, carol 0.47–0.58, against τ ≈ 0.30/0.37, and both orders are always alice, bob, carol. A regression that sorts by score, or by one domain only, is not detected.
- **Fix:**
  - Assert `result.accused[:2] == ["alice", "bob"]`. Bob is about 9 std above τ. Carol is only about 4 std above, so do not require her.
  - To test "the larger of the two domains", build a leak where the domains disagree. For example, add one user's watermark to absolute positions in a chain-free part, and another's to the operands only. Then assert the order the margins give.

### C-M9 — test_trace.py:199-203 (and test_client.py:55-56) — comment — error in the TEST
- **What is wrong:** both comments call the slots "independent" (here: "X ~ Binomial(M, …) (independent slots)"; in test_client: "612 independent values per axis"). The 1,224-value standard document is 2 blocks at N = 2048.
  - Slot j of block 0 and slot j of block 1 are decrypted with the same offset g.
  - probe_blocks.py (300 users, 40 slot pairs) measured their correlation at **RMS 0.28, max 0.58**. The noise floor is 0.058; for different slots the RMS is 0.056.
- **Effect:** negligible for both bounds.
  - test_client: about +1.7% on the variance of the sample variance, against a window with 1e-42 tails.
  - test_trace: pairs exceeding together add about 1e-10 at the binomial limit of 10. The max-shift bound is a union bound and needs no independence.
- **Fix:** say "200 of the values share a slot index across the two blocks and are correlated (about 0.25); the effect on this bound is negligible". Or note the caveat once, in stat_bounds.rel_std_of_std.

### C-M10 — test_trace.py:48-49 (and test_corpus.py:113-114) — comment — error in the TEST
- **What is wrong:** "The leaker's residual is its own watermark up to e_sys/Delta: the score is 1 to within ~1e-6". probe_score_dev.py, 40 runs:
  - |S − 1| from the raw `decrypt_signal` doubles (e_sys only) is 1.4e-8;
  - from the written copy it is 5.7e-7.

  The deviation is the C7 write rounding (a step of 1e-6 pt), about 40× e_sys.
- **Fix:** attribute the deviation to the C7 write step. This matters for C-M2, where it is the δ.

## test_cli.py

### C-M6 — test_cli.py:60-62 and 75-77 (`test_cli_trace_reports`) — weak (F9, no derivation) — error in the TEST
- **What is wrong:** the same pattern as C-M5, at the CLI's default ε = 1e-6:
  - The "a-ben" trace returns 1 if the wrong candidate accuses anyone: ≤ 5e-7 by the bound, about 3.4e-8 under the Gaussian model.
  - "No user accused." for the unrelated layout: ≤ 1e-6 by the bound, about 6.9e-8 under the Gaussian model.
- **Fix:** pass `--epsilon 1e-7` to both traces. The "tiny" trace is fine: by Cauchy–Schwarz D ≥ 1/√(χ²_M), so P(τ ≤ 1) ≤ P(χ²_2 > 2 ln(n/ε)) = ε/n = 5e-8. The same argument covers the corpus scan (2.5e-8).

## test_client.py

### C-M8 — test_client.py:74-77 — comment (stale σ_w) — error in the TEST
- **What is wrong:** "(0.50 pt seen 1 run in ~70)". Over the 8 × 612 slots:
  - at σ_w = 0.05: 8 × 612 × slot_tail(0.5, 0.05) = 1.2e-8, i.e. 1 run in 8e7;
  - at the former 0.0825: 1 in 225.

  Neither is 1 in 70. The bound the test now uses is 0.547 pt.
- **Fix:** drop the anecdote, or say "0.5 pt is 10σ: about 1e-8 over the 8 × 612 slots".

See also C-M9 for this file's "612 independent values". The rest of the file is sound:
- the σ window is right: ν = 515.4, tails 4e-45 and 4e-42 at 0.0501;
- the D8 ordering test (a `Recording` Engine) detects an engine built before `verify`;
- the /ID tests do what their docstrings say.

## test_signal.py

### C-M12 — test_signal.py:645-655 (`test_no_private_signal_name_is_used_outside_signal_py`) — weak — error in the TEST
- **What is wrong:** the pattern `\bsignal\._[A-Za-z]` matches only attribute access. `from ldw.signal import _walk` or `from .signal import _offsets` (for example, in trace.py) passes the C10 check. No such import exists today: grep finds none.
- **Fix:** also match `from (ldw)?\.?signal import .*\b_[A-Za-z]` (and `getattr(signal, "_`).

### C-M13 — test_signal.py:679-689 (`test_malformed_offsets_raise_value_error`) plus middleware/ldw/signal.py:287-296 — weak / CODE (low impact)
- **What is wrong:** the docstring promises that offsets "not a mapping of in-range indices to numbers" are a ValueError. `_offsets` accepts any string `float()` parses, and booleans. probe_offsets.py:
  - `{"0": "nan"}` gives extract → `[nan, 4.0]`;
  - `"inf"` and `"1e400"` give −inf;
  - `True` gives an offset of 1.0.
- **What the code then does:** `inject` writes the non-finite operand as a token that makes the instruction unreadable. The value drops out of the Signal silently: `signal_values` of the output is `[]`. That is the very case `rewrite_signal` rejects (C10).
- **Impact:** low. The manifest is authenticated (signed C_syn, or the store), so only a broadcaster bug or a store edit produces one.
- **Fix:**
  - in `_offsets`, reject non-finite values and non-numeric JSON types (bool, str);
  - in `inject`, raise on non-finite values, as `rewrite_signal` does;
  - add `{"0": "nan"}`, `{"0": "inf"}` and `{"0": True}` to the parametrization.

Otherwise test_signal is sound. Every expected value was recomputed: units, nested CTM/Matrix, chains, resets, offsets, the fingerprint lines, the C7 decimals and the rewrite semantics.

## pytest configuration (pyproject.toml)

### C-M14 — pyproject.toml `[tool.pytest.ini_options]` — weak (tier safety)
- **What is wrong:** `--strict-markers` is not set. A misspelled marker (`@pytest.mark.slwo`) only raises PytestUnknownMarkWarning, seen in a probe run, and the test silently lands in the fast tier (F8).
- **Fix:** `addopts = ["-m", "not slow", "--strict-markers"]`. Also consider `xfail_strict = true`: the coverage pass relied on strict xfails, and only per-test `strict=True` enforces them now.

## Duplicates (comment, optional)
Harmless overlaps, each a near-subset of another:
- test_payload `test_unsigned_payload_versions_are_rejected` (version 1) and `test_other_magics_and_versions_are_rejected` (version 3, magic);
- test_store `test_store_reopens_with_the_same_keys` and `test_reopening_keeps_the_master_key_and_caches_loaded_keys`;
- test_credential `test_credential_round_trip`'s bad-input loop and `test_each_credential_failure_is_named`.

Merging them would shorten the files. Not required.

## Files with no findings
- **conftest.py:** no findings. text_document gives M = 2·pages·(lines + 1). round_operands uses the operand unit. The SMALL_CONFIG comment's 9e-7 per slot at 0.0825 checks out.
- **stat_bounds.py:** no findings. two_sided_z, rel_std_of_std, slot_tail, max_abs_bound and binomial_bound were re-derived. The docstring's "well below 10^-5 per run" holds once C-M1 is fixed (today C-M1 alone is about 6e-5).
- **test_stat_bounds.py:** no findings. The simulations are seeded, and the deep-tail reference is independent of slot_tail.
- **test_credential.py:** no findings.
- **Recomputed without findings:**
  - test_trace's rounding test: the 2X binomial argument, z at CHECK_FAILURE/2 and the limit of 10 at σ ≈ 0.05; the exact operand identity; indices 10, 500 and 900 are chained Td x operands.
  - The batch-release weakref test: it catches a dropped `del`.
  - The ε split checks: exact threshold equalities.
  - test_corpus's χ²₃₇ window: 1.1e-9 and 3e-15.
  - test_cli's calibration bound: Z√2 × 2.41%.
