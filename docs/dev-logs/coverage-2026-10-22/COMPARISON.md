# COMPARISON: spec requirements (BOB) vs current tests (ALICE)

Worktree `build/wt-coverage` (branch `test/coverage`, base af85894). Uncommitted, nothing pushed or stashed. Every test I added is behind a public API, except the white-box C++ checks. Those read key and ciphertext structs, which are public in `engine.hpp`. No production code was changed.

Status legend:
- **C**: covered before this work.
- **C+**: covered, and I added a test for a missing edge.
- **ADD**: not covered, and I added a test.
- **P**: partially covered, and the rest is not tested (see the cases).
- **N**: not covered, and no test was added (see the cases or "No action").
- **U**: the spec does not define the behaviour, or it cannot be tested without production changes.
- **M**: a meta or infrastructure rule.
- **—**: Bob's item points at other items.

Counts: 280 B-items (BOB has no B-47). Of these, 115 were covered before (C), 69 were covered and got an extra edge test (C+), and 71 got new tests (ADD), so 255 are now covered. 1 is partial (P) and 6 are not covered by tests (N): evaluation-level or research items. 3 are undefined (U), 12 are meta (M) and 3 are references (—).

## (a) Mapping B → A

| B | A-items | Status | Note / test added |
|---|---|---|---|
| B-1 | A-16 (small config only) | ADD | test_config "PKEConfig defaults"; test_bindings::test_defaults_are_production_and_keyword_only |
| B-2 | — | ADD | test_config "q is a single 58-bit prime"; test_production same at N = 2^15 |
| B-3 | A-1 | C | |
| B-4 | A-2 | C | |
| B-5 | A-3 | C | |
| B-6 | A-4 (61 only) | C+ | bitSize 12 rejected, 14 and 60 accepted. 13 throws an OpenFHE error: Code finding 2 |
| B-7 | A-5 (1000) | C+ | 0, 1 and −1024 rejected, 2 accepted |
| B-8 | A-6 (0) | C+ | negative σ |
| B-9 | A-7 | C | |
| B-10 | A-8 (0) | C+ | negative scale |
| B-11 | A-11, A-12, A-13 | C | |
| B-12 | A-11 | C | Setup's internal width check cannot fail through the public API (logic_error). The observable part is covered |
| B-13 | A-16 | C+ | test_production: 16,384 slots |
| B-14 | A-15 (> 1191 only) | C+ | test_production: MaxAbsValue == q/2/Δ − 1 exactly, in (1266, 1268); Python test_properties_match_their_definitions |
| B-15 | A-19 (> 0) | ADD | test_tracing (≈6.94e6 = SPECTRAL_BOUND); test_production (2.72e7) |
| B-16 | — | ADD | test_config "Params() reports…" |
| B-17 | A-9 | C | |
| B-18 | A-10 | C | |
| B-19 | — | ADD | test_config "CalibrateScale ignores config.scale", "…rejects an invalid configuration" |
| B-20 | — | ADD | test_config "the watermark scales exactly as 1/Delta" |
| B-21 | — | ADD | test_statistics (slow) "CalibrateScale at production reproduces the default Delta" |
| B-22 | — | ADD | test_config "the corrected Eq 13 closed form matches…, the printed one does not" |
| B-23 | A-17 | C | slow |
| B-24 | — | ADD | test_statistics (slow) "slots beyond 0.15 pt follow the scale-mixture tail" |
| B-25 | A-215 (no scale check) | ADD | test_cli::test_cli_init_recalibrates_a_non_default_ring |
| B-26 | A-11 (a only) | ADD | test_scheme shapes of a, s, T |
| B-27 | — | ADD | test_scheme "a_0 is the constant polynomial 1" |
| B-28 | A-24 (implicit) | ADD | test_scheme "b − <a, s> is a small error e0, b + <a, s> is not" |
| B-29 | — | ADD | test_scheme "s has standard deviation sigma" |
| B-30 | A-24 (implicit) | ADD | test_scheme "<a, g_i> = 0 mod q" |
| B-31 | A-20 (indirect) | ADD | test_scheme "offsets are non-zero and two users' keys differ" |
| B-32 | A-18 | C | |
| B-33 | — | ADD | test_tracing "every component of the offsets is centered" |
| B-34 | — | ADD | test_scheme "copied keys decrypt like the original" |
| B-35 | — | ADD | test_scheme "keys and ciphertexts stay usable after their engine is destroyed" |
| B-36 | A-7 | — | |
| B-37 | A-44 (none) | ADD | test_scheme "slot k is the plaintext polynomial at zeta^(5^k)" (naive evaluation) |
| B-38 | A-28 | C | |
| B-39 | A-28 | C | |
| B-40 | — | ADD | test_scheme "Encrypt zero-pads…" |
| B-41 | A-40 | C | |
| B-42 | A-41 (no message, positive only) | C+ | test_scheme and test_bindings: index and value named, both signs |
| B-43 | — | ADD | test_scheme "values at ±MaxAbsValue decrypt … without wrapping" |
| B-44 | A-31 | C | |
| B-45 | A-31 | C | |
| B-46 | — | U | Case 7. The code already rejects NaN and ±inf (the message names them) |
| B-48 | — | ADD | test_scheme "c0 and e1 are 1 x l" |
| B-49 | — | ADD | test_scheme "two encryptions … differ in c0, c1 and e1" |
| B-50 | A-25, A-26 | C+ | master key added. Every user at σ_w 0.0835 violates F9: Case 1 |
| B-51 | A-26 | C | int type asserted in test_bindings::test_results_have_the_documented_types |
| B-52 | A-29..A-31 | C | |
| B-53 | A-31, A-32, A-45 | C | |
| B-54 | A-47 | C | |
| B-55 | A-28 | C | |
| B-56 | A-48, A-54 | C | the innocent-score checks are exactly this correlation |
| B-57 | — | ADD | test_scheme "…a fresh encryption gives the same user another watermark" |
| B-58 | A-69, A-70 (implicit) | ADD | test_scheme "decryption is deterministic" |
| B-59 | A-30, A-184 | C | |
| B-60 | A-34 | C+ | lengths 1, N/2, N/2 + 1, 3N/2 |
| B-61 | A-35 | C+ | same edges |
| B-62 | — | ADD | test_scheme "…blocks' results concatenated and truncated" |
| B-63 | A-42 | C+ | TraceScores, TraceDeviation and TraceThreshold (test_tracing); load (test_serialization, B-112) |
| B-64 | — | U | Case 7 (empty signal: EncryptSignal gives 0 blocks; the middleware refuses empty documents) |
| B-65 | A-82, A-186 | C | |
| B-66 | A-46 (by hand, argmax only) | ADD | test_tracing "TraceScores = <w, ExpectedWatermark> / <w, w>" |
| B-67 | — | ADD (reworded) | Bob's statement is wrong as written: S(αw) = S(w)/α. Tested: 1/α and 1/\|α\| scaling, and Δ-invariance (the A14 claim). See No action 1 |
| B-68 | A-47, A-195 | C | |
| B-69 | A-50 (1e-3) | C | tolerance: No action 2 |
| B-70 | — | ADD | test_calibration (slow): member spread for c = 4 |
| B-71 | A-54, A-57 | C | |
| B-72 | A-60, A-61 | C | |
| B-73 | — | ADD (1 block) | test_tracing brute force at N = 256. **Multi-block is wrong: Code finding 1** |
| B-74 | — | ADD | test_tracing scaling check |
| B-75 | A-53 | C | |
| B-76 | A-48, A-195 | C | |
| B-77 | A-49 | C | |
| B-78 | A-57, A-58 | C | slow |
| B-79 | A-207 (no innocent accused) | C+ | test_tracing: S/D std 1 for a residual on 4 values |
| B-80 | A-212 | C+ | engine-level M = 2 check in test_tracing (B-90) |
| B-81 | A-191 (dither only) | ADD | test_tracing "with added noise the deviation narrows…", "the leaker's score is σ²/(σ² + v)" |
| B-82 | — | N | evaluation X2 only: No action 4 |
| B-83 | A-62 (none) | ADD | test_tracing closed form and input errors; Python instance method |
| B-84 | A-59 | C+ | test_statistics (slow): mean ratio ≈ 1 within 1.4% at production |
| B-85 | A-209 | C | the middleware threshold equals trace_threshold exactly |
| B-86 | A-63, A-65 | C+ | TraceThreshold wrong length |
| B-87 | A-64, A-65 | C+ | TraceThreshold zero residual |
| B-88 | A-66 | C | implemented and tested, though Bob flagged it as unspecified |
| B-89 | — | ADD | test_tracing "scores come in the users' order; no users give no scores" |
| B-90 | A-212 | C+ | test_tracing "a leak of 2 values has a threshold above 1" (bound derived). M = 16 is not reliably > 1: No action 5 |
| B-91 | — | N | evaluation X3: No action 4 |
| B-92 | A-47 | C | |
| B-93 | A-69..A-74 | C+ | test_serialization: all 7 types re-serialize bit-identically |
| B-94 | A-69..A-73, A-21 | C+ | Python test_loaded_objects_trace_like_the_originals |
| B-95 | — | ADD | test_serialization header layout; ldw::Serialize writes the given params |
| B-96 | A-77 | C | |
| B-97 | A-78 (v1) | C+ | version 3 |
| B-98 | A-79 (1000) | C+ | tag length 65 |
| B-99 | A-82, A-87, A-90, A-91 | C+ | exact messages for N, q, base, σ and scale (C++); Python σ and q |
| B-100 | A-86, A-87 | C | |
| B-101 | A-88 | C | |
| B-102 | A-89 (2Δ) | C+ | Δ differing in the last bit (nextafter) |
| B-103 | A-83, A-85 | C | |
| B-104 | A-81 (half) | C+ | empty blob, sampled prefixes, trailing byte |
| B-105 | A-96 | C+ | coefficient q − 1 accepted |
| B-106 | A-93, A-94 | C | |
| B-107 | A-95 | C | |
| B-108 | — | ADD | byte-flip fuzz. Header bytes are all rejected; a declared length within the same block count loads (No action 6) |
| B-109 | — | ADD | fuzz: 300 flips, only invalid_argument or a load |
| B-110 | A-75 | C | |
| B-111 | A-97 (none) | ADD | test_serialization "loaded polynomials are in EVALUATION format on the engine's ring" |
| B-112 | — | ADD | test_serialization "a signal blob whose length and block count disagree is rejected" |
| B-113 | A-16 | C+ | defaults, positional TypeError |
| B-114 | A-2, A-5, A-105 | C | |
| B-115 | A-99 (PublicKey only) | C+ | all six classes |
| B-116 | A-74, A-27 | C+ | loaded objects in trace_scores |
| B-117 | A-101 | C | |
| B-118 | A-102, A-103 | C+ | σ and q object mismatches |
| B-119 | A-104 | C | |
| B-120 | A-80, A-82, A-87, A-89 | C | |
| B-121 | — | ADD | test_to_bytes_writes_the_parameters_the_object_carries |
| B-122 | A-98 | C | |
| B-123 | A-26 (list ==) | ADD | test_results_have_the_documented_types |
| B-124 | A-16, A-19, A-107 | C+ | max_abs_value formula, offset_sigma range, accusation_threshold instance, calibrate_scale static |
| B-125 | A-41 | C+ | too many values; index named |
| B-126 | A-100 | C | |
| B-127 | A-106 | C+ | py.typed ships |
| B-128 | — | ADD / finding | docstrings present and the raw-doubles warning tested. Undocumented `data` argument of load_*: xfail, Code finding 4 |
| B-129 | — | M | not a pytest concern (CI/manual) |
| B-130 | A-109, A-113, A-114 | C+ | test_signal::test_only_translations_are_signal (TL, ', ", TJ, path, /Matrix) |
| B-131 | A-108, A-115 | C | |
| B-132 | A-116, A-117 | C+ | nested Form XObjects |
| B-133 | A-121 (none) | ADD | test_annotation_appearances_are_untouched |
| B-134 | A-118 | C | |
| B-135 | A-110 | C+ | no original value anywhere in the Syntax |
| B-136 | A-183 (copies) | C+ | split and inject write no metadata |
| B-137 | A-120 | C | |
| B-138 | A-138 | C+ | len(signal_values) too |
| B-139 | A-111, A-112, A-122 | C+ | non-uniform scaling |
| B-140 | A-123 | C | |
| B-141 | A-120 (1e-7) | C+ | k = 0 |
| B-142 | A-108 | C | |
| B-143 | A-125 | C | |
| B-144 | A-126, A-128 (BT, Tm) | C+ | q, Q, cm, Tm, BT each reset (test_every_chain_reset_operator) |
| B-145 | A-128, A-145 | C+ | chains() == prev == read().chains |
| B-146 | A-127, A-135 | C | |
| B-147 | A-184 | C | σ upper bound 0.12 excludes σ√i drift |
| B-148 | A-131 | C | |
| B-149 | A-131 (≤ 1024) | C+ | \|p − o\| ≤ 512 |
| B-150 | A-131, A-132 | C | |
| B-151 | — | ADD | test_payload::test_the_payload_carries_nothing_in_clear (manifest not in payload) |
| B-152 | A-134 (≥ only) | C+ | exact constants |
| B-153 | A-133 (3 k) | C+ | sweep over 10 decades |
| B-154 | A-133, A-125 | C | |
| B-155 | — | ADD | test_inject_writes_the_c7_rounding_of_each_value |
| B-156 | A-136, A-137 | C+ | fixed-point text of a 1e-7 value |
| B-157 | A-137 | C | |
| B-158 | A-137 | C+ | via B-130 test |
| B-159 | A-147 | C | |
| B-160 | — | ADD | test_signal_values_are_immutable |
| B-161 | A-151 | C | |
| B-162 | A-148..A-150 | C | |
| B-163 | A-152 | C | |
| B-164 | — | ADD | test_rewrite_signal_writes_like_inject |
| B-165 | — | ADD | test_no_private_signal_name_is_used_outside_signal_py |
| B-166 | A-139, A-197 | C | |
| B-167 | A-141, A-142 | C | |
| B-168 | A-140 | C | |
| B-169 | — | ADD | test_fingerprint_definition (hash of the documented lines) |
| B-170 | A-139, A-145 | C+ | Layout.signal == extract, chains |
| B-171 | A-143 | C | |
| B-172 | A-144 | C+ / finding | round trip and MANIFEST_FORMAT added. Wrong-type offsets: xfail, Code finding 3 |
| B-173 | A-154, A-158 | C+ | test_payload_layout |
| B-174 | — | ADD | test_payload_layout (AD and signed_bytes boundaries) |
| B-175 | A-155, A-158 | C+ | magic "XXXX", version 3. Nonce and signature lengths are not parsed: Case 5 |
| B-176 | A-156, A-157 | C+ | test_the_signature_covers_every_byte (verify directly, 6 regions) |
| B-177 | A-157 | C | |
| B-178 | A-157 | C | |
| B-179 | — | ADD | test_gcm_binds_the_header_and_ciphertexts (5 fields) |
| B-180 | — | ADD | test_syntax_container_and_fresh_keys |
| B-181 | A-159 | C+ | container layout |
| B-182 | A-157 | C | |
| B-183 | — | ADD | test_payload_layout (config == store's) |
| B-184 | — | ADD | test_the_payload_carries_nothing_in_clear |
| B-185 | A-161, A-163 | C+ | test_credential_layout |
| B-186 | A-162, A-163 | C | |
| B-187 | A-161, A-167 | C | |
| B-188 | A-186 | C | |
| B-189 | A-165, A-170 | C+ | master key and cached objects on reopen |
| B-190 | A-165 (000, 022) | C+ | umask 077 |
| B-191 | A-171 | C+ | an existing document id is not overwritten |
| B-192 | A-173 | C | |
| B-193 | A-174 (simulated) | ADD | test_concurrent_add_user_processes (slow, two real processes) |
| B-194 | — | ADD | test_a_failed_link_leaves_no_file |
| B-195 | A-166 | C+ | mode named in the message |
| B-196 | A-166 | C+ | 0755 left unchanged |
| B-197 | A-171, A-172 | C+ | `.a`, `A1`, `x_y.z-1` |
| B-198 | A-168 | C+ | works with corrupt and unreadable key files |
| B-199 | A-168, A-169, A-211 | C | |
| B-200 | A-167, A-169 | C | |
| B-201 | A-175 | C | |
| B-202 | A-165, A-177, A-190 | ADD | test_documents_are_stored_as_specified |
| B-203 | A-180 | C | |
| B-204 | A-179 | C | |
| B-205 | — | ADD | test_reopening_keeps_the_master_key_and_caches_loaded_keys |
| B-206 | A-189 (indirect) | ADD | test_signature_is_checked_before_any_lattice_decryption (instrumented Engine) |
| B-207 | A-182 | C | |
| B-208 | A-184 | C | |
| B-209 | A-185 | C+ (reworded) | same user → same Signal and content streams. Bytes differ (/ID): Case 6 |
| B-210 | A-186 | C+ | GCM path through a broadcaster-signed corrupt C_syn |
| B-211 | A-186 | C | |
| B-212 | A-187 | C | |
| B-213 | A-183, A-125 | C | |
| B-214 | all client tests (N = 2048 payloads) | C | |
| B-215 | — | ADD | verify with the store key (test_the_signature_covers_every_byte) |
| B-216 | A-201 (implicit) | ADD | ids differ; the id occurs once in the payload |
| B-217 | A-194 (none) | ADD | test_dither_is_off_by_default; test_documents_are_stored_as_specified |
| B-218 | A-190 | C+ | fresh offsets, d not stored |
| B-219 | A-192 | C+ | NaN and inf rejected, 10 accepted |
| B-220 | A-193 | C | implemented ("no layout coordinates"), though Bob flagged it as unspecified |
| B-221 | A-39 | C | slow |
| B-222 | — | N | No action 7 |
| B-223 | A-195 | C+ | test_trace_result_fields |
| B-224 | A-209 | C | |
| B-225 | A-209 (threshold only) | ADD | test_operand_scores_are_the_rescaled_engine_scores |
| B-226 | A-208, A-207 | C | |
| B-227 | A-213 (CLI) | C+ | test_a_document_without_chains_uses_all_of_epsilon |
| B-228 | A-215 (first line) | ADD | test_accused_users_are_listed_best_first |
| B-229 | A-196 | C | |
| B-230 | — | ADD | test_rounding_operands_to_one_decimal_is_traced |
| B-231 | A-207, A-191 | C | |
| B-232 | A-207 | C | |
| B-233 | A-212 | C | |
| B-234 | A-200, A-198, A-202 | C | |
| B-235 | A-202, A-203, A-205 | C | |
| B-236 | A-201 | C | |
| B-237 | A-198, A-199 | C | |
| B-238 | A-210, A-211 | C | |
| B-239 | A-206 | C | implemented ("no users") |
| B-240 | — | U | Case 3 (ε ≥ 1 is accepted and accuses innocents) |
| B-241 | A-203 | C | |
| B-242 | A-204 | C | |
| B-243 | A-215 | ADD | test_cli_init_recalibrates_a_non_default_ring; test_cli_init_at_production (slow) |
| B-244 | A-219 | C | |
| B-245 | A-220 | C | |
| B-246 | A-221 | C | |
| B-247 | A-223 (none) | ADD | test_cli_encrypt_decrypt_and_trace_options |
| B-248 | A-216 | C+ | tampered payload: exit 1, `ldw: error:` and "signature" |
| B-249 | A-218 | C+ | `--doc-id`; no-match exit 1 |
| B-250 | — | ADD | `--c-max` → argparse exit 2 |
| B-251 | — | ADD | OSError and ValueError: `ldw: error:` with no traceback |
| B-252 | A-222 | C | |
| B-253 | A-171 (Store) | C+ | CLI add-user "dave\n" exit 1 |
| B-254 | A-225 | C | |
| B-255 | A-226 | C | |
| B-256 | A-227, A-212 | C | |
| B-257 | A-119 | C | |
| B-258 | A-132 | C | |
| B-259 | A-39 | C | |
| B-260 | A-125 | C | |
| B-261 | A-226 | C | |
| B-262 | — | N | No action 7 |
| B-263 | A-17, A-51, A-55, A-56 | C | |
| B-264 | — | ADD | test_statistics (slow) "the slot kurtosis is 3(1 + 1/l)" |
| B-265 | — | N | evaluation: No action 4 |
| B-266 | A-229..A-233 | P | C++ helpers untested: Case 8 |
| B-267 | A-186 | C | |
| B-268 | — | — | |
| B-269 | — | — | |
| B-270 | — | N | Case 9 |
| B-271 | A-234, A-235 | M | |
| B-272 | A-235, A-237 | M | the new >1 s tests are marked slow |
| B-273 | A-234 | M | |
| B-274 | — | M | all new statistical checks state their distribution |
| B-275 | — | M | |
| B-276 | A-236 | M | |
| B-277 | — | M | passes |
| B-278 | A-238 | M | builds |
| B-279 | — | M | the build log has no warnings |
| B-280 | — | M | verified by grep: `using namespace lbcrypto` is only inside `namespace ldw` |
| B-281 | — | M | |

**A-items that no B-item asks for:**
- A-173 tests the `_write_private` internals.
- A-208 and the new trace tests use the private `ldw.trace._operand_residual`.
- A-224 checks the corpus feature list.
- A-176 and A-178 check that `Store.create` refuses a non-empty directory and that `Store` rejects a directory that is not a store.
- A-237 and A-238 describe the infrastructure.

All are reasonable; see No action 8.

## (b) Tests added

**C++ (fast, unless marked otherwise). Check names are in quotes.**
- **test_config:**
  - Edges of bitSize, base, σ and scale (B-6..B-10).
  - The PKEConfig defaults (B-1).
  - q: one tower, a 58-bit prime (B-2), and Params() (B-16).
  - The corrected Eq 13 against the calibrated Δ (B-22). Bound z·√(r_cal² + r_offset²), about 13%. The printed Eq 13 is 37× off.
  - CalibrateScale ignores scale: the ratio of two calibrations is within z·√2·r_cal (B-19). It rejects an invalid config.
  - The watermark scales exactly as 1/Δ (B-20, exact).
- **test_scheme:**
  - The no-wrap error message and both signs (B-42). ±MaxAbsValue does not wrap (B-43; |w| < 1 pt is a > 12σ bound).
  - Key shapes, a₀ = 1, e0 small (B-26..B-28). The e0 bound is σ·z(1e-7/N), for the maximum of N Gaussians.
  - s has std σ (B-29). Bound z·RelStdOfSampleStd(ℓN, 3).
  - ⟨a, g_i⟩ = 0, g ≠ 0, users differ (B-30, B-31).
  - Copied keys and keys that outlive their engine (B-34, B-35).
  - Shapes, randomness, determinism, a fresh watermark (B-48, B-49, B-57, B-58).
  - The master key on the key path and the padding slots (B-50, B-40).
  - The naive slot evaluation at ζ^(5^k) (B-37).
  - Block edges, exact lengths and concatenation (B-60..B-62).
- **test_tracing:**
  - Offsets are centered (B-33). Rigorous bound s·√(2 ln(2ℓ/1e-7)), by sub-Gaussianity.
  - OffsetSigma == SPECTRAL_BOUND (B-15).
  - Concentrated residual: S/D std 1 (B-79). Bound z·RelStdOfSampleStd(150, 3).
  - TraceThreshold errors and a mismatched record (B-86, B-87, B-63).
  - The score definition, order and empty user list (B-66, B-89).
  - 1/α scaling and Δ-invariance (B-67, B-74).
  - AccusationThreshold closed form and errors (B-83).
  - Untraceable at M = 2 (B-90). P(fail) ≤ P(χ²₂ > 2 ln(n/ε)) = ε/n, by Cauchy–Schwarz.
  - Noise narrows D (B-81). Delta-method bound z·(½√(3.6/M) + √(2.4/M)), about 27%. The leaker's score has a rigorous bound from B ~ N(0, vA).
  - Brute-force s‖Lᵀw‖/⟨w, w⟩ at N = 256 for one partial block (B-73, exact). It runs with one OpenMP thread for speed. The tracing executable now takes about 5–6 s.
- **test_serialization:**
  - Bit-identical re-serialization of all 7 types (B-93).
  - Loaded polys are on the engine's ring (B-111).
  - Header layout and explicit params (B-95).
  - Prefixes, trailing byte, version 3, tag length 65 (B-97, B-98, B-104).
  - Exact mismatch messages for N, q, base, σ and scale (B-99).
  - Δ differing in its last bit (B-102).
  - q − 1 accepted (B-105).
  - Length/block mismatch on load (B-112).
  - Header byte flips (B-108) and a seeded 300-flip fuzz (B-109).
- **test_production:** q, slots, width, the exact MaxAbsValue, OffsetSigma at production (B-2, B-13, B-14, B-15).
- **test_statistics (slow):**
  - Tail beyond 0.15 pt (B-24). Normal approximation to the Bernoulli sum, plus the per-record σ estimate in quadrature.
  - Kurtosis 3(1 + 1/ℓ) (B-264). Delta-method variance from the mixture's moments.
  - AccusationThreshold / TraceThreshold mean ratio within z·√(3.3/(M·30)) (B-84).
  - Production recalibration within 1% + z·√(r_cal² + r_offset²) (B-21).
- **test_util.hpp:** new helpers `Centered(poly)` and `SlotTail(t, σ, ℓ)`, a port of `slot_tail`.

**Python (fast, unless marked otherwise):**
- **test_bindings:**
  - defaults_are_production_and_keyword_only (B-1, B-113)
  - no_object_has_a_python_constructor (B-115)
  - results_have_the_documented_types (B-51, B-123)
  - properties_match_their_definitions (B-14, B-124, B-83)
  - input_limits_raise_value_error (B-125)
  - sigma_and_modulus_mismatches_are_named (B-118)
  - to_bytes_writes_the_parameters_the_object_carries (B-121)
  - loaded_objects_trace_like_the_originals (B-116)
  - the_package_ships_its_stubs_and_warns_about_raw_doubles (B-127, B-128)
  - every_method_documents_each_argument (**xfail strict**, Code finding 4)
- **test_calibration (slow):** coalition member spread √((1 + 1/ℓ)(c − 1)/M) for c = 4 (B-70). Relative tolerance Z·√(3/(4·records·(c − 1))).
- **test_signal:**
  - only_translations_are_signal (B-130, B-158)
  - nested_form_xobjects (B-132)
  - annotation_appearances_are_untouched (B-133)
  - syntax_keeps_no_signal_value_and_no_metadata (B-135, B-136, B-138)
  - units_of_non_uniform_and_degenerate_spaces (B-139, B-141)
  - every_chain_reset_operator (B-144, B-145)
  - coarse_offsets_leave_at_most_half_a_step (B-149)
  - written_precision_constants_and_sweep (B-152, B-153, B-156)
  - inject_writes_the_c7_rounding (B-155)
  - signal_values_are_immutable (B-160)
  - rewrite_signal_writes_like_inject (B-164)
  - no_private_signal_name (B-165)
  - fingerprint_definition (B-169)
  - layout_and_manifest_round_trip (B-170, B-172)
  - malformed_offsets_raise_value_error[2 cases] (**xfail strict**, Code finding 3)
- **test_payload:**
  - payload_layout (B-173, B-174, B-183, B-182)
  - other_magics_and_versions (B-175)
  - the_signature_covers_every_byte[6 regions] (B-176, B-215)
  - gcm_binds_the_header_and_ciphertexts[5 fields] (B-179)
  - syntax_container_and_fresh_keys (B-180, B-181, B-216)
  - the_payload_carries_nothing_in_clear (B-184, B-151)
- **test_credential:** credential_layout (B-185).
- **test_store:**
  - umask 077 added to the parametrize (B-190).
  - 0755 left unchanged and the mode named in the message (B-195, B-196).
  - Ids `.a`, `A1`, `x_y.z-1` (B-197).
  - reopening_keeps_the_master_key_and_caches_loaded_keys (B-189, B-205)
  - users_are_listed_without_reading_any_key (B-198)
  - a_failed_link_leaves_no_file (B-194)
  - documents_are_stored_as_specified (B-202, B-191, B-217)
  - concurrent_add_user_processes (**slow**, B-193)
- **test_client:**
  - signature_is_checked_before_any_lattice_decryption (B-206)
  - the_same_user_gets_the_same_layout_again (B-209)
  - a_signed_payload_with_a_corrupt_syntax_fails_authentication (B-210)
- **test_broadcast:**
  - dither_is_off_by_default (B-217)
  - dither_offsets_are_fresh_and_not_stored (B-218)
  - dither_limits (B-219)
- **test_trace:**
  - trace_result_fields (B-223)
  - operand_scores_are_the_rescaled_engine_scores (B-225)
  - a_document_without_chains_uses_all_of_epsilon (B-227)
  - accused_users_are_listed_best_first (B-228)
  - rounding_operands_to_one_decimal_is_traced (B-230; margin > 15 std, innocent accusations ≤ ε)
- **test_cli:**
  - init_recalibrates_a_non_default_ring (B-25, B-243; bound Z·√2·rel_std_of_std(1024, κ))
  - init_at_production (**slow**, B-243)
  - encrypt_decrypt_and_trace_options (B-247..B-251, B-253)

**Results:**
- `ctest -L fast`: 5/5 pass (about 8 s). `ctest -L slow`: statistics passes (about 23 s).
- `uv run pytest`: 184 passed, 3 xfailed (about 14 s).
- `uv run pytest -m slow`: 9 passed (about 65 s).
- `pre-commit run --all-files`: clean.
- **Files changed (worktree only):**
  - engine/tests/: test_util.hpp, test_config.cpp, test_scheme.cpp, test_tracing.cpp, test_serialization.cpp, test_production.cpp, test_statistics.cpp
  - engine/python/tests/: test_bindings.py, test_calibration.py
  - middleware/tests/: test_signal.py, test_payload.py, test_credential.py, test_store.py, test_client.py, test_broadcast.py, test_trace.py, test_cli.py

## (c) Cases for the user

1. **The key path at the test parameters violates F9.**
   - At N = 2048 and Δ = 2^40 (σ_w ≈ 0.0835), P(|w| > 0.5) per slot is 1.1e-6 (from `slot_tail`).
   - test_scheme's 2 users × 32 slots fail about 7e-5 per run. test_bindings::test_key_path_is_exact (3 × 256 slots) fails about 9e-4 per run.
   - Every middleware `decrypt_document` (32 slots) fails about 4e-5. The whole suite fails about 1e-3 per run with "key decryption failed".
   - Bob's B-50 ("< 1e-7 at σ_w ≤ 0.08") is wrong too.
   - Options:
     - (a) Raise the test scale to Δ = 2^41 (σ_w ≈ 0.042, about 1e-14 per slot). The σ-based tests and their comments change with it.
     - (b) Check only the K slots, with a separate high-Δ engine, for key-path tests.
     - (c) Accept it and document it as an F9 exception.
   - **Recommendation:** (b) for the engine tests, and (a) for the middleware fixtures if the σ-dependent assertions are easy to re-derive. I did not add the "every user" check because of this.
2. **TraceDeviation is exact only for single-block records** (Code finding 1).
   - Options: (a) fix the engine to include the cross-block terms; (b) document D as approximate for D > 1 blocks, and bound how much the cross terms can lower it.
   - **Recommendation:** (a). The A15 bound is claimed for any leak, and multi-block documents are common (reportlab-integer, any document over 16,384 values).
   - The brute-force test at N = 256 can then be extended to 2 blocks (the probe is ready: 200 values gave 0.0002750 against 0.0002713).
3. **ε is not validated by trace_document or the CLI.**
   - `epsilon = 1.5` is accepted when the document has chains, because the engine sees ε/2 = 0.75. The probe accused both users, one of them innocent.
   - With k candidates, ε up to k is accepted.
   - Options: (a) reject ε ∉ (0, 1) in `trace_document` (one line); (b) leave it.
   - **Recommendation:** (a), plus a test.
4. **Engine docstrings: the load_* methods do not document `data`** (Code finding 4). There is a strict xfail test.
   - Options: fix the six docstrings, or drop the rule.
   - **Recommendation:** fix them, then remove the xfail.
5. **Payload nonce and signature lengths are not checked by `Payload.from_bytes`.**
   - A wrong length fails later, at verify or GCM, so this is harmless.
   - Bob expected the parser to name the error.
   - **Recommendation:** add the two length checks to the parser, with a test, or record that it is intentional.
6. **Decrypted copies are not byte-deterministic.** qpdf's `/ID` depends on the time.
   - A-185 ("4 distinct PDFs") would pass even for identical layouts. My new test compares the Signal instead.
   - Options: (a) save with a deterministic /ID in production (a production change); (b) keep content-level comparisons.
   - **Recommendation:** decide whether a time-dependent /ID is acceptable. It is not a marker of the document id, but it does reveal the decryption time.
7. **Undefined behaviours** (Bob's open list). Each needs a decision before a test can be written:
   - NaN/±inf in `Encrypt`: already rejected by `!(|v| <= bound)`. The message says "outside the no-wrap range".
   - An empty signal: `EncryptSignal` returns 0 blocks; the broadcaster rejects it.
   - Store without users, nothing to watermark, n/ε in the engine: already implemented and tested.
   - **Recommendation:** declare the current behaviours as the spec (A12, D6/E3), then add the NaN and empty-signal tests.
8. **The C++ statistics helpers (`TwoSidedZ`, `RelStdOfSampleStd`, `SlotKurtosis`, the new `SlotTail`) have no tests of their own.**
   - Options: (a) a new fast `test_helpers` executable (a sixth CTest area; CLAUDE.md lists five); (b) leave them.
   - **Recommendation:** (a) if you want parity with `test_stat_bounds.py`. It is cheap: compare with the Python values.
9. **B-270, the key-recovery demonstration at tiny N** (raw doubles recover s_i, C7-rounded values do not): this is a research-grade test.
   - **Recommendation:** put it in the evaluation (next to `security_estimate.py`), not in pytest.
10. **Docs are now stale on test content and timings.**
    - CLAUDE.md's test bullets and TODO.md "Completed" do not list the new checks.
    - The fast C++ tier takes about 8 s, and tracing about 6 s.
    - Not done, because I was asked only to write tests.
    - **Recommendation:** update them when these tests are merged.

## (d) Code findings

1. **TraceDeviation drops cross-block terms.**
   - `h = Σ_b L_bᵀ w_b` shares g across blocks, but the closed form sums only per-block energies. ⟨L_1ᵀw_1, L_2ᵀw_2⟩ ≠ 0.
   - At N = 256 with 200 values (2 blocks), the closed form gave 0.0002750 against the brute force's 0.0002713 (+1.4%). The sign is random, so D can also be underestimated, which makes the threshold too low.
   - The test covers single blocks only. `engine/src/engine.cpp`, `TraceDeviation`.
2. **`PKEConfig.bitSize = log₂M + 1` passes validation, then OpenFHE throws its own error** ("LastPrime(): overflow shrinking candidate"), not `std::invalid_argument`. This happens even though 12289 is a valid 13-bit prime for M = 4096. Minor. The test uses log₂M + 2.
3. **A malformed Signal manifest raises the wrong exception types** (strict xfails in test_signal).
   - `offsets` as a list raises AttributeError.
   - An out-of-range index raises IndexError.
   - Both should be ValueError. The manifest is authenticated (from C_syn or the store), so the impact is low.
4. **The load_* docstrings omit their `data` argument** (strict xfail in test_bindings).
5. **ε ≥ 1 is accepted by `trace_document`** (Case 3).

## (e) No action needed

1. **B-67** says scores are invariant under αw. They scale as 1/α. The A14 claim is invariance in σ_w and Δ, which is now tested. Bob misread it; no test change is needed.
2. **B-69** asks for 1e-9; A-50 uses 1e-3. The sum deviates from c by about c·⟨r, e_sys⟩/⟨r, r⟩, which is random (about 1e-8 here), so 1e-9 is not safe. 1e-3 is fine.
3. **B-12:** Setup's width check is not reachable through the API, and the observable shape is tested.
4. **B-82, B-91, B-265:** these are evaluation claims (X2, X3, scale). They are covered by `evaluation/run.py`, and nightly `--quick`. They are too slow and too model-dependent for unit tests.
5. **B-90's "M = 16 at production":** the threshold is only expected to be above 1. P(τ < 1) ≈ P(χ²₁₆ > 2 ln(n/ε)) ≈ 1%, so it is not testable at F9. M = 2 is tested instead.
6. **B-108:** a flipped declared length that needs the same number of blocks loads as a record of that length. This is structurally valid and consistent with A23. Blob integrity against the store is TODO.md "Store security", not the loader's job. The test asserts exactly this.
7. **B-222 and B-262** (production payload size, PIC.pdf end to end): measurements documented in CLAUDE.md and EVALUATION. A production-size test would be slow and only re-measure them.
8. **A-items no spec item asks for** (`_write_private` internals, `_operand_residual`, corpus features, `Store.create` and `Store()` guards): useful regression tests, consistent with the decisions. Keep them.
9. **B-46, B-64, B-88, B-220, B-239, B-240:** "unspecified" per Bob. B-88, B-220 and B-239 are already implemented and tested with clear errors. The rest is in Case 7 and Case 3.
10. **Meta items B-271..B-281:** satisfied by the repository as it is (build warning-free, pre-commit clean, end_to_end built, tiers configured).
