# What the tests cover (ALICE)

Source: only the tests and test infrastructure in the worktree `build/wt-coverage` (branch `test/coverage` = main at af85894): `engine/tests/*` with their CTest registration in `engine/CMakeLists.txt`, `engine/python/tests/*`, `middleware/tests/*`, `[tool.pytest.ini_options]` in `pyproject.toml`, `scripts/ci.sh`, and the corpus manifest's data that `test_corpus.py` reads. I did not read the source under test, so each line states what the test literally asserts.

Notation:
- C++ tests: `<executable>: "<Check message>"`. Python tests: `file::test_name`.
- Tier: **fast** (CTest label `fast` with a 60 s timeout, or pytest without the `slow` marker) or **slow** (CTest label `slow` with a 600 s timeout, or `@pytest.mark.slow`).
- Kind: **exact** (deterministic, or exact up to floating point / e_sys/Δ), **stat** (statistical, with its bound), **error** (error path), **smoke** (only runs, or only a loose sanity check).
- Small fixture: N = 2048, M = 4096, Δ = 2^40 (σ_w ≈ 0.08 pt, 0.0835 according to test comments). Production: the engine's default config (N = 2^15).

---

## 1. Parameters and configuration

| id | Behaviour (testable statement) | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-1 | The engine constructor rejects `M != 2N` with `std::invalid_argument`. | test_config: "M != 2N is rejected" | fast | error |
| A-2 | It rejects N that is not a power of two (N = 3000, M = 6000). | test_config: "N not a power of two is rejected"; test_bindings.py::test_invalid_config_and_values (`Engine(N=3000)` raises ValueError) | fast | error |
| A-3 | It rejects `numTowers != 1` (2). | test_config: "numTowers != 1 is rejected" | fast | error |
| A-4 | It rejects `bitSize` above the maximum modulus size (61). The lower bound (bitSize ≤ log₂M) is **not** tested. | test_config: "bitSize above MAX_MODULUS_SIZE is rejected" | fast | error |
| A-5 | It rejects a gadget base that is not a power of two (1000). | test_config: "a base that is not a power of two is rejected"; test_bindings.py::test_invalid_config_and_values (`Engine(base=1000)`) | fast | error |
| A-6 | It rejects `sigma <= 0` (0). Negative sigma is not tested separately. | test_config: "sigma <= 0 is rejected" | fast | error |
| A-7 | It rejects `balanced = true`. | test_config: "balanced = true is rejected" | fast | error |
| A-8 | It rejects `scale <= 0` (0). | test_config: "scale <= 0 is rejected" | fast | error |
| A-9 | `CalibrateScale(config)` (default target 0.05) returns a Δ for which a fresh engine, keys and user give σ_w = 0.05 pt over 8 fresh empty-input records (8 × 1,024 slots of `ExpectedWatermark`), within `TwoSidedZ() * sqrt(rCal² + rTest²)` with `RelStdOfSampleStd` and the slot kurtosis 3(1 + 1/ℓ) (about ±14%). | test_config: "calibrated Delta gives sigma_w = 0.05 pt within the derived bound" | fast | stat (≤1e-7) |
| A-10 | `CalibrateScale` rejects a target σ of 0 and of −0.05. | test_config: "CalibrateScale rejects a target sigma that is not positive" | fast | error |
| A-11 | At production defaults the public key `a` has 8 columns (6 gadget digits for b = 2^10, plus 2). | test_production: "trapdoor has 6 gadget digits (b = 2^10)" | fast | exact |
| A-12 | `Width()` is 8 for base 2^10 and 6 for base 2^15 on the small ring (58-bit q by default). | test_serialization: "Width() matches the trapdoor (8 for b = 2^10, 6 for b = 2^15)" | fast | exact |
| A-13 | Base 2^11 has the same width as base 2^10. | test_serialization: "base 2^11 has the same width as 2^10"; test_bindings.py::test_objects_carry_their_engine_parameters (`wide.width == engine.width`) | fast | exact |
| A-14 | At production defaults, σ_w of one 16,384-slot record (`ExpectedWatermark` with all values 842) is in (0.045, 0.055) pt. | test_production: "sigma_w is within 10% of 0.05 pt" | fast | stat (>5σ margin, comment) |
| A-15 | At production defaults, `MaxAbsValue() > 1191` (A3 page coordinates fit the no-wrap bound). | test_production: "A3 page coordinates (1191 pt) fit" | fast | exact |
| A-16 | Python `Engine(N=2048, scale=2^40)`: `config["N"] == 2048`, `config["scale"] == 2^40`, `slot_count == 1024`, `width == 8`, `max_abs_value > 1000`. | test_bindings.py::test_config_and_properties | fast | exact |
| A-17 | Over 30 production records (24 users), σ_w = 0.05 pt within 1% (calibration) + `z * RelStdOfSampleStd(count, kurtosis)`. | test_statistics: "sigma_w = 0.05 pt within the calibration and sampling bound" | slow | stat (≤1e-7) |

## 2. Key generation (Setup, UserKeyGen)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-18 | Every one of the ℓ components of the offsets g = s_i − s (6 users × N coefficients, centered mod q) has a sample std equal to `OffsetSigma()`, within `TwoSidedZ(1e-7/ℓ) * RelStdOfSampleStd(6N, 3)`. | test_tracing: "every component of the offsets has standard deviation OffsetSigma" | fast | stat (≤1e-7) |
| A-19 | `offset_sigma` (Python property) is positive. | test_bindings.py::test_trace_scores | fast | smoke |
| A-20 | Different users decrypt to different values. The engine is shown to give distinct per-user copies only through the middleware: 4 users get 4 distinct PDFs. | test_client.py::test_users_get_different_copies | fast | exact |
| A-21 | A master key that was serialized and loaded into a second engine still issues a new user who decrypts a fresh ciphertext (made with the reloaded public key) to the exact key bytes. | test_serialization: "deserialized MasterSecretKey issues a working new user" | fast | exact |
| A-22 | `user_keygen` with a master key from an engine of another base raises ValueError naming "master_key was made with base 2048, this engine uses 1024". | test_bindings.py::test_objects_carry_their_engine_parameters | fast | error |
| A-23 | `user_keygen` works with keys from an engine that differs only in scale. | test_bindings.py::test_objects_carry_their_engine_parameters (`rescaled.user_keygen(pk, msk)`) | fast | smoke |
| A-24 | Not tested directly: `a · g_i = 0` (the nullspace property), and that `b = <a, s> + e0`. These are covered only implicitly, because the master key decrypts exactly (A-28) and users decrypt to values + expected watermark. | (implicit) | — | — |

## 3. Encoding, encryption and decryption

### Key path (DecryptKey)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-25 | 32 random bytes (0–255) encrypted with `Encrypt` are recovered exactly by `DecryptKey` for two users (only the first 32 slots are checked; the padding slots are deliberately not checked). | test_scheme: "user 1 recovers K exactly", "user 2 recovers K exactly" | fast | exact (probabilistic only in principle) |
| A-26 | Python: the values 0..255 encrypted with `encrypt` come back exactly from `decrypt_key(...)[:256]` for 3 users. | test_bindings.py::test_key_path_is_exact | fast | exact |
| A-27 | Python: `decrypt_key(...)[:2] == [1, 2]` after loading the user key and ciphertext into a second engine. | test_bindings.py::test_bytes_round_trip | fast | exact |

### Signal path (DecryptSignal)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-28 | Decrypting with the master key s (as a `UserSecretKey`) returns the coordinates (uniform in [0, 842], 1,024 slots) with max error < 1e-4 (encoding + decoding precision, e_sys/Δ only). | test_scheme: "master-key decryption matches the coordinates" | fast | exact |
| A-29 | A user's decryption differs from the coordinates by a non-zero watermark (rms > 0). | test_scheme: "watermark is non-zero" | fast | exact |
| A-30 | The user watermark's max abs over 1,024 slots is < 1 pt at σ_w ≈ 0.08. | test_scheme: "watermark stays small relative to the coordinates" | fast | stat (P≈3e-12) |
| A-31 | Python: for 3 users on a 2,500-value signal, `decrypt_signal` returns 2,500 values, 0 < max abs residual < 1, and the residual equals `expected_watermark` within 1e-4. | test_bindings.py::test_signal_path_matches_expected_watermark | fast | exact + stat (>12σ) |
| A-32 | At production parameters, `DecryptSignal` = coordinates (842.0 everywhere) + `ExpectedWatermark`, within 1e-4. | test_production: "decryption = coordinates + expected watermark" | fast | exact |
| A-33 | Decryption with a key loaded into an engine that differs only in scale (2^41) returns 5 ± 0.5 for an encrypted 5.0 (keys work across Δ). | test_bindings.py::test_objects_carry_their_engine_parameters | fast | stat (>12σ) |

