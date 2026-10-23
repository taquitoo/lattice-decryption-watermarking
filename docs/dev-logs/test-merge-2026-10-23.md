# Test merge log (2026-10-23, branch `test/merge`)

What this merge did: it put the test-review fixes (`test-review-2026-10-22/`, a diff against f1ecb1d) and the coverage pass's tests (`coverage-2026-10-22/`, a diff against af85894) onto c031353 (main plus the fixes for the coverage pass's code findings). It also added tests for those fixes and calibrated the test rings to σ_w = 0.05.

## 1. The review's fixes
`git apply -3` applied 11 of 13 files cleanly. There were two conflicts:
- **CLAUDE.md:** the per-trace text was kept. The review's "each with a fresh user" was carried over. Its "key path at Δ = 2^44" was dropped (see §4).
- **test_corpus.py:** the review dropped the `stat_bounds` import because its new σ window needs none of it. The per-trace branch had since added `CHECK_FAILURE`. The import now brings in `CHECK_FAILURE` only.

The review's findings that the per-trace branch had already handled (R1-4, R1-5, R2-3, R3-4, R3-5, R3-7) were in files the review had not touched. Nothing was re-applied for them.

## 2. The coverage tests
One file conflicted: **test_config.cpp**. Both sides were kept. The coverage pass's edge, default and q checks come before the CalibrateScale block. That block keeps the review's comment and its fresh user per record. The coverage pass's 1/Δ check used the user that the review had moved into the loop, so it now generates its own user.

Some files applied cleanly but conflicted in meaning:
- **test_scheme.cpp:** the review had cut the fixture to one `user` and moved the key path onto a separate engine. The coverage checks used `users[0..1]`, `keyBytes` and `keyCt`. The fixture now has two users (`user` = `users[0]`), and the key bytes are shared.
- **test_serialization.cpp:** `users[leaker]` became `user`, the review's single fixture user.

Possible duplicates were checked and kept, because each tests something the other does not:
- `test_store`: "listed without loading keys" monkeypatches the loaders. "Listed without reading any key" uses corrupt and unreadable key files.
- `test_bindings`: the old `PublicKey()` check is a subset of `test_no_object_has_a_python_constructor`. It was left in its original test.
- `test_serialization`: the older "σ/q named" checks are weaker than the coverage pass's exact-message check. They came from main, so they were left in place.

## 3. Tests for the fixes in c031353
- **Strict xfails removed:**
  - `test_every_method_documents_each_argument` now passes.
  - `test_malformed_offsets_raise_value_error` now asserts the message "malformed Signal manifest". It has three more cases: a negative index, a non-integer index and a non-numeric value.
- **`test_tracing`:** the brute-force `TraceDeviation` runs at N = 256 for 100 values (1 block) and 200 values (2 blocks). It asserts the closed form to 1e-9. Both match exactly: 0.000284992 for 2 blocks.
- **ε outside (0, 1):** `test_trace` passes 0, 1, 1.5, −1e-3 and NaN to `trace_document`. `test_cli` passes the same values to `ldw trace --epsilon=…`, which exits 1 with "epsilon must be in (0, 1)".
- **`test_payload`:** nonces of 0, 11 and 13 bytes and signatures of 0, 63 and 65 bytes. The full message is asserted.
- **`test_client`:**
  - A repeat decryption equals the first one byte for byte, and the trailer has an /ID.
  - A slow test decrypts twice 1.1 s apart, more than qpdf's clock resolution, and gets identical bytes. Checked: without `deterministic_id`, the same save differs after 1.1 s.
- **`bit_size` 13 at N = 2048:**
  - Python: `Engine(N=2048, bit_size=13)` raises ValueError with "no prime".
  - C++: `test_config` checks that bitSize 13 throws `invalid_argument` naming "no prime" and "bitSize = 13". The only candidate, 4097, is 17 × 241.

## 4. The test rings calibrated to σ_w = 0.05 (DECISIONS.md F9, revision)
- **The value:** `Engine.calibrate_scale(N=2048)` was run 2,000 times (`OMP_NUM_THREADS=1`).
  - Mean 1.8147e12, root mean square 1.8152e12.
  - One calibration spreads by 2.37%, and the standard error of the mean is 0.053%. Range 1.684e12–1.959e12.
  - The value is set to Δ = 1.815e12, the root mean square: σ_w is a root mean square.
  - The corrected Eq 13 gives 1.8145e12 (printed by `test_config`).
  - Measured at that Δ: σ_w = 0.0501 over 204,800 slots (10 setups × 20 records).
- **Where it is set:**
  - `kSmallScale` in `test_util.hpp`, used by `SmallConfig()`.
  - `SMALL_CONFIG` in `middleware/tests/conftest.py` and in `engine/python/tests/test_bindings.py`.
  - The population in `test_calibration.py`, whose scores do not depend on Δ.
