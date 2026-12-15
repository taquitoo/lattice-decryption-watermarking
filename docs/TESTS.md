# Tests

What each test of the project checks, suite by suite and file by file. It describes the tests as they are in the code; where this file and a test disagree, the test is right and this file is out of date (see "Keeping this file current").

References in the tables are to `docs/DECISIONS.md` (A1, C7, …), `docs/THREAT_MODEL.md` (TM: guarantees 1–5 and the trust assumptions), `docs/PAPER_CORRECTIONS.md` (PC) and `docs/EVALUATION.md` (X1, …).

## Overview

### Suites

| Suite | Where | Runner | What it covers | Size |
|---|---|---|---|---|
| C++ engine tests | `engine/tests/test_*.cpp` | CTest | the scheme, tracing, serialization and configuration, white-box where useful | 6 executables, 146 checks |
| Python engine tests | `engine/python/tests/` | pytest | the `ldw_engine` bindings: objects, bytes, parameter checks, errors; a large threshold calibration | 2 files, 24 functions, 55 collected tests |
| Middleware tests | `middleware/tests/` | pytest | the `ldw` package, one file per module, the statistics helpers, and the maintenance scripts | 14 files, 280 functions, 413 collected tests |
| Corpus checks | `middleware/tests/test_corpus.py` with `corpus/` | pytest | nine real PDFs pinned by `corpus/manifest.json` and run through the whole pipeline | part of the middleware tests (47 collected tests) |
| Wild corpus | `corpus/wild/run.py` with a fetched sample | `standard` by hand; `small` weekly in CI (`wild.yml`) | the Signal traversal on a producer-stratified sample of web PDFs (SafeDocs), and a survey of what they contain | 200 (`small`) or 2,000 (`standard`) files |

In total: 146 C++ checks and 304 Python test functions (468 collected tests once parametrized: 453 in the fast tier, 15 in the slow one).

The rules behind the layout are DECISIONS.md F6 (module tests: one executable or file per module, shared helpers in one place, no monolith), F7 (the corpus), F8 (tiers), F9 (statistical bounds), F10 (coverage), F11 (CI) and F12 (development logs: the reasoning behind many of the bounds below is in `docs/dev-logs/`).

### Running them

| What | Command | Time (about) |
|---|---|---|
| Python, fast tier | `uv run pytest` | 15 s |
| Python, slow tier | `uv run pytest -m slow` | 70 s, mostly `test_calibration.py` |
| Python, everything | `uv run pytest -m ""` | |
| One file or test | `uv run pytest middleware/tests/test_trace.py -k coalition` | |
| C++ build | `cmake -S engine -B build/host && cmake --build build/host -j` (`build/container` in the dev container) | |
| C++, fast tier | `ctest --test-dir build/host -L fast --output-on-failure` (`-j` runs the areas in parallel processes; each runs with one OpenMP thread) | 2–3 s |
| C++, slow tier | `ctest --test-dir build/host -L slow --output-on-failure` | 40 s |
| One C++ area | `ctest --test-dir build/host -R tracing`, or run `build/host/test_tracing` directly (it prints every check) | |
| Coverage | `uv run python scripts/coverage.py` (`--all`: the slow tiers too) | |
| Wild corpus (F13) | `uv run python corpus/wild/fetch.py --sample small`, then `uv run python corpus/wild/run.py --sample small` (`standard`: 2,000 files, 3.7 GB) | 5 min small, about 1.5 h standard (3 jobs) |
| What CI runs | `./dev sh scripts/ci.sh fast` or `./dev sh scripts/ci.sh nightly` | |

Tiers (F8): pytest's `slow` marker is excluded by default (`addopts = ["-m", "not slow", "--strict-markers"]` in `pyproject.toml`, so a misspelled marker is an error; `xfail_strict = true`, so an xfail that passes fails the run). The C++ areas carry the CTest label `fast` (60 s timeout, 300 s in the coverage build) or `slow` (600 s timeout); only `statistics` is slow. A test that takes more than about a second is marked slow.

Each C++ executable prints `[PASS]` or `[FAIL]` and the message for every check, plus diagnostics (measured values next to their windows), and exits 0 only when all its checks pass.

### What CI runs (F11)

- **Every push** (`lint.yml`): `pre-commit run --all-files` (clang-format, ruff, ruff-format, whitespace, YAML).
- **Every push that touches more than `docs/**` and `*.md`** (`ci.yml`, in the dev container, `scripts/ci.sh fast`): `scripts/check_docs.py` (the documents against the code), `uv run pytest -q` (fast tier), the CMake build (tests and `end_to_end`), `ctest -L fast`.
- **Nightly**, 03:00 UTC, only when `main` moved (`nightly.yml`, `scripts/ci.sh nightly`): `uv run pytest -q -m slow`, `ctest -L slow`, `evaluation/run.py --quick`, `scripts/coverage.py`.
- **By hand only:** the full evaluation (X1–X8, X10–X13, X16), `evaluation/scale.py`, the lattice estimator, corpus regeneration. `engine/examples/end_to_end.cpp` is built by CI but not run by any test.

### The statistical rule (F9)

OpenFHE's randomness cannot be seeded, so keys, encryptions and watermarks differ on every run. Every assertion on a random quantity has a bound derived for a false-failure probability of at most 10⁻⁷ (z = 5.33 for a two-sided Gaussian bound), with the distribution stated in a comment next to it. A failure is then almost surely a bug, not bad luck.

- Sample standard deviations and their ratios get exact χ² and F quantile windows at 5·10⁻⁸ per side (`ChiSquareStdWindow`, `FStdWindow`), or the delta-method spread √((κ − 1)/(4n)) where that is accurate enough. Where the same users are scored in several records, the dependence through their shared offsets is accounted for with an effective number of degrees of freedom or with disjoint slots.
- A watermark slot is Gaussian given e1 with a χ²₂ℓ/(2ℓ) variance factor, so its kurtosis is 3(1 + 1/ℓ) and its tails are heavier than a Gaussian's; maxima use `max_abs_bound` / `SlotTail`, not a fixed multiple of σ.
- An "only the leaker is accused" check passes ε = 10⁻⁷ to the per-trace threshold (A15): an innocent user is accused with probability at most ε, which is then the check's false-failure probability. The leaker scores 1 (up to e_sys/Δ and the written rounding of C7, at most `leaker_score_band`), far above it.
- **The test rings are calibrated like production** (F9 revision of 2026-10-23): N = 2048 with Δ = 1.815e12 (`kSmallScale` in `test_util.hpp`, `SMALL_CONFIG` in `middleware/tests/conftest.py` and `engine/python/tests/test_bindings.py`), so σ_w = 0.05 pt. A key-path slot misrounds (|w| > 0.5) with probability 2.5·10⁻¹², so no test needs a separate high-Δ engine. σ-dependent bounds are derived at 0.05.
- Seeded simulations (the C++ coordinates from `std::mt19937_64(42)`, `random.Random(n)` in Python, the byte-flip fuzz) are deterministic and need no bound.

### Kinds of check

The tables classify each check:

- **exact**: a deterministic equality, identity or format (including floating-point comparisons whose only error is rounding or e_sys/Δ, many orders of magnitude below the tolerance).
- **error path**: invalid input is rejected, usually with the message checked.
- **statistical**: a random quantity against a bound derived under F9.
- **end-to-end**: drives the whole pipeline (store, encryption, decryption, tracing) or the CLI.
- **mutation-sensitive**: built to fail under a specific plausible wrong implementation (a negative control, a rejected alternative formula, stubbed values for which every wrong ordering differs).

### Shared helpers and fixtures