### Blocking (multi-ciphertext signals)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-34 | `EncryptSignal` of 2·(N/2) + 300 values produces 3 ciphertext blocks and 3 record blocks. | test_scheme: "2.3 blocks of values use 3 ciphertexts" | fast | exact |
| A-35 | `DecryptSignal` of a multi-block signal returns exactly the encrypted length. | test_scheme: "decryption returns exactly the encrypted length" | fast | exact |
| A-36 | The multi-block residual equals the multi-block `ExpectedWatermark` within 1e-4. | test_scheme: "multi-block residual equals the expected watermark" | fast | exact |
| A-37 | Python: `SignalCiphertext.length == 2500`, `.blocks == 3`, `SignalRecord.length == 2500` for 2,500 values at N = 2048. | test_bindings.py::test_objects_have_types_and_no_constructor | fast | exact |
| A-38 | Encrypting one or two values (lengths 1..20) works. Signal records of lengths 1..20 round-trip with the right `.length`. | test_serialization: "20 shapes load twice through the bounded template cache" | fast | exact |
| A-39 | Corpus: a 2-block real document (reportlab-integer, 17,920 values) encrypts, decrypts and traces (slow tier). | test_corpus.py::test_split_and_inject_restore_the_syntax[reportlab-integer], ::test_a_leaked_copy_is_traced_to_its_user[reportlab-integer], ::test_each_pdf_matches_the_manifest[reportlab-integer] | slow | exact/stat |

### Input limits

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-40 | `Encrypt` rejects more than N/2 values. | test_scheme: "Encrypt rejects more than N/2 values" | fast | error |
| A-41 | `Encrypt` rejects a value of `MaxAbsValue() + 1` (production). Python `encrypt` rejects `2 * max_abs_value` with ValueError. Not tested: that the error names the index and value, or a negative value beyond the bound. | test_production: "Encrypt rejects values beyond the no-wrap bound"; test_bindings.py::test_invalid_config_and_values | fast | error |
| A-42 | `DecryptSignal` and `ExpectedWatermark` reject a `SignalCiphertext`/`SignalRecord` whose `length` (N/2) does not match its 3 blocks. | test_scheme: "a signal whose length does not match its block count is rejected" | fast | error |
| A-43 | Not tested at the engine level: an empty `Encrypt` input decrypts (it is only used in test_config with `{}` to produce records). `EncryptSignal` of zero values is not tested in the engine. The middleware rejects a document without coordinates (A-193). | test_config (uses `Encrypt(pk, {})`) | fast | smoke |

### Encode/Decode

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-44 | Encode/Decode is tested only through the end-to-end round trips (A-28, A-32). There is no direct test of the slot ordering (ζ^(5^k)), of FFTSpecialInv, or of Encode/Decode as standalone functions. | (implicit) | — | — |

## 4. Tracing (engine level)

### Expected watermark and scores

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-45 | User 1's decryption residual equals `ExpectedWatermark(record, user1, msk)` within 1e-4 (one block). | test_tracing: "residual equals user 1's expected watermark" | fast | exact |
| A-46 | Among 6 users, the leaker has the highest normalized score <w_leak, w_exp,j>/<w_leak, w_leak> (computed by hand in the test with Dot). | test_tracing: "tracing identifies the leaking user" | fast | stat (implicit) |
| A-47 | `TraceScores` on a single leaker's 2.3-block residual: the leaker scores 1 within 1e-3. | test_tracing: "the leaker scores 1" | fast | exact |
| A-48 | `TraceScores` + `TraceThreshold(residual, record, n = 6, ε = 1e-7)`: exactly the single leaker is accused. | test_tracing: "a single leaker is the only user accused" | fast | stat (ε = 1e-7) |
| A-49 | An averaging coalition of 3 (users 0, 2, 4, exact average of their decryptions): exactly the members score above their `TraceThreshold`, and nobody else. No c_max is passed. | test_tracing: "every member of an averaging coalition of 3 is accused, nobody else" | fast | stat (ε = 1e-7) |
| A-50 | For an exact average, the members' scores sum to the coalition size 3 within 1e-3. | test_tracing: "the members' scores sum to the coalition size" | fast | exact |
| A-51 | Production, 30 records, 24 users with the leaker rotating: every leaker's score is 1 within 1e-3. | test_statistics: "every leaker scores 1" | slow | exact |
| A-52 | Python `trace_scores` on a 3,000-value leak by user 1 of 3: `[s > tau]` is `[False, True, False]` with `tau = trace_threshold(..., 3, 1e-7)`. | test_bindings.py::test_trace_scores | fast | stat (ε = 1e-7) |

### Per-trace deviation and threshold

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-53 | `TraceThreshold(r, rec, n, ε) == TraceDeviation(r, rec) * sqrt(2 ln(n/ε))`, to relative 1e-12. Python: `trace_threshold ≈ trace_deviation * sqrt(2 ln(n/ε))` (pytest.approx). | test_tracing: "TraceThreshold = TraceDeviation * sqrt(2 ln(n / epsilon))"; test_bindings.py::test_trace_scores | fast | exact |
| A-54 | Over 30 fresh records, the innocent z = S_j / TraceDeviation(v) has std 1, both for the leaked residual and for an unrelated N(0, 1) random residual. The tolerance is `TwoSidedZ() * RelStdOfSampleStd(count, 3)`. | test_tracing: "innocent scores divided by TraceDeviation have standard deviation 1" | fast | stat (≤1e-7) |
| A-55 | Same at production (30 records × 23 innocent users). | test_statistics: "innocent scores divided by TraceDeviation have standard deviation 1" | slow | stat (≤1e-7) |
| A-56 | Production: the largest innocent z stays below the sub-Gaussian bound sqrt(2 ln(count/1e-7)). | test_statistics: "the largest innocent z stays inside the bound" | slow | stat (≤1e-7) |
| A-57 | N = 2048, 200 users, c = 1 (50 records) and c = 4 (25 records, averaged coalition): std(S/TraceDeviation) = 1 within Z·sqrt(2/(4n)). | test_calibration.py::test_innocent_spread_and_false_accusations[1-50], [4-25] | slow | stat (≤1e-7) |
| A-58 | Same: the number of innocent z above sqrt(2 ln(USERS/ε)), with ε = 1e-2, is at most the Poisson(1e-7) upper bound around the Gaussian expectation. The test also asserts that the expectation ≤ n·ε/USERS. | test_calibration.py::test_innocent_spread_and_false_accusations | slow | stat (≤1e-7) |

### A-priori estimate (AccusationThreshold) and innocent spread

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-59 | `AccusationThreshold(M, n, ε, 1)` is within 25% of the per-trace `TraceThreshold` of a clean single leak (C++ M = 2,348; Python M = 3,000). | test_tracing: "AccusationThreshold estimates the per-trace threshold of a clean leak"; test_bindings.py::test_trace_scores | fast | stat (comment: < 21% at 5.33σ) |
| A-60 | Production: the innocent score std matches sqrt((1 + 1/ℓ)/M) within z·RelStdOfSampleStd(count, 3). | test_statistics: "innocent scores spread as sqrt((1 + 1/l)/M)" | slow | stat (≤1e-7) |
| A-61 | N = 2048: the innocent score std matches sqrt((1 + 1/ℓ)·c/M) for c = 1 and c = 4, within Z·sqrt(3/(4n)). | test_calibration.py::test_innocent_spread_and_false_accusations | slow | stat (≤1e-7) |
| A-62 | Not tested: the exact closed form of `AccusationThreshold` (sqrt(2 ln(2n/ε))·sqrt(cMax/M)), and its c_max > 1 behaviour. It is checked only against the per-trace threshold at c_max = 1. | — | — | — |