- **The Δ = 2^44 key-path engines were removed** (`test_scheme.cpp` and `test_bindings.py` `KEY_CONFIG`).
  - At σ_w = 0.05 a slot misrounds with probability `slot_tail(0.5, 0.05)` = 2.54e-12.
  - Key-path slots in a full run of both tiers:
    - C++ `test_scheme`: 2 users × 1,024.
    - `test_bindings`: 3 × 1,024 + 2.
    - 36 `decrypt_document` calls × 32 (counted with a probe plugin).
    - 9 direct key decryptions in `test_payload` × 32.
  - That is about 6,560 slots, so the run fails by chance with probability 1.7e-8. The largest single check, `test_key_path_is_exact` (3,072 slots), fails with 7.8e-9.
  - Both are within F9, so the special engines are not needed. They tested nothing else: keys loading across Δ is covered by `test_objects_carry_their_engine_parameters`.
  - The key-path checks still cover all 1,024 slots, padding included. `test_scheme` prints its failure probability.
- **Bounds and constants re-derived:**
  - **`test_client` σ window:**
    - Measured σ_w is 0.0501 (was 0.0825).
    - The window is 0.03–0.0725, ratios 0.6 and 1.45. Under χ²₅₁₅/515 its tail probabilities are 8e-45 and 1.4e-42.
    - The max-shift bound already follows the measured σ.
  - **`test_corpus` σ window:** 0.4–2 × 0.05. The χ²₃₇ tails are unchanged.
  - **`test_scheme` and `test_bindings` comments:**
    - |w| < 1 pt is 20σ: `slot_tail` = 9e-28 per slot.
    - The 2^41 engine has σ_w 0.041: 0.5 pt has `slot_tail` = 1.3e-15.
  - **`test_serialization`:** the comment on the master-key noise is now 2.5e-8 pt per slot.
  - **`test_trace`, rounding to the grid:**
    - The off-by-one operands occurred in 21 of 300 runs at 0.0825. At 0.05 they occurred in 0 of 300 runs, and the binomial limit is now 8–12.
    - So that the concentrated-residual trace still runs on every run, the test now adds one unit to three operands (indices 10, 500, 900) and asserts that no innocent user is accused (ε = 1e-7).
    - The "no watermark" branch is kept.
  - **`test_trace`, rounding to 0.1:** re-measured over 100 runs.
    - The leaker's operand score is 0.853 ± 0.010 and the threshold 0.201 ± 0.005; the ratio is at least 3.99.
    - The docstring said about 0.9 vs 0.17.
  - **`test_broadcast` dither** (rounding a dithered copy to whole units):
    - At σ_w = 0.05, the 1,224-operand document gives a ratio of 1.34 ± 0.16 over 150 runs (min 0.97, 1 miss), under 3 std. The margin grows as √M.
    - The test now uses `text_document(pages=36)`, 3,672 operands. Over 200 runs (4 stores): the operand score is 0.056 ± 0.004, and the ratio to the threshold is 2.32 ± 0.165 (min 1.93), 8.0 std above 1. The absolute domain stays at 0.35 ± 0.18 and does not accuse.
    - The dither shift check's tolerance falls to about 0.7% with the larger document.
  - **Engine statistical checks at N = 2048:**
    - `test_tracing` and `test_config` use ratios that do not depend on σ_w (S/D, calibrations against each other, 1/Δ).
    - `test_scheme`'s e0 and s checks do not involve Δ. Nothing else needed changing.
- **Documents updated** to the new numbers:
  - DECISIONS.md A15 "Checked" and C9 "Limitation lifted": the dither ratios.
  - TODO.md and CLAUDE.md.

## 5. Results (2026-10-23, host, Release)
- `ctest -L fast`: 5/5 pass, about 8.5 s run one after another (config 21 checks, scheme 29, tracing 31, serialization 42, production 9). `ctest -L slow`: statistics passes in about 23 s.
- `uv run pytest`: 202 passed in about 15 s. `uv run pytest -m slow`: 10 passed in about 67 s.
- The fast tiers were run 3 times; all passed. `pre-commit run --all-files` is clean.
- Not run: the evaluation (no code under evaluation changed), coverage.

## Critic review (middleware) fixes
The review is in `docs/dev-logs/critic-review-2026-10-23/MIDDLEWARE.md`. All 14 findings were checked against the code and accepted; each was fixed as below.