- **`engine/tests/test_util.hpp`**: `Check` and `Finish` (one line per check, exit code), `ThrowsInvalid`, vector helpers (`Dot`, `MaxAbs`, `Sub`), `Centered(poly)` (coefficients centred mod q, for white-box checks), `PeakRssKb`/`CurrentRssKb` (memory checks), `Sci`, and the statistics: `kCheckFailure` = 10⁻⁷, `TwoSidedZ`, `RelStdOfSampleStd`, `UpperGammaQ`, `IncompleteBeta`, `InvertCdf`, `ChiSquareStdWindow`, `FStdWindow`, `SlotKurtosis`, `SlotTail`; `SmallConfig()` (N = 2048, Δ = `kSmallScale`).
- **`middleware/tests/conftest.py`**: `SMALL_CONFIG`, `USERS` (alice, bob, carol, dave); PDF builders `make_pdf` (pages, Form XObjects, `/UserUnit`), `text_document` (default 12 pages × 50 lines: 1,224 Signal values in two blocks at N = 2048, integer coordinates, one scaled text space per page; `origin` moves each page's text block) and `glyph_document` (pdfium-style, every glyph placed with `dx 0 Td`, C14: by default 4 pages × 20 lines of 12 glyphs plus a scaled glyph line per page, 1,096 Signal values and 928 baseline zeros); `word_origins` (PyMuPDF word positions); module-scoped fixtures `store` (four users), `document`, `sibling_pdf` (the document with each page's text block moved by 5 pt in x and y: same structure and count, all but 24 values 5 pt away), `payload` and `copies` (each user's copy decrypted from the serialized payload) and `glyph_payload` (the glyph document, its payload and each user's copy), so each test file gets its own store; attack and edit helpers `round_operands`, `resave_stripped`, `insert_noop`, `uncompressed`; leak makers `redistill` (PyMuPDF's clean and garbage collection: content streams rewritten, as `mutool clean -s`), `retypeset` (every glyph PyMuPDF finds drawn alone at its absolute origin with Tm, in a seeded random order, by pikepdf), `stand_in_copy` (every Signal value moved by seeded N(0, 0.05²) pt, a copy without a store), `delete_page`, `append_pages`; partial-leak edits (D18) `drop_pages`, `drop_last_text_block`, `drop_last_lines`, `insert_pages` and `random_pages` (seeded pages of random text); `raw_pdf` (a one-page PDF written byte by byte: chosen header lines, content-stream compressor, /ID, unreferenced objects and an incremental update).
- **`middleware/tests/stat_bounds.py`**: `CHECK_FAILURE`, `two_sided_z`, `Z`, `rel_std_of_std`, `slot_kurtosis`, `slot_tail`, `max_abs_bound`, `leaker_score_band`, `binomial_bound`; tested in `test_stat_bounds.py`. `DECODING_ERROR` (1e-6 pt): the bound on a decrypted value's distance from original + expected watermark at `SMALL_CONFIG` (e_sys/Δ, A16: measured std 2.45e-8 pt, so 40 std), times κ when shaped.
- **`engine/python/tests/test_bindings.py`** has its own module fixtures: `keys` (an engine, its keys and three users), `signal` (2,500 values in three blocks), `own_objects` and `foreign` (one object of each kind from this engine and from a base-2^11 engine).

---

## C++ engine tests (`engine/tests/`)

Every area builds its own fixture; all but `production` and `statistics` use `SmallConfig()`. The tables list each `Check` by its message (shortened where long), grouped by the section the executable prints.

### `test_config` (fast, 21 checks)

Configuration validation and `CalibrateScale`. Each rejection builds an engine from a valid N = 2048 config with one field changed; the calibration checks build fresh engines, keys and records at N = 2048.

| Check | What it checks | Kind | Protects |
|---|---|---|---|
| **Config validation** | | | |
| M != 2N is rejected | the constructor rejects a cyclotomic order that is not 2N | error path | A4 |
| N not a power of two is rejected | N = 3000 is rejected | error path | A4 |
| numTowers != 1 is rejected | two RNS towers are rejected | error path | A4 |
| bitSize above MAX_MODULUS_SIZE is rejected | bitSize 61 is rejected | error path | A4 |
| a base that is not a power of two is rejected | base 1000 is rejected | error path | A5 |
| sigma <= 0 is rejected | σ = 0 is rejected | error path | |
| balanced = true is rejected | a balanced trapdoor is rejected | error path | A6 |
| scale <= 0 is rejected | Δ = 0 is rejected | error path | A10 |
| bitSize = log2(M) is rejected; log2(M) + 2 and 60 are accepted | the edges of the (log₂M, 60] range | error path, exact | A4 |
| bitSize = log2(M) + 1 (no NTT-friendly prime) is invalid_argument saying there is no prime | a bitSize with no prime q ≡ 1 mod M is a configuration error naming the bitSize, not OpenFHE's own exception | error path | A24 |
| base 0, 1 and -1024 are rejected, base 2 is accepted | the edges of the base rule | error path | A5 |
| a negative sigma or scale is rejected | σ = −3.19 and Δ = −1 are rejected | error path | |
| PKEConfig defaults: N 2^15, one 58-bit tower, base 2^10, sigma 3.19, not balanced, scale 1.136e14 | the default configuration is production | exact | A4–A6, A10 |
| q is a single 58-bit prime (one tower, below 2^64) | the ring has one tower whose modulus is a prime (Miller–Rabin) of exactly bitSize bits | exact | A4 |
| Params() reports N, base, sigma and Delta of the configuration | `Params()` echoes the configuration | exact | A17 |
| **CalibrateScale** | | | |
| calibrated Delta gives sigma_w = 0.05 pt within the derived bound | over 8 fresh records, each with a fresh user, the Δ returned gives σ_w = 0.05 pt (F-distribution window 0.877–1.152) | statistical | A10, A11 |
| the corrected Eq 13 closed form matches the calibrated Delta, the printed one does not | Δ = N√(ℓ/2)σ s/0.05 agrees with the calibration within its spread, and the paper's printed Eq 13 is off by more than 10× that tolerance | statistical, mutation-sensitive | A10, PC 19 |
| CalibrateScale ignores config.scale | two calibrations at scales 10⁻³ and 10²⁰ agree within an F window (0.834–1.200) | statistical | A10 |
| CalibrateScale rejects an invalid configuration | M = N is rejected | error path | |
| the watermark scales exactly as 1/Delta | the same keys and record decoded by an engine with 2Δ give exactly half the expected watermark | exact | A10 |
| CalibrateScale rejects a target sigma that is not positive | targets 0 and −0.05 are rejected | error path | |

### `test_scheme` (fast, 30 checks)

Encryption and decryption (§4, Eqs 1–5). One engine at `SmallConfig()`, two users, layout coordinates uniform in [0, 842] pt.

| Check | What it checks | Kind | Protects |
|---|---|---|---|
| **Key path (DecryptKey, Eq 4)** | | | |
| user 1 / user 2 recovers K exactly (padding slots round to 0) | one check per user: all 1,024 slots of a 32-byte key ciphertext round to the key bytes and the padding to 0 (P(any misround) = 5·10⁻⁹) | statistical | A9, D3 |
| **Key path near MaxAbsValue (Encode's 2^53 ceiling)** | | | |
| integers up to ±floor(MaxAbsValue) round-trip exactly | ±79,401, ±79,400, half and a third of it, 1 and 0 come back exactly from `DecryptKey`, although `Encode`'s double loses the low bits of coefficients above 2^53 (Fable review 1, finding 4) | statistical | A12 |
| **Signal path (DecryptSignal, Eq 5)** | | | |
| master-key decryption matches the coordinates | decrypting with s alone leaves only e_sys/Δ (< 10⁻⁴ pt) | exact | A7, A8 |
| watermark is non-zero | a user's decryption differs from the coordinates | exact | |
| watermark stays small relative to the coordinates | every slot's watermark is below 1 pt (9·10⁻²⁵ by `SlotTail`) | statistical | A11 |
| **Signal blocking (EncryptSignal)** | | | |
| 2.3 blocks of values use 3 ciphertexts | 2,348 values give 3 ciphertext and record blocks | exact | |
| decryption returns exactly the encrypted length | no padding values are returned | exact | |
| multi-block residual equals the expected watermark | the decrypted residual equals `ExpectedWatermark` over all three blocks (< 10⁻⁴) | exact | A14 |
| **Input validation** | | | |
| Encrypt rejects more than N/2 values | 1,025 values are rejected | error path | A12 |
| a signal whose length does not match its block count is rejected | `DecryptSignal` and `ExpectedWatermark` reject a length of N/2 with 3 blocks | error path | |
| Encrypt rejects \|value\| > MaxAbsValue on either side, naming the index and value | the no-wrap error names `value[i] = v` for negative and positive values | error path | A12 |
| Encrypt and EncryptSignal reject NaN, +inf and -inf, naming the index and saying it is not finite | non-finite values are rejected with "is not finite" | error path | A25 |
| values at +-MaxAbsValue decrypt to value + watermark without wrapping | a full block at ±bound decrypts to the value plus the expected watermark | exact | A12, Eq 14 |
| **Key generation (Setup, UserKeyGen)** | | | |
| a is 1 x l, s is l x 1, the trapdoor rows are 1 x (l - 2) | key and trapdoor shapes | exact | A5 |
| a_0 is the constant polynomial 1 | the first public-key polynomial is 1 (OpenFHE's computational MP12) | exact | PC (§4.1) |
| b - <a, s> is a small error e0 ..., b + <a, s> is not | b = ⟨a, s⟩ + e0 with e0 below σ·z(10⁻⁷/N), and the opposite sign convention gives no small error | statistical, mutation-sensitive | A7 |
| s has standard deviation sigma | the ℓN coefficients of s have std σ (χ² window) | statistical | §4.1 |
| every offset g_i = s_i - s satisfies <a, g_i> = 0 mod q | user offsets lie in the nullspace exactly | exact | §4.1, A6 |
| offsets are non-zero and two users' keys differ | g_i ≠ 0 and keys are distinct | exact | |
| copied keys keep their allocator: s_i - s works on them and throws on a key without one | copy-constructed and copy-assigned keys do arithmetic with the key on the left; a matrix assigned into a default-constructed one throws `bad_function_call` (negative control) | exact, mutation-sensitive | A18 |
| keys and ciphertexts stay usable after their engine is destroyed | a key and ciphertext made by a destroyed engine still multiply, subtract and decrypt identically | exact | A18 |
| **Encryption and decryption** | | | |
| c0 and e1 are 1 x l (a block is l + 1 polynomials) | ciphertext and record shapes | exact | PC (§8.1) |
| two encryptions of the same values differ in c0, c1 and e1 | encryption is randomized | exact | |
| decryption is deterministic, and a fresh encryption gives the same user another watermark | the same ciphertext decrypts identically twice; a new encryption of the same values decrypts differently | exact | |
| the master key recovers K exactly | the master key on the key path gives the key bytes | exact | |
| Encrypt zero-pads: the padding slots decrypt to 0 with the master key | padding slots are 0 | exact | |
| slot k is the plaintext polynomial at zeta^(5^k) | slots 0–3, 100 and N/2 − 1 match a naive evaluation of (c1 − ⟨c0, s⟩)/Δ at ζ^(5^k), independent of the engine's FFT | exact | A8 |
| **Signal blocking at the edges** | | | |
| lengths 1, N/2, N/2 + 1 and 3N/2 use 1, 1, 2 and 3 blocks | D = ⌈length/(N/2)⌉ | exact | |
| DecryptSignal and ExpectedWatermark return exactly length values | for each of those lengths | exact | |
| a whole signal's results are the blocks' results concatenated and truncated | the whole-signal overloads equal the per-block calls | exact | |

### `test_tracing` (fast, 32 checks)

Tracing (§6, A14, A15). Six users, user 2 the leaker; a one-block signal and a 2,348-value (three-block) signal. The brute-force section builds its own N = 256 engine.

| Check | What it checks | Kind | Protects |
|---|---|---|---|
| **Tracing (ExpectedWatermark, Eqs 6–8)** | | | |
| residual equals user 1's expected watermark | a decrypted residual equals `ExpectedWatermark` (< 10⁻⁴) | exact | A14 |
| tracing identifies the leaking user | the leaker has the highest normalized score | exact | A14 |
| **Offsets (OffsetSigma)** | | | |
| every component of the offsets has standard deviation OffsetSigma | each of the ℓ components of g_i over 6 users has std `OffsetSigma()` | statistical | A15, TM trust (sampler) |
| every component of the offsets is centered | √n·\|mean\| of each component stays below the sub-Gaussian bound | statistical | A15, TM trust (sampler) |
| OffsetSigma is OpenFHE's SPECTRAL_BOUND(N, l - 2, base), ~6.9e6 at N = 2048 | the value and its source | exact | A15 |
| **Per-trace deviation (TraceDeviation)** | | | |
| innocent scores divided by TraceDeviation have standard deviation 1 | over 30 records (rotating leaker), innocent S/D for the leak and for a random residual has std 1 (300 scores, effective χ²₂₈₄ window) | statistical, mutation-sensitive | A15 |
| for a residual on 4 values, innocent S / TraceDeviation also has standard deviation 1 | the same for a residual concentrated on 4 disjoint slots per record (χ²₁₅₀) | statistical | A15 |
| **Tracing API (TraceScores, TraceThreshold)** | | | |
| a single leaker is the only user accused | at ε = 10⁻⁷ on the three-block leak | statistical | A15, TM 2–3 |
| the leaker scores 1 | within 10⁻³ (its residual is its own watermark) | exact | A14 |
| TraceThreshold = TraceDeviation * sqrt(2 ln(n / epsilon)) | the threshold's definition (10⁻¹²) | exact | A15 |
| CrossBlockFactor counts the pairs of blocks per slot | `CrossBlockFactor(M)` equals an independent count f = 1 + Σ B_k(B_k − 1)/(2(ℓ + 1)M) for the 2,348-value leak (3 partial blocks) | exact | A14 |
| AccusationThreshold estimates the per-trace threshold of a clean leak of several blocks | the estimate (which includes f) matches τ within 5.33√(3.3/M) | statistical | A14, A15 |
| every member of an averaging coalition of 3 is accused, nobody else | a 3-copy average at ε = 10⁻⁷ | statistical | A14, A15, TM 2–3 |
| the members' scores sum to the coalition size | the scores of an exact average sum to 3 (10⁻³) | exact, mutation-sensitive | A14 |
| TraceScores rejects a residual of the wrong length | | error path | |
| TraceScores rejects a zero residual (a copy with no watermark) | | error path | |
| TraceDeviation rejects a residual of the wrong length | | error path | |
| TraceDeviation rejects a zero residual | | error path | |
| TraceThreshold rejects n = 0 and epsilon outside (0, 1) | n = 0, ε = 0 and ε = 1 | error path | A15 |
| TraceThreshold rejects a residual of the wrong length and a zero one | | error path | |
| a record whose length does not match its block count is rejected by TraceScores, TraceDeviation and TraceThreshold | | error path | |
| **Score and deviation identities** | | | |
| TraceScores = <w, ExpectedWatermark> / <w, w> for every user | the score's definition, computed independently | exact | A14, PC (Eqs 7, 11) |
| scores come in the users' order; no users give no scores | reversed users give reversed scores; an empty list gives none | exact | |
| TraceScores(alpha w) = TraceScores(w) / alpha and TraceDeviation(alpha w) = TraceDeviation(w) / \|alpha\| | for α = 3.7 and −2 | exact | A15 |
| scores and deviation do not depend on Delta | an engine with 2Δ, given half the leak, gives the same scores and D | exact | A14 |
| AccusationThreshold = sqrt(2 ln(n/eps)) sqrt((1 + 1/l) cMax / M) on one block | the a-priori estimate's closed form | exact | A15 |
| on B full blocks, CrossBlockFactor = 1 + (B − 1)/(2(l + 1)) and the estimate grows by its square root | B = 2, 3, 5; and f = 1 for M = 0 and one full block | exact | A14 |
| AccusationThreshold rejects M, n or cMax = 0 and epsilon outside (0, 1) | | error path | |
| a leak of 2 values has a threshold above 1 ...: untraceable | a two-value leak can never accuse (probability ε/n otherwise) | statistical | A15, TM 2 |
| with added noise the deviation narrows as predicted | D of a leak plus Gaussian noise matches the closed form σ√((σ²(1 + 1/ℓ)f + v)/M)/(σ² + v) | statistical | A15, X2 |
| the leaker's score is sigma^2 / (sigma^2 + v) | the noisy leaker's score lies in the derived interval around A/(A + C) | statistical | A14 |
| **TraceDeviation closed form (brute force, N = 256)** | | | |
| TraceDeviation matches s \|\|L^T w\|\| / <w, w> for 100 values (1 block) / 200 values (2 blocks) | one check per length (two lines): the closed form equals a brute force over every basis offset, including the cross-block terms of two blocks (10⁻⁹) | exact, mutation-sensitive | A15 (fix in c031353) |

### `test_serialization` (fast, 43 checks)

Serialization and hardened loading (A17, A23). Objects: keys, a key ciphertext and record, a three-block signal and record; a second engine with the same parameters loads them. Further engines differ in ring (N = 4096), base (2^15: width 6; 2^11: width 8), Δ, σ or q.

| Check | What it checks | Kind | Protects |
|---|---|---|---|
| **Serialization** | | | |
| Ciphertext + UserSecretKey: DecryptKey is identical | reloaded objects decrypt the key path identically | exact | A17 |
| SignalCiphertext: DecryptSignal is identical | | exact | A17 |
| SignalRecord + MasterSecretKey: ExpectedWatermark is identical | | exact | A17 |
| EncryptionRecord: ExpectedWatermark is identical | | exact | A17 |
| deserialized MasterSecretKey issues a new user with <a, s_new - s> = 0 exactly | the reloaded trapdoor still works | exact | A17 |
| deserialized PublicKey encrypts for it: decryption = values + expected watermark | | exact | A17 |
| a blob of the wrong type is rejected | | error path | A17 |
| a blob from a different ring is rejected | N = 4096 engine | error path | A17 |
| with forged matching parameters, the structure check rejects its size | a blob re-labelled with the other ring's parameters fails `CheckStructure` | error path | A23 |
| a truncated blob is rejected | | error path | A23 |
| **Deserialization hardening** | | | |
| Width() matches the trapdoor (8 for b = 2^10, 6 for b = 2^15) | | exact | A5 |
| a public key from another base is rejected (parameters) | | error path | A17 |
| a public key of the wrong width is rejected (its size) | with forged parameters | error path | A23 |
| a master key of the wrong width is rejected (its size) | with forged parameters | error path | A23 |
| base 2^11 has the same width as 2^10 | the case only the parameters block can catch | exact | A17 |
| blobs from base 2^11 are rejected by a base-2^10 engine, naming the base | every key, signal ciphertext and record | error path | A17 |
| and blobs from base 2^10 by a base-2^11 engine | the other direction | error path | A17 |
| keys load into an engine that differs only in Delta | keys survive a recalibrated Δ | exact | A17, B2 |
| ciphertexts and records from another Delta are rejected | | error path | A17 |
| a blob declaring an impossible size is rejected | a 2^63 − 1 length prefix | error path | A23 |
| a blob declaring a huge but allocatable size is rejected | a 2^26-element declaration | error path | A23 |
| and nothing of that size was allocated | peak memory grows by less than 64 MB | exact | A23 |
| a signal record declaring 2^40 values is rejected | before a template of that size is built | error path | A23 |
| **Header checks for every type** | | | |
| each type rejects another type's blob, naming both | for all seven types | error path | A17 |
| each type rejects another format version | version 1 for all seven types | error path | A17 |
| a tag length beyond any type's is rejected before reading the tag | tag length 1000 | error path | A17 |
| a key from another sigma is rejected, naming sigma | | error path | A17 |
| a key from another modulus is rejected, naming q | | error path | A17 |
| a coefficient equal to q is rejected | per-polynomial check after the structure check | error path | A17 |
| 20 shapes load twice, correctly across the template cache's clears | | exact | A23 |
| the template cache is bounded (64 large shapes keep < 48 MB) | resident memory after 64 distinct 1.3 MB shapes | exact | A23 |
| **Round trips and layout** | | | |
| every type re-serializes bit-identically after loading | | exact | A17 |
| loaded polynomials are in EVALUATION format on the engine's ring | | exact | A17 |
| a blob starts with its tag, version 2 and the 36-byte parameters block; ldw::Serialize writes the parameters given | the header layout, byte by byte | exact | A17 |
| the empty blob, every sampled prefix and a trailing byte are rejected | 13 prefix lengths and one extra byte | error path | A23 |
| format version 3 and a tag length of 65 are rejected | | error path | A17 |
| each parameter mismatch names the parameter and both values | exact messages for N, q, base, σ and the scale's prefix | error path | A17 |
| a Delta differing in the last bit rejects ciphertexts and records | Δ is compared exactly | error path, mutation-sensitive | A17 |
| a coefficient equal to q - 1 is accepted | the largest valid coefficient | exact | A17 |
| a signal blob whose length and block count disagree is rejected by its size (the structure check) | | error path | A23, F10 |
| **Byte-flip fuzz** | | | |
| every flipped header byte of a SignalRecord blob is rejected | bits 0 and 7 of every header byte | error path | A17, A23 |
| a flipped declared length loads only as a length with the same block count | | exact | A23 |
| a flipped byte anywhere either loads or is rejected with invalid_argument | 300 seeded flips over three blobs: no other exception | error path | A17, A23 |

### `test_production` (fast, 9 checks)

Production parameters (§7): one engine with the defaults (N = 2^15), one user, one record of 16,384 slots at 842 pt.

| Check | What it checks | Kind | Protects |
|---|---|---|---|
| trapdoor has 6 gadget digits (b = 2^10) | the public key has width 8 | exact | A5 |
| sigma_w is within 10% of 0.05 pt | one record's watermark size (a margin over 5 std of sampling plus the ±1% calibration) | statistical | A10, A11 |
| A3 page coordinates (1191 pt) fit | `MaxAbsValue()` > 1191 | exact | A12, Eq 14 |
| decryption = coordinates + expected watermark | | exact | A14 |
| Encrypt rejects values beyond the no-wrap bound | | error path | A12 |
| q is a single 58-bit prime below 2^64 (one tower) | | exact | A4 |
| 16,384 slots per block, width 8 | | exact | A5 |
| MaxAbsValue = q/2/Delta - 1 = ... pt | exactly, between 1266 and 1268 | exact | A12 |
| OffsetSigma = SPECTRAL_BOUND(N, 6, 2^10) = ... | between 2.7e7 and 2.75e7 | exact | A15 |

### `test_statistics` (slow, 11 checks)

Statistics at production parameters (about 25 s): 24 users, 30 records of 16,384 random layout values, the leaker rotating through the users. The per-slot offset check runs at N = 2,048 with 400 users (about 20 s more).

| Check | What it checks | Kind | Protects |
|---|---|---|---|
| sigma_w = 0.05 pt within the calibration and sampling bound | over 491,520 slots, within 1% plus sampling | statistical | A10, A11 |
| innocent scores spread as sqrt((1 + 1/l)/M) | 690 innocent scores against the a-priori model | statistical | A14, A15 |
| innocent scores divided by TraceDeviation have standard deviation 1 | χ²₆₈₀ window | statistical | A15 |
| the largest innocent z stays inside the bound | max S/D below √(2 ln(count/10⁻⁷)) | statistical | A15, TM 3 |
| every leaker scores 1 | within 10⁻³ in all 30 records | exact | A14 |
| the slots beyond 0.15 pt follow the scale-mixture tail | the count beyond 3σ_w matches `SlotTail` (about 0.5%, not 0.27%) | statistical | Eq 12, PC 11 |
| the slot kurtosis is 3(1 + 1/l) | mean per-record kurtosis | statistical | PC 11 |
| AccusationThreshold matches the per-trace threshold at production | mean ratio over 30 one-block records | statistical | A15 |
| CalibrateScale at production reproduces the default Delta | within 1% plus one calibration's spread | statistical | A10 |
| components 0 and 1 follow the trapdoor slot by slot with slope 1 | at N = 2,048 with 400 users, each slot's offset variance in components 0 and 1 regressed on the trapdoor's slot energy c²Σ\|σ_k(e_j)\|²/s² (and r): slope 1 within z·se (OpenFHE 1.5.1's known per-slot deviation; fails if an upgrade or the sampler patch changes it) | statistical | A15, TM trust |
| components 2 and 3 do not follow the trapdoor (slope 0) | the same regression on components 2 and 3: slope 0 within z·se | statistical | A15 |

---

## Python engine tests (`engine/python/tests/`)

### `test_bindings.py` (fast, 23 functions, 53 collected)

The `ldw_engine` API (B1–B3): opaque objects, bytes I/O, parameter checks and errors as `ValueError`. Fixtures: `keys` (an engine at `SMALL_CONFIG`, keys, three users), `signal` (2,500 values, three blocks), `own_objects`, `foreign` (base 2^11).

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_config_and_properties` | `config`, `slot_count` 1,024, `width` 8 and `max_abs_value` of the small engine | exact | fast | B2 |
| `test_objects_have_types_and_no_constructor` | `setup` and `encrypt_signal` return the opaque types, `.length`/`.blocks` are (2500, 3), the repr names N, `PublicKey()` is a `TypeError` | exact | fast | B2 |
| `test_bytes_round_trip` | every type survives `to_bytes` and its `load_*` with identical bytes; a reloaded key decrypts a reloaded ciphertext in a second engine | exact | fast | A17, B2 |
| `test_key_path_is_exact` | all 1,024 slots of three users decrypt to 256 byte values and zero padding | statistical | fast | A9, D3 |
| `test_signal_path_matches_expected_watermark` | each user's residual is non-zero, below 1 pt and equal to `expected_watermark` | statistical, exact | fast | A14 |
| `test_trace_scores` | only the leaker exceeds `trace_threshold` at ε = 10⁻⁷; τ = D√(2 ln(n/ε)); `cross_block_factor` equals an independent count and the a-priori estimate (which includes it) matches τ on 3,000 values (3 blocks); bad n, ε, residual length, zero residual and c_max = 0 raise | statistical, error path | fast | A15 |
| `test_bad_blobs_and_objects_raise` | junk, another type's blob and a `SignalCiphertext` blob as `Ciphertext` raise `ValueError`; a wrong object type raises `TypeError`; objects and blobs from N = 2048 are rejected by an N = 1024 engine naming N | error path | fast | A17, B2 |
| `test_objects_carry_their_engine_parameters` | base 2^11 (same width): objects and blobs are rejected both ways naming the base and both values; scale 2^41: keys are accepted as objects and bytes and decrypt correctly, ciphertexts and records are rejected naming the scale | error path, mutation-sensitive | fast | A17, B2 |
| `test_every_method_rejects_an_object_of_another_engine` (16 cases: every method × object argument) | each call succeeds with its own objects, and fails naming the argument and both bases when that one argument comes from the base-2^11 engine | error path | fast | B2 |
| `test_only_ciphertexts_and_records_depend_on_the_scale` (16 cases, as above) | a scale-2^41 engine accepts every key argument and rejects every ciphertext and record argument, naming the scale | error path | fast | B2 |
| `test_invalid_config_and_values` | N = 3000, base 1000 and `bit_size` 13 ("no prime") raise; a value twice the no-wrap bound raises | error path | fast | A12, A24 |
| `test_type_stubs_match_the_module` | `_native.pyi` declares exactly the classes and public members of the compiled module | exact | fast | B2 |
| `test_defaults_are_production_and_keyword_only` | `Engine().config` is production; a positional argument is a `TypeError` | exact | fast | A4–A6, A10 |
| `test_no_object_has_a_python_constructor` | none of the six object types can be constructed from Python | exact | fast | B2 |
| `test_results_have_the_documented_types` | `decrypt_key` gives `slot_count` ints (not bools); `decrypt_signal` and `expected_watermark` give floats of the signal's length | exact | fast | |
| `test_properties_match_their_definitions` | q is 58-bit, `max_abs_value` = q/2/Δ − 1, `offset_sigma` ≈ 6.9e6, `accusation_threshold`'s closed form on one block and on 2, 3 and 5 full blocks with `cross_block_factor` = 1 + (B − 1)/(2(ℓ + 1)) (instance methods), `calibrate_scale` static | exact | fast | A12, A15 |
| `test_input_limits_raise_value_error` | more than N/2 values; the no-wrap message names index and value; NaN and ±inf "is not finite", through `encrypt` and `encrypt_signal` | error path | fast | A12, A25 |
| `test_sigma_and_modulus_mismatches_are_named` | engines with σ = 6.38 and a 50-bit q reject objects, naming the parameter | error path | fast | B2 |
| `test_to_bytes_writes_the_parameters_the_object_carries` | a key loaded by a scale-2^41 engine re-serializes differing only in the 8-byte scale field | exact | fast | A17, B2 |
| `test_loaded_objects_trace_like_the_originals` | `trace_scores` with reloaded record, keys and master key in a second engine equals the originals' exactly | exact | fast | A17 |
| `test_the_package_ships_its_stubs_and_warns_about_raw_doubles` | `py.typed` ships, every public method and property has a docstring, `decrypt_signal`'s says "Never publish" | exact | fast | B2, C7 |
| `test_every_method_documents_each_argument` | every argument in a method's signature line appears in its docstring | exact | fast | B2 |
| `test_an_empty_signal_has_no_blocks` | an empty signal encrypts to 0 blocks; `decrypt_signal` and `expected_watermark` return empty lists | exact | fast | A25 |

### `test_calibration.py` (slow, 1 function, 2 collected)

Calibration of the accusation threshold over about 10⁴ innocent scores (G3, A15), about 1 minute: 200 users at N = 2048 (Δ = 1.815e12), records of 1,024 values.

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_innocent_spread_and_false_accusations` (c = 1 over 50 records; c = 4 over 25 records) | the innocent spread is √((1 + 1/ℓ)c/M); innocent S/D has std 1; false accusations at ε = 10⁻² stay within a Poisson bound of the Gaussian expectation; for c = 4, members spread around 1 as √((1 + 1/ℓ)(c − 1)/M) | statistical | slow | A14, A15, TM 3 |

---

## Middleware tests (`middleware/tests/`)

### `test_signal.py` (fast, 75 functions, 115 collected)

The Signal/Syntax split (`ldw.signal`, C1–C10, C14, D5): which values are Signal, their units, chains, offsets, written precision, the baseline zeros, the fingerprint, the public read/rewrite API and the file-level properties a copy keeps (C11). Synthetic PDFs from `make_pdf`/`text_document`/`glyph_document`, and from `raw_pdf` for the file-level tests; no store. `assert_round_trip` checks that the Syntax has zeros, and that injecting the original Signal restores every word position (10⁻⁴ pt) and the extracted values.

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_pymupdf_document` | a two-page PyMuPDF document (20 values) round-trips | exact | fast | C6 |
| `test_syntax_hides_positions` | a `Tm`'s e, f are Signal and the Syntax draws the word at the origin | exact | fast | C1, C6 |
| `test_scaled_text_space_is_normalized_to_points` | a `Td` in 12-pt text space is normalized by k = 12 | exact | fast | C2 |
| `test_text_line_chains_are_absolute` | each `Td` is the line's position since `BT`; noise on one line moves no later line | exact | fast | C8 |
| `test_td_leading_stays_in_syntax` | only `TD`'s tx is Signal; its ty (the leading `T*` reuses) stays | exact | fast | C1 |
| `test_nested_cm` | nested `cm` translations normalized by the accumulated scale | exact | fast | C2 |
| `test_rotation_keeps_unit_length` | a rotation has unit k | exact | fast | C2 |
| `test_linear_parts_stay_in_syntax` | the linear part of `cm` is written unchanged | exact | fast | C1 |
| `test_form_xobject_processed_once` | a Form XObject is walked at its first `Do` (k from its `/Matrix`); later uses add nothing | exact | fast | C5 |
| `test_multiple_content_streams` | a page's several content streams are all walked | exact | fast | C5 |
| `test_user_unit` | `/UserUnit` 2 doubles the normalized values | exact | fast | C2 |
| `test_out_of_range_values_get_coarse_offsets` | values beyond ±1024 pt get multiples of 1024 in the manifest, and inject restores the original operands | exact | fast | C3 |
| `test_count_and_fingerprint_of_split` | `count`, the manifest's count and the values agree (16); the fingerprint is 64 hex digits and equal for the PDF, its Syntax and `read` | exact | fast | D5 |
| `test_same_count_different_documents_have_different_fingerprints` | four pairs with equal counts but another operator, unit, chain link or layout have different fingerprints | exact, mutation-sensitive | fast | D5 |
| `test_fingerprint_survives_resaving_without_metadata` | a re-saved, linearized copy without metadata keeps the fingerprint | exact | fast | D5 |
| `test_fingerprint_ignores_an_inserted_noop` | an inserted `q Q` changes neither the fingerprint nor the extracted values | exact | fast | D5 |
| `test_structure_mismatch_is_rejected` | extracting with another document's manifest, and injecting too few values, raise `ValueError` | error path | fast | C6 |
| `test_legacy_manifests_keep_the_fixed_c7_step_in_points` | with a format-1 manifest (documents from before 2026-10-27), for units 0.01, 1 and 12 every written step is in [WRITE_STEP, 10·WRITE_STEP), WRITE_STEP ≥ MIN_SAFE_STEP, and each `Td` is the rounded difference of the targets (no feedback), as before | exact | fast | C7, TM 4 |
| `test_split_records_the_decimals_of_each_operator_class` | the manifest's `decimals` are the original's maximum per class (`Td` with `TD`, `Tm`, `cm`; trailing zeros count, integers have none), only for the classes present; `class_decimals`, `written_decimals`, `operator_class` | exact | fast | C7 |
| `test_copies_write_the_decimals_of_each_class` | with every class at 3 decimals (k = 1), a copy writes at most 3 per value and exactly the original's maximum per class | exact (seeded) | fast | C7 |
| `test_a_whole_number_class_is_written_at_the_coarsest_step` | whole-number classes get the fewest decimals with a step ≤ 0.001 pt: 3 at k = 1, 2 at k = 0.1, 5 at k = 12 | exact (seeded) | fast | C7 |
| `test_many_decimals_are_clamped_to_the_c7_step` | classes with 7 and 9 decimals are written with `decimals_for(k)` (6 at k = 1, 5 at k = 0.25), never a step below WRITE_STEP | exact (seeded) | fast | C7, TM 4 |
| `test_matched_decimals_sweep` | for k from 10⁻⁵ to 10⁴ and D from 0 to 13, the step lies in [the C7 step, 0.001 pt] and d = D whenever D's step does | exact | fast | C7, TM 4 |
| `test_error_feedback_keeps_every_position_within_half_a_step` | along a 300-line chain at 3 decimals, every position is within 0.0005 pt of its target; rounding the differences without feedback drifts beyond 0.002 pt | exact (seeded) | fast | C7, C8 |
| `test_format_keeps_integer_digits` | `format_operand` cases (integers, negative zero, trailing zeros, rounding) | exact | fast | C7 |
| `test_unreadable_instructions_are_skipped` | an unmatched `Q`, malformed `cm`/`Td`, a `Td` with k below the write step and an inline image stay in the Syntax, written back unchanged | exact | fast | C6, C7 |
| `test_operands_are_written_exactly` | operands below 10⁻⁶ or beyond 15 significant digits keep their digits (pikepdf's own encoding rounds them); a k = 40 value gets 7 decimals (its ty, written 0, is a baseline zero) | exact | fast | C7 |
| `test_resources_inherited_from_the_page_tree` | a page without `/Resources` uses its parent's Form XObjects | exact | fast | C5 |
| `test_form_xobject_drawn_at_several_scales_takes_its_first_unit` | a form drawn at scale 2 then 1 takes k = 2, and its second use moves half as far | exact | fast | C5, TODO "Middleware coverage gaps" |
| `test_malformed_manifests_are_rejected` | undecodable, non-JSON and non-object manifests, and an unknown format, raise named `ValueError`s | error path | fast | C6 |
| `test_signal_values_describe_each_value` | `signal_values` gives index, operator, operand position, k, chain link, the written `Decimal` (trailing zeros kept), value and point | exact | fast | C10 |
| `test_rewrite_signal_with_none_keeps_the_signal` | `fn` returning None leaves every operand's text and the fingerprint | exact | fast | C10 |
| `test_rewrite_signal_writes_a_float_with_the_c7_step` | without a manifest, a float is written with `decimals_for(k)` decimals | exact | fast | C7, C10 |
| `test_rewrite_signal_writes_a_decimal_exactly` | a `Decimal` is written as given | exact | fast | C10 |
| `test_rewrite_signal_changes_only_the_values_fn_replaces` | `fn` sees the original values; only the replaced operand changes, and the later points of its chain move | exact | fast | C8, C10 |
| `test_rewrite_signal_rejects_values_that_are_not_finite` | NaN and infinities (float and `Decimal`) raise, naming the value's index | error path | fast | C10, A25 |
| `test_only_translations_are_signal` | `TL`, `'`, `"`, `TJ` kerning, path coordinates and a form's `/Matrix` translation are Syntax and written back exactly | exact | fast | C1 |
| `test_nested_form_xobjects_are_walked` | a form inside a form is walked with both `/Matrix` scales in its k | exact | fast | C5 |
| `test_annotation_appearances_are_untouched` | annotation appearance streams are not Signal and are written back unchanged | exact | fast | C5 |
| `test_the_syntax_keeps_no_signal_value_and_no_metadata` | no original value survives anywhere in the uncompressed Syntax; split and inject write no metadata | exact | fast | TM 1, D5 |
| `test_units_of_non_uniform_and_degenerate_spaces` | x and y units differ under a non-uniform scale (row norms); a degenerate space leaves its `Td` in the Syntax | exact | fast | C2 |
| `test_every_chain_reset_operator` | `BT`, `Tm`, `cm`, `q` and `Q` each start a new chain; `chains`, `signal_values` and `read` agree | exact | fast | C8 |
| `test_coarse_offsets_leave_at_most_half_a_step` | after the offset every value is within ±512 pt | exact | fast | C3 |
| `test_the_amplitude_cap_keeps_the_key_secrecy_floor` | the finest step of a shaped value's decryption, WRITE_STEP·σ_w/MAX_AMPLITUDE (5·10⁻⁸ pt today), is at least 10·MIN_SAFE_STEP | exact | fast | C7, C13, TM 4 |
| `test_written_precision_constants_and_sweep` | WRITE_STEP = 10⁻⁶, MIN_SAFE_STEP = 10⁻⁹; for k from 10⁻⁵ to 10⁴ the step is in range; fixed-point text, never an exponent | exact | fast | C7, TM 4 |
| `test_inject_writes_the_matched_rounding_of_each_value` | each written operand is `format_operand` of the difference from the previous read-back position with `matched_decimals(k, D)` (3, 4 and 5 decimals at k = 1, 2, 24 for classes with 1, 0 and 2), never the raw double; each position within half a step | exact | fast | C7, C8 |
| `test_signal_values_are_immutable` | `SignalValue` is frozen | exact | fast | C10 |
| `test_rewrite_signal_writes_like_inject` | rewriting a decrypted copy with its own values gives identical content streams | exact | fast | C10 |
| `test_rewrite_signal_with_a_manifest_writes_like_inject` | with the manifest, rewriting with None or the copy's own values changes nothing; shifted floats get the matched decimals and land within half a step of the intended positions (error feedback); without a manifest or with a legacy one, `decimals_for(k)` and no feedback | exact | fast | C7, C10 |
| `test_rewrite_signal_checks_the_manifest` | a manifest of another count, or without the document's classes, raises | error path | fast | C7, C10 |
| `test_malformed_decimals_raise_value_error` (8 cases: missing, a list, negative, float, string, boolean, a missing class, an unknown class) | `inject` and `rewrite_signal` raise "malformed Signal manifest", never fall back to another rule | error path | fast | C7 |
| `test_every_manifest_format_is_read_and_others_rejected` | `extract` reads formats 1, 2 and 3 (shaped, C13) alike, every walk value (`split(..., baseline_zeros=False)` gives format 2); format 4 (C14) reads the walk without its baseline zeros; formats 0, 5, None, "2" and true are refused | error path | fast | C7, C13, C14, D4 |
| `test_no_private_signal_name_is_used_outside_signal_py` | no file in `middleware/`, `evaluation/`, `corpus/` or `scripts/` uses a private `signal._*` name (the pattern is checked against probes first) | exact | fast | C10 |
| `test_fingerprint_definition` | the fingerprint is the SHA-256 of the documented per-slot lines (format 1) | exact | fast | D5 |
| `test_layout_and_manifest_round_trip` | manifest format 4 (count, offsets, decimals, baseline zeros) round-trips through `dump_manifest`/`load_manifest`; `Layout.signal` equals `extract` | exact | fast | C6 |
| `test_malformed_offsets_raise_value_error` (15 cases: a list, out-of-range, negative and non-integer indices, strings, booleans, None, NaN, infinities, 1e400, a huge integer, a JSON 1e400) | `extract` and `inject` raise "malformed Signal manifest", not another exception or a non-finite value | error path | fast | C3 (fix in c031353) |
| `test_inject_refuses_non_finite_values` (NaN, +inf, −inf) | `inject` raises naming the value's index | error path | fast | C10, A25 |
| `test_copies_keep_the_header_lines_and_version` (4 headers: qpdf's length, longer with CR/CRLF ends, a long binary comment, text on the header line alone) | the Syntax PDF and a copy start with the original's header and comment lines byte for byte, have its version and open without warnings | exact | fast | C11 |
| `test_headers_that_cannot_be_kept_keep_the_version` (a bare `%PDF-1.3`, a header line holding `obj`) | the output keeps qpdf's comment line, with the original's version | exact | fast | C11 |
| `test_copies_keep_both_id_strings` | both /ID strings are the original's in the Syntax PDF and a copy; without an original /ID two copies are byte-identical (content-hash /ID) | exact | fast | C11, C4 |
| `test_copies_of_a_linearized_original_are_linearized` | a linearized original gives linearized outputs that pass qpdf's linearization check, with its /ID; a non-linearized one does not | exact | fast | C11 |
| `test_rewritten_content_streams_keep_the_zlib_level` (levels 1, 6, 9) | a rewritten content stream is exactly `zlib.compress(data, level)` at the original's level | exact | fast | C11 |
| `test_an_unknown_compressor_keeps_its_zlib_header_level` | a stream no zlib level reproduces (memLevel 1) is rewritten with the same two zlib header bytes | exact | fast | C11 |
| `test_no_earlier_revision_or_orphan_reaches_the_syntax_or_a_copy` | an incremental update's earlier content stream and an unreferenced stream, both holding clean coordinates, appear in neither the Syntax PDF nor a copy (raw bytes, every decoded stream, and the copy fully uncompressed) | security invariant | fast | C11 |
| `test_baseline_zeros_leave_the_signal` | `split` lists exactly the `Td` ty written as 0 (`0.0`, `-0` too; not tx = 0, `TD`, or 0.001) as `baseline_zeros` (format 4) and leaves them out of the Signal: M = walk values − zeros on a glyph document; `signal_slots` maps the Signal to the walk; Syntax, fingerprint and walk equal the pre-C14 split's (`baseline_zeros=False`, format 2); `Layout.signal_chains` skips the zeros to the nearest Signal ancestor and equals `chains` for format 2 | exact | fast | C14, C8, D5 |
| `test_a_copy_writes_baseline_zeros_as_0_and_glyphs_share_their_baseline` | on a pdfium-style page (seeded stand-in watermark) every baseline zero's operand is written `0` exactly where the original's is, the x operands move, and PyMuPDF finds 6 baselines of 8 glyphs each in the copy as in the original (every line shifted as one); each zero sits at its predecessor's position | exact (seeded) | fast | C14 |
| `test_chains_through_baseline_zeros_keep_error_feedback` | 200 lines interleaving kept values and zeros at k = 0.75, a zero anchoring the y chain: every Signal position is within half its step of the target at depths over 500, `extract` gives the walk positions at `signal_slots`, every zero is written 0 at its predecessor's position | exact (seeded) | fast | C14, C7, C8 |
| `test_baseline_zeros_come_from_the_manifest_only` | an attacker writing a kept ty as 0 and a zero as 0.5 changes what a re-detection would find, not the Signal read with the manifest (M values at the manifest's slots); `rewrite_signal` visits every walk value; the edited zero moves its chain's next line start by 0.5 pt | exact | fast | C14, C10 |
| `test_malformed_baseline_zeros_raise_value_error` (9 cases: missing, a string, floats, booleans, unsorted, repeated, negative, outside the walk, a `Td` tx) | `extract` (but for the tx case, which it cannot see), `inject` and `rewrite_signal` refuse them; `baseline_zeros` in format 2 is refused | error path | fast | C14 |
| `test_shapes_equal_for_original_syntax_and_copy` | the slot shapes (format 1) of a page drawing a Form XObject are the same for the original, its Syntax PDF and a copy | exact | fast | D18 |
| `test_shapes_join_to_the_fingerprint_order` | concatenated, the tokens are the walk's values in order (operator, operand, k, chain distance or `-`), one per value; each stream's hash is the SHA-256 of its tokens (a text document and `PIC.pdf`) | exact | fast | D18, D5 |
| `test_shapes_size` | `PIC.pdf`'s `shape.json` is under 100 KB | exact | fast | D18 |
| `test_shapes_use_the_read_only_walk` | on 12 pages of 1,500 path operators each, `signal.shapes`' Python memory peak (tracemalloc) stays below a quarter of the full walk's (`signal_values`): the read-only walk releases each stream | exact | fast | D18 |
| `test_malformed_graphics_are_skipped_and_named` (a Form's resources, an /XObject entry, a Do operand, a Form /Matrix) | each malformed element is skipped, not a crash: `read()` names it once in `Layout.skipped` ("page 1: …") and still reads the page's values; `split()` raises a `SkippedElementWarning` naming it | exact, error path | fast | traversal audit 2026-12-15 |
| `test_values_too_large_to_represent_are_left_unwatermarked` | a `cm` whose scale overflows a double: `split` warns (`SkippedElementWarning`) instead of raising OverflowError, `read()` skips the same values (same count, all positions finite) and names them, the sane Td chain is still read, and a copy reads back the same | exact, error path | fast | traversal audit finding 7 |

### `test_payload.py` (fast, 18 functions, 39 collected)

The payload file, its authentication and K's encoding (D1, D2, D3, D8): conftest's store and the standard document's payload.

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_payload_round_trip` | `from_bytes(to_bytes())` is equal; a truncated payload and a PDF are rejected | exact, error path | fast | D1 |
| `test_unsigned_payload_versions_are_rejected` | version 1 (unsigned) is rejected | error path | fast | D8 |
| `test_tampering_is_detected` (header, c_sig, c_syn, signature) | one flipped bit in each region is caught by the signature check, before GCM or the parser | error path | fast | D8 |
| `test_recipient_cannot_forge_a_payload` | a recipient re-sealing C_syn around a crafted c_sig passes GCM but not the client, also when re-signed with another key | error path, mutation-sensitive | fast | D8, TM 4 |
| `test_each_parsing_failure_is_named` | truncation inside a length and inside a body, at the signature, a trailing byte and a bare magic are named | error path | fast | D1 |
| `test_a_nonce_of_the_wrong_size_is_named` (0, 11, 13 bytes) | the parser names the nonce length | error path | fast | D1 (fix in c031353) |
| `test_a_signature_of_the_wrong_size_is_named` (0, 63, 65 bytes) | the parser names the signature length | error path | fast | D8 (fix in c031353) |
| `test_a_wrong_syntax_key_fails_authentication` | a random K fails AES-GCM | error path | fast | D2 |
| `test_payload_layout` | magic, version 3, engine config, doc id, five length-prefixed sections (nonce 12, signature 64 bytes), the associated-data and signed-bytes boundaries, and the blob types of c_key and c_sig | exact | fast | D1, D4, D8 |
| `test_other_magics_and_versions_are_rejected` | another magic and version 4 | error path | fast | D1 |
| `test_the_signature_covers_every_byte` (header, c_key, c_sig, nonce, c_syn, signature) | `verify` passes, and fails after one flipped bit in that section | error path | fast | D8 |
| `test_gcm_binds_the_header_and_ciphertexts` (config, doc_id, c_key, c_sig, nonce) | tampering with any field before C_syn fails AES-GCM on its own | error path | fast | D1 |
| `test_syntax_container_and_fresh_keys` | C_syn is u32 length, manifest, Syntax PDF; a new encryption draws a new K, nonce and doc id; the doc id appears once in clear | exact | fast | D2, D5 |
| `test_key_spacing_fits_and_keeps_its_margin` (σ_w = 0.02, 0.03, 0.04, 0.05, 0.1, 0.2) | with production's no-wrap bound scaled to σ_w, the spacing is a power of two, every stored byte value fits the bound, and s/2 is at least 49σ_w (s = 8 at 0.05) | exact | fast | D3 |
| `test_key_spacing_of_the_engines` | production's engine gets s = 8; the test ring's spacing satisfies 128·s ≤ bound < 256·s | exact | fast | D3 |
| `test_decode_key_rounds_to_the_nearest_spaced_value` | rounded slots off by up to ±3 (< s/2) decode to K; a slot outside the byte range or a short key is refused; version 2 decodes the bytes themselves | exact, error path | fast | D3 |
| `test_version_2_payloads_still_open` | a version-2 payload (K unspaced, re-sealed and re-signed) parses as version 2 and decrypts to the same copy as the version-3 payload with the same c_sig | exact, end-to-end | fast | D3 |
| `test_the_payload_carries_nothing_in_clear` | neither the Syntax, the manifest nor any document text appears in the payload's bytes (patterns of 8+ bytes: chance hit ~2·10⁻¹⁴) | exact | fast | TM 1 |

### `test_credential.py` (fast, 3 functions)

User credential files (D9), from conftest's store.

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_credential_round_trip` | the fields and bytes round-trip; truncated, padded, wrong-magic blobs and a bare user key are rejected | exact, error path | fast | D9 |
| `test_each_credential_failure_is_named` | a newer version, truncation at each section, trailing bytes and a 31-byte broadcaster key each have their message | error path | fast | D9 |
| `test_credential_layout` | magic LDWK, u16 version 1, u64 32 and the broadcaster key, u64 length and the user key | exact | fast | D9 |

### `test_store.py` (22 functions, 27 collected; 1 slow)

The broadcaster's store (D6, D8, D9, D16): conftest's store, or a fresh store per test in `tmp_path`.

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_secrets_are_private` | `master.key`, `signing.key` and every user key are 0600 | exact | fast | D6, TM trust (store) |
| `test_users_and_credentials_agree` | `credentials()` is sorted like `user_ids()`; each holds the broadcaster key and the user's key | exact | fast | D9 |
| `test_users_are_listed_without_loading_keys` | with every key loader patched to fail, `user_ids` and `user_count` work; `iter_users(3)` gives batches of 3 and 1 in order; batch size 0 and an unknown user raise | exact, error path | fast | D6 |
| `test_store_reopens_with_the_same_keys` | reopening gives the same config, broadcaster key and public key | exact | fast | D6 |
| `test_invalid_and_duplicate_user_ids_are_rejected` | ten invalid ids (empty, slashes, `..`, whitespace, leading `-`, `_`, `.`) and a duplicate are rejected; `users/` is unchanged | error path | fast | D6 |
| `test_user_ids_with_dots_dashes_and_underscores_pass` | valid ids with `.`, `-`, `_` are accepted | exact | fast | D6 |
| `test_a_planted_symlink_is_never_followed` | a dangling symlink at a user's key path makes `add_user` fail and writes nothing at its target; `_write_private` refuses it without leaving a temporary file | error path | fast | D6, TM trust (store) |
| `test_a_second_add_user_for_one_id_fails` | a second `add_user` fails; a simulated concurrent one finishing after the existence check also fails and the winner's credential stays | error path | fast | D6 |
| `test_modes_do_not_follow_the_umask` (umask 000, 022, 077, 277) | every store directory is 0700 and every file (the twelve kinds, `shape.json` included) 0600, also under 0277, which only the explicit `fchmod`/`chmod` survive | exact | fast | D6 |
| `test_stores_writable_by_others_are_refused` (root, `users`, `documents`) | 0755 is accepted and left; 0775 and 0757 are refused naming the directory, mode and `chmod go-w` | error path | fast | D6 |
| `test_stores_without_a_signing_key_are_rejected` | a store without `signing.key` is refused | error path | fast | D8 |
| `test_create_refuses_a_non_empty_directory` | | error path | fast | D6 |
| `test_unknown_documents_are_rejected` | an unknown id and a non-UUID | error path | fast | D6 |
| `test_a_directory_without_a_store_is_rejected` | "not an ldw store" | error path | fast | D6 |
| `test_reopening_keeps_the_master_key_and_caches_loaded_keys` | same master key; the loaded public and master keys are cached objects | exact | fast | D6 |
| `test_users_are_listed_without_reading_any_key` | listing works with a corrupt and an unreadable (0000) key file | exact | fast | D6 |
| `test_a_failed_link_leaves_no_file` | a write failing before its hard link leaves neither the file nor a temporary file | error path | fast | D6 |
| `test_documents_are_stored_as_specified` | `document()` returns record, original (f64 LE in `original.bin`) and manifest; `meta.json` has name, count, fingerprint and creation time (no `dither` since C9's code was removed); `layout.json` and `render.json` hold the original's fingerprints, returned by `identification()`; `walk_counts()` gives the walk count (M plus the baseline zeros, C14); an existing document id is never overwritten | exact | fast | D5, D6, D16, D17 |
| `test_documents_without_the_newer_records_are_listed_without_them` | a document without `layout.json`, with an unreadable `render.json` and without a structural fingerprint is left out of `identification()` and `fingerprints()` without an error, and keeps its count | exact | fast | D16 |
| `test_store_original_matches_document` | `original()` returns `document()`'s original and manifest without the record; an unknown id raises | exact, error path | fast | D16 |
| `test_concurrent_add_user_processes` | two processes adding the same id: exactly one succeeds and its credential is the stored one | end-to-end | slow | D6 |
| `test_old_documents_have_no_shapes` | `encrypt_document` writes `shape.json` (0600) equal to `signal.shapes`; `original()` returns `document()`'s original and manifest; a document added without shapes (before D18) has none | exact | fast | D18, D6 |

### `test_client.py` (13 functions, 14 collected; 1 slow)

Client decryption (§5.2): conftest's store, payload and the four users' copies, and the glyph document's (`glyph_payload`).

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_syntax_is_recovered_exactly` | every copy has the original's text and fonts on every page | exact | fast | D2 |
| `test_copies_carry_no_document_id` | copies add no document info keys or XMP, and contain neither "LDW" nor the doc id in any form | exact | fast | D5 |
| `test_layout_carries_a_small_watermark` | per-line shifts (612 per axis) have σ between 0.03 and 0.0725 pt and a maximum below `max_abs_bound` | statistical | fast | A11, C8 |
| `test_users_get_different_copies` | four distinct PDFs | exact | fast | |
| `test_wrong_key_is_rejected` | another broadcaster's credential fails the signature; the right broadcaster key with another store's user key fails "key decryption" | error path | fast | D8, D9 |
| `test_credential_from_another_store_is_rejected` | a user key from a base-2^11 store is rejected naming another store and both bases | error path | fast | B2 |
| `test_signature_is_checked_before_any_lattice_decryption` | with `Engine` replaced by a recorder, a bad signature raises before any engine is built or used | error path, mutation-sensitive | fast | D8, TM 4 |
| `test_the_same_user_gets_the_same_layout_again` | decrypting again gives identical bytes (with a two-entry /ID); users differ in the Signal itself | exact | fast | (fix in c031353) |
| `test_the_pdf_id_does_not_depend_on_the_time` | two decryptions 1.1 s apart are byte-identical | exact | slow | (fix in c031353) |
| `test_a_signed_payload_with_a_corrupt_syntax_fails_authentication` | a correctly signed payload with a corrupt C_syn is refused by AES-GCM | error path | fast | D2 |
| `test_documents_encrypted_before_the_precision_change_keep_the_c7_rule` | a payload and stored document with a format-1 manifest (an old broadcaster's split) decrypt with the former rule (6 decimals at k = 1, `decimals_for(k)` at most) and the copy accuses its user (ε = 10⁻⁷, score 1 within 10⁻⁴) | statistical, end-to-end | fast | C7, D4 |
| `test_a_copy_keeps_the_originals_baseline_zeros` | on the glyph document (M = 1,096, 928 zeros) every user's copy writes each baseline zero as 0 at its predecessor's position, every Signal value is the original plus the user's expected watermark within half a 0.001 pt step plus `DECODING_ERROR` (1e-6 pt, 40 std of e_sys/Δ), and PyMuPDF finds 21 baselines of 12 glyphs on a page | exact | fast | C14, C7 |
| `test_payloads_split_before_baseline_zeros_still_decrypt_and_trace` (unshaped, `map9`) | a glyph document encrypted by the pre-C14 split has a format-2 (shaped: 3) manifest of all 2,024 walk values; bob's copy writes the zeros with the watermark (at most a binomial bound of them 0, per alternate half, at `CHECK_FAILURE`/2 each) and accuses only bob on 2,024 coordinates (ε = 10⁻⁷) | statistical, end-to-end | fast | C14, C13, D4 |

### `test_broadcast.py` (fast, 5 functions)

The broadcaster (`encrypt_document`): input checks, the untraceable-document warning (D14) and the Signal it encrypts (C14).

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_a_document_without_coordinates_is_rejected` | a PDF with nothing to watermark is refused with its message | error path | fast | A25 |
| `test_tiny_document_warns_and_still_round_trips` | a two-value document raises `UntraceableDocumentWarning` (estimate 4.1 ≥ 1 at n = 4), and is still encrypted and decrypted with both values | exact | fast | D14, A15 |
| `test_ordinary_document_does_not_warn` | the standard document (M = 1,224) raises no such warning | exact | fast | D14 |
| `test_warning_counts_at_least_one_user` | in a store without users the estimate uses n = 1 and says so | exact | fast | D14 |
| `test_baseline_zeros_are_not_encrypted` | a small glyph document (9 Signal values, 5 zeros, 14 walk values) warns with M = 9; the stored manifest is `split`'s (format 4), the stored original its Signal and the record's length 9 | exact | fast | C14, D14 |

### `test_shaping.py` (fast, 13 functions, 21 collected)

Perceptual shaping (`shaping.py`, C13): the classifier, the maps, a shaped copy and its trace. Conftest's store (a shaped copy of the standard-sized document for bob is a module fixture).

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_the_classes_are_x15s_on_the_corpus` (9 documents: the corpus but `scan`, and PIC.pdf) | the SHA-256 of each document's classes equals the one of the classes X15 measured (saved with X15's raw data), so X15's results hold for the module | exact | fast | C13, X15 |
| `test_glyph_positioned_lines_and_the_other_classes` | on a page with a 12 pt leading, a line positioned glyph by glyph (6 pt steps) has its baselines in glyph-y and a word-positioned one (40 pt) in inline-y; aligned line starts, inline positions and a `cm` block get their classes | exact | fast | C13 |
| `test_named_and_custom_maps` | `map9`'s amplitudes (0.15, line spacing 0.1, glyph baselines 0.05), a returned copy; a custom map keeps 0.05 elsewhere; unknown names and classes, empty maps, amplitudes below 0.05 or above 1, booleans, strings and NaN are refused | exact, error path | fast | C13 |
| `test_kappa_and_the_effective_count` | κ = amplitude / 0.05; M_eff = (Σκ²)²/Σκ⁴ (M for uniform κ, 2500/410 for five values at 1 and five at 3, 0 for none) | exact | fast | C13 |
| `test_a_manifests_scales_are_checked` | format 2 has no scales; a format-3 manifest returns its κ; shaping in format 2, a missing or short κ list, κ outside [1, 20], infinite, NaN, boolean or a string are refused; format 4 has scales only with `shaping` (and `shape` keeps it format 4), formats 1 and 3 cannot be shaped | error path | fast | C13, C14 |
| `test_a_shaped_copy_carries_kappa_times_the_watermark` | the stored manifest is map9's with κ from the classes; every written position equals the original plus κ times bob's expected watermark within half a 0.001 pt step plus κ `DECODING_ERROR` (dividing by κ and multiplying back distorts nothing), and the unshaped writer given m + κw writes the same layout within one step | exact | fast | C13, C7 |
| `test_values_at_the_edges_survive_shaping` | at κ = 20 (1 pt RMS), `cm` values at ±1023.999 (the coarse offsets' edge, C3), 1024.5, 5000.25, 0 and 0.001 come back as original + 20w within half a step plus 20 `DECODING_ERROR` | exact | fast | C13, C3, A12 |
| `test_the_leaker_of_a_shaped_copy_is_accused` | the trace of bob's shaped copy names the shaped map, accuses only bob, whose scores in both domains are 1 within `leaker_score_band`, and keeps every innocent under both thresholds | statistical, end-to-end | fast | C13, A15, E3 |
| `test_the_leaker_of_an_aligned_shaped_copy_scores_one` | a map9-shaped copy without its last page is aligned; bob is accused with score 1 up to the rounding in both domains, so the aligned trace uses each stored value's κ | statistical, end-to-end | fast | D18, C13 |
| `test_unshaped_documents_are_unchanged` | without a map the stored manifest is format 4 without shaping and the trace reports none | exact | fast | C13 |
| `test_the_untraceable_warning_counts_what_a_shaped_document_is_worth` | a 44-value document shaped unevenly is worth 4 values and warns (D14 with M_eff), the same document unshaped does not | exact | fast | C13, D14 |
| `test_a_bad_map_is_refused_before_anything_is_stored` | an unknown class is refused and no document is added | error path | fast | C13 |
| `test_a_shaped_document_with_baseline_zeros` | the glyph document with `map9`: format 4 with `shaping`, κ the walk's classes' at `signal_slots` (1,096), carol's copy writes the zeros as 0 and the original plus κ times her watermark within half a step plus κ `DECODING_ERROR`, and only carol is accused (ε = 10⁻⁷, score 1 within `leaker_score_band`) | statistical, end-to-end | fast | C13, C14 |

### `test_align.py` (fast, 14 functions)

Aligning a partial leak with a stored document by slot shapes (`ldw.align`, D18): synthetic shapes, and `latex-article` (12 pages, 1,908 values) with a seeded 0.05 pt stand-in watermark, edited with conftest's partial-leak helpers. Deterministic: no store, no engine.

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_identical_shapes_align_every_slot` | identical shapes (synthetic, and a full copy) pair every slot with itself; every value agrees | exact | fast | D18 |
| `test_last_page_removed_aligns_the_rest` | without its last page, every remaining value is paired with itself and agrees | exact | fast | D18 |
| `test_last_lines_of_a_stream_removed` | without its page's last text block, every remaining value aligns (the stream's by the slot pass), shifted by the removed count after it | exact | fast | D18 |
| `test_middle_page_deleted` | without a middle page, every other page's values align in order and agree | exact | fast | D18 |
| `test_foreign_page_inserted` | a page of another corpus document inserted in the middle: every stored value aligns, none of the foreign ones does, the score is the document's count | exact | fast | D18 |
| `test_many_random_pages_inserted` | three times the document's values in random pages spread between its pages: the score is unchanged | exact | fast | D18 |
| `test_unrelated_documents_score_below_the_floor` | four corpus documents from different producers agree below M_min = (1 + 1/ℓ)·2 ln(n/ε) (D5's tracing floor, 35.8 for 4 users at 10⁻⁶) against each other | exact | fast | D18 |
| `test_identical_pages_pair_in_place` | twelve streams of one shape, the fifth cut short: each stream pairs with the one at its own place and the cut one by the slot pass (difflib's longest-run-first match paired the last seven with the first seven) | exact | fast | D18 |
| `test_long_changed_streams_pair_only_their_ends` | above `MAX_TOKEN_MATCH` a changed stream pair keeps only its common prefix and suffix; below it the middle's equal run is paired too | exact | fast | D18 |
| `test_chains_link_only_at_the_stored_distance` | synthetic: with stored slot 2 missing from the leak, stored 3's leak predecessor is one slot back in the leak but two in the stored walk, so it stays unlinked; stored 1 links to stored 0 | exact | fast | D18 |
| `test_chains_pass_through_a_baseline_zero_only_at_its_distance` | synthetic: a chain passes through an aligned baseline zero (C14) only when the zero is as far back in the stored walk as in the leak; aligned with a stored zero elsewhere it links nothing | exact | fast | D18, C14 |
| `test_tied_alignment_scores_are_ordered_by_gap` | a stub store: two documents with the same 50 slots both agree on every value (agreement 50); the one 0.1 pt from the leak comes before the one 0.3 pt away, despite its id | exact | fast | D18 |
| `test_an_unreadable_document_is_skipped_not_fatal` | a stub store: a document whose original cannot be read is skipped as "unreadable" and one without shapes as "no shapes"; the readable one is still aligned | exact | fast | D18 |
| `test_documents_that_cannot_reach_the_floor_are_never_matched_token_by_token` | two exact upper bounds (aligned pairs join identical tokens only; floor 35.8): a document sharing no token is skipped before its original is read; one sharing 40 tokens, whose unchanged stream disagrees by 5 pt and whose changed stream shares 20, is skipped before token matching; the identical document is found without it | exact | fast | D18 |

### `test_trace.py` (66 functions, 76 collected; 3 slow)

Tracing a leaked PDF (`trace_document`; §6, A15, D5, D16, D17, D18, E3): conftest's store and copies, the glyph document's copies (`glyph_payload`), a `twice` fixture (the same PDF encrypted twice in a two-user store), a `siblings` fixture (a two-user store with the standard document, `sibling_pdf` and the document moved by 10 pt: one structure, one count, and alice's and bob's copies of each), and a `several` fixture (a two-user store with `a.pdf`, 3 pages of 40 lines; `b.pdf`, its template with 30 lines; `c.pdf`, 123 cm translations with a.pdf's Signal count and no text; and alice's and bob's copies of a.pdf), and an `aligned_store` fixture (20 users; a 6-page and a related 4-page text document, each with every user's copy).

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_trace_single_leaker` | each of the four copies accuses exactly its user at ε = 10⁻⁷, with score 1 within `leaker_score_band` (1.4·10⁻³ at M = 1,224) | statistical, end-to-end | fast | A15, TM 2–3 |
| `test_the_leaker_of_a_glyph_positioned_copy_is_accused` | each of the four copies of the glyph document is traced on its 1,096 Signal values (928 baseline zeros skipped in both domains) and accuses exactly its user at ε = 10⁻⁷, with scores 1 within `leaker_score_band` in both domains | statistical, end-to-end | fast | C14, A15, E3 |
| `test_a_glyph_positioned_copy_is_identified_by_its_count` | the glyph document's walk count is 1,096 + 928 (`walk_count`, `walk_counts`, the leak's positions); carol's copy is traced as an intact copy, labelled "structure", not through alignment, and only carol is accused | statistical, end-to-end | fast | D16, C14 |
| `test_a_glyph_copy_named_by_its_doc_id_is_traced` | `--doc-id` compares the leak's walk count with the named document's (M plus baseline zeros): carol's glyph copy is traced as an intact copy (not aligned) and only carol accused | statistical, end-to-end | fast | D16, C14 |
| `test_a_small_glyph_copy_is_judged_by_its_signal_values` | a one-line glyph document has M = 27 < M_min = 39.4 ≤ its walk count 50 (4 users, ε = 10⁻⁷): its structure match is reported in `small_match`, so the floor counts Signal values, not baseline zeros | exact, end-to-end | fast | D5, C14 |
| `test_trace_averaging_coalition` | the average of alice's and bob's copies accuses both, with no coalition size given | statistical, end-to-end | fast | A15, TM 2 |
| `test_every_copy_has_the_documents_fingerprint` | the stored fingerprint is the original's and every copy's | exact | fast | D5 |
| `test_trace_after_stripping_metadata_and_resaving` | a re-saved copy without metadata is matched and traced | end-to-end | fast | D5 |
| `test_trace_after_an_inserted_noop` | an inserted `q Q` keeps the match and the accusation | end-to-end | fast | D5 |
| `test_a_file_with_no_matching_structure_is_rejected` | "no stored document matches" | error path | fast | D5 |
| `test_the_same_pdf_twice_is_traced_through_candidates` | with two encryptions of one PDF, each copy is traced to its document and user, both candidates listed | end-to-end | fast | D5 |
| `test_candidate_traces_share_epsilon` | two same-count candidates share (1 − β)ε, β = 0.1 kept for alignment: the shared trace's threshold equals a named trace's at 0.9ε/2 | exact | fast | D5, A15 |
| `test_no_accusation_lists_the_candidates_tried` | a layout with unrelated noise gives `NoAccusation` listing the candidates and their results; naming the document traces it alone | statistical | fast | D5, TM 3 |
| `test_documents_without_a_current_fingerprint_are_traced_as_candidates` | the stored fingerprint is the original's; without one, or with another format, the copy is still traced and accuses, labelled "values", also with `method="layout"` and with the layout and render fingerprints removed (no scores when a trace accused) | statistical, end-to-end | fast | D5, D16 |
| `test_rounding_to_the_original_grid_erases_the_watermark` | rounding to whole units leaves exactly round(D w) per operand; the non-zero operands stay under a binomial bound; with three edited operands at most alice is accused | exact, statistical | fast | C9, A15 |
| `test_operand_residual_is_the_chain_difference` | ⟨DᵀD r, w⟩ = ⟨D r, D w⟩ for the chain-difference operator (seeded) | exact | fast | E3 |
| `test_a_malformed_element_is_reported_and_the_rest_traced` | a `5 Do` appended to alice's copy: the trace names it in `skipped` and accuses only alice | statistical, error path | fast | traversal audit 2026-12-15 |
| `test_operand_threshold_is_the_per_trace_bound_of_the_rescaled_scores` | the absolute threshold is the engine's at (1 − β)ε/2 (β = 0.1); the operand threshold is the engine's for DᵀD r times ‖DᵀD r‖²/‖D r‖² | exact | fast | E3, A15 |
| `test_trace_is_independent_of_the_batch_size` | batch sizes 1, 2 and 4 give bit-identical scores, thresholds and accusations | exact | fast | D6 (streaming keys) |
| `test_trace_holds_one_batch_of_keys_at_a_time` | every `UserKey` of a batch is freed (weak references) before the next batch loads | exact | fast | D6 (streaming keys) |
| `test_an_unwatermarked_layout_fails_against_every_candidate` | the original PDF "carries no watermark" | error path | fast | |
| `test_accusations_against_several_documents_stop_at_the_first` | a leak carrying alice's watermark of one encryption and bob's of the other: the first candidate in the order (equal differences: the lower id) accuses and the other is not traced | statistical, end-to-end | fast | D16, A15 |
| `test_a_store_without_users_cannot_trace` | "no users" | error path | fast | |
| `test_trace_result_fields` | doc id, candidates, coordinates (1,224), ε, both score maps, thresholds in (0, 1), not untraceable, bob accused | exact | fast | A15, E3 |
| `test_operand_scores_are_the_rescaled_engine_scores` | operand scores are the engine's scores of DᵀD r times the same rescaling | exact | fast | E3 |
| `test_a_document_without_chains_uses_one_domain_at_the_full_share` | without text-line chains there is one domain, at the trace's whole share (1 − β)ε | exact | fast | E3 |
| `test_accused_users_are_listed_best_first` | in a 0.5/0.3/0.2 mix the accused are ordered by margin, alice then bob | statistical | fast | E3 |
| `test_accusation_order_takes_the_larger_domain_margin` | with a stubbed engine whose four candidate orderings all differ, the order is by the larger of the two domain ratios | exact, mutation-sensitive | fast | E3 |
| `test_rounding_operands_to_one_decimal_is_traced` | rounding every operand to 0.1 still accuses the leaker (measured margin over 60 std) | statistical, end-to-end | fast | E3, X4 |
| `test_epsilon_outside_the_unit_interval_is_rejected` (0, 1, 1.5, −10⁻³, NaN) | ε outside (0, 1) is refused before any tracing | error path | fast | A15 (fix in c031353) |
| `test_a_copy_is_identified_by_its_structure` | c.pdf (the leak's count, another structural fingerprint) stays a candidate (no exclusion); a.pdf is traced first and accuses, labelled "structure"; the threshold equals a named trace at (1 − β)ε/2 | statistical, exact | fast | D16, A15, TM 3 |
| `test_a_redistilled_leak_is_named_and_traced_on_what_lines_up` (re-distilled, retypeset, stripped and re-distilled; layout, render) | the method names a.pdf (score ≥ 0.95, c.pdf below `PLAUSIBLE`), no label; after PyMuPDF's clean every plausible document is traced (a.pdf first) on the few values that line up and nobody is accused; a retypeset copy lines up nowhere, so a.pdf is reported as restructured with no results | end-to-end | fast | D16, D17 |
| `test_by_default_a_redistilled_leak_is_rejected_with_a_hint` | the default chain computes no leak fingerprint (`identify.fingerprint` patched to fail); a re-distilled copy is "no stored document matches", saying it may have been re-distilled and suggesting `--identify layout` | error path | fast | D16 |
| `test_a_structure_match_below_the_tracing_floor_identifies_nothing` | a 4-value leak whose structure matches its document: `min_structure_values` equals (1 + 1/ℓ)·2 ln(n/ε) and exceeds 4; the same-count document of another structure stays a candidate, the matched one is traced first, no trace is labelled (`small_match`, `min_values` set) and its trace is untraceable (ε = 10⁻⁷) | statistical, exact | fast | D5, D16 |
| `test_a_leak_with_a_page_deleted_or_added_is_traced_by_alignment` (deleted, added) | a copy with a page deleted or one added matches no stored walk count; it is aligned (D18) and alice is accused against a.pdf at ε = 10⁻⁷, labelled "aligned"; the opt-in method ran first and scores a.pdf as plausible | statistical, end-to-end | fast | D16, D18 |
| `test_a_removed_structural_fingerprint_only_fails_to_help` | the same PDF encrypted twice beside a same-count document of another structure (three candidates, ε/3 each): with one encryption's structural fingerprint removed, its copy ties with the other on the difference, loses the structure tie-break and accuses second, labelled "values"; the same with `method="layout"` and with its layout and render fingerprints removed (ε = 10⁻⁷ per call) | statistical, end-to-end | fast | D16, TM 3 |
| `test_a_structure_collision_never_drops_the_real_document` | with the stored fingerprints patched so that c.pdf has the leak's and a.pdf another, a.pdf stays a candidate and alice is accused through it (fix (a): X17's counter-examples) | statistical, end-to-end | fast | D16, TM 3 |
| `test_rank_candidates_puts_the_leaked_document_first` | a copy of the 5 pt sibling ranks it before the standard document: it agrees on every value (difference below 0.3 pt), the other only on the 24 shared scaled-text values (difference about 5 pt) | statistical, exact | fast | D16 |
| `test_rank_candidates_separates_near_identical_documents` | two documents equal but for one page in eight (moved by 5 pt) have equal median differences to a leak of either; the count of agreeing values puts the leaked one first | exact | fast | D16 (option A, 2026-12-07) |
| `test_rank_candidates_uses_no_user_key` | with `iter_users`, `user_key`, `document` and `master_key` patched to fail, the ranking still works | exact, mutation-sensitive | fast | D16 (ε argument) |
| `test_rank_candidates_ranks_unreadable_last` | a candidate without `original.bin` is last with the keys (−1, ∞); with an unreadable manifest too, both are, in id order | error path | fast | D16 |
| `test_siblings_are_traced_in_difference_order_and_stop_at_the_first_accusation` | three same-structure siblings, a leak of the third: it has the smallest difference, is traced alone and accuses bob | statistical, end-to-end | fast | D16 |
| `test_identical_siblings_still_accuse` | the same PDF encrypted twice, a copy of the second: at most two traces, the last is the second, which accuses bob; nothing errors | statistical, end-to-end | fast | D16 |
| `test_epsilon_share_is_fixed_before_ordering` | a noise leak traced against three siblings: each trace's threshold is the engine's at (1 − β)ε/3/2 | exact | fast | D16, A15 |
| `test_a_leak_equal_to_one_original_does_not_stop_the_others` | a leak equal to one sibling's original ranks it first (difference 0); its error is kept and the other two are traced | error path | fast | D16 |
| `test_the_accusing_trace_is_labelled_by_its_structure` | a clean copy is labelled "structure"; with the stored fingerprints hidden, "values" | statistical, end-to-end | fast | D16 |
| `test_identify_layout_does_not_reorder_candidates` | with the method's scores patched to the reverse order and no structure match, `traced` is the same with and without `method="layout"`; scores are kept only with the method | statistical, mutation-sensitive | fast | D16, D17 |
| `test_a_failed_traversal_falls_through_to_the_layout` | with the Signal traversal failing (patched), the layout (`method="layout"`) still identifies a.pdf | end-to-end | fast | D16 |
| `test_a_file_that_is_not_a_pdf_is_rejected` | "cannot read the leaked file as a PDF" | error path | fast | |
| `test_the_document_can_be_named_by_prefix_or_name` | `doc_id` as an 8-digit prefix, the stored name or the upper-case id traces a.pdf alone at all of ε (the same threshold as the full id); an unknown name, an ambiguous name (`twice`: both ids listed) and a re-distilled copy of the named document (fewer than M_min values line up after alignment: "not implemented yet") are errors | end-to-end, error path | fast | D16 |
| `test_an_unknown_method_is_rejected` | | error path | fast | D17 |
| `test_score_refactor_changes_nothing` | for alice's and dave's copies, `_trace`'s scores and thresholds are the engine's own for the residual (both domains), and the aligned path with every slot aligned to itself gives identical scores, thresholds and accusations (deterministic) | exact | fast | D18, A15, E3 |
| `test_a_copy_with_its_last_page_removed_accuses_the_leaker` | each user's copy without its last page is traced by alignment against the right document alone, accuses exactly its user at ε = 10⁻⁷, with 1,122 of 1,224 values aligned | statistical, end-to-end | fast | D18, TM 2–3 |
| `test_a_copy_with_its_last_lines_removed_accuses_the_leaker` | a copy whose page lost its last 20 lines (a stream cut inside) accuses its user, every remaining value aligned | statistical, end-to-end | fast | D18, TM 2 |
| `test_a_copy_with_random_pages_inserted_accuses_the_leaker` | 150 random pages (over three times the document's values) inserted between and after the pages: every stored value aligns and the leaker is accused | statistical, end-to-end | fast | D18, TM 2 |
| `test_aligned_candidates_are_fixed_before_any_score` | in a 20-user store with two related documents (`aligned_store`), every alignment read (`align.candidates`, `Store.original` outside the trace's own `Store.document`) happens before the first engine score; a leak of A without its last page has candidates [A, B], A first, and accuses its leaker | exact, statistical | slow | D18, A15 |
| `test_aligned_traces_accuse_no_innocent` | partial leaks of both documents: the leaker is accused and every innocent's \|score\| over its sub-Gaussian deviation stays below √(2 ln(2·38/10⁻⁷)) in both domains | statistical | slow | D18, A15, TM 3 |
| `test_aligned_candidates_share_epsilon` | a leak of A without its last page aligns with A and B (k = 2); A's trace accuses its leaker with thresholds equal to the same aligned trace at ε/2 (no same-count document: alignment gets all of ε) | exact, end-to-end | slow | D18, A15 |
| `test_a_copy_cut_to_another_documents_count_is_aligned_with_its_own` | A (408 values) without its last page has B's count (306): B is traced at 0.9ε and accuses nobody, then alignment traces A at 0.1ε (its thresholds equal the aligned trace's) and accuses dave; traced [B, A], labelled "aligned" | statistical, exact, end-to-end | fast | D18, D16, A15 |
| `test_identify_names_the_document_after_an_aligned_round` | a cut copy of A carrying no watermark (seeded 0.05 pt noise) aligns with A and accuses nobody; `--identify layout` still runs and names A | statistical, end-to-end | fast | D16, D18 |
| `test_a_cut_copy_named_by_its_doc_id_is_aligned_with_it` | `--doc-id` on A without its last page (B has its count): aligned with A only (306 values), dave accused, labelled "doc-id", at all of ε (the aligned trace's threshold); B not traced | statistical, exact, end-to-end | fast | D18 |
| `test_plausible_documents_are_traced_in_the_alignment_round` | the method's scores fixed (A plausible); a cut copy of A with all but 10 values moved by N(0, 20 pt) agrees on fewer than M_min: only the method makes A a candidate, traced after B on its agreeing values at the round's 0.1ε alone; no accusation, nothing restructured | statistical, exact, end-to-end | fast | D16, D18 |
| `test_identify_runs_only_when_the_same_count_round_accuses_nobody` | with the method's ranking stubbed and counted: an intact copy caught in the same-count round never runs it; a copy cut to another document's count runs it once and is caught by alignment | end-to-end | fast | D16, D18 |
| `test_old_document_without_shapes_is_named_in_the_error` | a partial copy of a document stored without `shape.json` is not traced: the no-candidate error names the document, asking to re-encrypt it | error path | fast | D18 |
| `test_an_aligned_trace_passes_its_chains_through_baseline_zeros` | the glyph document (1,096 Signal values, 928 baseline zeros), every walk slot aligned to itself: the agreeing pairs are the Signal values only, 928 zeros recorded, `align.chains` equals `Layout.signal_chains`, and the aligned trace scores exactly as `_trace` and accuses only the leaker | exact, end-to-end | fast | D18, C14 |
| `test_an_aligned_copy_of_a_document_with_coarse_offsets_is_traced` | a document starting at (1500, 1500) pt (coarse offsets in the manifest): a copy without its last page (306 of 408 values) is aligned and dave is accused, so the aligned residual subtracts each stored slot's offset | statistical, end-to-end | fast | D18, C3 |

### `test_identify.py` (fast, 16 functions, 25 collected)

Identifying the stored document a leak was made from without its structure (`ldw.identify`; D16, D17): the layout fingerprint, the rendered-page hash, their scores and `resolve_document`. No store: five stored documents (`lines40` and `lines30` of text_document's template, `report-a` and `report-b` of one template that differ only in their paragraph breaks, and `slides`), leaks made with `stand_in_copy` (deterministic).

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_the_right_document_ranks_first` (copy, re-distilled, retypeset, stripped and re-distilled; layout, render) | every document's leak scores ≥ 0.95 against its own document and above every other, the same template's included; by render the two reports tie (below) | exact (seeded) | fast | D16, D17 |
| `test_render_hashes_miss_paragraph_variants` | the two reports' page hashes are at most 4 bits apart, so render scores both ≥ 0.95 for a re-distilled report-a, while the layout gives 1 and below 0.95 (a finding of the comparison) | exact (seeded) | fast | D17 |
| `test_same_template_documents_score_lower_by_layout` | re-distilled lines40 and report-a score 1 against themselves and below 0.95 against their template sibling | exact | fast | D16 |
| `test_deleted_and_added_pages_keep_the_document_first` (layout, render) | a page deleted (also re-distilled) or unknown pages appended keep lines30 first and plausible; a leak holding two stored documents' pages scores both plausible | exact (seeded) | fast | D16, D17 |
| `test_another_page_size_lowers_but_does_not_exclude` | the same content on A4 scores 0.5 against its Letter original, still first | exact | fast | D16 |
| `test_unrelated_documents_are_not_plausible` | an unrelated two-page PDF scores below `PLAUSIBLE` against every document, by both methods | exact | fast | D16, D17 |
| `test_layout_fingerprint_definition` | the points of Td, T* with TL, ', ", TD (setting TL), Tm inside cm, and a Form XObject drawn twice; a show after a show and invisible text skipped; sorted | exact | fast | D16 |
| `test_positions_are_in_the_displayed_page` | a page with an offset media box and `/Rotate 90` gives the same points and size as the same page with the box at the origin and the rotation in a cm; pdfium renders both at the rotated size with hashes at most 2 bits apart | exact | fast | D16, D17 |
| `test_matching_tolerates_crossing_a_rounding_boundary` | positions moved from x.49 to x.94 round to another cell and still score 1; moved by 3 pt they are not plausible | exact | fast | D16 |
| `test_stored_points_are_capped_by_an_even_subsample` | 2,301 points on a page are stored as 1,024 of them, which still score 1 against the full page | exact | fast | D16 |
| `test_a_page_whose_content_cannot_be_parsed_has_no_points` | a page with an unterminated string has no points, the other page keeps its own; a non-PDF is a ValueError for both methods | error path | fast | D16 |
| `test_phash_definition` | `_phash` equals the bits of a direct evaluation of the 8 × 8 lowest DCT-II coefficients above their median | exact | fast | D17 |
| `test_render_fingerprint_shape` | three pages, each with its size and 16 hex digits; valid | exact | fast | D17 |
| `test_malformed_stored_fingerprints_are_invalid` | wrong format, pages not a list, an odd or non-integer point list, a bad size, a boolean point, a bad hash: invalid; an unknown method is an error | error path | fast | D16, D17 |
| `test_resolve_document` | the id, the dashed upper-case id, a unique prefix and the stored name resolve; a string that is a prefix of two ids and the name of a third, and a name stored twice, are ambiguous (listed); unknown references fail | exact, error path | fast | D16 |
| `test_real_redistillers` (pdftocairo, mutool convert) | where the tool is installed (skipped otherwise): the copy loses its structure and both methods rank its document first at ≥ 0.9 | end-to-end | fast | D16, D17 |

### `test_cli.py` (12 functions, 13 collected; 1 slow)

The `ldw` command line, end to end (D7), each test with its own store at N = 2048.

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_cli` | `init`, `add-user -o`, `encrypt`, `decrypt`, `trace`: the leaker is the first ACCUSED line; decrypting a non-payload exits 1 | end-to-end | fast | D7 |
| `test_cli_trace_reports` | the report's forms: several candidates, no accusation ("No user accused."), one domain without chains, and "This leak cannot accuse anyone" for a two-value document | end-to-end | fast | A15, D5, E3 |
| `test_add_user_writes_a_private_credential_once` (umask 022, 277) | `-o` writes the credential 0600, equal to the store's, says it is confidential; an existing file or symlink is never overwritten and no user is added; a failed write names where the credential is | end-to-end, error path | fast | D6, D9 |
| `test_python_m_ldw` | `python -m ldw --help` works | exact | fast | D7 |
| `test_cli_init_recalibrates_a_non_default_ring` | `init --n 2048` calibrates its own scale, within the spread of a second calibration | statistical | fast | A10 |
| `test_cli_init_at_production` | `init` keeps the production scale; `--calibrate` recalibrates within 1% plus one calibration's spread | statistical | slow | A10 |
| `test_cli_encrypt_decrypt_and_trace_options` | `encrypt` prints the doc id; a tampered payload gives `ldw: error:` without a traceback or output; `trace --doc-id --epsilon` reports the bound; no-match, missing-file, ε outside (0, 1), `--c-max` (usage error) and an invalid user id fail cleanly | end-to-end, error path | fast | D7, D8, A15 |
| `test_init_warns_about_a_small_ring` | `init --n 2048` exits 0 and warns on stderr, not stdout, that N is below 4096 and for tests only | end-to-end | fast | D15, A22 |
| `test_encrypt_warns_about_an_untraceable_document` | `encrypt` of a two-value PDF exits 0, writes the payload and prints `ldw: warning:` with the reason on stderr | end-to-end | fast | D14 |
| `test_cli_shaping` | `encrypt --shape` says the document is shaped with map9, the trace report says so and its first ACCUSED line is the leaker; `--shape-map FILE` stores a custom map; a map file that is not JSON, not an object or out of range exits 1 with its reason; `--shape` with `--shape-map` is a usage error | end-to-end, error path | fast | C13, D7 |
| `test_cli_trace_identification` | a copy is "Identified by its structure", and with the stored fingerprints hidden "Identified by its values (its structure changed)"; by default a re-distilled copy exits 1 with "no stored document matches", "re-distilled" and "--identify layout"; with `--identify layout` it is "Identified by its layout … as <id> (doc.pdf)", score 1.00, "traced on the" few values that line up, "re-distilled", "not implemented yet", no accusation and no "no stored document matches"; `--identify render` says "rendered pages"; `--doc-id` with the name or a prefix says "Named with --doc-id."; a re-distilled copy with `--doc-id` exits 1; a name stored twice exits 1 listing the ids; an unknown `--identify` is a usage error | end-to-end, error path | fast | D16, D17, D7 |
| `test_cli_traces_a_partial_copy` | a copy without its last page: the report says "Identified by aligning its values (D18)" and "Traced on the values aligned with it … 306 of 408 values" and the leaker is the only ACCUSED line | end-to-end | fast | D18, D7 |

### `test_corpus.py` (9 functions, 47 collected; 5 slow)

The corpus (F7): nine real PDFs in `corpus/`, pinned by `corpus/manifest.json`. Multi-block documents (only `reportlab-integer`) are in the slow tier; `scan` (2 values) is excluded from the round-trip and tracing tests.

| Document | Producer | Pages | Signal values | Blocks | Units k | Notable |
|---|---|---|---|---|---|---|
| `latex-article` | pdfTeX | 12 | 1,908 | 1 | 1 | two columns, tables, rotated box, reused Form XObject |
| `xelatex-cjk` | XeTeX | 1 | 82 | 1 | 1 | CJK and mixed scripts |
| `lualatex-a0` | LuaHBTeX | 1 | 56 | 1 | 1 | A0 page, coarse offsets, rotation |
| `writer-report` | LibreOffice | 2 | 324 | 1 | 1 | tables, header and footer |
| `chromium-page` | Chromium | 1 | 310 | 1 | 0.24–1 | CSS columns, rotation, CJK |
| `reportlab-integer` | ReportLab | 160 | 17,920 | 2 | 1 | whole-number coordinates |
| `gs-redistilled` | Ghostscript | 12 | 846 | 1 | 0.1–1 | a re-distilled copy |
| `cairo-slides` | pdftocairo | 11 | 328 | 1 | 1–39.8 | font size in `Tm`: `Td` units 8–40 pt |
| `scan` | Ghostscript | 1 | 2 | 1 | 1 | image only |

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_the_corpus_covers_what_it_should` | the manifest's fingerprint format is current; the corpus has two columns, tables, a reused form, CJK, offsets, several blocks, whole numbers, k ≥ 30, and distinct fingerprints | exact | fast | F7 |
| `test_each_pdf_matches_the_manifest` (9 documents) | the SHA-256 and everything `corpus/manifest.py` describes (count, units, offsets, chains, decimals per class, fingerprint, …) equal the manifest | exact | fast (`reportlab-integer`: slow) | F7, C2, C3, C8, D5 |
| `test_the_read_only_walk_reads_what_the_full_walk_does` (9 documents) | `signal.read` (each content stream walked in place and released, only the slots kept) gives the same fingerprint, positions and chains as the full walk of `signal_values`, and the manifest's fingerprint; `signal.shapes` (also the read-only walk) gives, token for token, the operator, operand, k and chain distance of `signal_values`' full walk (D18) | exact | fast (`reportlab-integer`: slow) | D16, C8, D5 |
| `test_split_and_inject_restore_the_syntax` (8 documents) | split and inject give the same decoded streams, the values within 20 write steps, and the same text | exact | fast (`reportlab-integer`: slow) | C6, C7 |
| `test_copies_follow_the_originals_decimals_per_class` (9 documents) | the manifest's decimals per class equal the original's and the pinned ones; a copy (seeded stand-in watermark) writes at most the matched decimals, each Signal position within half a step and each baseline zero (C14) as 0; per class no more than the original except where a clamp acts, which happens exactly on `reportlab-integer`, `scan`, `gs-redistilled`, `xelatex-cjk` (whole-number classes, 0.001 pt) and `chromium-page` (the C7 step) | exact (seeded) | fast (`reportlab-integer`: slow) | C7 |
| `test_a_leaked_copy_is_traced_to_its_user` (8 documents) | bob's copy keeps the text; at most bob is accused at ε = 10⁻⁷; bob scores 1 within `leaker_score_band(M, 0.001)` in each domain (the written rounding) and is accused exactly when a threshold is below 1 (outside that guard band); documents of 200+ values must accuse him | statistical, end-to-end | fast (`reportlab-integer`: slow) | A15, TM 2–3 |
| `test_large_operand_units_shift_by_points_not_units` | in `cairo-slides`, values at k > 5 and at k = 1 both move by about σ_w in points (σ in 0.02–0.1 pt), each written with at most its unit's C7 decimals | statistical | fast | C2, C7 |
| `test_the_same_form_xobject_is_drawn_more_than_once` | `latex-article` really draws one Form XObject several times (the C5 case is exercised) | exact | fast | C5 |
| `test_an_image_only_scan_has_nothing_to_trace` | the scan's two values give a threshold above 1: `untraceable`, nobody accused | statistical | fast | A15, TM 2 |

Regenerate the corpus only after changing a source (`docker compose -f docker/compose.yaml --profile corpus run --rm corpus`, then `uv run python corpus/manifest.py` and review the diff); after an intended traversal change, rerun `corpus/manifest.py` only.

### `test_stat_bounds.py` (6 functions; 2 slow)

The Python statistics helpers (`stat_bounds.py`, F9), against seeded simulations and an independent integral.

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_z_for_the_check_failure_probability` | Z ≈ 5.33, and `two_sided_z` inverts erfc | exact | fast | F9 |
| `test_binomial_bound_is_the_exact_tail` | Binomial(10, 1/2) tail cases | exact | fast | F9 |
| `test_rel_std_of_std_matches_a_simulation` | Gaussian and uniform samples, within 10% | exact (seeded) | slow | F9 |
| `test_slot_tail_matches_a_simulation` | 400,000 scale-mixture draws at t = 2, 3, within 10% | exact (seeded) | slow | F9 |
| `test_leaker_score_band_covers_a_rounded_copy` | a seeded simulation (originals on a 0.001 pt grid, copies rounded back, M = 56 and 300, both domains): the band's std is 1–2× the simulated spread and no score leaves the band | exact (seeded) | fast | F9, C7 |
| `test_slot_tail_in_the_deep_tail` | `slot_tail` matches a 100,000-step reference at 8 and 10 σ (10⁻⁶), and `max_abs_bound(1, 1000)` has exactly probability 10⁻⁷ by the reference | exact | fast | F9 |

### `test_scripts.py` (fast, 8 functions)

The maintenance scripts: `scripts/check_docs.py`, which checks the documents against the code (every pytest function and C++ test area named in this file, every DECISIONS id used in the code and the guidance files an entry of DECISIONS.md, every experiment label a section of EVALUATION.md or in its `RETIRED` list), and `scripts/freeze_results.py`, which keeps evaluation results in git (G1). The scripts are loaded by path; the freeze tests use directories of their own.

| Test | What it checks | Kind | Tier | Protects |
|---|---|---|---|---|
| `test_repository_documents_match_the_code` | `check_docs.problems` finds nothing in this repository | exact | fast | this file, DECISIONS, EVALUATION |
| `test_check_docs_reports_an_undescribed_test` | in a small tree, a pytest function and a C++ area missing from TESTS.md are each reported, and the described ones are not | exact | fast | F6 |
| `test_check_docs_reports_unknown_ids_and_labels` | an id and a label with no entry are reported; existing ones, and look-alikes (`Z9`, `A4-size`, `x.B2`), are not | exact | fast | G2 |
| `test_check_docs_runs_from_any_directory` | `main()` returns 0 and prints nothing from another working directory (the root is the script's own location) | exact | fast | F11 |
| `test_freeze_keeps_the_exact_bytes_and_is_reproducible` | the frozen file decompresses to the result's bytes; the manifest records size, SHA-256 and the note; freezing again gives identical bytes | exact | fast | G1 |
| `test_freeze_keeps_other_experiments_entries` | freezing one experiment leaves the manifest entries of the others | exact | fast | G1 |
| `test_freeze_refuses_a_missing_result` | a missing result raises `FileNotFoundError` and nothing is written | error path | fast | G1 |
| `test_evaluation_load_prefers_build_and_falls_back_to_frozen` | `evaluation/common.load` reads `build/evaluation/` first, the frozen copy otherwise, and names both paths when neither exists | exact | fast | G1 |

---

## Wild corpus (`corpus/wild/`, F13)

Not a test suite in pytest's sense: a runner over real-world PDFs that classifies each file, run by hand (`standard`) and weekly in CI (`small`, `wild.yml`, `run.py --strict`: any failure fails the run); in neither pytest tier. The sample is pinned in `corpus/wild/sample.json` (SafeDocs CC-MAIN-2021-31, stratified by producer family, pages and size; `small` 200 files ⊂ `standard` 2,000); the PDFs are downloaded into `$LDW_WILD_CORPUS` (default `~/.cache/ldw/wild-corpus`) and never committed. How to fetch and run: `corpus/wild/README.md`.

Each file runs in its own subprocess (`python -I`, 3 GB address space, CPU and wall-clock limit of 600 s), so a hostile or huge file is classified, not fatal.

| Mode | What it checks per file | Outcome |
|---|---|---|
| robustness | the file opens (pikepdf); `split`; `inject` of the Signal plus seeded N(0, 0.05²) pt noise, written with the C7 step; `extract` gives back every injected value within its written rounding (each operand's step k·10⁻ᵈ/2, accumulated along its text-line chain, C8); the fingerprint (D5) is identical for the original, the Syntax PDF and the copy; the page count and the text (PyMuPDF, whitespace removed) are unchanged | `ok`; `unsupported` (not a PDF, a user password, M = 0); `failure` with the stage (`open`, `split`, `inject`, `extract`, `fingerprint`, `text`, `limits`) and the error |
| survey | M and blocks at N = 2¹⁵, operators, chained values, offsets, units k, the decimals the producer wrote, `evaluation/exposure.py`'s measures (predictable values, whole points, the client's decimals) | per-family tables, corpus-weighted totals, the share too small to trace (a-priori estimate of A15, n = 100, ε = 10⁻⁶) |

The text is extracted with every glyph, also those outside the page (MuPDF otherwise clips to the media box, and a glyph just past the edge leaves the text when a 0.05 pt shift moves it across). The check accepts two differences, each recorded as a `text_check` note on an `ok` file: MuPDF drops a glyph drawn again at the same place (fake bold, overprinted plot markers), and a shift can make two copies overlap or stop overlapping, so the texts are compared again with runs of one character collapsed; and MuPDF orders a line's characters by position, so right-to-left text drawn in pieces at nearly equal positions (Arabic) can swap pieces, so the same multiset of glyphs on every page also passes. A failure is classified as `limits` (memory) when the worker hit the address-space limit, whatever the error says: qpdf reports a failed allocation while inflating a stream as "errors while decoding content stream". Results and the triage of failures: EVALUATION.md ("Wild corpus survey") and `docs/dev-logs/wild-corpus-2026-10-27.md`. A failure that is a bug in `ldw` gets a minimal reproduction, built by our own code, in the module's test file (as an xfail until fixed); no SafeDocs file enters the tests.

---

## What is not tested

From `docs/TODO.md` ("Review and improve the tests", "Middleware coverage gaps") and the spec-coverage pass (`docs/dev-logs/coverage-2026-10-22/COMPARISON.md`, sections (c) and (e)):

- **The C++ statistics helpers** (`TwoSidedZ`, `RelStdOfSampleStd`, `SlotKurtosis`, `SlotTail`, `UpperGammaQ`, `IncompleteBeta`, `ChiSquareStdWindow`, `FStdWindow`) have no test of their own; their quantiles were checked once against scipy (`docs/dev-logs/critic-review-2026-10-23/ENGINE-fixes.md`). The Python helpers have `test_stat_bounds.py`. Option: a sixth fast CTest area comparing them with the Python values.
- **Key recovery at tiny N** (raw `decrypt_signal` doubles recover s_i, C7-rounded values do not): research-grade; it belongs in the evaluation next to `security_estimate.py`, not in pytest.
- **Evaluation-level claims** (quantization against Eq 9, coalitions against Eq 10, scale): covered by `evaluation/run.py` (`--quick` nightly), too slow and model-dependent for unit tests. Production payload size and `PIC.pdf` end to end are measurements in CLAUDE.md and EVALUATION.md, not tests.
- **The threshold at production with M = 16:** only expected above 1, with P(τ < 1) ≈ 1%, which F9 cannot test; M = 2 is tested instead (`test_tracing`).
- **Unreachable defence in depth** (F10): since A23's structure check, `LoadTagged`'s cereal and allocation handlers, `AdoptPoly`/`AdoptMatrix`'s ring, format, tower, modulus and shape checks, and the loaders' `CheckBlockCount` cannot be reached through the public loaders; the tests assert that the structure check rejects those blobs first. `Setup`'s width check is not reachable through the API either (the observable width is tested).
- **Real-world producers still missing from the committed corpus:** Word, PDFs with OCR layers, annotation-heavy files. The wild corpus (F13) runs the traversal on them (weekly in CI on `small`), but no pytest test pins them.
- **Known limitations, documented rather than tested as failures:** a re-distilled copy (or one with pages deleted or added) is identified (with `--identify layout` or `render`) but not traced (D16; tested as such); Ghostscript and browsers' print to PDF are not among the re-distillers the tests run (X17 measures them); a Form XObject drawn at several scales is exact only at its first use (tested as such); `TJ` kerning, annotation appearances and path coordinates carry no watermark (tested as Syntax); lines drawn with `T*`, `'` and `"` after a `TD` carry only the noise of the operands before them.
- **Not exercised by tests:** `engine/examples/end_to_end.cpp` (built, not run), thread safety (the engine is single-threaded by design, A19), the runtime Docker image and the wheels.
- **Coverage:** engine branch coverage (about 73%) is the weakest number; read the report of `scripts/coverage.py`, not the percentage (F10).

## Keeping this file current

Update this file in the same change that adds, removes or renames a test, changes what a test checks, moves a test between tiers, or changes a fixture or helper listed above. `uv run python scripts/check_docs.py` (in CI's fast step, and `test_scripts.py`) fails when a test function or C++ area is not named here; what a test checks, and the counts, it cannot see. Keep the counts in the overview and in each section heading in step (for Python, `uv run pytest --collect-only -q -m ""` lists every collected test; for C++, count the `Check(` calls, two of which run in loops and print two lines each).