### Tracing errors

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-63 | `TraceScores` rejects a residual of the wrong length (M − 1). | test_tracing: "TraceScores rejects a residual of the wrong length" | fast | error |
| A-64 | `TraceScores` rejects an all-zero residual. | test_tracing: "TraceScores rejects a zero residual (a copy with no watermark)" | fast | error |
| A-65 | `TraceDeviation` rejects the wrong length (C++, Python `leaked[:-1]`) and an all-zero residual (C++, Python). | test_tracing: "TraceDeviation rejects a residual of the wrong length", "TraceDeviation rejects a zero residual"; test_bindings.py::test_trace_scores | fast | error |
| A-66 | `TraceThreshold` rejects n = 0, ε = 0 and ε = 1 (C++). Python rejects n = 0 and ε = 1.0 with ValueError. | test_tracing: "TraceThreshold rejects n = 0 and epsilon outside (0, 1)"; test_bindings.py::test_trace_scores | fast | error |
| A-67 | Python `accusation_threshold(M, n, 1e-6, 0)` (c_max = 0) raises ValueError. | test_bindings.py::test_trace_scores | fast | error |
| A-68 | Python `trace_scores` with a record from another ring raises ValueError matching "N 2048". | test_bindings.py::test_bad_blobs_and_objects_raise | fast | error |

## 5. Serialization and hostile inputs (engine)

### Round trips

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-69 | A Ciphertext + UserSecretKey serialized and loaded into a second engine give identical `DecryptKey` output. | test_serialization: "Ciphertext + UserSecretKey: DecryptKey is identical" | fast | exact |
| A-70 | A SignalCiphertext (3 blocks) round-trips: `DecryptSignal` is bit-identical. | test_serialization: "SignalCiphertext: DecryptSignal is identical" | fast | exact |
| A-71 | SignalRecord + MasterSecretKey round-trip: `ExpectedWatermark` is bit-identical. | test_serialization: "SignalRecord + MasterSecretKey: ExpectedWatermark is identical" | fast | exact |
| A-72 | EncryptionRecord round-trips: `ExpectedWatermark` is bit-identical. | test_serialization: "EncryptionRecord: ExpectedWatermark is identical" | fast | exact |
| A-73 | A PublicKey and a MasterSecretKey round-trip into a working key pair (see A-21). | test_serialization: "deserialized MasterSecretKey issues a working new user" | fast | exact |
| A-74 | Python: for PublicKey, MasterKey, UserKey, Ciphertext, SignalCiphertext and SignalRecord, `to_bytes()` returns `bytes`, `load_*` returns the same type, and re-serializing gives identical bytes. | test_bindings.py::test_bytes_round_trip | fast | exact |
| A-75 | 20 signal records of distinct lengths (distinct shapes) load correctly twice in a row through the bounded template cache (more than 16 shapes). | test_serialization: "20 shapes load twice through the bounded template cache" | fast | exact |

### Rejections (type, header, parameters)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-76 | A blob of the wrong type (a user key loaded as a public key) is rejected. | test_serialization: "a blob of the wrong type is rejected"; test_bindings.py::test_bad_blobs_and_objects_raise (pk bytes as a user key; SignalCiphertext bytes as a Ciphertext) | fast | error |
| A-77 | For each of the 7 types, another type's blob is rejected with an error containing "expected a". | test_serialization: "each type rejects another type's blob, naming both" | fast | error |
| A-78 | For each of the 7 types, a blob with format version 1 is rejected with "format version". | test_serialization: "each type rejects another format version" | fast | error |
| A-79 | A tag length of 1000 is rejected with "unreadable type tag". | test_serialization: "a tag length beyond any type's is rejected before reading the tag" | fast | error |
| A-80 | Junk bytes (`b"junk"`) are rejected by `load_user_key` (ValueError). | test_bindings.py::test_bad_blobs_and_objects_raise | fast | error |
| A-81 | A truncated blob (half of a SignalCiphertext) is rejected. | test_serialization: "a truncated blob is rejected" | fast | error |
| A-82 | A user key from another ring (N = 4096) is rejected. Python: N = 1024 rejects an N = 2048 user key blob ("N 2048"). | test_serialization: "a blob from a different ring is rejected"; test_bindings.py::test_bad_blobs_and_objects_raise | fast | error |
| A-83 | With forged matching parameters (the N = 2048 key serialized with N = 4096 params), the polynomials are still rejected. | test_serialization: "with forged matching parameters, its polynomials are still rejected" | fast | error |
| A-84 | A public key from base 2^15 (width 6) is rejected by a base-2^10 engine (parameters). | test_serialization: "a public key from another base is rejected (parameters)" | fast | error |
| A-85 | A public key or master key of the wrong width with forged matching parameters is rejected (shape check). | test_serialization: "a public key of the wrong width is rejected (shape)", "a master key of the wrong width is rejected (shape)" | fast | error |
| A-86 | Blobs (msk, pk, usk, SignalCiphertext, SignalRecord) from base 2^11 are rejected by a base-2^10 engine with an error naming "base", and the other way round for msk, usk and SignalRecord. | test_serialization: "blobs from base 2^11 are rejected by a base-2^10 engine, naming the base", "and blobs from base 2^10 by a base-2^11 engine" | fast | error |
| A-87 | Python: the same base mismatch on blobs, both ways, with the message "base 2048, this engine uses 1024" (and "base 1024, this engine uses 2048"). | test_bindings.py::test_objects_carry_their_engine_parameters | fast | error |
| A-88 | Keys (pk, msk, usk) load into an engine that differs only in Δ (C++ and Python). | test_serialization: "keys load into an engine that differs only in Delta"; test_bindings.py::test_objects_carry_their_engine_parameters | fast | exact |
| A-89 | A Ciphertext, EncryptionRecord, SignalCiphertext and SignalRecord from another Δ are rejected. Python: `load_signal_ciphertext` and `load_signal_record` fail with "scale". | test_serialization: "ciphertexts and records from another Delta are rejected"; test_bindings.py::test_objects_carry_their_engine_parameters | fast | error |
| A-90 | A user key from another σ is rejected, naming "sigma". | test_serialization: "a key from another sigma is rejected, naming sigma" | fast | error |
| A-91 | A user key from another modulus (bitSize 50) is rejected, naming "made with q ". | test_serialization: "a key from another modulus is rejected, naming q" | fast | error |

### Hostile sizes and coefficients

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-92 | A user key blob whose matrix length prefix declares 0x7fffffffffffffff elements is rejected. | test_serialization: "a blob declaring an impossible size is rejected" | fast | error |
| A-93 | A declared size of 2^26 elements (allocatable) is rejected. | test_serialization: "a blob declaring a huge but allocatable size is rejected" | fast | error |
| A-94 | Peak RSS grows by less than 64 MB while doing so (nothing of that size is allocated). | test_serialization: "and nothing of that size was allocated" | fast | exact (resource) |
| A-95 | A SignalRecord declaring 2^40 values is rejected. | test_serialization: "a signal record declaring 2^40 values is rejected" | fast | error |
| A-96 | A user key with one coefficient equal to q (same blob size) is rejected with "coefficient >= q". | test_serialization: "a coefficient equal to q is rejected" | fast | error |
| A-97 | Not tested: a polynomial in COEFFICIENT format, a wrong number of towers, or a wrong modulus inside an otherwise matching blob (only the "forged matching parameters" cases A-83 and A-85). | — | — | — |