- **C-M1 (`test_payload`, short patterns in ciphertext): agreed.** `b"%PDF"` (6e-5 per run) and `b"/Font"` (~2e-7) can turn up by chance in the ~445 KB of near-uniform c_key/c_sig bytes. Now every pattern is at least 8 bytes: `syntax[:64]` instead of `%PDF`, `/BaseFont` instead of `/Font` (chance ≤ 2e-14 at 8 bytes; the derivation is in a comment).
- **C-M2 (`test_corpus`, leaker identity near τ = 1): agreed.** The test now asserts |S_bob − 1| < 1e-4 in each domain (the deviation is ~6e-7, from the C7 write step), and then that bob is accused if min τ < 1 − 1e-4 and not accused if min τ > 1 + 1e-4. A τ inside the band (~2e-4 of lualatex-a0 runs) is not checked, so the assertion cannot fail by chance. The comment now attributes δ to C7, not e_sys.
- **C-M3 (`test_broadcast`, dither offsets not stored): agreed.** `random.SystemRandom` is replaced by a subclass that records the exact d it draws. The test checks that one d is drawn per value and searches every stored file for the first 16 offsets of each encryption as `<d`, `>d` and `repr()` text. Verified with a mutation of `broadcast.py` that writes the exact d to `documents/<id>/dither.bin`: the test fails (the old one passed in 1,000 of 1,000 probe trials). The mutation was reverted.
- **C-M4 (`test_store`/`test_cli`, umask cases that cannot fail): agreed.** `umask277` was added to `test_modes_do_not_follow_the_umask`, and `test_add_user_writes_a_private_credential_once` is parametrized over umask 022 and 277. Mutations: with the `os.fchmod` in `_write_private` removed, both umask277 cases fail; with the `os.chmod` in `_mkdir_private` removed, the store case fails (the CLI case writes into an existing directory). On the real code all cases pass.
- **C-M5 (`test_trace`, candidate traces at ε = 1e-6): agreed.** The shared trace runs at ε = 2·CHECK_FAILURE (it raises if the other candidate accuses: ≤ ε/2 = 1e-7), the named one at CHECK_FAILURE, and the `NoAccusation` and named traces of the unrelated layout at CHECK_FAILURE, each with a comment. The comment notes that the bound does not rely on the noise, since the per-trace threshold scales with the residual.
- **C-M6 (`test_cli`, traces at ε = 1e-6): agreed.** The "a-ben" and unrelated traces pass `--epsilon 1e-7`, with a comment. The "tiny" trace already did.
- **C-M7 (`test_trace`, order test that passes with nobody accused): agreed.** The real-leak test now also asserts `accused[:2] == ["alice", "bob"]` (alice ~1.34, bob ~0.75 vs τ ≈ 0.30/0.37, 8–9 score std apart; carol, ~4 std above, is not required). New `test_accusation_order_takes_the_larger_domain_margin` replaces the store's engine by a stub (`trace_threshold` 1, `trace_scores` fixed per user and domain) so that the absolute, operand, sum and max orders all differ, and asserts the max order (carol, alice, bob, dave). It is deterministic. Mutations: sorting by the sum of the two ratios, or by the absolute ratio alone, fails it.
- **C-M8 (`test_client`, "0.50 pt seen 1 run in ~70"): agreed.** Replaced by "0.5 pt is 10σ: about 1e-8 over the 8 × 612 slots".
- **C-M9 (`test_trace`, `test_client`, "independent" slots): agreed.** Both comments say that the 1,224 values are two blocks at N = 2048 and that values sharing a slot index across blocks are correlated (about 0.25), with the negligible effect on each bound.
- **C-M10 (`test_trace`, "up to e_sys/Delta"): agreed.** The deviation is attributed to the C7 write step (1e-6 pt; e_sys alone gives ~1e-8). Fixed in `test_corpus` as part of C-M2.
- **C-M11 (`test_broadcast` comments): agreed.** The 1,224-operand margin now cites 1.34 ± 0.16 over 150 runs (min 0.97, 1 miss; A15, C9). The F9 allowance is Z standard errors of a 200-run std (27%), which gives 6.3 std above 1, still > Z.
- **C-M12 (`test_signal`, private-name scan): agreed.** The pattern also matches `from ldw.signal import … _x`, `from .signal import … _x` and `getattr(signal, "_…")`. The test checks the pattern against probe strings (built so that the test file itself still passes the scan) and checks that a public import does not match. No such import exists today.
- **C-M13 (`signal.py`, malformed offsets): agreed, code fixed.** `_offsets` accepts only JSON numbers (an int or float, not a bool or str) that are finite and fit a float. Anything else raises "malformed Signal manifest offset …". `inject` raises "Signal value i: x is not finite" on a non-finite operand, as `rewrite_signal` does. `test_malformed_offsets_raise_value_error` gained "nan", "inf", "1e400", "1024" (strings), True, None, NaN, −inf, 10**400 and a JSON-parsed 1e400. It now checks `extract` and `inject` both. New `test_inject_refuses_non_finite_values` covers NaN, inf and −inf. Recorded in DECISIONS.md C3 ("Manifest validation").
- **C-M14 (pytest config): agreed.** `addopts = ["-m", "not slow", "--strict-markers"]` and `xfail_strict = true`. The only markers in use are `slow` (registered) and `parametrize`. A probe with `@pytest.mark.slwo` now fails at collection. DECISIONS.md F8 and CLAUDE.md were updated.
- **Duplicates (optional):** left as they are; they are harmless.
- **Docs:** CLAUDE.md test descriptions (umask 277, malformed manifests, order by margin, strict markers, 218 fast tests), DECISIONS.md C3 and F8, and `docs/dev-logs/README.md` (the new `critic-review-2026-10-23/` directory).
