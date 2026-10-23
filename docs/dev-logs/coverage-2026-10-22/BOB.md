# BOB: tests the specification requires

Derived from the specification only (DECISIONS.md > THREAT_MODEL.md > PAPER_CORRECTIONS.md > PIC.pdf > CLAUDE.md/README/EVALUATION/TODO "Completed", engine.hpp and `ldw` docstrings as API documentation). No test code and no test-description bullets were read.

Conventions:
- **Kind:** `exact` (deterministic equality or invariant), `error` (an error path: the input is rejected with the stated exception or message), `stat` (statistical: the distribution to bound is given, and per F9 the bound is set for a false-failure probability of at most 1e-7 per assertion, z = 5.33), `e2e` (end to end through several modules or the CLI), `meta` (build, tooling or repository rule).
- **Priority:** `core` (a guarantee or the scheme's correctness depends on it), `important` (a decision's contract or an error path that protects users), `nice` (documentation-level claims, performance-adjacent or cosmetic).
- "N = 2048 fixture" means a small engine (Δ recalibrated); "production" means the default PKEConfig.

---

## 1. Parameters and configuration

| ID | Requirement (testable statement) | Source | Kind | Priority |
|---|---|---|---|---|
| B-1 | The default `PKEConfig` is N = 32768, M = 65536, numTowers = 1, bitSize = 58, base = 1024, σ = 3.19, balanced = false, scale = 1.136e14. | A4, A5, A6, A10; engine.hpp | exact | important |
| B-2 | With the defaults, q is a single prime of 58 bits, q < 2^64, and the ring has exactly one tower. | A4; PAPER_CORRECTIONS 20, 24 | exact | core |
| B-3 | The constructor throws `std::invalid_argument` when M ≠ 2N. | CLAUDE.md config; engine.hpp | error | important |
| B-4 | The constructor throws when N is not a power of two. | CLAUDE.md config | error | important |
| B-5 | The constructor throws when numTowers ≠ 1. | A4 | error | important |
| B-6 | The constructor throws when bitSize ≤ log₂M or bitSize > 60 (both edges: log₂M and 61 rejected, log₂M + 1 and 60 accepted). | CLAUDE.md config | error | important |
| B-7 | The constructor throws when the base is not a power of two (e.g. 1000, 0, negative). | CLAUDE.md config | error | important |
| B-8 | The constructor throws when σ ≤ 0 (0 and negative). | CLAUDE.md config | error | important |
| B-9 | The constructor throws when balanced = true. | A6 | error | core |
| B-10 | The constructor throws when scale ≤ 0. | CLAUDE.md config | error | important |
| B-11 | `Width()` = ⌈log₂q / log₂base⌉ + 2: 8 for the defaults (6 gadget digits + 2); also 8 for base 2^11 with a 58-bit q, and the corresponding value for another base (e.g. 2^15 gives 6). | A5; PAPER_CORRECTIONS 2, 21, 28 | exact | core |
| B-12 | `Setup` checks that OpenFHE's trapdoor width agrees with `Width()`: the public `a` has exactly `Width()` polynomials. | A5; PAPER_CORRECTIONS 28 | exact | important |
| B-13 | `SlotCount()` = N/2 (16,384 at production). | A8 | exact | important |
| B-14 | `MaxAbsValue()` = q/2/Δ − 1, about 1267 pt at production, and it covers A3 (≥ 1191 pt). | A12; Eq 14 via PAPER_CORRECTIONS 20 | exact | core |
| B-15 | `OffsetSigma()` equals OpenFHE's `SPECTRAL_BOUND(N, ℓ − 2, base)`: about 6.9e6 at N = 2048 and 2.7e7 at production. | A15 | exact | core |
| B-16 | `Params()` returns N, q, base, σ and Δ equal to the engine's configuration and ring. | A17; engine.hpp | exact | important |
| B-17 | `CalibrateScale(config, 0.05)` returns a Δ for which the measured slot σ_w of fresh records is 0.05 pt within a derived bound (sample std of slots with kurtosis 3(1 + 1/ℓ), plus the calibration's own one-record error). | A10; CLAUDE.md | stat (sample std; rel. spread √((κ−1)/(4n))) | core |
| B-18 | `CalibrateScale` rejects a target σ ≤ 0. | CLAUDE.md config | error | important |
| B-19 | `CalibrateScale` ignores `config.scale` (same result, within its statistical error, for two different input scales) and rejects an invalid config. | engine.hpp | stat / error | nice |
| B-20 | The watermark scales exactly as 1/Δ: for the same keys and e1 at two Δ (via ExpectedWatermark of a record re-scaled, or by measuring σ_w at Δ and 2Δ), σ_w halves. | engine.hpp CalibrateScale | stat | nice |
| B-21 | At production, the calibrated Δ agrees with 1.136e14 within the calibration's bound (slot σ at Δ = 1 is 5.67e12 ± 1%). | A10 | stat (slow) | important |
| B-22 | The corrected Eq 13 closed form Δ = N√(ℓ/2) σ_err σ_g / σ_w (with σ_g = OffsetSigma, ℓ = 8) agrees with the calibrated Δ within a few percent; Eq 13 as printed (√(Nℓ) with ℓ = 6) does not. | PAPER_CORRECTIONS 19 | stat | nice |
| B-23 | At production, σ_w over decoded coordinates is 0.05 pt within a derived bound (≈ 1% + sampling). | A11; Eq 12 | stat (slow; sample std over ≥ 30 records) | core |
| B-24 | Eq 12 envelope: at production the fraction of slots with |w| > 0.15 pt matches the χ²_{2ℓ}-mixed Gaussian tail (≈ 0.3% or slightly more), within a Binomial bound. | A11; Eq 12 | stat (Binomial tail) | nice |
| B-25 | A store initialized with a non-default N recalibrates Δ (its config scale is not the default and gives σ_w = 0.05). | README (`ldw init --n`); CLAUDE.md | e2e | important |

## 2. Key generation

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-26 | `Setup` returns a public key with `a` of shape 1 × ℓ and a scalar `b`, and a master key with `s` of shape ℓ × 1 and a trapdoor whose rows are 1 × (ℓ − 2). | A5; PAPER_CORRECTIONS 28; CLAUDE.md | exact | important |
| B-27 | `a₀` is the constant polynomial 1 (coefficient 0 equals 1, all others 0). | PAPER_CORRECTIONS 3, 24, 28 | exact | nice |
| B-28 | `b − ⟨a, s⟩` is a small error e0 (centered coefficients bounded by a Gaussian tail of σ = 3.19), i.e. b = ⟨a, s⟩ + e0, not −a·s + e (sign convention of §4). | A7; PAPER_CORRECTIONS 26 | exact / stat (max of N Gaussians) | core |
| B-29 | `s` coefficients are narrow-Gaussian (σ ≈ 3.19): sample std within a derived bound. | §4.1; CLAUDE.md | stat | nice |
| B-30 | `UserKeyGen` returns s_i = s + g_i with ⟨a, g_i⟩ = 0 exactly mod q (g_i = s_i − s). | §4.1; README; CLAUDE.md | exact | core |
| B-31 | g_i is non-zero and two user keys from the same Setup differ. | §4.1 | exact | core |
| B-32 | Every component of the offsets g_i has standard deviation OffsetSigma() within a derived F9 bound (the guard for A15's assumption); it runs in the fast tier on every CI run. | A15 "Assumption"; THREAT_MODEL trust assumptions | stat (sample std of ~N·ℓ Gaussian coefficients) | core |
| B-33 | The offsets are centered: per-component sample mean within z·s/√n of 0. | A15 (D_{Λ⊥, s} centered at 0) | stat | important |
| B-34 | Keys returned by `Setup`/`UserKeyGen` (and copies of them) support arithmetic: decryption with a copied key does not throw `bad_function_call` (allocator kept). | A18 | exact | important |
| B-35 | Keys and ciphertexts remain usable after the engine that made them is destroyed (allocators capture ring params by value), e.g. used by a second engine with the same parameters. | A18; CLAUDE.md gotcha | exact | nice |
| B-36 | With a hypothetical balanced trapdoor the scheme would break; covered by B-9 (balanced rejected). No separate test. | A6 | — | — |

## 3. Encoding and decoding (slot domain)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-37 | Slot k of an encoded polynomial equals the polynomial evaluated at ζ^(5^k) (checked against a naive evaluation, white-box at small N). | A8; CLAUDE.md | exact (tolerance 1e-9 relative) | important |
| B-38 | Encoding then decoding (encrypt then decrypt with the master key) returns the values within the master-key baseline error (≈ 1e3/Δ, far below σ_w). | A8; §4.2 Eq 1 as corrected (PAPER_CORRECTIONS 4) | exact (bound) | core |
| B-39 | Δ is applied once: decrypting with the master key returns m, not Δ·m (regression for Eq 1's double Δ). | PAPER_CORRECTIONS 4 | exact | core |
| B-40 | `Encrypt` zero-pads inputs shorter than N/2: padding slots decrypt (master key) to ≈ 0. | engine.hpp | exact | important |
| B-41 | `Encrypt` rejects more than N/2 values with `invalid_argument`. | A12 | error | core |
| B-42 | `Encrypt` rejects any |value| > MaxAbsValue(); the message names the offending index and value. Both +bound+ε and −bound−ε. | A12 | error | core |
| B-43 | Values exactly at ±MaxAbsValue() are accepted and decrypt (user key) to value + w without wrapping. | A12; Eq 14 | exact | core |
| B-44 | Negative values and values with fractional parts round-trip (signal path) within σ_w-sized error. | A8 | exact (bound) | important |
| B-45 | Decoding centers each coefficient mod q (single limb): a negative plaintext decrypts negative, not ≈ q/Δ. | A4 | exact | important |
| B-46 | Non-finite inputs (NaN, ±inf) are rejected rather than encrypted (not stated explicitly; |NaN| > bound is false, so the bound check alone would let NaN through). Flag as an open question. | A12 (intent) | error | nice |

## 4. Encryption and decryption

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-48 | `Encrypt` returns a ciphertext with c0 of shape 1 × ℓ and a scalar c1 (a block is ℓ + 1 = 9 polynomials) and a record with e1 of shape 1 × ℓ. | A13; PAPER_CORRECTIONS 21, 23 | exact | important |
| B-49 | Encryption is randomized: two encryptions of the same values differ in c0, c1 and e1. | §4.2 | exact | important |
| B-50 | `DecryptKey` returns the exact integers for 32 slots holding byte values 0–255, for every user key and for the master key. | A9; D3; Eq 4 | exact (failure prob. per slot < 1e-7 at σ_w ≤ 0.08; state it) | core |
| B-51 | `DecryptKey` returns `int64` values, not doubles, and rounds to the nearest integer (values like 255 and 0 at the edges). | A9 | exact | important |
| B-52 | `DecryptSignal` returns doubles m + w_i with w_i small and non-zero (not rounded). | A9; Eq 5 | exact / stat | core |
| B-53 | For a user key, `DecryptSignal(ct) − m` equals `ExpectedWatermark(record, usk, msk)` up to the user-independent e_sys term (bounded by the master-key baseline). | A13; Eq 3 as corrected (PAPER_CORRECTIONS 5, 9) | exact (bound) | core |
| B-54 | The watermark sign is −⟨e1, g_i⟩/Δ: the residual correlates positively (score ≈ +1, not −1) with ExpectedWatermark. | A7; PAPER_CORRECTIONS 9, 17 | exact | core |
| B-55 | Decryption with the master key s gives the baseline (no watermark): residual ≪ σ_w. | §4.2; CLAUDE.md | exact (bound) | important |
| B-56 | Two users decrypting the same ciphertext get different values; their watermarks are nearly uncorrelated (|corr| within z·√((1+1/ℓ)/M)). | §4; README | stat | core |
| B-57 | The same user decrypting two fresh encryptions of the same values gets different watermarks (fresh e1). | §4.2 | stat | important |
| B-58 | Decryption is deterministic: the same user and ciphertext give bit-identical outputs. | §4.2 | exact | important |
| B-59 | The largest watermark over the slots of a block stays under `max_abs_bound` (Gaussian given e1 with a Gamma(ℓ, 1/ℓ) variance factor, union bound over slots), ≈ 0.25–0.29 pt typical at production. | CLAUDE.md "Watermark size"; F9 | stat (union bound on slot tails) | important |
| B-60 | `EncryptSignal` splits a signal into D = ⌈length/(N/2)⌉ blocks: lengths 1, N/2, N/2 + 1 and 3·N/2 give 1, 1, 2 and 3 blocks; the record has the same number of blocks. | CLAUDE.md "A whole document"; engine.hpp | exact | core |
| B-61 | `DecryptSignal(SignalCiphertext)` and `ExpectedWatermark(SignalRecord)` return exactly `length` values; the last block's padding is dropped. | engine.hpp | exact | core |
| B-62 | The whole-document `ExpectedWatermark` equals the concatenation of the per-block ones, truncated to `length`; likewise `DecryptSignal`. | engine.hpp | exact | important |
| B-63 | A `SignalCiphertext`/`SignalRecord` whose `length` does not match its block count is rejected by `DecryptSignal`, `ExpectedWatermark`, `TraceScores` (and on load). | CLAUDE.md; TODO Completed (coverage) | error | important |
| B-64 | `EncryptSignal` with an empty signal: defined behaviour (error or a zero-block ciphertext), not a crash. Unspecified; flag. | — | error | nice |
| B-65 | Mismatched objects in C++ calls: a ciphertext from an engine with other parameters is rejected (covered via loaders; see §6), and decrypting with a user key from another Setup yields garbage for the key path (no false "success"): K check fails in the middleware (§12). | A17; D3 | error | important |

## 5. Tracing (scores, deviation, thresholds, coalitions, domains, untraceable)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-66 | `TraceScores` returns S_j = ⟨w, w_exp,j⟩ / ⟨w, w⟩ for every user, equal (to 1e-12 relative) to an independent computation from `ExpectedWatermark`. | A14; Eqs 6–8 as corrected | exact | core |
| B-67 | Scores are scale-invariant: TraceScores(α·w) = TraceScores(w) for α ≠ 0 (independent of σ_w and Δ). | A14 "Why" | exact | important |
| B-68 | A single leaker's clean residual (decrypted − original) scores 1 within a tight bound (e.g. ±1e-3; the deviation from e_sys is ~1e-7), positive sign. | A14; A16 | exact (bound) | core |
| B-69 | For an exact average of c copies, the members' scores sum to exactly c (to 1e-9). | A14 "Guilty users" | exact | core |
| B-70 | Each coalition member's score has mean ≈ 1 and spread √((1 + 1/ℓ)(c − 1)/M). | A14 | stat (sample std of member scores over records) | important |
| B-71 | Innocent scores divided by `TraceDeviation` (S/D) have unit variance, for the leaked residual and for an unrelated random residual, at N = 2048 over fresh records. | A15; THREAT_MODEL guarantee 3 | stat (sample std; χ² bound) | core |
| B-72 | Innocent scores have spread √((1 + 1/ℓ) c/M) (a-priori model) for single leakers (c = 1) and c-averages. | A14; PAPER_CORRECTIONS 11 | stat | important |
| B-73 | `TraceDeviation(w, record)` equals s·‖Lᵀw‖/⟨w, w⟩ computed by brute force (white-box at small N: apply L to each basis offset via ExpectedWatermark with s_i = s + e_{c,t}), i.e. the closed form (N/2)/Δ² Σ_k w_k² Σ_c |σ(e1_c)_k|² is right. | A15 "Closed form" | exact | core |
| B-74 | `TraceDeviation(α·w) = TraceDeviation(w)/|α|` (homogeneity) and D is defined for any vector (not only a leak). | A15 "Any vector" | exact | important |
| B-75 | `TraceThreshold(w, record, n, ε)` = TraceDeviation(w, record) · √(2 ln(n/ε)) exactly (one-sided: ln(n/ε), not ln(2n/ε)). | A15 | exact | core |
| B-76 | Accusation rule: user j is accused iff S_j > τ (strict); a single leaker is accused and nobody else at ε = 1e-7 on an N = 2048 fixture. | A15; THREAT_MODEL guarantees 2–3 | stat (false-failure prob. = the bound itself) | core |
| B-77 | A 3-member averaging coalition: every member accused, nobody else, at ε = 1e-7, without declaring c. | A14; A15 | stat | core |
| B-78 | False accusations of innocent users occur with frequency ≤ ε: over many innocent scores (slow tier: ~200 users × 75 records at N = 2048) the count at ε = 1e-2 stays within a Poisson/Binomial bound around nε·records, for single leakers and coalitions; the tail of |S/D| lies under 2·exp(−t²/2). | A15; G3; THREAT_MODEL 3 | stat (slow; Poisson/Binomial tail) | core |
| B-79 | The bound holds for concentrated residuals (non-zero on only a few values): S/D still has unit variance and no innocent user is accused (e.g. rounding whole-number originals to a 0.4 pt grid). | A15 "Why" (concentrated residuals); EVALUATION X2 | stat | core |
| B-80 | The bound holds for tiny M (e.g. M = 2, the scan): no innocent user is accused, and the threshold is ≥ 1. | A15 "Why" (small documents) | stat / exact | core |
| B-81 | Adding independent noise of variance v to a leak narrows D as predicted, σ_w√((σ_w²(1 + 1/ℓ) + v)/M)/(σ_w² + v), and the leaker's score follows σ_w²/(σ_w² + v). | A15 "Why" (noise); PAPER_CORRECTIONS 14 | stat | important |
| B-82 | Quantization: a leak rounded to an unrelated grid with δ well below δ* = σ_w√(12(M/z² − (1 + 1/ℓ))) still accuses the leaker; well above, nobody (and no innocent). | PAPER_CORRECTIONS 14; EVALUATION X2 | stat (slow / evaluation) | nice |
| B-83 | `AccusationThreshold(M, n, ε, cMax)` = √(2 ln(n/ε)) · √((1 + 1/ℓ) cMax/M) exactly; it is an instance method (needs ℓ). | A15 | exact | important |
| B-84 | On a clean leak, `AccusationThreshold(M, n, ε, 1)` is within a measured tolerance (≈ 25% at N = 2048, ~1% at production) of `TraceThreshold`. | A15 "Checked"; EVALUATION X3/X7 | stat (recorded measurement) | important |
| B-85 | `AccusationThreshold` never accuses: no API path uses it to decide accusations (the middleware accuses only with TraceThreshold). | A15 | exact (code path / middleware behaviour) | important |
| B-86 | `TraceScores`, `TraceDeviation` and `TraceThreshold` reject a residual whose length differs from the record's length. | CLAUDE.md tracing; engine.hpp | error | important |
| B-87 | They reject an all-zero residual (⟨w, w⟩ = 0). | TODO Completed (coverage) | error | important |
| B-88 | `TraceThreshold` rejects n = 0 and ε outside (0, 1) (not stated; ln(n/ε) is undefined or negative otherwise). Flag as unspecified. | A15 (formula domain) | error | nice |
| B-89 | `TraceScores` with an empty user list returns an empty list; scores are in the users' order. | engine.hpp | exact | nice |
| B-90 | The threshold rises above 1 for a leak too small to accuse even a single leaker (e.g. M = 16 at production): untraceable. | A15 "Untraceable"; EVALUATION X1 | stat | important |
| B-91 | Coalition margin (slow/evaluation): every member is caught up to about c*/4 = M/(8(1 + 1/ℓ) ln(n/ε)), about half at c* (Gaussian approximation); at least one member whenever τ < 1 for an exact average. | A14; THREAT_MODEL guarantee 2 | stat (slow) | nice |
| B-92 | e_sys is not subtracted: tracing uses the raw residual, and the leaker still scores ≈ 1. | A16 | exact | nice |

## 6. Serialization and hostile inputs

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-93 | Every type (PublicKey, UserSecretKey, MasterSecretKey, Ciphertext, SignalCiphertext, EncryptionRecord, SignalRecord) round-trips: Serialize → Deserialize → Serialize is bit-identical, also through a second engine with the same parameters. | A17; CLAUDE.md | exact | core |
| B-94 | Loaded objects are functional: decrypt with a loaded key, a loaded ciphertext; trace with a loaded record and master key; results equal those of the originals (A18 allocators restored). | A17; A18 | exact | core |
| B-95 | A blob starts with the type tag, `kFormatVersion` = 2, and a 36-byte parameters block (N, q, base, σ, Δ) equal to the engine's; `ldw::Serialize(obj, params)` writes the given params. | A17 | exact | important |
| B-96 | Each loader rejects every other type's blob (wrong tag), with `invalid_argument`. | A17 | error | core |
| B-97 | Each loader rejects another format version (1 and 3). | A17 ("no compatibility with version 1") | error | important |
| B-98 | A tag length above 64 or an unreadable header is rejected. | A23 | error | important |
| B-99 | Keys are rejected when N, q, base or σ differ; the error names the parameter and both values (e.g. "the MasterSecretKey blob was made with base 2048, this engine uses 1024"). One test per parameter. | A17; engine.hpp CheckParams | error | core |
| B-100 | Base 2^11 vs 2^10 (same width 8): a master key, user key and public key are rejected both ways, naming the base. | A17 "Why" | error | core |
| B-101 | Keys load across Δ (engines differing only in Δ). | A17; B2 | exact | important |
| B-102 | Ciphertexts, signal ciphertexts and records are rejected when Δ differs (compared exactly: Δ differing in the last bit is rejected). | A17 | error | core |
| B-103 | With forged matching parameters, a blob from another ring (N = 4096) or width (base 2^15) is still rejected (structure/shape checks). | A17; A23 | error | important |
| B-104 | Truncated blobs (every prefix length, or a sample of them) and blobs with trailing bytes are rejected; the empty blob is rejected. | A17; A23 (must have the template's size) | error | core |
| B-105 | A coefficient equal to q (or above) is rejected; q − 1 is accepted. | A17; TODO Completed | error / exact | important |
| B-106 | A forged declared size of 2^26 elements is rejected before any allocation (peak memory does not grow measurably). | A23 | error (with memory measurement) | core |
| B-107 | A multi-block type declaring a length that needs more blocks than the blob can hold (e.g. 2^40 values) is rejected before templates are built. | A23 | error | important |
| B-108 | Changing any structural byte (outside the coefficients) of a valid blob is rejected; changing a coefficient byte yields either a valid load or a "coefficient ≥ q" rejection, never a crash. (Exhaustive or sampled byte-flip fuzz.) | A23 | error (fuzz) | important |
| B-109 | No load error escapes as anything but `std::invalid_argument` (no `bad_alloc`, `length_error`, cereal exceptions, crashes). | A17; A23 | error | core |
| B-110 | The template cache handles many shapes (e.g. 20 signal lengths) correctly and stays bounded. | A23; CLAUDE.md | exact | nice |
| B-111 | A loaded polynomial is in EVALUATION format on the engine's ring (one tower, N coefficients, the engine's modulus). | A17; CLAUDE.md | exact | nice |
| B-112 | A SignalCiphertext/SignalRecord blob whose length and block count disagree is rejected. | A17; A23 | error | important |

## 7. Python bindings API (`ldw_engine`)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-113 | `Engine(N=, bit_size=, base=, sigma=, scale=)` takes keyword-only arguments; defaults equal production; positional arguments raise TypeError; `config` reports them. | CLAUDE.md Python; B2 | exact / error | important |
| B-114 | Invalid configurations raise `ValueError` (the C++ invalid_argument mapping). | CLAUDE.md | error | important |
| B-115 | `PublicKey`, `MasterKey`, `UserKey`, `Ciphertext`, `SignalCiphertext`, `SignalRecord` have no Python constructor (instantiation raises TypeError). | B2 | error | important |
| B-116 | `to_bytes()` and the matching `load_*` round-trip every type, also into a second engine with the same parameters; loaded objects work in every method. | B2 | exact | core |
| B-117 | Passing an object of the wrong class (e.g. a UserKey as `public_key`) raises TypeError. | B2 | error | important |
| B-118 | Every method rejects an object from an engine with another N, q, base or σ with `ValueError` naming the parameter and both values ("user_key was made with base 2048, this engine uses 1024"). | B2 | error | core |
| B-119 | Keys are accepted across engines differing only in Δ; ciphertexts and records are rejected (Δ named). | B2 | exact / error | core |
| B-120 | `load_*` of a blob from another engine or of a hostile/corrupted blob raises ValueError (the hardened loaders). | B2; A17; A23 | error | core |
| B-121 | `to_bytes()` writes the parameters the object carries (an object loaded into engine E2 and re-serialized gives the same bytes). | B2 | exact | important |
| B-122 | `encrypt` returns only a `Ciphertext` (no record); `encrypt_signal` returns `(SignalCiphertext, SignalRecord)` with `.length` and `.blocks`. | B2 | exact | important |
| B-123 | `decrypt_key` returns Python ints; `decrypt_signal`, `expected_watermark` return float lists of exactly `length`. | B2; A9 | exact | important |
| B-124 | `trace_scores`, `trace_deviation`, `trace_threshold`, `accusation_threshold` (instance, not static), `offset_sigma`, `slot_count`, `width`, `max_abs_value` match the C++ values; `calibrate_scale` is static. | A15; B2; CLAUDE.md | exact | important |
| B-125 | Input-limit errors (too many values, a value over the bound naming index and value) raise ValueError. | A12; CLAUDE.md | error | important |
| B-126 | Object reprs name the parameters. | TODO Completed (parameter mismatches) | exact | nice |
| B-127 | `_native.pyi` declares exactly the module's classes and members (no missing or extra names), and `py.typed` ships with the package. | B2 | meta | important |
| B-128 | Every method and property has a docstring documenting its arguments; `decrypt_signal`'s warns never to publish the raw doubles. | B2; C7 | meta | nice |
| B-129 | `uv build --all-packages --wheel` builds both wheels; in the container the engine wheel links OpenFHE statically and depends only on libgomp and the C/C++ runtimes. | B1; F2 | meta | nice |

## 8. Signal extraction and injection (`ldw.signal`)

### 8a. Traversal and Signal definition

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-130 | The Signal is exactly: e, f of `cm` and `Tm`; tx, ty of `Td`; tx of `TD`. Linear parts a–d, `TD`'s ty, `TL`, `T*`, `'`, `"`, `TJ` kerning, path coordinates and Form `/Matrix` are not Signal and are left exactly as in the original. | C1 | exact | core |
| B-131 | Traversal order: pages in order, instructions in order, a page's multiple `/Contents` streams treated as one. | C5; C6 | exact | core |
| B-132 | Form XObjects drawn with `Do` are traversed recursively (nested forms too), each once at its first `Do`, with k from its first use; a form drawn at two scales takes the first unit. | C5 | exact | core |
| B-133 | Annotation appearance streams are left untouched (not Signal, not rewritten). | C5 | exact | important |
| B-134 | Resources inherited from the page tree are resolved (a form found through inherited `/Resources`). | TODO Completed (coverage) | exact | nice |
| B-135 | In the Syntax PDF every Signal operand is replaced by 0, and no original Signal value remains anywhere in the Syntax PDF. | C6; THREAT_MODEL guarantee 1 | exact | core |
| B-136 | Nothing is written into the PDF's metadata (Info, XMP): no document id or marker in the Syntax PDF or any copy. | D5 | exact | core |
| B-137 | Unreadable instructions (unmatched `Q`, malformed `cm`/`Td` operands, inline images) do not crash the walk; such instructions are not Signal and are kept as they are. | TODO Completed (coverage); `rewrite_signal` docstring | exact / error | important |
| B-138 | `count(pdf)` equals the length of the Signal from `split`, and of `signal_values`. | signal API | exact | important |

### 8b. Units (C2)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-139 | k is the length of the relevant row of the linear map to default user space: parent CTM for `cm`, CTM for `Tm`, L(Tlm)·L(CTM) for `Td`/`TD`; checked for a scaled `cm`, a rotated matrix, a `Tm 12 0 0 12` text space (k = 12) and non-uniform scaling (x and y rows differ). | C2 | exact | core |
| B-140 | `/UserUnit` multiplies k. | C2 | exact | important |
| B-141 | A value with k = 0 or k < WRITE_STEP stays in the Syntax (not Signal, written unchanged). | C2; C7 | exact | core |
| B-142 | Normalization: `split` returns p = v·k (minus offsets), and `inject` divides by k, so split→inject of the clean Signal reproduces the operands within the write step. | C2 | exact | core |
| B-143 | The physical shift is σ_w in page points whatever k: for operands at k = 12 (or 8–40), the shift in operand units is ≈ σ_w/k. | C2; corpus cairo-slides | stat | important |

### 8c. Text-line chains (C8)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-144 | A `Td`/`TD` value is encoded as the running sum of k·v since the chain anchor; chains reset at `BT`, `Tm`, `cm`, `q` and `Q` (one test per reset operator). | C8 | exact | core |
| B-145 | `chains(pdf)` returns for each Signal value the index of the previous value of its chain, None for anchors and matrix values. | C8; signal API | exact | important |
| B-146 | `inject` writes differences of positions, and `extract` re-accumulates: extract(inject(syntax, manifest, s)) = s within the write step. | C8 | exact | core |
| B-147 | Noise does not accumulate down a text block: in a decrypted copy, the absolute position error of line i has std σ_w (σ_w√2 relative to a noisy `Tm` anchor), not σ_w√i. | C8 | stat | important |

### 8d. Range (C3)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-148 | For |p| > 1024, the manifest records o = 1024·round(p/1024) and the Signal carries p − o; values with |p| ≤ 1024 get no offset (boundary 1024 exactly). | C3 | exact | core |
| B-149 | Every Signal value is within MaxAbsValue() (|p − o| ≤ 512 for offset values), so `encrypt_signal` never rejects a real document. | C3; A12 | exact | core |
| B-150 | Offsets are restored on inject and extract (an A0 page with values beyond ±1024 round-trips and traces). | C3 | e2e | important |
| B-151 | The offsets live only in the manifest, which travels inside C_syn (never in clear in the payload). | C3 | exact | important |

### 8e. Written precision (C7, a security invariant)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-152 | `WRITE_STEP` = 1e-6 and `WRITE_STEP ≥ MIN_SAFE_STEP` = 1e-9. | C7 | exact | core |
| B-153 | `decimals_for(k)` gives the largest d with k·10⁻ᵈ ≥ WRITE_STEP, so the step lies in [1e-6, 1e-5) pt, for k = 0.01, 1, 12 and a sweep of k (property test across magnitudes). | C7 | exact | core |
| B-154 | Every Signal operand written by `inject` (a decrypted copy) has at most `decimals_for(k)` decimals: no copy carries precision finer than the C7 step, for every k in a document. | C7; THREAT_MODEL guarantee 4 | exact | core |
| B-155 | The raw doubles never reach the file: the written value equals `format_operand(value/k, decimals_for(k))`, not the double. | C7 | exact | core |
| B-156 | `format_operand` writes fixed-point text: no exponent, no trailing zeros, no "-0", correct rounding; 0 decimals writes an integer. | C7; C10 | exact | important |
| B-157 | Operands are handed to pikepdf as text: a 1e-7 coefficient (Signal or not, e.g. a matrix coefficient) is not zeroed; a 7-decimal value at k ≥ 10 keeps its last decimal; values beyond 15 significant digits are not truncated. | C7 (2026-10-17) | exact | core |
| B-158 | Non-Signal operands of walked streams are written back unchanged in value (byte-for-byte numeric text equivalence). | C1; C7 | exact | important |

### 8f. Read/rewrite API (C10)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-159 | `signal_values(pdf)` returns frozen `SignalValue`s in walk order with index, operator, operand position, k, `prev`, `written` (Decimal, the exact text), `value` (float in its own unit) and `point` (page points, chains accumulated); it does not modify the PDF. | C10 | exact | important |
| B-160 | `SignalValue` is immutable (assignment raises). | C10 | error | nice |
| B-161 | `rewrite_signal(pdf, fn)`: `fn` is called once per value in walk order with the original's values (chain points do not follow earlier replacements). | C10 | exact | important |
| B-162 | `fn` returning None keeps the operand exactly; a float is written with the C7 step (decimals_for(k)); a Decimal is written exactly as given. | C10 | exact | important |
| B-163 | A non-finite float (NaN, ±inf) from `fn` raises ValueError. | C10 docstring | error | important |
| B-164 | `rewrite_signal` writes like `inject`: rewriting a decrypted copy with `fn = lambda v: v.value` (or None) yields the same content streams. | C10 | exact | important |
| B-165 | No code outside `signal.py` uses a `signal._*` name (static check over middleware, evaluation, corpus, tests). | C10 | meta | nice |

### 8g. Fingerprint, layout and manifest (D5)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-166 | `fingerprint` is equal for the original, the Syntax PDF and every user's copy (values never enter it). | D5 | exact | core |
| B-167 | `fingerprint` is unchanged by deleting metadata, re-saving (linearized, object streams), and inserting a no-op `q Q`. | D5 | exact | important |
| B-168 | `fingerprint` differs for documents with the same Signal count but a different operator, unit k or chain link. | D5 | exact | important |
| B-169 | `FINGERPRINT_FORMAT` = 1; the fingerprint is a SHA-256 hex digest of (stream index, operator, operand index, k as `%.9g`, chain link) per slot; deterministic across runs. | D5 | exact | nice |
| B-170 | `read(pdf)` returns, from one walk, a `Layout` whose fingerprint, positions and chains equal `fingerprint`, the extracted positions and `chains`; `Layout.signal(manifest)` equals `extract(pdf, manifest)`. | D5; signal API | exact | important |
| B-171 | `inject`/`extract` raise ValueError for a PDF whose structure does not match the manifest (other count or shape). | CLAUDE.md signal | error | important |
| B-172 | Manifest `dump_manifest`/`load_manifest` round-trip; `MANIFEST_FORMAT` = 1; a malformed manifest (wrong format, wrong types, missing keys, count mismatch) raises ValueError. | signal API; TODO Completed | error / exact | important |

## 9. Payload format and authentication (`ldw.payload`)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-173 | Layout: magic `LDWP`, u16 version = 2, config (u32 N, u32 bit_size, i64 base, f64 σ, f64 Δ), 16-byte doc id, then length-prefixed c_key, c_sig, nonce (12 bytes), C_syn, signature (64 bytes); little-endian; `to_bytes`/`from_bytes` round-trip exactly. | D1; D8; payload docstring | exact | core |
| B-174 | `associated_data()` is every byte before C_syn; `signed_bytes()` every byte before the signature. | D1; D8 | exact | core |
| B-175 | `from_bytes` rejects: wrong magic, version 1 (unsigned), any other version, truncation at every field, trailing bytes, a length prefix beyond the data, a nonce not 12 bytes, a signature not 64 bytes — each with a ValueError naming the problem. | D1; D8; TODO Completed | error | core |
| B-176 | `verify(broadcaster_key)` passes for the store's key; fails (ValueError) for another key, for one flipped signature bit, and for any flipped byte of the signed part. | D8 | error | core |
| B-177 | Recipient forgery: a recipient who knows K re-tags a payload around a crafted c_sig; it passes the AES-GCM check but fails the signature check, and the client refuses it. | D8; PAPER_CORRECTIONS 6, 7; THREAT_MODEL "What a leaker can do" | e2e / error | core |
| B-178 | A payload re-signed with a different Ed25519 key is refused by the client. | D8 | error | core |
| B-179 | Tampering with any header field, c_key, c_sig or the nonce makes AES-GCM decryption fail (associated data binding), independently of the signature. | D1 | error | important |
| B-180 | C_syn is AES-256-GCM under a 32-byte K with a random 96-bit nonce; two encryptions of the same document use different nonces and different K. | D2; §5.1 | exact | important |
| B-181 | The syntax container is u32 length | manifest JSON | Syntax PDF; `open_syntax` with the right K returns both; with a wrong K it raises. | payload docstring; D2 | exact / error | important |
| B-182 | K is carried as 32 byte-valued slots in c_key (a `Ciphertext` blob). | D3 | exact | important |
| B-183 | The payload carries the engine configuration (N, bit_size, base, σ, Δ) equal to the store's, and the client builds its engine from it. | D4 | exact | important |
| B-184 | Confidentiality: the payload contains neither the Syntax PDF, nor the manifest, nor any Signal value in clear (search the payload bytes for distinctive plaintext strings). | THREAT_MODEL guarantee 1; §5 | exact | core |

## 10. Credentials (`ldw.credential`)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-185 | Layout: magic `LDWK`, u16 version 1, u64 length + 32-byte raw Ed25519 public key, u64 length + UserSecretKey blob; round-trip exact. | D9; credential docstring | exact | core |
| B-186 | `from_bytes` rejects wrong magic, other version, truncation, a broadcaster key not 32 bytes, a length beyond the data, trailing bytes — each with a named ValueError. | D9; TODO Completed | error | important |
| B-187 | `Store.credential(id)` parses, its broadcaster key equals `Store.broadcaster_key`, and its user key equals `Store.user_key(id)`. | D9 | exact | important |
| B-188 | The client takes the verification key only from the credential (a payload cannot substitute it): a payload signed by another key is refused even though it is well-formed. | D9; D8 | error | core |

## 11. Store (`ldw.store`)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-189 | `Store.create` makes `config.json`, `public.key`, `master.key`, `signing.key`, `users/`, `documents/`; reopening gives the same config, keys and broadcaster key. | D6 | exact | core |
| B-190 | Every file is 0600 and every directory 0700 (root, `users/`, `documents/`, each `documents/<id>/`) under umask 000, 022 and 077, including metadata and user credentials. | D6; THREAT_MODEL table | exact | core |
| B-191 | Files are created exclusively: `add_user` with an existing id fails with "user 'x' already exists (<path> is taken)"; no file is ever overwritten (also documents' files). | D6 | error | core |
| B-192 | A planted symlink (dangling or pointing elsewhere) at `users/<id>.key` makes `add_user` fail; nothing is written at the symlink's target or outside the store, and no temporary file is left. | D6 | error | core |
| B-193 | Two concurrent `add_user` for the same id (threads or processes): exactly one succeeds and the stored key is that one's. | D6 | e2e | important |
| B-194 | A failed write (simulated crash before the link) leaves either no file or the complete file under the final name, never a truncated one. | D6 | error | important |
| B-195 | Opening refuses a store whose root, `users/` or `documents/` is writable by group or by others (each case), naming the directory, its mode and the fix `chmod go-w`. | D6 | error | core |
| B-196 | A store with 0755 directories (readable by others) opens, and its modes are left unchanged. | D6 | exact | important |
| B-197 | User ids: accepted `a`, `A1`, `x_y.z-1`; rejected empty, `.`, `..`, `-a`, `_a`, `.a`, `a/b`, `a b`, `dave\n` (full match, no trailing newline). | D6 | error / exact | core |
| B-198 | `user_ids()` is sorted and `user_count()` matches, both without reading any key file (e.g. work when key contents are unreadable/corrupt). | D6; store docstrings | exact | important |
| B-199 | `iter_users(batch_size)` yields (id, UserKey) lists in id order, each of at most batch_size, covering every user once; batch_size ≤ 0 raises ValueError; it holds no reference to a previous batch while loading the next. | store docstrings; TODO Completed | exact / error | important |
| B-200 | `user_key(id)` and `credential(id)` load one user; an unknown id raises a clear error; `credentials()` returns all, sorted by id. | D9; store docstrings | exact / error | important |
| B-201 | A store without `signing.key` is rejected with a message to create a new store. | D8 | error | important |
| B-202 | `add_document` stores `signal.rec`, `original.bin` (f64 little-endian), `manifest.json`, `meta.json` (name, count, dither, creation time, fingerprint {format, shape}); `document(id)` returns (SignalRecord object, original list, manifest) equal to what was stored; an unknown id raises; an existing doc id is not overwritten. | D6; D5 | exact / error | core |
| B-203 | `fingerprints()` returns every document's fingerprint and raises for a document without a fingerprint or with another `FINGERPRINT_FORMAT` (re-encrypt). | D5 | error | important |
| B-204 | `documents()` lists the metadata of every stored document. | store API | exact | nice |
| B-205 | `public_key` and `master_key` are loaded objects bound to the store's engine (cached). | TODO Completed (Python API) | exact | nice |

## 12. Client (`ldw.client.decrypt_document`)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-206 | The signature is verified before any lattice decryption: with a bad signature, no `decrypt_key`/`decrypt_signal` call happens (instrument the engine) and ValueError is raised. | D8; THREAT_MODEL "Clients follow the protocol" | error | core |
| B-207 | With a valid credential, the output is the Syntax with the user's watermarked Signal injected: all non-Signal content (decoded streams, fonts, text) equals the original; the text matches ignoring whitespace. | §5.2; C6 | e2e | core |
| B-208 | The copy's shifts from the original are σ_w = 0.05 pt in page points (std within bound) and the maximum under `max_abs_bound`. | A11; C2 | stat | core |
| B-209 | Different users get different copies; the same user decrypting the same payload twice gets identical copies. | §5.2 | exact | important |
| B-210 | A K slot outside 0–255 is reported as a wrong key (or tampering); a failed GCM check likewise. | D3; client docstring | error | important |
| B-211 | A credential from another store (other broadcaster key) is refused by the signature check. | D9 | error | core |
| B-212 | A credential whose user key was made with other parameters (e.g. a base-2^11 store) but the right broadcaster key is refused with an error saying a credential from another store is the likely cause. | B2; CLAUDE.md | error | important |
| B-213 | The copy satisfies C7 (see B-154) and contains no document id or marker (B-136). | C7; D5 | exact | core |
| B-214 | The client uses the engine parameters from the payload header, not defaults (a payload from an N = 2048 store decrypts). | D4 | e2e | important |

## 13. Broadcaster (`ldw.broadcast.encrypt_document`)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-215 | `encrypt_document` returns a signed payload that verifies with the store's broadcaster key, and records the document (record, original Signal, manifest, meta with fingerprint of the Syntax PDF). | D5; D6; D8 | e2e | core |
| B-216 | The doc id is random (16 bytes), unique across encryptions of the same PDF, appears only in the payload header and the store folder name. | D5 | exact | important |
| B-217 | Without dither (default 0), the stored original equals the Signal exactly and meta records dither 0. | C9 | exact | important |
| B-218 | With dither A, every stored original lies in m + [−A/2, A/2] and the offsets' std is A/√12 within a derived bound; two encryptions use different offsets (CSPRNG); d itself is not stored anywhere. | C9 | stat / exact | important |
| B-219 | Dither A outside [0, 10] (negative, > 10, NaN) is rejected with ValueError. | C9 | error | important |
| B-220 | A PDF with no Signal values (e.g. empty page): defined behaviour without crashing (spec mentions a broadcaster check; the exact outcome is not specified: flag). | TODO Completed (module tests) | error | nice |
| B-221 | A multi-block document (> N/2 values) encrypts, decrypts and traces. | §6.1, §8.3; F7 | e2e | important |
| B-222 | The payload size is dominated by one c_key and D c_sig blocks of ≈ 2.4 MB each at production. | CLAUDE.md measured | exact (size bound) | nice |

## 14. Tracer (`ldw.trace.trace_document`)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-223 | A leaked copy of one user is traced to that user (score ≈ 1), nobody else accused; `TraceResult` fields: doc_id, scores, threshold, accused (best first), coordinates = M, epsilon, untraceable, operand_scores, operand_threshold, candidates. | §6.1; A15; trace API | e2e | core |
| B-224 | Absolute-domain threshold = engine `TraceThreshold(r, record, n, ε/2)` with n = total number of users. | A15; E3 | exact | core |
| B-225 | Operand domain: scores equal engine scores of DᵀDr rescaled by ‖DᵀDr‖²/‖Dr‖², and the operand threshold equals TraceThreshold(DᵀDr, record, n, ε/2) times the same factor (deterministic). | E3; A15 "Any vector" | exact | core |
| B-226 | The identity ⟨DᵀDr, w_j⟩ = ⟨Dr, Dw_j⟩ holds for the chains of a document (D from `signal.chains`). | E3 | exact | important |
| B-227 | A document without chains uses one domain with all of ε (operand fields None). | E3 | exact | important |
| B-228 | A user above either threshold is accused; `accused` is sorted by score, best first. | E3; trace API | exact | important |
| B-229 | An averaged copy of c PDFs (coalition) accuses every member and no innocent, without a coalition size (no `c_max` parameter exists). | A14; A15 | e2e / stat | core |
| B-230 | Rounding every operand to one decimal is traced (in the operand domain at least) to the leaker; no innocent accused. | E3; EVALUATION X4 | stat (recorded measurement) | important |
| B-231 | Rounding the integer-coordinate document back to whole units without dither: the copy equals the original and the report says the copy carries no watermark (no engine error); with `dither=1` the leaker is accused (operand score/threshold ≈ 2.17 ± 0.15; bound from that recorded measurement). | C9 (2026-10-22); TODO Completed | e2e / stat | important |
| B-232 | Rounding whole-number originals to the grid (a concentrated residual): no innocent user is accused. | A15; F9 | stat | core |
| B-233 | `untraceable` is true when every threshold is ≥ 1 (e.g. the scan, M = 2) and nobody is accused. | A15 "Untraceable" | exact | important |
| B-234 | Document selection: `--doc-id` is used when given; otherwise candidates are the stored documents with the leak's fingerprint; no match raises ValueError; a leak of another structure is rejected. | D5 | error / exact | core |
| B-235 | With k > 1 candidates, each is traced at ε/k; the accusing one is returned with `candidates` listing all; none accusing → `NoAccusation` with candidates and per-candidate results (empty accused); several accusing → ValueError asking for `--doc-id`. | D5 | exact / error | core |
| B-236 | The same PDF encrypted twice: a leak of one is traced to the right document and user. | D5 | e2e | important |
| B-237 | A leak with metadata stripped, re-saved (linearized, object streams) or with an inserted `q Q` is still found and traced. | D5 | e2e | important |
| B-238 | Scores, thresholds and accused list are bit-identical for batch_size 1, 2 and ≥ n; batches are released before the next one loads; the threshold uses the total user count. | TODO Completed (streaming); trace docstring | exact | important |
| B-239 | A store without users: defined behaviour (error or empty result), no crash. | TODO Completed (coverage) | error | nice |
| B-240 | ε outside (0, 1) is rejected (not specified explicitly; flag). | A15 domain | error | nice |
| B-241 | An unrelated layout with the same structure (random residual) accuses nobody (the bound holds for any residual). | A15; PAPER_CORRECTIONS 27 | stat | important |
| B-242 | A leak equal to the original against two candidate documents is reported as carrying no watermark / NoAccusation, not an engine error. | TODO Completed (coverage) | exact | nice |

## 15. CLI (`ldw`)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-243 | `ldw init STORE` creates a production store and prints its config; `--n 16384` recalibrates Δ; `--calibrate` recalibrates at the default N. | D7; README | e2e | important |
| B-244 | `ldw add-user STORE ID` adds a user; with `-o FILE` it writes the credential with mode 0600 (under umask 022), says it is the user's secret key to deliver over a confidential, authenticated channel, then delete. | D9; D6 | e2e | important |
| B-245 | `add-user -o` refuses an existing file or symlink at the output path before adding the user (no user added). | D6; D9 | error | core |
| B-246 | If writing the `-o` file fails after the user was added, the error names the store's copy (`users/<id>.key`). | TODO Completed (store hardening) | error | nice |
| B-247 | `ldw encrypt STORE PDF -o OUT [--dither A]` writes the payload and prints the document id. | D7; C9; D5 | e2e | important |
| B-248 | `ldw decrypt PAYLOAD --key CRED -o OUT` writes the watermarked copy; a forged or tampered payload is refused (exit 1, `ldw: error: …`). | D8; D9 | e2e / error | core |
| B-249 | `ldw trace STORE PDF [--doc-id] [--epsilon]` prints the document id, M, the statement "P[any innocent user accused] ≤ ε, whatever the leakers did", per-user scores with the threshold in both domains, the accused users or "No user accused."; the untraceable line when applicable; the NoAccusation form with candidates. | A15; D5; E3 | e2e | important |
| B-250 | There is no `--c-max` option (argparse rejects it). | A15 "No coalition size" | error | nice |
| B-251 | Any ValueError/OSError ends with `ldw: error: <message>` on stderr and exit status 1, without a traceback. | cli.py | error | important |
| B-252 | `python -m ldw` runs the same CLI. | CLAUDE.md | e2e | nice |
| B-253 | A user id with a trailing newline is rejected by `add-user` (no report injection in `trace` output). | D6 | error | important |

## 16. Real PDFs (corpus)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-254 | Each of the nine corpus PDFs matches `corpus/manifest.json`: SHA-256, Signal count, blocks at N = 2^15, units k, whole-number fraction, coarse offsets, chained values, fingerprint. | F7 | exact | core |
| B-255 | Each corpus PDF survives split→inject of its own Signal: same decoded content streams and same text. | F7; C6 | exact | core |
| B-256 | A leaked copy of each corpus PDF is traced to its user; the scan (M = 2) accuses nobody and is flagged untraceable. | F7; A15 | e2e | core |
| B-257 | `latex-article` has a Form XObject drawn many times and it is processed once. | C5; F7 | exact | important |
| B-258 | `lualatex-a0` exercises coarse offsets (30), and they round-trip and trace. | C3; F7 | e2e | important |
| B-259 | `reportlab-integer` spans two ciphertext blocks and traces. | F7 | e2e (slow) | important |
| B-260 | `cairo-slides` (k = 8–40): shifts are σ_w in points, not k·σ_w, and every written operand has at most the decimals of its unit (C7). | C2; C7; F7 | stat / exact | core |
| B-261 | CJK documents (XeLaTeX, Chromium) round-trip with identical text. | F7 | e2e | nice |
| B-262 | `docs/PIC.pdf` end to end at production: 4,532 values in one block, leaker ≈ 1.000, others below threshold (nice, slow). | CLAUDE.md measured | e2e (slow) | nice |

## 17. Statistical properties (cross-cutting, F9 bounds)

Each is already listed above where it belongs; this section lists the remaining distribution-level checks and the helpers.

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-263 | Production (slow): over many records and users, σ_w = 0.05 within 1% + sampling; innocent S/D std 1; max S/D below the √(2 ln(n·records/1e-7)) bound; every leaker at 1 within 1e-8–1e-9. | A15 "Checked"; A11 | stat (slow) | core |
| B-264 | Slot kurtosis of the watermark is 3(1 + 1/ℓ) (Gaussian given e1 with a χ²_{2ℓ} variance), within a derived bound. | PAPER_CORRECTIONS 11; F9 | stat | important |
| B-265 | Innocent spread at production matches √(1.125/M) for M from 256 to 65,536 (slow/evaluation). | PAPER_CORRECTIONS 11 | stat (slow) | nice |
| B-266 | Test helpers: `rel_std_of_std` = √((κ − 1)/(4n)), `slot_kurtosis` = 3(1 + 1/ℓ), `slot_tail`, `max_abs_bound`, `binomial_bound` (exact Binomial tail), `Z` = 5.33 (two-sided 1e-7), and the C++ counterparts (`TwoSidedZ`, `RelStdOfSampleStd`, `SlotKurtosis`) agree with seeded simulations and with each other. | F9 | exact (seeded, deterministic) | important |

## 18. Threat-model guarantees (mapping)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-267 | Guarantee 1 (confidentiality): without a valid credential, neither K, nor the Syntax, nor the layout can be obtained from a payload (decrypting c_key with a non-member key fails K's 0–255/GCM checks); see also B-184. | THREAT_MODEL 1 | e2e | core |
| B-268 | Guarantee 2 (traceability): covered by B-76, B-77, B-223, B-229, B-256; "reported as untraceable" by B-90, B-233. | THREAT_MODEL 2 | — | — |
| B-269 | Guarantee 3 (no false accusation, any attack): covered by B-71, B-76–B-80, B-232, B-241 and the sampler guard B-32. | THREAT_MODEL 3 | — | — |
| B-270 | Guarantee 4 (key secrecy): covered by C7 (B-152–B-157) and D8 (B-176–B-178, B-206). Add: a key-recovery attempt from published copies at the C7 step fails (sanity: least squares on many copies of a tiny-N instance recovers s_i from raw doubles but not from C7-rounded values). | THREAT_MODEL 4; C7 | stat (tiny-N demonstration) | nice |

## 19. Test infrastructure rules (F6, F8–F11, build)

| ID | Requirement | Source | Kind | Priority |
|---|---|---|---|---|
| B-271 | One C++ test executable per area, each registered with CTest under its name with a tier label; one pytest file per `ldw` module; shared helpers in `test_util.hpp` / `conftest.py`; no monolithic test. | F6 | meta | important |
| B-272 | pytest's `slow` marker is excluded by default (`addopts`); `-m slow` and `-m ""` select the tiers; every test over ~1 s is marked slow. | F8 | meta | important |
| B-273 | CTest labels `fast` and `slow`; fast tests have a 60 s timeout, `test_statistics` 600 s; `ctest -L fast` runs in seconds and in parallel safely. | F8; CLAUDE.md | meta | important |
| B-274 | Every statistical assertion states its distribution and a false-failure probability ≤ 1e-7 in a comment; no ad-hoc margins; seeded simulations are deterministic. | F9 | meta (review / lint) | core |
| B-275 | `scripts/coverage.py` builds with `LDW_COVERAGE`, runs CTest and pytest against the instrumented module, and writes gcovr and coverage.py reports (`--all` adds slow tiers). | F10 | meta | nice |
| B-276 | `scripts/ci.sh fast` runs the fast pytest tier, the CMake build (tests and `end_to_end`) and `ctest -L fast`; `nightly` adds the slow tiers, `evaluation/run.py --quick` and coverage; the workflows call it. | F11 | meta | important |
| B-277 | `pre-commit run --all-files` passes (clang-format, ruff, ruff-format, whitespace, YAML). | F11 lint.yml | meta | important |
| B-278 | `engine/examples/end_to_end.cpp` compiles with the current API (built in CI). | CLAUDE.md | meta | important |
| B-279 | Our targets build warning-free with `-Wall -Wextra`; single-config builds default to Release. | A20 | meta | nice |
| B-280 | No `using namespace lbcrypto` at global scope in engine sources and headers; all engine types are in `ldw`. | A3 | meta (grep) | nice |
| B-281 | `evaluation/run.py --quick` runs to completion and writes `build/evaluation/<X>.json` for each experiment (nightly). | G1; F11 | e2e (slow) | nice |

---

## Spec conflicts and gaps found while deriving the list

1. **CLAUDE.md is stale on the threshold.** Its engine and middleware sections describe `AccusationThreshold(M, n, ε, cMax)` with ln(2n/ε) as the accusation rule, as a static function, with `c_max` and M_op in the tracer. DECISIONS A15/E3 (revised 2026-10-22) and THREAT_MODEL replace these with the per-trace `TraceThreshold` (one-sided ln(n/ε)), an instance-method estimate, no c_max, no M_op, and `untraceable`. The tests above follow DECISIONS.
2. **The `ldw.broadcast` docstring is stale.** It says that with the dither the leaker "stays below the threshold unless the document is long". C9 (limitation lifted 2026-10-22) says the leaker is now accused.
3. **The written-precision floor differs.** PAPER_CORRECTIONS item 6 puts the dangerous step at ≈ 4e-12 pt; C7 says ~1e-9 pt (`MIN_SAFE_STEP`). DECISIONS wins, so B-152 tests 1e-9.
4. **The single-leaker condition differs.** PAPER_CORRECTIONS item 10 says M ≳ 2 ln(2n/ε) (two-sided, without 1 + 1/ℓ). A15 and EVALUATION X1 give (1 + 1/ℓ)·2 ln(n/ε).
5. **Unspecified behaviours (flagged nice):** NaN/inf inputs to `Encrypt` (B-46), an empty signal (B-64), validation of n and ε (B-88, B-240), a PDF with nothing to watermark (B-220), and tracing against a store with no users (B-239).
6. **Open items in TODO (not requirements; tests needed once done):**
   - untrusted-input limits for payloads (hostile payload sizes);
   - "report leaks not derived from a copy";
   - written precision with fewer decimals;
   - an encrypt-time warning from `AccusationThreshold`;
   - store security design fixes (key separation, rotation);
   - thread safety.