## 6. Python bindings API (ldw_engine)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-98 | `setup` returns `PublicKey` and `MasterKey` instances, and `user_keygen` returns `UserKey`. `encrypt_signal` returns `SignalCiphertext` and `SignalRecord`, and `encrypt` returns a `Ciphertext`. | test_bindings.py::test_objects_have_types_and_no_constructor, ::test_bytes_round_trip | fast | exact |
| A-99 | `PublicKey()` cannot be constructed from Python (TypeError). | test_bindings.py::test_objects_have_types_and_no_constructor | fast | error |
| A-100 | `repr(pk)` contains "N = 2048", and `repr(msk)` from a base-2048 engine contains "base = 2048". | test_bindings.py::test_objects_have_types_and_no_constructor, ::test_objects_carry_their_engine_parameters | fast | exact |
| A-101 | Passing an object of the wrong type (a PublicKey as the user key) raises TypeError. | test_bindings.py::test_bad_blobs_and_objects_raise | fast | error |
| A-102 | Objects (not blobs) from another ring raise ValueError "made with N 2048, this engine uses 1024" in `decrypt_signal`. | test_bindings.py::test_bad_blobs_and_objects_raise | fast | error |
| A-103 | Objects from another base raise ValueError naming the base in `user_keygen`, `decrypt_signal` (both directions) and `expected_watermark`. The message contains the role, e.g. "user_key was made with base 1024, this engine uses 2048". | test_bindings.py::test_objects_carry_their_engine_parameters | fast | error |
| A-104 | Ciphertexts and records from another scale raise ValueError "scale" in `decrypt_signal` and `expected_watermark`. A key object from another scale works in `encrypt_signal`, `user_keygen` and `decrypt_signal`. | test_bindings.py::test_objects_carry_their_engine_parameters | fast | error/exact |
| A-105 | C++ `std::invalid_argument` surfaces as Python ValueError (config, values, blobs, tracing). | test_bindings.py (several) | fast | error |
| A-106 | The type stub `_native.pyi` declares exactly the classes of `ldw_engine._native`, and for each class exactly its public members (except `__init__`). | test_bindings.py::test_type_stubs_match_the_module | fast | exact |
| A-107 | Not tested: the `static` nature of `accusation_threshold`/`calibrate_scale`; Python `calibrate_scale` is not called anywhere; `max_abs_value` only > 1000; docstrings. | — | — | — |

## 7. Signal extraction and injection (`ldw.signal`)

### Traversal and which values are Signal

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-108 | A 2-page PyMuPDF document of 5 lines per page gives 20 Signal values, and split, then extract (all zeros), then inject restores every word's position within 1e-4 pt and the extracted values within 1e-5. | test_signal.py::test_pymupdf_document (via `assert_round_trip`) | fast | exact |
| A-109 | `Tm` e, f are Signal: `1 0 0 1 200 500 Tm` gives [200, 500], and in the Syntax the word sits at x ≈ 0 (positions hidden). | test_signal.py::test_syntax_hides_positions | fast | exact |
| A-110 | The Syntax from `split` extracts as all zeros (checked in every `assert_round_trip`). | test_signal.py (assert_round_trip helper) | fast | exact |
| A-111 | `cm` e, f are Signal, also nested: `2 0 0 2 10 10 cm` and inside it `1 0 0 1 5 5 cm` with `3 4 Td` give [10, 10, 10, 10, 6, 8] (inner values in points: k = 2). | test_signal.py::test_nested_cm | fast | exact |
| A-112 | Under a 90° rotation cm, the unit k stays 1: [400, 100, 3, 4]. | test_signal.py::test_rotation_keeps_unit_length | fast | exact |
| A-113 | The linear parts of cm stay in the Syntax: `2 0 0 3 10 20 cm` becomes `2 0 0 3 0 0 cm`. | test_signal.py::test_linear_parts_stay_in_syntax | fast | exact |
| A-114 | `TD`: only tx is Signal (ty sets the leading) and `0 -13 TD` stays in the Syntax; `T*` adds nothing. | test_signal.py::test_td_leading_stays_in_syntax | fast | exact |
| A-115 | Multiple content streams on one page are traversed in order: [72, 700, 5, 5]. | test_signal.py::test_multiple_content_streams | fast | exact |
| A-116 | A Form XObject is walked once, at its first `Do`, with its `/Matrix` scaling the unit (k = 2). Later uses (on the same page and on another page) add nothing: [50, 50, 6, 8]. | test_signal.py::test_form_xobject_processed_once | fast | exact |
| A-117 | A Form XObject drawn first at scale 2 and then at scale 1 takes k = 2 from its first use. Values are [0, 0, 6, 8] with k [1, 1, 2, 2], and changing its Td by 0.2 pt moves the scale-2 draw by 0.2 pt and the scale-1 draw by 0.1 pt. | test_signal.py::test_form_xobject_drawn_at_several_scales_takes_its_first_unit | fast | exact |
| A-118 | A page without `/Resources` uses its parent's from the page tree, Form XObjects included: values [3, 4]. | test_signal.py::test_resources_inherited_from_the_page_tree | fast | exact |
| A-119 | Real PDFs: latex-article reuses one Form XObject (it is drawn more than once). The manifest pins its Signal count, which shows it is visited once (see A-225). | test_corpus.py::test_the_same_form_xobject_is_drawn_more_than_once | fast | exact |
| A-120 | Unreadable instructions are skipped and stay in the Syntax untouched: an unmatched `Q` (first item is still `Q`), a cm with too few operands, a Td with a name operand, a Td in a space with k = 1e-7 (below the write step; but that tiny cm's own e, f are Signal), and an inline image (written back byte-exactly, `\x80 EI`, one inline image). Expected values [10, 20, 0, 0, 7, 8, 0, 0, 30, 40], and inject + extract round-trips. | test_signal.py::test_unreadable_instructions_are_skipped | fast | exact |
| A-121 | Not tested: `Tm`/`cm` after `q`/`Q` restore of the linear map beyond nesting; `'` and `"` operators; Type 3 fonts; annotations; pattern/shading content. | — | — | — |

### Units (normalization to page points)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-122 | In a 12-pt scaled text space (`12 0 0 12 100 700 Tm`, `0 -1.5 Td`), the values are [100, 700, 0, −18]: Td is in units of k = 12. | test_signal.py::test_scaled_text_space_is_normalized_to_points | fast | exact |
| A-123 | `/UserUnit 2` doubles k: `3 4 Td` gives [6, 8]. | test_signal.py::test_user_unit | fast | exact |
| A-124 | `signal_values` reports k [1, 1, 2, 2, 24 × 5] for a scaled cm (×2), Tm (×12) and a Td/TD chain. | test_signal.py::test_signal_values_describe_each_value | fast | exact |
| A-125 | Real document (cairo-slides, Td units 8–40 pt): the normalized shifts in points of the >250 values with k > 5 and the >40 values with k = 1 both have std 0.0835 pt within Z·rel_std_of_std. Each operand is written with at most `decimals_for(k)` decimals. | test_corpus.py::test_large_operand_units_shift_by_points_not_units | fast | stat (≤1e-7) |

### Text-line chains

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-126 | Each Td is encoded as the running line position since BT: `72 740 Td`, `0 -13 Td`, `5 -13 Td` give [72, 740, 72, 727, 77, 714]. | test_signal.py::test_text_line_chains_are_absolute | fast | exact |
| A-127 | Injecting noise into one line's position moves only that line, not the following ones (x = [72, 72.5, 77]). | test_signal.py::test_text_line_chains_are_absolute | fast | exact |
| A-128 | `SignalValue.prev` gives the chain link: [None × 6, 4, 5, 6] for a Tm then Td, Td, TD. Values after a Tm start a new chain. | test_signal.py::test_signal_values_describe_each_value | fast | exact |
| A-129 | `rewrite_signal` changing one chain operand (index 6) moves that point and the later point of its chain (index 8) by 2 × 24 pt. Only index 6's written value changes. | test_signal.py::test_rewrite_signal_changes_only_the_values_fn_replaces | fast | exact |
| A-130 | Not tested directly: that `q`/`Q`/`cm`/`BT` each break a chain (only BT and Tm appear in tests, plus the fingerprint pair "two Td in one BT vs two BTs"). | (partial: A-140) | — | — |

### Range / coarse offsets

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-131 | Values beyond ±1024 get a coarse offset (a multiple of 1024) in the manifest: 3000 → offset 3072 (value −72), −2500 → −2048 (−452). 1000 and −1024 get none. All values satisfy \|v\| ≤ `OFFSET_STEP`, and inject restores the original `1 0 0 1 3000 -2500 cm`. | test_signal.py::test_out_of_range_values_get_coarse_offsets | fast | exact |
| A-132 | The corpus has a document with offsets (lualatex-a0), and it encrypts and traces. | test_corpus.py::test_the_corpus_covers_what_it_should, ::test_a_leaked_copy_is_traced_to_its_user[lualatex-a0] | fast | exact |

### Written precision (C7)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-133 | Every injected value is written with at most `decimals_for(k)` decimals, and the step k·10^−decimals is in [WRITE_STEP, 10·WRITE_STEP) for k ∈ {0.01, 1, 12}. | test_signal.py::test_written_precision_is_a_fixed_step_in_points | fast | exact |
| A-134 | `WRITE_STEP >= MIN_SAFE_STEP`. | test_signal.py::test_written_precision_is_a_fixed_step_in_points | fast | exact |
| A-135 | Extracting the injected noisy values returns them within 20·WRITE_STEP. Corpus split + inject + extract is within 20·WRITE_STEP too. | test_signal.py::test_written_precision_is_a_fixed_step_in_points; test_corpus.py::test_split_and_inject_restore_the_syntax | fast (+slow for 2-block) | exact |
| A-136 | `format_operand(x, decimals)` rounds and keeps the integer digits: 720/0 → "720", −0.4/0 → "0" (no "-0"), −1e-7/3 → "0", 12.5/3 → "12.5", 100/2 → "100", −3.25/1 → "-3.2" (round half to even). | test_signal.py::test_format_keeps_integer_digits | fast | exact |
| A-137 | Operands are written back with the digits they were read with: `0.0000001 0 0 -0.0000009 0 0 cm` and `1234567890123.4567 w` survive in the Syntax. A k = 40 Td of 3e-7 (1.2e-5 pt) is Signal and is written back as `0.0000003 0 Td`. | test_signal.py::test_operands_are_written_exactly | fast | exact |

### Fingerprint, count, read, structure checks

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-138 | `count(syntax) == manifest["count"] == len(values)` (16 for 2 pages × 3 lines). | test_signal.py::test_count_and_fingerprint_of_split | fast | exact |
| A-139 | `fingerprint` is 64 hex characters, equal for the original and its Syntax, and equal to `read(syntax).fingerprint`. | test_signal.py::test_count_and_fingerprint_of_split | fast | exact |
| A-140 | Documents with the same count but a different operator (cm vs Td), unit k (Tm 12 vs 10), chain link (two Td in one BT vs two BTs) or page structure have different fingerprints. | test_signal.py::test_same_count_different_documents_have_different_fingerprints | fast | exact |
| A-141 | The fingerprint survives adding a title, deleting metadata and re-saving linearized with object streams. | test_signal.py::test_fingerprint_survives_resaving_without_metadata | fast | exact |
| A-142 | An inserted no-op `q Q` keeps the fingerprint, and extracting with the old manifest still returns the original values. | test_signal.py::test_fingerprint_ignores_an_inserted_noop | fast | exact |
| A-143 | Extracting with the manifest of a structurally different document raises ValueError "structure". Injecting one value too few raises ValueError. | test_signal.py::test_structure_mismatch_is_rejected | fast | error |
| A-144 | `load_manifest` rejects `\xff`, "not json" and `[1, 2]` with "malformed Signal manifest". `extract` with `format: 0` raises "unsupported Signal manifest format". | test_signal.py::test_malformed_manifests_are_rejected | fast | error |
| A-145 | `read(pdf).positions` equals the `.point` of `signal_values`. | test_signal.py::test_signal_values_describe_each_value | fast | exact |
| A-146 | Not tested: that nothing is written into the PDF's metadata by `split`/`inject`. This is only tested for decrypted copies (A-183). | — | — | — |

### Reading and rewriting values (public API)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-147 | `signal_values` returns per value: index 0..8, (operator, operand position) [("cm", 4), ("cm", 5), ("Tm", 4), ("Tm", 5), ("Td", 0), ("Td", 1), ("Td", 0), ("Td", 1), ("TD", 0)], k, prev, `written` as a `Decimal` with its exact text (also for integers; "-1.50" keeps its trailing zero), `value == float(written)`, and `point` in page points [10, 20.5, 200, 1200, 0, −36, 72, −66, 72]. | test_signal.py::test_signal_values_describe_each_value | fast | exact |
| A-148 | `rewrite_signal(pdf, lambda v: None)` keeps every value with its exact text (including "-1.50") and the fingerprint. | test_signal.py::test_rewrite_signal_with_none_keeps_the_signal | fast | exact |
| A-149 | `rewrite_signal` with a float writes `format_operand(value, decimals_for(k))` with exactly that many decimals, and keeps the fingerprint. | test_signal.py::test_rewrite_signal_writes_a_float_with_the_c7_step | fast | exact |
| A-150 | `rewrite_signal` with a `Decimal` writes it exactly, even beyond the C7 step. | test_signal.py::test_rewrite_signal_writes_a_decimal_exactly | fast | exact |
| A-151 | `fn` is called once per value, with the original `SignalValue`s in order. | test_signal.py::test_rewrite_signal_changes_only_the_values_fn_replaces | fast | exact |
| A-152 | `rewrite_signal` rejects NaN, inf, Decimal NaN and Decimal −Infinity with ValueError "Signal value 3: ". | test_signal.py::test_rewrite_signal_rejects_values_that_are_not_finite | fast | error |
| A-153 | `round_operands` (conftest), which uses `rewrite_signal` + `format_operand`, keeps the structure: traces of rounded copies work (A-207, A-191). | test_trace.py, test_broadcast.py | fast | exact |

## 8. Payload format and authentication

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-154 | `Payload.from_bytes(p.to_bytes()) == p`. Dropping the last byte, or passing a PDF header, raises ValueError. | test_payload.py::test_payload_round_trip | fast | exact/error |
| A-155 | A payload whose version field (bytes 4–5) is set to 1 is rejected with "version". | test_payload.py::test_unsigned_payload_versions_are_rejected | fast | error |
| A-156 | Flipping one bit in the header (byte 30), in c_sig (the middle), in C_syn (end − 100) or in the signature (end − 5) makes `decrypt_document` raise ValueError. | test_payload.py::test_tampering_is_detected[header, c_sig, c_syn, signature] | fast | error |
| A-157 | A recipient who knows K builds a payload with a crafted c_sig and re-sealed C_syn. `open_syntax` (GCM) accepts it, but `decrypt_document` rejects it with "signature", also after re-signing with a random key. | test_payload.py::test_recipient_cannot_forge_a_payload | fast | error |
| A-158 | Each parser failure is named: truncation inside the c_key length or its body gives "truncated payload (at c_key)", truncation in the signature "at signature", an extra byte "trailing bytes after payload", and `b"LDWP"` alone "not an LDW payload". The header is 54 bytes, followed by five length-prefixed sections. | test_payload.py::test_each_parsing_failure_is_named | fast | error |
| A-159 | `open_syntax` with a random key fails with "Syntax authentication failed". | test_payload.py::test_a_wrong_syntax_key_fails_authentication | fast | error |
| A-160 | Not tested: a wrong magic other than truncated "LDWP"; a version newer than 2; that the engine config inside the payload is checked against the credential before decryption (the base-mismatch case goes through the credential, A-187). | — | — | — |

## 9. Credentials

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-161 | `Credential.from_bytes` of a stored credential gives the store's broadcaster key and that user's key bytes, and `to_bytes` reproduces the blob. | test_credential.py::test_credential_round_trip | fast | exact |
| A-162 | It rejects: one byte short, one extra byte, the magic changed to "LDWP", and a bare user-key blob. | test_credential.py::test_credential_round_trip | fast | error |
| A-163 | Each failure is named: version + 1 gives "unsupported credential version", truncation in the broadcaster key "truncated credential (at broadcaster key)", truncation in the user key "(at user key)", an extra byte "trailing bytes after credential", and a 31-byte key "malformed broadcaster key". | test_credential.py::test_each_credential_failure_is_named | fast | error |

## 10. Store

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-164 | `master.key`, `signing.key` and every `users/*.key` have mode 0600. | test_store.py::test_secrets_are_private | fast | exact |
| A-165 | Under umask 000 and under 022, after create + add_user + encrypt: the store root, `users/`, `documents/` and the document directory are 0700, and the nine files (config.json, public.key, master.key, signing.key, ann.key, signal.rec, original.bin, manifest.json, meta.json) are 0600 and are exactly the files present. | test_store.py::test_modes_do_not_follow_the_umask[umask000, umask022] | fast | exact |
| A-166 | A store whose root, `users/` or `documents/` is 0775 or 0757 is refused with "writable by group or others", and the message names "chmod go-w" and the directory. 0755 and 0700 open. | test_store.py::test_stores_writable_by_others_are_refused[root, users, documents] | fast | error |
| A-167 | `credentials()` keys == `user_ids()` == sorted. Each credential carries the broadcaster key and `user_key(id)` bytes, and `credential(id)` equals it. | test_store.py::test_users_and_credentials_agree | fast | exact |
| A-168 | `user_ids()` is sorted, `user_count()` == 4, and `iter_users(batch_size=3)` yields batches [3, 1] of (id, UserKey) in sorted order whose keys equal `user_key`. | test_store.py::test_users_are_listed_without_loading_keys | fast | exact |
| A-169 | `iter_users(batch_size=0)` raises ValueError. `user_key("nobody")` raises "unknown user". | test_store.py::test_users_are_listed_without_loading_keys | fast | error |
| A-170 | Reopening `Store(path)` gives the same config, broadcaster key and public key bytes. | test_store.py::test_store_reopens_with_the_same_keys | fast | exact |
| A-171 | Invalid user ids ("", "a/b", "../x", "with space", "dave\n", ".", "..", "-x", "_x") are rejected by `add_user` with "invalid user id" and by `credential` with "unknown user". A duplicate ("alice") raises "already exists". Nothing in `users/` changes. | test_store.py::test_invalid_and_duplicate_user_ids_are_rejected | fast | error |
| A-172 | Ids "a", "7", "Bob_2", "carol.smith" and "d-e.f_g" are accepted and listed sorted. | test_store.py::test_user_ids_with_dots_dashes_and_underscores_pass | fast | exact |
| A-173 | A dangling symlink planted at `users/carol.key`: `add_user("carol")` raises "already exists" and writes nothing at the target. `_write_private` onto the symlink raises FileExistsError and leaves no temporary file. | test_store.py::test_a_planted_symlink_is_never_followed | fast | error |
| A-174 | A second `add_user` for one id fails, and the first credential stays. A concurrent `add_user("ben")` that completes after this call's existence check makes this one fail with "already exists", and the concurrent credential is kept. | test_store.py::test_a_second_add_user_for_one_id_fails | fast | error (simulated race) |
| A-175 | A store without `signing.key` is rejected, naming "signing.key". | test_store.py::test_stores_without_a_signing_key_are_rejected | fast | error |
| A-176 | `Store.create` refuses a non-empty directory. | test_store.py::test_create_refuses_a_non_empty_directory | fast | error |
| A-177 | `store.document` rejects an unknown id ("0" × 32) and a non-uuid. | test_store.py::test_unknown_documents_are_rejected | fast | error |
| A-178 | `Store(dir)` on a directory without a store raises "not an ldw store". | test_store.py::test_a_directory_without_a_store_is_rejected | fast | error |
| A-179 | `meta.json` holds `fingerprint == {format: FINGERPRINT_FORMAT, shape: fingerprint(document)}`. `store.fingerprints()[doc_id]` equals the document's fingerprint. `documents()[id]["dither"]` and `["name"]` are recorded. | test_trace.py::test_stored_documents_need_a_current_fingerprint, ::test_every_copy_has_the_documents_fingerprint; test_broadcast.py::test_dither_survives_rounding_to_the_original_grid; test_cli.py::test_cli_trace_reports | fast | exact |
| A-180 | A document without a fingerprint in meta.json, or with format 0, makes tracing fail with "re-encrypt". | test_trace.py::test_stored_documents_need_a_current_fingerprint | fast | error |
| A-181 | Not tested: the store's memory behaviour of listing without loading keys (only the API shape; see A-211 for batches during tracing); a `config.json` that is tampered with or mismatched. | — | — | — |

## 11. Client (decrypt_document)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-182 | Every user's copy has the same page text and fonts (without xref) as the original. | test_client.py::test_syntax_is_recovered_exactly | fast | exact |
| A-183 | Copies carry no document id: the docinfo keys are those of the original, there is no `/Metadata`, and the uncompressed bytes contain no "LDW" and no form of the doc id (hex, str, upper hex, raw bytes). | test_client.py::test_copies_carry_no_document_id | fast | exact |
| A-184 | Word positions move with σ in (0.05, 0.12) pt in x and y separately, and the max shift is below `max_abs_bound(σ(1 + spread), 8·n)`. Words match one-to-one. | test_client.py::test_layout_carries_a_small_watermark | fast | stat (≤1e-7) |
| A-185 | The 4 users get 4 distinct PDFs. | test_client.py::test_users_get_different_copies | fast | exact |
| A-186 | A credential of another broadcaster fails with "signature". The right broadcaster key with another store's user key fails with "key decryption failed". | test_client.py::test_wrong_key_is_rejected | fast | error |
| A-187 | A credential whose user key comes from a store with base 2048 (signed as if by this broadcaster) fails with "another store … base 2048, this engine uses 1024". | test_client.py::test_credential_from_another_store_is_rejected | fast | error |
| A-188 | Decryption from a re-parsed payload (`Payload.from_bytes(blob)`) works (the `copies` fixture). Real corpus documents decrypt to the same text (whitespace ignored). | conftest `copies`; test_corpus.py::test_a_leaked_copy_is_traced_to_its_user | fast | exact |
| A-189 | Not tested: "a key slot outside 0–255" as a separate message (only "key decryption failed"); that the signature is verified **before** lattice decryption is shown indirectly, because a foreign broadcaster fails with "signature" and not with a key error. | — | — | — |

## 12. Broadcaster (encrypt_document)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-190 | `dither=1.0` is recorded in the metadata. The stored original minus the clean values is within ±0.5 pt, with std 1/√12 within Z·rel_std_of_std(n, 1.8). | test_broadcast.py::test_dither_survives_rounding_to_the_original_grid | fast | stat (≤1e-7) |
| A-191 | With dither 1, a copy rounded to whole units is still traced to its leaker (bob) only, at ε = 1e-7. | test_broadcast.py::test_dither_survives_rounding_to_the_original_grid | fast | stat (empirical margin of 7.5σ, documented in comment) |
| A-192 | A dither of −0.1 or 11.0 is rejected. | test_broadcast.py::test_dither_is_validated | fast | error |
| A-193 | A document without layout coordinates (only path operators) is rejected with "no layout coordinates". | test_broadcast.py::test_a_document_without_coordinates_is_rejected | fast | error |
| A-194 | The default (dither 0) is used by every other test. That the default is 0 is not asserted. | — | — | — |

## 13. Tracer (trace_document)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-195 | Each of the 4 users' copies is traced to exactly that user, is not `untraceable`, and that user's score is 1 within 1e-3. | test_trace.py::test_trace_single_leaker | fast | stat (ε = 1e-7) + exact |
| A-196 | A 2-member average (alice, bob) accuses exactly both, with no coalition size passed. | test_trace.py::test_trace_averaging_coalition | fast | stat (ε = 1e-7) |
| A-197 | Every copy's fingerprint equals the stored one and the original's. | test_trace.py::test_every_copy_has_the_documents_fingerprint | fast | exact |
| A-198 | A copy stripped of metadata and re-saved linearized is found (doc_id, candidates = [id]) and accuses carol. | test_trace.py::test_trace_after_stripping_metadata_and_resaving | fast | stat |
| A-199 | A copy with an inserted `q Q` keeps its fingerprint and accuses dave. | test_trace.py::test_trace_after_an_inserted_noop | fast | stat |
| A-200 | A file whose structure matches no stored document fails with "no stored document matches". | test_trace.py::test_a_file_with_no_matching_structure_is_rejected | fast | error |
| A-201 | With the same PDF encrypted twice (identical fingerprints), each copy is traced to its own doc_id, `candidates` lists both, and the right user is accused. | test_trace.py::test_the_same_pdf_twice_is_traced_through_candidates | fast | stat |
| A-202 | Candidate traces share ε: with 2 candidates at ε = 1e-6, the threshold equals that of a single doc-id trace at 5e-7 (rel 1e-12) and is above the default-ε doc-id trace. `result.epsilon == 1e-6`. | test_trace.py::test_candidate_traces_share_epsilon | fast | exact |
| A-203 | A leak with unrelated noise (σ = 1 pt) returns `NoAccusation` with `accused == []`, `candidates` = both ids, and `results` keyed by the candidates. Naming the doc_id traces only it, with nothing accused. | test_trace.py::test_no_accusation_lists_the_candidates_tried | fast | stat |
| A-204 | The original (unwatermarked) PDF matching two candidates fails with "carries no watermark". | test_trace.py::test_an_unwatermarked_layout_fails_against_every_candidate | fast | error |
| A-205 | A leak carrying alice's watermark of encryption 1 and bob's of encryption 2 fails with "against 2 stored documents". With a doc_id given, each accuses the right user. | test_trace.py::test_accusations_against_several_documents_need_a_document_id | fast | error + stat |
| A-206 | A store without users fails with "no users". | test_trace.py::test_a_store_without_users_cannot_trace | fast | error |
| A-207 | Rounding a copy of an integer document to whole units leaves exactly round(D·w) in the operand domain. If that is all zero, tracing fails with "no watermark". Otherwise the count of non-zero operands is ≤ 2·binomial_bound(...) and at most alice is accused. | test_trace.py::test_rounding_to_the_original_grid_erases_the_watermark | fast | exact + stat (≤1e-7) |
| A-208 | `_operand_residual(r, prev)` returns D·r (the chain differences) and DᵀD·r, with <DᵀD r, w> = <D r, D w> (prev [None, 0, 1, None, 3, None]). | test_trace.py::test_operand_residual_is_the_chain_difference | fast | exact |
| A-209 | `result.threshold == engine.trace_threshold(residual, record, n, ε/2)` exactly, and `operand_threshold == trace_threshold(DᵀD r, ...)·‖DᵀD r‖²/‖D r‖²` (rel 1e-12). This shows that ε is split in half between the two domains. | test_trace.py::test_operand_threshold_is_the_per_trace_bound_of_the_rescaled_scores | fast | exact |
| A-210 | Batch sizes 1, 2 and 4 give bit-identical scores, thresholds, operand scores, operand thresholds and accusations. | test_trace.py::test_trace_is_independent_of_the_batch_size | fast | exact |
| A-211 | With batch_size = 1, each batch of keys is released (garbage-collected) before the next is loaded, and there are 4 batches. | test_trace.py::test_trace_holds_one_batch_of_keys_at_a_time | fast | exact |
| A-212 | A document with 2 values (corpus scan; CLI tiny doc) is `untraceable`, its threshold is > 1, and nobody is accused. | test_corpus.py::test_an_image_only_scan_has_nothing_to_trace; test_cli.py::test_cli_trace_reports | fast | exact/stat |
| A-213 | A document without text-line chains (cm only) is traced in one domain (`operand_threshold` is None; the report has no "operands" line). | test_cli.py::test_cli_trace_reports; test_corpus.py (handles `operand_threshold is None`) | fast | exact |
| A-214 | Not tested: the "effective count" M_op = tr(DᵀD)²/tr((DᵀD)²) by name (it is subsumed by the per-trace threshold identity A-209); thresholds computed once for the total user count (implied by A-210 only). | — | — | — |

## 14. CLI

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-215 | `init --n 2048`, `add-user -o`, `encrypt -o`, `decrypt --key -o` and `trace` all return 0. The trace report names ben, and the first ACCUSED line starts with "ben". | test_cli.py::test_cli | fast | exact |
| A-216 | `decrypt` of a non-payload (a PDF) with a non-credential key returns 1. | test_cli.py::test_cli | fast | error |
| A-217 | `add-user` without `-o` prints "User ann added". | test_cli.py::test_cli_trace_reports | fast | exact |
| A-218 | Report forms: "matches 2 stored documents" + ACCUSED; for an unrelated layout, "traced against each" + "No user accused."; for a chainless document, no "operands" line, a "(threshold" line, "whatever the leakers did", no "cannot accuse", and ben accused; for a 2-value document at `--epsilon 1e-7`, "This leak cannot accuse anyone" and no ACCUSED. | test_cli.py::test_cli_trace_reports | fast | exact/stat |
| A-219 | `add-user -o` under umask 022 writes the credential with mode 0600, equal to the stored credential, and prints "credential written to … (mode 0600)" and "confidential". | test_cli.py::test_add_user_writes_a_private_credential_once | fast | exact |
| A-220 | `add-user -o` onto an existing file, an existing credential, or a dangling symlink returns 1 with "never overwritten", leaves the file (and the symlink target) untouched, and adds no user. | test_cli.py::test_add_user_writes_a_private_credential_once | fast | error |
| A-221 | If the write fails after the user was added (the output directory does not exist), it returns 1 and the error names "users/ben.key". The user is added. | test_cli.py::test_add_user_writes_a_private_credential_once | fast | error |
| A-222 | `python -m ldw --help` exits 0 and lists "trace". | test_cli.py::test_python_m_ldw | fast | smoke |
| A-223 | Not tested: `trace --doc-id`, `encrypt --dither` and `--name` through the CLI; `init` with options other than `--n`; the exit code when tracing raises (no match, etc.). | — | — | — |

## 15. Corpus (real PDFs)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-224 | The manifest's `fingerprint_format` equals `signal.FINGERPRINT_FORMAT`. The corpus has the features "two columns", "tables", "reused Form XObject" and "CJK text"; some document has offsets; one has more than 1 block; a traceable document has integer_fraction 1 and one has k max ≥ 30. Traceable documents have distinct fingerprints. | test_corpus.py::test_the_corpus_covers_what_it_should | fast | exact |
| A-225 | Each of the 9 PDFs matches its SHA-256 and every field that `corpus/manifest.py`'s `describe()` returns (per the manifest's keys: e.g. signal_count, blocks, k, integer_fraction, offsets, chained, fingerprint, pages). | test_corpus.py::test_each_pdf_matches_the_manifest[9 documents; reportlab-integer slow] | fast/slow | exact |
| A-226 | For each document with more than 50 values (8, without the scan), split + inject gives the same decoded streams as the Syntax, extracted values within 20·WRITE_STEP, and the same text ignoring whitespace. | test_corpus.py::test_split_and_inject_restore_the_syntax | fast/slow | exact |
| A-227 | For the same 8, an encrypted and decrypted copy keeps its text and is found by fingerprint. Only bob can be accused, bob is accused iff min(threshold, operand threshold) < 1, and documents with ≥ 200 values accuse exactly bob. | test_corpus.py::test_a_leaked_copy_is_traced_to_its_user | fast/slow | stat (ε = 1e-7) + exact identity |
| A-228 | Large operand units (cairo-slides) shift in points: see A-125. A Form XObject is reused (latex-article): see A-119. The image-only scan is untraceable: see A-212. | test_corpus.py | fast | — |

## 16. Statistical helper correctness (test infrastructure tested)

| id | Behaviour | Test(s) | Tier | Kind |
|---|---|---|---|---|
| A-229 | `Z ≈ 5.33` (±0.01), and `two_sided_z(0.05)` inverts erfc. | test_stat_bounds.py::test_z_for_the_check_failure_probability | fast | exact |
| A-230 | `binomial_bound` is the exact tail for Binomial(10, 1/2) at four probabilities. | test_stat_bounds.py::test_binomial_bound_is_the_exact_tail | fast | exact |
| A-231 | `rel_std_of_std` matches seeded simulations for Gaussian (kurtosis 3) and uniform (1.8) values within 10%. | test_stat_bounds.py::test_rel_std_of_std_matches_a_simulation | slow | exact (seeded) |
| A-232 | `slot_tail` matches a seeded scale-mixture simulation at t = 2, 3 within 10%, and `max_abs_bound(1, 1000)` satisfies its definition. | test_stat_bounds.py::test_slot_tail_matches_a_simulation | slow | exact (seeded) |
| A-233 | Not tested: the C++ helpers `TwoSidedZ`, `RelStdOfSampleStd` and `SlotKurtosis` (they mirror the Python ones but have no test of their own). | — | — | — |

## 17. Tiers and CI

| id | Behaviour | Where | Tier | Kind |
|---|---|---|---|---|
| A-234 | CTest registers six tests named config, scheme, tracing, serialization, production and statistics (executables `test_<area>`). `statistics` is labelled `slow` with a 600 s timeout, and the others `fast` with 60 s. | engine/CMakeLists.txt lines 100–110 | — | config |
| A-235 | pytest collects `engine/python/tests` and `middleware/tests`, defines the `slow` marker, and by default runs `-m "not slow"`. | pyproject.toml `[tool.pytest.ini_options]` | — | config |
| A-236 | `scripts/ci.sh fast` runs `pytest -q` (fast tier), builds `build/container` and runs `ctest -L fast`. `nightly` runs `pytest -m slow`, `ctest -L slow`, `evaluation/run.py --quick` and `scripts/coverage.py`. Lint (pre-commit) is not in ci.sh. | scripts/ci.sh | — | config |
| A-237 | Slow pytest items: test_calibration.py (whole module), the 2 simulation tests in test_stat_bounds.py, and the corpus tests parametrized with reportlab-integer (blocks > 1). | markers | slow | — |
| A-238 | `engine/examples/end_to_end.cpp` is not run by any test or by ci.sh (only compiled by the CMake build when examples are on). | — | — | smoke (compile only) |

---

## Weakly covered

- **Nullspace property a·g_i = 0, and b = <a, s> + e0** (A-24): never checked directly. Only the end results are checked (exact master-key decryption, users' residual = expected watermark).
- **Encode/Decode, slot ordering** (A-44): only checked through round trips. No standalone test, and no check against a naive evaluation.
- **Key-path padding slots**: deliberately not checked (only the 32 or 256 used slots).
- **`AccusationThreshold` formula** (A-59, A-62): only compared within 25% to the per-trace threshold at c_max = 1. The closed form and its c_max > 1 behaviour are not checked. Its only error-path test is c_max = 0.
- **Lower bound of `bitSize`** (≤ log₂M) and a negative σ: not tested. Each config check uses a single bad value.
- **Encrypt no-wrap error message** (index and value named): not tested, only that it throws. A negative out-of-range value is not tested.
- **`offset_sigma`** in Python: only checked to be > 0. The C++ statistical check (A-18) is the real one.
- **The `Engine` Python properties**: `max_abs_value` is only checked to be > 1000.
- **Python `calibrate_scale`**: not called by any test.
- **"Leaker identified" in test_tracing (A-46)**: by argmax, not by threshold. That is weaker than A-48, which covers it anyway.
- **Store concurrency** (A-174): a single simulated race through monkeypatching `ldw.store.Credential`. No real multi-process test.
- **Memory bounds of tracing**: only "one batch alive at a time" (A-211). No measurement of peak memory per batch, and no scaling with many users.
- **Thread safety**: not tested at all (no test exercises engines from several threads).
- **`python -m ldw`**: `--help` only.
- **CLI paths**: `--doc-id`, `--dither` and trace failures (exit codes for no match / several documents) are not exercised through the CLI. They are tested only at the Python API level.
- **Dither default off**: not asserted. The dither upper bound is tested only with 11.0 (the exact limit is not).
- **Payload**: a newer version (> 2) is not tested, only version 1. Bad magic is only tested on a 4-byte blob. The client error for a key slot outside 0–255 is not distinguished from a GCM failure.
- **Signal traversal**: the `'` and `"` operators, `TJ`, `Tf`, and chain breaks at `cm`/`q`/`Q` inside a BT are not tested. A Form XObject inside a Form XObject is not tested.
- **Metadata-free Syntax** (nothing written to metadata by split/inject): only checked on decrypted copies (A-183).
- **The CMake test executables' `Finish` exit code and the end_to_end example**: the example is not run.
- **The corpus manifest fields** are pinned via `describe()` from `corpus/manifest.py`. What `describe()` computes is outside the tests (I did not read it). The test compares every key it returns with the manifest.
- **Statistical tests of production statistics** (A-17, A-51, A-55, A-56, A-60): only in the slow tier, so they run only nightly in CI.

## Test infrastructure

### C++ (`engine/tests/test_util.hpp`)
- `Check(ok, what)` prints PASS/FAIL per check and counts failures. `Finish(area)` returns exit code 0 or 1. Each executable is one CTest test.
- `ThrowsInvalid(f)` is true only if `f` throws `std::invalid_argument`. Other exception types count as "not rejected".
- `PeakRssKb()` (getrusage `ru_maxrss`) is used for the no-allocation check (A-94).
- Vector helpers: `Dot`, `MaxAbs`, `Sub`, `Sci`.
- Statistics (F9): `kCheckFailure = 1e-7`. `TwoSidedZ(p)` uses bisection on erfc (5.33 at 1e-7). `RelStdOfSampleStd(n, kurtosis) = sqrt((κ − 1)/(4n))` (delta method). `SlotKurtosis(ℓ) = 3(1 + 1/ℓ)`.
- `SmallConfig()`: N = 2048, M = 4096, Δ = 2^40 (σ_w ≈ 0.08). Every area except production and statistics builds its own fixture with it: Setup, 6 users, `mt19937_64(42)` coordinates in [0, 842], leaker = user index 1, a 1-block and a 2.3-block signal.
- `test_production` and `test_statistics` use the default (production) `CryptoEngine`. Statistics uses 24 users × 30 records, with `mt19937(11)` layouts.
- OpenFHE randomness is unseeded. Only the input coordinates are seeded.

### Python engine tests (`engine/python/tests/`)
- `test_bindings.py`: module-scoped `keys` (Engine(N=2048, scale=2^40), setup, 3 users) and `signal` (2,500 values = 3 blocks).
- `test_calibration.py`: module-scoped `population` (200 users at N = 2048), `random.Random(3)` layouts of M = 1024. It has a local `_poisson_upper` (smallest k with P(Poisson > k) ≤ 1e-7) and a Gaussian tail. The whole module is slow.

### Middleware (`middleware/tests/conftest.py`)
- `SMALL_CONFIG = {N: 2048, scale: 2^40}`, `USERS = [alice, bob, carol, dave]`.
- `make_pdf(pages, xobjects, user_unit)`: a pikepdf PDF with Helvetica /F1, one or several content streams per page, shared Form XObjects with a given /Matrix, and an optional /UserUnit.
- `text_document(pages=12, lines=50)`: multi-page text with Td chains plus one scaled Tm (12 pt) per page. M = 2·pages·(lines + 1) (1,224 for the default), with integer coordinates.
- `word_origins(pdf)`: (text, x0, y1) of every word via PyMuPDF.
- Fixtures (module scope, so each test file gets its own): `store` (Store.create + 4 users), `document` (the text_document), `payload` (encrypt_document), `copies` (each user's decryption from a re-parsed serialized payload).
- Leaker/attack helpers: `round_operands(pdf, decimals)` (rewrite every Signal operand via the public `rewrite_signal`), `resave_stripped` (delete Info/Metadata, linearize, object streams), `insert_noop` (prepend `q Q`), `uncompressed` (plain-text PDF for byte searches).
- `test_trace.py` has its own module fixture `twice`: a store with alice and bob, and the same document encrypted twice with both users' copies.

### `middleware/tests/stat_bounds.py` (tested by test_stat_bounds.py)
- `CHECK_FAILURE = 1e-7`, `two_sided_z`, `Z` (5.33), `rel_std_of_std(n, kurtosis)`, `slot_kurtosis(width=8)`.
- `slot_tail(t, σ, width)`: P(\|w\| > t) for the scale mixture N(0, σ²v) with v ~ Gamma(ℓ, 1/ℓ), by numerical integration.
- `max_abs_bound(σ, count, p)`: a union bound over `slot_tail`.
- `binomial_bound(n, p, prob)`: the exact binomial upper tail.

These helpers guarantee that every non-seeded statistical assertion has a stated false-failure probability of at most about 1e-7. Seeded simulations are deterministic.

### Corpus data used by tests
- `corpus/manifest.json` (format, fingerprint_format, and 9 documents with file, sha256, features, signal_count, blocks, k, integer_fraction, offsets, chained, fingerprint, …).
- `corpus/manifest.py`'s `describe()` is loaded dynamically by `test_each_pdf_matches_the_manifest`.
- Documents: latex-article (1,908 values), xelatex-cjk (82), lualatex-a0 (56), writer-report (324), chromium-page (310), reportlab-integer (17,920, 2 blocks, slow), gs-redistilled (846), cairo-slides (328), scan (2).
