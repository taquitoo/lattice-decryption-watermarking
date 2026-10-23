# Design decisions

Every design decision in the project, why it was taken, and the alternatives that were considered. Section and equation numbers refer to the paper (`docs/PIC.pdf`). When a decision changes, edit its entry (and note the change) rather than adding a contradicting one.

Each entry has: **Decision**, **Why**, **Alternatives** (and why they lost). Entries marked *(implementer's choice)* were made during implementation without a dedicated discussion; they are open to revision.

---

## A. Cryptographic engine

### A1. Build on OpenFHE's `DCRTPoly` and MP12 trapdoor utilities
- **Decision:** The engine is C++17 on OpenFHE: `DCRTPoly` ring arithmetic, `RLWETrapdoorUtility` (`TrapdoorGen`, `GaussSamp`) from `lattice/trapdoor.h`.
- **Why:** The scheme needs a ring trapdoor and a Gaussian preimage sampler; OpenFHE ships audited implementations of both, with fast NTTs. §8.1 prescribes it.
- **Alternatives:** Writing the MP12 sampler ourselves (large, error-prone, unaudited). Python FHE wrappers (OpenFHE-Python, TenSEAL): they only expose fixed RLWE key shapes, not an ℓ-wide public key with a nullspace trapdoor (§8.1).

### A2. Custom Approximate PKE, no homomorphic evaluation
- **Decision:** Implement Setup / UserKeyGen / Encrypt / Decrypt (§4, Eqs 1–3) directly on polynomials; use CKKS only for encoding.
- **Why:** The ℓ-wide key with user offsets `g_i` in the nullspace of `a` is incompatible with FHE evaluation keys, and no multiplication is needed.
- **Alternatives:** Using an OpenFHE CKKS `CryptoContext` (cannot express `s_i = s + g_i` with a trapdoor-sampled `g_i`).

### A3. Namespace `ldw`
- **Decision:** All engine types live in `namespace ldw` (Lattice Decryption Watermarking); never `using namespace lbcrypto` at global scope.
- **Why:** `lbcrypto` has its own `PublicKey` and `Ciphertext`.
- **Alternatives:** Prefixing type names (`LdwPublicKey`): noisier, and still fragile next to `using namespace`.

### A4. Single 58-bit RNS limb (q < 2^64)
- **Decision:** `numTowers = 1`, `bitSize = 58`; the constructor rejects `numTowers ≠ 1`.
- **Why:** The paper's core efficiency claim (§7.2): all arithmetic in native 64-bit words, no CRT. 58 bits = the ~50-bit no-wrap baseline + ~8 bits for the larger σ_g of base 2^10 (§7.3). Per-limb centering in `Decode` is only correct for a single limb.
- **Alternatives:** 50-bit q (as §8.1 says): too small once σ_g grows with the gadget base. Multi-limb q: defeats the 64-bit design.

### A5. Gadget base b = 2^10, width ℓ + 2 = 8
- **Decision:** `base = 1024`: 6 gadget digits; OpenFHE's MP12 ring trapdoor adds 2 columns, so `a`, `s`, `s_i`, `c0`, `e1` have 8 polynomials. `Width()` computes it and `Setup` checks OpenFHE agrees.
- **Why:** Shrinks the mask vector from ~50 (binary gadget) to 8 polynomials (§7.3) while q stays below 2^64.
- **Alternatives:** b = 2 (ℓ ≈ 60, ~7× bigger ciphertexts). Larger b (2^15+): σ_g and so Δ and q grow past 64 bits.

### A6. `balanced = false`
- **Decision:** Non-balanced gadget digits; the constructor rejects `balanced = true`.
- **Why:** `GaussSamp` always decomposes with non-balanced digits. With a balanced trapdoor, `<a, g_i>` came out ≈ 5e8 instead of 0, i.e. decryption failed.
- **Alternatives:** Balanced digits (smaller σ_g) would need a patched sampler.

### A7. Sign convention of §4
- **Decision:** `b = <a, s> + e0`, decrypt as `c1 − <c0, s_i>`; the watermark is `−<e1, g_i>/Δ`.
- **Why:** Matches the scheme section the rest of the paper builds on.
- **Alternatives:** The CKKS background convention of §2.4 (`b = −a·s + e`): mixing them flips signs in tracing.

### A8. Slot-domain (CKKS) encoding of plaintexts
- **Decision:** Plaintexts are N/2 real values per ciphertext, encoded with the inverse canonical embedding (`DiscreteFourierTransform::FFTSpecialInv`); slot k is the polynomial at ζ^(5^k).
- **Why:** §4.2 encrypts `m ∈ C^(N/2)` CKKS-style; the slot domain spreads the watermark evenly over coordinates and packs 16,384 coordinates per ciphertext.
- **Alternatives:** Coefficient encoding (N values per ciphertext, but the noise per coordinate is the raw coefficient noise and not what the paper describes).

### A9. Separate key and signal decryption paths
- **Decision:** `DecryptKey` rounds each slot (Eq 4) and returns integers; `DecryptSignal` returns full-precision doubles `m + w_i` (Eq 5).
- **Why:** K must be recovered exactly; the layout must keep the noise, which *is* the watermark.
- **Alternatives:** One `Decrypt` with rounding left to the caller: easy to misuse (rounding the signal erases the watermark).

### A10. Δ calibrated empirically in the slot domain
- **Decision:** Default `scale` Δ = 1.136e14, measured to give σ_w = 0.05 pt per coordinate (slot σ at Δ = 1 is 5.67e12 ± 1%). `CalibrateScale(config)` recomputes it for other N / base / σ.
- **Why:** Eq 13 sizes Δ from coefficient-domain noise; slots carry √(N/2) ≈ 128× more, so Eq 13's Δ would give σ_w ≈ 6.4 pt. Measuring avoids depending on σ_g approximations.
- **Alternatives:** Eq 13 corrected by √(N/2) analytically: fine as a check, but σ_g from OpenFHE's sampler is only known approximately.

### A11. σ_w = 0.05 pt target
- **Decision:** Watermark standard deviation 0.05 pt (Eq 12: 3σ ≤ 0.15 pt).
- **Why:** Shifts beyond 0.1–0.2 pt disrupt kerning (§7.2).
- **Alternatives:** Larger σ_w (stronger tracing, visible risk); smaller (weaker tracing). Kept the paper's value.

### A12. Encode rejects values beyond the no-wrap bound
- **Decision:** `Encode` rejects more than N/2 values and any |value| > `MaxAbsValue()` = q/2/Δ − 1 ≈ 1267 pt; the error names the index and value.
- **Why:** Eq 14: larger values wrap mod q and decrypt to garbage silently.
- **Alternatives:** Clamping (silently corrupts layout); larger q (breaks A4).

### A13. Broadcaster-only encryption records
- **Decision:** `Encrypt` returns `{Ciphertext, EncryptionRecord{e1}}`; `ExpectedWatermark` derives `g_j = s_j − s` from the master key. The broadcaster keeps every `SignalRecord`, every user key and the master key.
- **Why:** Tracing (Eq 7) needs `e1` per block and `g_j` per user.
- **Alternatives:** Storing `u` and recomputing `e1` (needs the randomness too, no gain). Storing `g_j` separately (redundant with `s_j` and `s`).

### A14. Tracing score normalized by ⟨w_leak, w_leak⟩
- **Decision:** `TraceScores` returns S_j = ⟨w_leak, w_exp,j⟩ / ⟨w_leak, w_leak⟩: ≈ 1 for a single leaker and for each member of an averaging coalition, ≈ N(0, (1 + 1/ℓ) c/M) for innocents (the 1 + 1/ℓ was found later; A15). Given the record and the leak, an innocent score is exactly sub-Gaussian with the per-trace parameter `TraceDeviation` (A15, revised 2026-10-22).
- **Why:** Independent of σ_w and Δ, so one threshold works for any parameters.
- **Guilty users (2026-10-09):** the threshold (A15) bounds false accusations only. "Guilty users are caught while the threshold is below 1" is wrong as a guarantee: τ < 1 only puts a colluder's *mean* score above τ, and at c* = M/(2 ln(2n/ε)) about half the members are caught (EVALUATION.md X3). In a coalition of c averaging copies, a member's score is S_i ≈ 1 + (δ_i − δ̄ + Σ_{k≠i}⟨w_k, w_i⟩ − (2/c)Σ_{k<k′}⟨w_k, w_k′⟩)/(Mσ_w²), with δ_k = ‖w_k‖² − Mσ_w². Its variance is (1 + 1/ℓ)(c − 1)/M (exactly (c − 1)/M for i.i.d. Gaussian watermarks), about the innocent spread. So every member clears τ with the same z only while 1 − τ ≥ τ, i.e. **τ ≤ 1/2, c ≤ c\*/4 = M/(8 ln(2n/ε))**: ≈ 36 for PIC.pdf (M = 4,532, n = 3, ε = 10⁻⁶) instead of 145, and ≈ 530 for the paper's example (M = 10⁵, n = 10⁴) instead of 2,100. This is the margin of Eq 26 (σ_w²/c > 2τ̄), and PAPER_CORRECTIONS.md item 12 states it for the paper. It is a Gaussian approximation: S_i is a quadratic form in the coalition's keys. One deterministic fact does hold: for an exact average, Σ_{i∈C} S_i = c, so at least one member scores ≥ 1 and is accused whenever τ < 1 (the "catch one traitor" notion). *Update 2026-10-22 (A15 revised):* the reasoning is unchanged with the per-trace threshold, whose value for a clean c-copy average is about z√((1 + 1/ℓ)c/M) with the one-sided z² = 2 ln(n/ε). So c\* = M/(2(1 + 1/ℓ) ln(n/ε)), and every member is caught up to c\*/4: ≈ 34 for PIC.pdf (c\* ≈ 135) and ≈ 480 for the paper's example (c\* ≈ 1,930). The figures above use the first version's constant. Checked (scratch, 2026-10-09): a numpy model with i.i.d. and with e1-weighted (χ²_{2ℓ}) slots at M = 4,532 caught 25% of members where the threshold reached 1, 58% at 0.75 c* (τ ≈ 0.96), 95% at c*/2 and 100% at c*/4; the member std matched √((1 + 1/ℓ)(c − 1)/M) within 2%. With the engine at N = 2048, M = 4,096, 6 records, Σ S_i = c held to 10⁻⁹. X3 agrees: at M = 4,096 every member was caught up to c = 32 (≈ c*/3.5), 98% at 64.
- **Alternatives:** The paper's S_j / M (≈ σ_w² for the traitor, Eq 8): depends on σ_w.

### A15. Accusation threshold: a per-trace sub-Gaussian bound, with an a-priori estimate for planning *(revised 2026-10-22; first version 2026-09-30)*
- **Decision:** Accuse user j if S_j > `TraceThreshold(w, record, n, ε)` = D · √(2 ln(n/ε)), computed for each trace from the leak and its record:
  - **D = `TraceDeviation(w, record)`** = s · ‖Lᵀw‖ / ⟨w, w⟩, where L is the known linear map g ↦ −Re σ(⟨e1, g⟩)/Δ on the leaked slots (the map `ExpectedWatermark` applies to g_j = s_j − s).
  - **s = `OffsetSigma()`** = `SPECTRAL_BOUND(N, ℓ − 2, base)`, the standard deviation GaussSamp targets for every coefficient of an offset (≈ 6.9e6 at N = 2048, 2.7e7 at production). `UserKeyGen` takes its s from the same function, so the sampler and the bound cannot drift apart.
  - **Closed form:** ‖Lᵀw‖² = (N/2)/Δ² · Σ_c Σ_k |Σ_b σ(e1_{b,c})_k w_{b,k}|², summed over the ciphertext blocks b before the norm (for one block: Σ_k w_k² Σ_c |σ(e1_c)_k|²). Every block is decrypted with the same offset g, so Lᵀw = Σ_b L_bᵀ w_b; component c of L_b g is −Re(σ(e1_{b,c}) ⊙ V g_c)/Δ, where V holds the N/2 slot rows of the canonical embedding, the same for every block. With the conjugate rows it is the full embedding W, WᴴW = N·I, so ‖Re(Vᵀa)‖² = (N/2)‖a‖². *Corrected 2026-10-23:* the first implementation summed the blocks' norms, dropping the cross terms between blocks (found by the coverage pass: +1.4% on a 2-block record at N = 256, of either sign, so the threshold could be slightly too low on documents over N/2 values); single-block traces were exact. Cost: one embedding per component of `e1` (ℓ per block), negligible next to scoring.
  - **One-sided** (ln(n/ε), not ln(2n/ε)): only S_j > τ accuses (user's choice, 2026-10-22).
  - **Any vector:** D is the sub-Gaussian parameter of `TraceScores(v)` for *any* v, so a caller that scores a transformed residual and rescales the scores rescales D by the same factor. The operand domain (E3) uses this: its threshold is `TraceThreshold(DᵀDr)` × ‖DᵀDr‖²/‖Dr‖², the factor its scores already get, and M_op is no longer needed. Weighted or shaped residuals (TODO.md, "Resist rounding…") need no engine change either.
  - **`AccusationThreshold(M, n, ε, cMax)`** stays as the *a-priori estimate* for planning, before any leak exists: √(2 ln(n/ε)) · √((1 + 1/ℓ) · cMax/M), the expected per-trace threshold of a clean average of cMax copies. Used for choosing M, predicting c\* and c\*/4 (A14), the evaluation's predictions, and a possible encrypt-time warning (TODO.md). It is an instance method (it needs ℓ; Python: `engine.accusation_threshold`, no longer static). It never accuses.
  - **No coalition size:** `trace_document`, `TraceResult` and the CLI lost `c_max` / `--c-max` (user's choice); the CLI states "P[any innocent user accused] ≤ ε, whatever the leakers did".
  - **Untraceable leaks:** `TraceResult.untraceable` is true when every threshold is ≥ 1, i.e. not even a single leaker (score ≈ 1) could be accused from this leak (too few values, as in the corpus scan, or too much added noise); the CLI says so (user's choice: a minimal first step of TODO.md "Report leaks that are not derived from a watermarked copy").
- **Why:** The first version, √(2 ln(2n/ε)) · √(cMax/M), assumed innocent scores are N(0, c/M). It was a calibration, not a bound, and it failed in four ways:
  - **Spread:** the real spread is √((1 + 1/ℓ) c/M). Given `e1`, a slot's watermark variance is proportional to Σ_c |σ(e1_c)_k|², a χ² with 2ℓ degrees of freedom, and the leak is weighted by the same `e1`, so z was about 6% optimistic. Nothing proved the Gaussian tail either.
  - **Small documents:** S_j·√M is a Student t with M degrees of freedom, not a normal. For the corpus scan (M = 2), an innocent user crossed the threshold about 1.5% of the time.
  - **Concentrated residuals:** a residual carried by a few values (X2: `reportlab-integer` rounded to 0.4 pt) made 6–12 of 50 innocent users cross it.
  - **Noise:** a threshold fixed before the leak does not narrow when the attacker adds noise. Quantization escaped at δ\* = σ_w√(12(√M/z − 1)) ∝ M^(1/4) (0.55 pt for PIC.pdf), and the dither (C9) never got the leaker accused. It also needed c_max declared in advance; too small a c_max accused 2–33% of innocent users (X3).

  Conditioning on what the tracer knows removes all four. Given `e1` and w, an innocent score is linear in that user's offset: S_j = ⟨h, g_j⟩/‖w‖², h = Lᵀw. The offset comes from GaussSamp with a zero syndrome, so it is D_{Λ⊥(a), s}, a discrete Gaussian centered at 0 on the lattice {g : ⟨a, g⟩ = 0}. Such a distribution is 0-subgaussian with parameter s for any lattice (MP12, Lemma 2.8, the c = 0 case, which needs no smoothing condition). Hence P(S_j ≥ t) ≤ exp(−t²/(2D²)), and a union bound over the n users gives τ. The leak w is a function of the leakers' keys, `e1`, `e_sys` and whatever the leakers did, none of which depends on an innocent user's g_j. So the bound holds for any coalition, any attack and any number of values. With added noise, D shrinks with the noise, giving δ\* = σ_w√(12(M/z² − (1 + 1/ℓ))) ≈ σ_w√(12M)/z. Guilty users still score about 1, so the guilty-user margins of A14 are unchanged: c\* = M/(z²(1 + 1/ℓ)) and c\*/4.
- **Assumption (state it wherever the bound is claimed, in the paper too; noted by the user, 2026-10-22):** the bound holds *given that OpenFHE's sampler meets its specification*. That means two things:
  - GaussSamp's output is within a small statistical distance of D_{Λ⊥(a), s}.
  - Its spread is the configured s = `SPECTRAL_BOUND`.

  Neither is proved for OpenFHE's code. `SPECTRAL_BOUND` is a parameter OpenFHE chooses with a safety margin, and MP12's analysis covers the sampler's algorithm, not this implementation. The evidence is measurement only:
  - per-component offset std / s = 0.999–1.0014 over 200 users at N = 2048 (2026-10-07), and within 1.4% in `test_tracing` on every run;
  - innocent S/D has std 1.004 at production (`test_statistics`) and 0.97–1.01 at N = 2048;
  - the X7 tail sits under the bound.

  If the true spread were larger than s by a factor 1 + δ, the real ε would exceed the claimed one by roughly a factor (n/ε)^(2δ). That is small for δ ≈ 0.1%, but not zero. So call it "a bound, given that the sampler meets its specification (checked empirically)", not "exact". The offset-spread check in `test_tracing` (fast tier, every CI run) is the guard against a regression, e.g. after an OpenFHE upgrade. Any future change to key generation (seeded or compressed keys, user-contributed key parts; TODO.md) must keep an offset distribution whose sub-Gaussian parameter the tracer knows.
- **Checked:**
  - `test_tracing` (N = 2048): every component of the offsets has std s within 3.6% (F9). Over 30 fresh records, innocent S/D has std 1 within 22%, for the leaked residual and for an unrelated random residual. τ = D·√(2 ln(n/ε)). On a clean leak the a-priori estimate is within 25% of τ (measured 0.131 vs 0.130). A single leaker and a 3-member average are accused, and nobody else, at ε = 10⁻⁷ (that assertion's false-failure probability is the bound itself).
  - `test_statistics` (production, 690 innocent scores): S/D has std 1.0037, and its largest value is 2.8, under the bound 6.7 at 10⁻⁷.
  - Middleware: the operand threshold equals the engine's bound of the rescaled residual (deterministic), and the corpus scan accuses nobody and is flagged untraceable. Rounding the dithered test document to whole units now accuses the leaker: operand score / threshold 2.17 ± 0.15 over 150 runs (min 1.82), where it reached about 0.68× the fixed threshold. The concentrated rounding test asserts again that no innocent user is accused.
  - X1–X7 at production: EVALUATION.md.
- **Alternatives:**
  - Eq 25 with Bernstein's inequality and an unspecified C_B (the paper; not computable).
  - The first version above: a calibration, 6% optimistic, failing for small M, concentrated residuals and noise, and needing c_max.
  - Patching it with a Student-t quantile, or with the residual's effective count ‖r‖⁴/Σr_k⁴ as M: still a model of the innocent distribution rather than a bound, and each patch covers only one of the failures.
  - An empirical threshold from simulated innocent keys: costs key generations per trace and only estimates the tail.
  - Two-sided ln(2n/ε): about 2% larger for no reason.
  - The first per-trace implementation (2026-10-07, `feature/trace-threshold`, not adopted then): the same mathematics, rebuilt on the current code (module tests, Python handles, two domains, candidate traces).

### A16. The baseline error e_sys is not subtracted
- **Decision:** Tracing correlates the raw residual; e_sys is ignored.
- **Why:** It is independent of every g_j and only adds a centered background term (§6.1).
- **Alternatives:** Estimating and subtracting e_sys (needs u, e0, e2, s; no measurable gain).

### A17. Tagged, versioned binary serialization with hardened loading *(revised 2026-10-12: parameters block, format version 2)*
- **Decision:** A blob is type tag + `kFormatVersion` (2) + the parameters the object was made with (`EngineParams`: N, q, gadget base, σ, Δ; 36 bytes) + cereal binary archive. `engine.Serialize(obj)` writes the engine's own parameters; `ldw::Serialize(obj, params)` takes them explicitly (the Python objects pass the parameters they carry, B2). `Deserialize*` checks tag, version, then the parameters with `ldw::CheckParams` against the loading engine's (keys: N, q, base, σ; ciphertexts and records: also Δ; doubles compared exactly), then matrix shapes, and every polynomial's ring params, format, tower count, length, modulus and coefficient range, then rebuilds it on the engine's ring; any failure is `std::invalid_argument`, naming the differing parameter and both values ("the MasterSecretKey blob was made with base 2048, this engine uses 1024").
- **Why:** Blobs cross process and language boundaries (bindings, files); a blob from another ring or a corrupted one must fail loudly rather than crash or decrypt garbage. Ring and shape checks are not enough: base 2^10 and 2^11 both give width 8 with a 58-bit q, so a master key made with base 2^11 loaded into a base-2^10 engine passed every check, `GaussSamp` then decomposed with the wrong base, and new users' offsets were not in the nullspace (garbage decryptions, no error); a ciphertext or record from another Δ decoded silently scaled by Δ₁/Δ₂. Keys deliberately ignore Δ, so recalibrating Δ never invalidates them. Exact comparison of σ and Δ is safe because they always come from the same configuration (a store's `config.json`, a payload header). No compatibility with version 1 blobs: nothing has been released.
- **Alternatives:** OpenFHE's own `Serial::` JSON (large, no type tags, no ring checks). Raw coefficient dumps (no versioning). Only the ring and shapes (the first version: misses the base and Δ). A hash of the parameters instead of the values (smaller, but the error could not say which parameter differs). Comparing σ and Δ with a tolerance (no case needs it, and it would hide real mismatches).

### A18. Aggregate construction and engine allocators for matrices
- **Decision:** Build matrices with `EvalZeroAllocator()` and structs by aggregate construction; return keys by value; allocators capture ring params by value.
- **Why:** OpenFHE's `Matrix::operator=` and cereal's `load` drop the zero-allocator, causing `std::bad_function_call` at the first arithmetic operation. Matrices may outlive the engine.
- **Alternatives:** Assigning into default-constructed structs: the bug above.

### A19. The engine is single-threaded
- **Decision:** Declared not thread-safe; callers use one engine at a time from one thread. No locking in the engine.
- **Why:** OpenFHE fills process-wide caches lazily without locks; two engines with different rings hung intermittently. A lock around the FFT cache did not fix it (details in `TODO.md`).
- **Alternatives (deferred):** a global lock around every call; pre-building all lazy tables under a lock; one process per engine.

### A20. Build defaults
- **Decision:** Release by default for single-config generators, `-Wall -Wextra`, OpenFHE headers as `SYSTEM`, link OpenFHE's imported targets and `OpenMP::OpenMP_CXX`, `MATHBACKEND` from `OpenFHE_BACKEND`, PIC on (for the Python module).
- **Why:** Without Release our code compiled at -O0; the rest mirrors the installed OpenFHE.
- **Alternatives:** Raw `-fopenmp` flags and hard-coded `MATHBACKEND=4` (the first version): breaks on other installs.

### A21. Performance work is deferred
- **Decision:** Efficiency (OpenMP thread policy, threading, batching) is recorded in `TODO.md` and done later.
- **Why:** Correctness and a working product first.
- **Alternatives:** Tuning now on WSL2, whose timings are too noisy to be conclusive anyway.

### A22. Security estimated with the lattice estimator, margins by dimension halving *(2026-10-07)*
- **Decision:** `evaluation/security_estimate.py` runs the lattice estimator (pinned commit `53da598`) in the official SageMath Docker image on five instances: the public key (MLWE in s, rank 7 since OpenFHE's a₀ = 1), encryption (RLWE in u, 9 samples), the MP12 trapdoor (RLWE in rᵢ), and key recovery from published copies at the 10⁻⁶ pt rounding and at the 10⁻⁹ pt floor (LWE in s_i with Gaussian-modelled rounding error). It reports the rough estimate and, because every instance is beyond the estimator's range at production size, the dimension at which each would drop below 128 bits. Results in EVALUATION.md ("Security estimate").
- **Why:** The TODO asked for concrete security levels; the estimator is the community's reference. At N = 2^15 and q ≈ 2^58 every attack needs a block size above the lattice dimension, so a single number would read "∞"; the halving margin (≥ 3 halvings of N for encryption and the trapdoor, 7 for the public key, 8 for leak-based key recovery) is the informative quantity. SageMath runs in Docker so nothing is installed on the host or in the dev image.
- **Alternatives:** Adding SageMath to the dev image (several GB for a script run rarely). The HE Standard tables only (they cover encryption, not the public key's shape or the leak model). Estimating with fewer samples or a sparse-secret model (the scheme's secrets are Gaussian, not sparse).


### A23. A blob's structure is checked against a template of its shape before it is parsed *(2026-10-12)*
- **Decision:** Before cereal parses a blob, `CheckStructure` reads its header by hand (tag length at most 64, tag, version, parameters, and the declared length of the multi-block types), then compares the blob with templates of the expected shape: three objects of that type filled with coefficient values whose bytes differ wherever a coefficient below q can (0, q − 1, and 0x01 in every byte below q's top byte), serialized with the blob's own parameters. Every byte where the three agree is structural (tags, versions, parameters, declared sizes, moduli, formats); the blob must have the templates' size and their bytes there. A multi-block type whose declared length needs more blocks than the blob could hold is rejected before any template is built. The templates' structural runs are cached per (type, header, length), so a load costs one comparison (a 2 MB user key: 2.0 ms, as before the check).
- **Why:** cereal and OpenFHE allocate whatever a length prefix declares before reading the data: an impossible size raised `bad_alloc` (turned into `invalid_argument`), but a huge allocatable one (2^26 elements) would allocate gigabytes first. Every valid blob of a given shape is byte-identical outside the coefficients, so comparing with a template catches any forged size, wherever it is, without parsing cereal's format.
- **Alternatives:** A bounded cereal archive checking each size tag against the remaining bytes (OpenFHE's vectors read their length as a plain integer, not a size tag, so it would miss them). Checking only the blob's total size (a forged inner size can keep the total right). A memory limit around loading (process-wide, and hides the cause).
---

### A24. A ring size without an NTT-friendly prime is rejected as a configuration error *(2026-10-23)*
- **Decision:** The constructor turns OpenFHE's failure to find the modulus into `std::invalid_argument` ("no prime q = 1 (mod M) with bitSize bits for M = …, bitSize = …", with OpenFHE's message). `ValidatedConfig` keeps its range check, bitSize in (log₂M, 60].
- **Why (the bitSize problem, found by the coverage pass):** OpenFHE takes q to be a prime with exactly bitSize bits and q ≡ 1 (mod M), so that the NTT exists, and searches (2^(bitSize−1), 2^bitSize) for one. Near the lower end of the allowed range that interval holds only a few candidates k·M + 1, and possibly no prime:
  - At bitSize = log₂M + 1 the only candidate is M + 1. That is prime only when M + 1 is a Fermat prime (M = 2, 4, 16, 256, 65,536). So for every ring size the project uses (M = 2^12 … 2^16, except 2^16), the check passed and OpenFHE then threw "LastPrime(): overflow shrinking candidate": a raw OpenFHE error instead of the documented `invalid_argument`.
  - At log₂M + 2 the candidates are 2M + 1 and 3M + 1, and whether either is prime depends on M (M = 4,096 gives 12,289, which is prime).

  Whether a given size works can only be known by searching. So the engine tries, and reports a failure as a configuration error. Production uses bitSize = 58 at M = 2^16, where primes are plentiful.
- **Alternatives:** A fixed lower bound such as log₂M + 2: still M-dependent, so it can be wrong in both directions. Running the prime search inside `ValidatedConfig`: duplicates OpenFHE's logic.

## B. Python bindings

### B1. Two Python packages built with scikit-build-core in a uv workspace *(revised 2026-10-02)*
- **Decision:** The Python side is two packages. `ldw-engine` (module `ldw_engine`) is built from `engine/` by **scikit-build-core**, which runs the engine's own CMake and puts the pybind11 module into the wheel. `ldw` (the middleware) is a pure-Python package (hatchling) that depends on it. A root `pyproject.toml` declares a **uv workspace** with both members, the dev tools and one lockfile (`uv.lock`); `uv sync --all-packages` builds and installs everything, `uv run …` uses the venv without activation.
- **Why:** A real build: `pip`/`uv` install or build wheels directly, with no "run CMake first" step and no `PYTHONPATH` tricks. Two packages let other Python code (evaluation experiments, notebooks) use the engine without the PDF stack. The lockfile pins every dependency for reproducibility. `engine/pyproject.toml` lists the C++ sources as uv cache keys, so `uv sync` rebuilds the engine after C++ edits.
- **Alternatives:** The first version (until `5ffa54e`): `bindings/` built by the project's CMake, writing `_native*.so` into `middleware/ldw/`, with pybind11 from `.venv`; simple, but not installable and dependent on an activated venv. Before that, FetchContent of pybind11 (`d295e92`; needs network at configure time). meson-python (would mean rewriting the CMake build). A setuptools `build_ext` calling CMake (more hand-written, fragile code). py-build-cmake (less mature). One package containing engine and middleware (simpler packaging, but experiments would pull in the PDF dependencies). nanobind instead of pybind11 (no gain here).

### B2. Opaque objects with bytes I/O *(revised 2026-10-07; first version: bytes in, bytes out)*
- **Decision:** `ldw_engine` exposes the engine's types as opaque Python classes: `PublicKey`, `MasterKey`, `UserKey`, `Ciphertext`, `SignalCiphertext`, `SignalRecord` (the C++ `MasterSecretKey`/`UserSecretKey`, shortened). Engine methods take and return these objects. They have no Python constructor; each has `to_bytes()` (`ldw::Serialize`), and `Engine.load_public_key`, `load_master_key`, `load_user_key`, `load_ciphertext`, `load_signal_ciphertext`, `load_signal_record` run the hardened loaders (A17). Every object remembers the parameters of the engine that made (or loaded) it, and every method rejects an object whose relevant parameters differ from the engine's with `ValueError` (*revised 2026-10-12*): keys (`PublicKey`, `UserKey`, `MasterKey`) compare N, q, gadget base and σ; ciphertexts and records (`Ciphertext`, `SignalCiphertext`, `SignalRecord`) also Δ. The check is the same `ldw::CheckParams` the loaders apply to blobs (A17), and the error names the differing parameter and both values ("user_key was made with base 2048, this engine uses 1024"). `to_bytes()` writes the parameters the object carries. `encrypt` (one block, used for K) returns only the `Ciphertext`: its record is never traced. Arguments have descriptive names (`public_key`, `user_key`, `ciphertext`, `record`, `residual`, …), every method has a docstring with its arguments, and `ldw_engine/_native.pyi` plus `py.typed` give type checkers the API (a test keeps the stub in sync with the module).
- **Why:** The bindings are the engine's public Python interface (B4), and the evaluation experiments are about to depend on them. Objects make wrong arguments a `TypeError` at the call instead of a parse error deep inside, avoid re-parsing ~2.4 MB per key or block on every call (tracing parsed the master key and every user key on each call), and keep bytes exactly where they belong: files and the payload. The parameter check replaces what the loaders did implicitly before: with objects, a key from an N = 1024 engine could otherwise reach an N = 2048 engine unchecked. It covers more than the ring (the first version checked only N and q): two engines with the same N and q but another base or Δ accepted each other's objects, giving garbage decryptions or silently rescaled values (A17). Keys stay usable across engines that differ only in Δ, so recalibrating Δ does not invalidate them.
- **Alternatives:** Keep bytes everywhere and only add stubs and docstrings (least churn, but repeated parsing and stringly-typed arguments). Accept both bytes and objects in every method (two ways to do everything, and an untyped API). A generic `engine.load(bytes)` dispatching on the type tag (less explicit about what a file must contain). Exposing the C++ structs' fields (leaks OpenFHE types into Python).

### B3. GIL kept held
- **Decision:** Binding calls do not release the GIL.
- **Why:** The engine is not thread-safe (A19); holding the GIL serializes all calls for free.
- **Alternatives:** Releasing the GIL for long calls (needs A19 solved first).

### B4. The bindings live in the engine (`engine/python/`) *(2026-10-02)*
- **Decision:** The pybind11 module and its tests are part of the engine: `engine/python/` (module source, CMake, the `ldw_engine` package, tests). The engine's CMake builds it when `LDW_BUILD_PYTHON` is on (always in wheel builds).
- **Why:** The bindings are the engine's Python interface, not part of the PDF pipeline. Keeping them with the engine makes it a complete component (C++ and Python APIs, built, tested and versioned together); a change to `engine.hpp` and the binding code that must follow sit in the same place; the middleware becomes pure Python.
- **Cost:** The engine's build gains an optional Python/pybind11 dependency, and the bytes-based binding API (B2) is now a public API, which deserves a design pass later (TODO.md).
- **Alternatives:** `middleware/bindings/` (next to the only current consumer, one wheel; but the engine has no Python interface of its own). Top-level `bindings/` (the original layout). Inside the Python package directory (mixes C++ into it).

---

## C. PDF middleware

### C1. Signal = translation components only
- **Decision:** The Signal (watermarked, PKE-encrypted) is: e, f of `cm` and `Tm`, tx, ty of `Td`, and tx of `TD`. Everything else stays in the Syntax: the linear parts a, b, c, d of matrices, Form XObject `/Matrix`, `TL` / `T*`, `TD`'s ty, `TJ` kerning, path coordinates.
- **`TD`'s ty** *(implementer's choice)*: `TD` also sets the leading `TL = −ty` that every later `T*`, `'` and `"` reuses, so noise on ty would be repeated on each of those lines and drift linearly. It stays exact in the Syntax.
- **Why:** Matches the paper's "transformation matrices and text-positioning coordinates" (§5, §8.2). The linear parts are dimensionless (scale/rotation): σ = 0.05 there would be a visible ~5% distortion.
- **Alternatives:** Adding `TJ` kerning (more coordinates, but in thousandths of an em, needing another unit conversion). All geometry including paths (largest M, but moves drawings too).

### C2. Normalize Signal values to page points
- **Decision:** Each Signal value v is encrypted as p = v·k, where k converts its operand units to page points: the length of the matching row of the linear map from the operand's space to default user space (parent CTM for `cm`; CTM for `Tm`; L(Tlm)·L(CTM) for `Td`/`TD`), times `/UserUnit`. The client divides back by k. If k = 0 the value stays in the Syntax.
- **Why:** Operands are in the current (often scaled) space; e.g. after `Tm 12 0 0 12 x y`, `Td` units are 12 pt and σ = 0.05 would become 0.6 pt. Normalizing guarantees σ_w = 0.05 pt on the page for every coordinate. k depends only on linear parts, which are exact in the Syntax, so the client recomputes it identically.
- **Alternatives:** Raw operand units (simpler, but the physical watermark size then varies per generator and can exceed the 0.15 pt tolerance).

### C3. Out-of-range values: coarse offset in the Syntax
- **Decision:** If |p| > 1024, the middleware subtracts o = 1024·round(p/1024), stores o in the (AES-encrypted) Syntax manifest, and encrypts p − o.
- **Why:** Keeps every value watermarked and within the no-wrap bound (A12) for pages larger than A3 or unusual offsets. Only key holders see o, and it reveals only a 1024-pt bucket.
- **Alternatives:** Leaving such values unwatermarked in the Syntax (fewer coordinates, and a hole a pirate could exploit). Rejecting the document. Centering on the page center (§8 suggestion): only meaningful for absolute coordinates, not for relative `Td` or nested `cm`.

### C4. pikepdf for content streams, PyMuPDF for checks
- **Decision:** pikepdf parses and rewrites content streams and saves the Syntax PDF; PyMuPDF is used in tests (text positions, rendering).
- **Why:** pikepdf has a content-stream operator parser/writer (`parse_content_stream` / `unparse_content_stream`); PyMuPDF does not. This deviates from §8.2, which names PyMuPDF.
- **Alternatives:** PyMuPDF only, with a hand-written content-stream tokenizer (matches §8.2 literally; more code, more fragile).
- **Deterministic `/ID` (2026-10-23):** every PDF the middleware writes (the Syntax PDF, copies, rewritten files) is saved with pikepdf's `deterministic_id=True`. The trailer `/ID` is then a hash of the content instead of qpdf's default, which mixes in the current time. A time-based `/ID` told anyone holding a copy when it was decrypted, and made identical inputs give byte-different files (found by the coverage pass). The content hash leaks nothing new: the content is in the file anyway.

### C5. Coverage: page content streams and Form XObjects
- **Decision:** Watermark every page's content (multiple `/Contents` streams concatenated into one) and every Form XObject drawn via `Do`, recursively, tracking the inherited CTM and `/Matrix`. A Form XObject used several times is processed once, with k taken from its first use. Annotation appearance streams are left untouched.
- **Why:** Some generators put whole pages of text in Form XObjects; skipping them loses coordinates. Annotations are not document body and are often regenerated by viewers.
- **Alternatives:** Page streams only (simplest, misses XObject text). Everything including annotations (more code, little gain).
- **Known limitation:** For a shared XObject drawn at different scales, the physical σ_w is exact only for its first use.

### C6. Signal extraction by deterministic traversal; Syntax keeps zero placeholders *(implementer's choice)*
- **Decision:** The Signal is the ordered list of values found by a fixed traversal (pages in order, instructions in order, Form XObjects at their first `Do`). In the Syntax PDF each Signal operand is replaced by 0. The client and the tracer run the same traversal to know where each value goes or comes from.
- **Why:** No index tables needed: the structure itself is the index. The Syntax reveals nothing about the replaced values.
- **Alternatives:** Storing explicit (object, offset) positions in the manifest (fragile across rewrites). Keeping original values in the Syntax (would hand users clean coordinates and defeat the watermark).

### C7. Written precision: a fixed rounding step in page points, a security invariant *(revised 2026-10-07)*
- **Decision:** The client writes each watermarked value with the most decimals d whose step in page points, k·10⁻ᵈ, is still at least `WRITE_STEP` = 10⁻⁶ pt, so every step lies in [10⁻⁶, 10⁻⁵) pt whatever the operand unit k (C2). Values with k < 10⁻⁶ stay in the Syntax, like k = 0. A test checks the step for k = 0.01, 1 and 12, and that `WRITE_STEP` ≥ `MIN_SAFE_STEP` = 10⁻⁹ pt. Every operand is handed to pikepdf as its fixed-point text (2026-10-17): pikepdf writes a `Decimal` through a double, rounded to 6 decimals when it is below 10⁻⁶ (so 10⁻⁷ became 0, and a written value at k ≥ 10, with 7 decimals, lost its last one), and to 15 significant digits.
- **Why:** The rounding is not only about file size. A published copy is an approximate decryption of the public `c_sig`: re-encoding its coordinates gives `c1 − <c0, s_i>` up to the rounding, i.e. linear equations in `s_i` mod q (IND-CPA^D, Li–Micciancio 2021). `e1` cancels out of them, so the watermark hides nothing; the rounding is the only noise. With a step of 10⁻⁶ pt it is about 2^18 per coefficient, and recovering the key is Module-LWE/LWR in dimension 8N = 2^18 with q = 2^58. Below ~10⁻⁹ pt (d ≥ 12 at k = 1, or the raw doubles from `decrypt_signal`) the error is under 1 and about 58 PIC-sized leaks from one user solve for `s_i` exactly. The previous rule (always 6 decimals of the operand unit) gave steps of k·10⁻⁶ pt, so a space scaled down 1000× already reached 10⁻⁹ pt. The binding and header comments warn never to publish the raw doubles.
- **Alternatives:** Fixed 6 decimals of the operand unit (the first version: the step in points depended on k). Coarser steps (e.g. 10⁻³ pt: still far below σ_w and even safer, but the visible precision gain is nil and 10⁻⁶ already has a 1000× margin). Full double precision (breaks the invariant).

### C8. Text lines encoded as absolute positions
- **Decision:** `Td` / `TD` operands are relative to the previous line. Each one is encoded as the line's position relative to its chain's anchor: the running sum of k·v since the last `BT`, `Tm`, `cm`, `q` or `Q`. The client decrypts these positions and writes back their differences; the tracer re-accumulates the leaked operands.
- **Why:** With per-operand encoding, each `Td` gets independent noise and line i lands at its position plus n₁ + … + n_i: a random walk of σ_w·√i (≈ 0.35–0.6 pt after 50 lines, measured 0.38 pt σ in the first test run). Absolute encoding gives every line an error of σ_w (σ_w·√2 with a noisy `Tm` anchor) and every gap σ_w·√2, with no accumulation. Security is unchanged: the user sees value + own noise either way, and converting between absolute and relative is public arithmetic; tracing uses the same M independent values, so the §6 bounds still apply.
- **Alternatives:** Per-operand (relative) encoding, accepting the drift (gaps perturbed by only σ_w, but absolute positions off by up to ~1–1.5 pt (3σ) at the bottom of long blocks). Leaving `Td` in the Syntax (no drift, but most text-heavy documents would lose most of their Signal).

### C9. Optional secret grid dither against rounding to round originals *(2026-10-07; off by default, decided by the user the same day)*
- **Decision:** `encrypt_document(..., dither=A)` and `ldw encrypt --dither A` add a secret offset d ~ U(−A/2, A/2) pt (from the system CSPRNG) to every Signal value before encryption. The store keeps m + d as the original (and `dither` in `meta.json`), so tracing is unchanged; d itself is never stored. A is limited to [0, 10] pt. **The default is 0 (off)**: at A = 1 pt the shift is visible on close inspection (ragged line starts, uneven line spacing; rendered comparison 2026-10-07), so the user kept it off; integer-coordinate documents are a known limitation until a better defense exists (TODO.md).
- **Why:** When a document's coordinates are integers (common: `72 740 Td`, `0 -13 Td`), rounding a copy back to whole units restores the clean original exactly (|w| < 0.5 pt) and removes the watermark; Eq 9 assumes a grid unrelated to the originals. With A ≥ 1 pt (one grid cell), the rounding error becomes independent of the watermark (subtractive dither), and the attack degrades to X2's unrelated grid at δ = 1 pt. A = 0.75 pt suffices against operand rounding only (the operand-domain dither d_i − d_{i−1} is twice as wide).
- **Limitation lifted (2026-10-22):** A15 now accuses with a per-trace bound, which narrows with the attacker's noise, and the dither gets the leaker accused. On the test document (1,224 operands, A = 1 pt), rounding the operands to whole units accuses the leaker at 2.17 ± 0.15× the operand threshold over 150 runs (`test_broadcast` asserts it). The X5 rerun is in EVALUATION.md. The dither is still off by default, because of its visible cost (decided by the user on 2026-10-07, unchanged).
- **Limitation (2026-10-12, superseded by A15's revision):** with `AccusationThreshold` (A15), which does not narrow when the attacker adds noise, δ = 1 pt is beyond what tracing survives for ordinary document sizes (δ\* ≈ 0.55 pt at M ≈ 4,500, growing as M^(1/4); EVALUATION.md X2). Measured on a 4,960-value integer document (X5), the dither keeps the watermark (the leaker's score is ~10× the largest innocent one) but reaches only 0.5× the threshold against operand rounding and 0.35× against position rounding, so nobody is accused; the margin grows as √M. The dither was designed with the per-trace bound (TODO.md, "Rigorous accusation threshold"), under which the same attacks were caught from A = 1 pt (margins 1.9–2.9×). It is kept: it turns a complete erasure into a measurable trace, and becomes effective for long documents or with an adaptive threshold.
- **Cost:** every copy moves by d as well: 0.29 pt RMS and up to ~0.7 pt at A = 1 (σ_w alone: 0.05 / 0.24 pt). The shift applies to line and block positions, not to glyph spacing within a line.
- **Why no invisible variant:** the rounding attack is one instance of a general one: the attacker *predicts* the original layout (here, a grid) and snaps the copy onto the prediction. Any offset that keeps the layout's regularity (aligned line starts, constant leading), hence any invisible offset, can be estimated and undone just as invisibly. Measured (EVALUATION.md X6, M = 4,000): a rigid per-block offset of up to ±0.5 pt keeps a trace after naive rounding (0.35× the threshold) but none after an attacker snaps each block back onto the grid (0.003×); the per-value dither keeps a trace after both (0.27× and 0.18×, innocent users ≤ 0.06×) precisely because it breaks the alignment that makes it visible. With `AccusationThreshold` none of these reaches the threshold at this M (limitation above). For the watermark to survive, the originals must not be predictable to within the watermark's size.
- **Alternatives:** Always on with A = 1 pt (protects integer-coordinate documents, but every document pays the visible shift, including LaTeX output that does not need it). On only when the document's coordinates look gridded (automatic, but an attacker's grid need not be the one detected: 0.5 pt, 1/72 in). Dither only in the operand domain (independent noise per `Td` would accumulate down text blocks, C8). Larger σ_w instead (the watermark itself would have to exceed 0.5 pt, breaking Eq 12 for everyone). Leaving such documents unprotected (the attack is free and complete).

### C10. A public API to read and rewrite Signal values *(2026-10-19)*
- **Decision:** `signal.py` exposes `signal_values(pdf)`, a list of frozen `SignalValue`s in walk order (index, operator, operand position, unit k, chain link `prev`, the number as `written` (a `Decimal`), its float `value` in its own unit, and `point`, the page-point position with chains accumulated), and `rewrite_signal(pdf, fn)`, a copy in which each Signal operand becomes `fn(value)`: `None` keeps it, a float is a new operand value in its own unit written with the C7 step, a `Decimal` is written exactly. `fn` sees the original PDF's values. The C7 helpers are public as `decimals_for(k)` and `format_operand(x, decimals)`. `split`, `inject` and `rewrite_signal` write through the same internal step (`_write_back` + `_save`). Tests, X4/X5, `evaluation/exposure.py` and `corpus/manifest.py` use only this API; no code outside `signal.py` uses a `signal._*` name.
- **Why:** The private helpers (`_walk`, `_operands`, `_format`, `_write_back`, …) carry no stability promise, and every caller re-implemented the same walk-and-write loop against them. One write path means an attack experiment edits a copy exactly as the client writes it (including the exact-text fix of C7, 2026-10-17), so a difference in an experiment is the attack, not a different writer. Tests now check behaviour (what a value is, what gets written) instead of internal structures, so the traversal can change without rewriting them.
- **Alternatives:** A rewrite function only (the read-only callers, the precision tests, exposure and the corpus manifest, would still need the internals). A single `round_operands` helper (covers X4/X5 and the tests' leaker, but not other attacks or the read-only callers). `rewrite_signal(pdf, values)` taking a full list of new values (every caller would first have to read the values and build a list of the same length; a function also gives "keep this one" for free). Floats meaning page points instead of operand values (natural for snapping positions, but rounding operands is the common case and needs chains undone; possible later as a mode).

---

## D. Payload, keys and storage

### D1. Single binary payload file, header bound as associated data
- **Decision:** Magic `LDWP`, format version, engine config, document id, then length-prefixed `c_key`, `c_sig` and the AES-GCM nonce, then `C_syn`, then the broadcaster's signature (D8, since version 2). Everything before `C_syn` is AES-GCM associated data.
- **Why:** Compact (no base64 on ~2.4 MB blocks); tampering with any header field or lattice ciphertext makes AES-GCM fail.
- **Fixed-size sections (2026-10-23):** the parser also rejects a nonce other than 12 bytes and a signature other than 64 bytes, naming the section. Before, these failed later, in AES-GCM or the signature check, with a less precise error (coverage pass).
- **Alternatives:** ZIP archive with named members (inspectable, a bit more overhead). JSON + base64 (~33% larger).

### D2. AES-256-GCM for the Syntax
- **Decision:** `C_syn` = AES-256-GCM(K, Syntax) with a random 96-bit nonce, via `cryptography`.
- **Why:** Prescribed by §5.1 / §8.2; authenticated, so a wrong K or tampering is detected.
- **Alternatives:** ChaCha20-Poly1305 (equivalent; the paper names AES).

### D3. K encoded as 32 slots of byte values *(implementer's choice)*
- **Decision:** The 256-bit K is encrypted as 32 slots holding 0–255; the client rounds (`DecryptKey`) and rejects any value outside 0–255 as a wrong key.
- **Why:** Simplest integer encoding (Eq 4), far within the no-wrap bound and the rounding margin.
- **Alternatives:** Packing bits more densely (pointless: one ciphertext holds 16,384 slots anyway).

### D4. Engine configuration carried in the payload *(implementer's choice)*
- **Decision:** N, bitSize, base, σ and Δ are in the payload header; the client builds its engine from them.
- **Why:** The client must use exactly the broadcaster's ring and Δ; the user key blob alone does not carry Δ.
- **Alternatives:** A separate config file distributed with the user key (one more file to keep in sync).

### D5. Documents are recognized by a structural fingerprint, with candidate tracing; no marker in the PDF *(revised 2026-10-09)*
- **Decision:** Each encrypted document gets a random id, which lives only in the payload header (it names the store folder, is AES-GCM associated data and is printed by `ldw encrypt`); nothing is written into the PDF. `signal.fingerprint` hashes (SHA-256) the shape of the traversal: for each Signal slot in order, its stream index, operator, operand index, unit k (`%.9g`) and chain link; `FINGERPRINT_FORMAT = 1`. `encrypt_document` stores it in `meta.json` as `{"format", "shape"}`, next to `count` (kept as information only). `trace_document` uses `--doc-id` when given; otherwise the candidates are the stored documents with the leak's fingerprint (none: an error). One candidate is traced; with k > 1, the leak is traced against each at ε/k (so the union bound keeps P[any innocent accused] ≤ ε over all k traces; the thresholds grow by about √(ln(kn/ε)/ln(n/ε)), ~3% for k = 2) and the one that produces an accusation is returned (`NoAccusation`, listing the candidates, if none does; an error asking for `--doc-id` if more than one does). A stored document without a fingerprint of the current format is an error (re-encrypt it); nothing has been released, so there is no fallback.
- **Why:** The previous design wrote the id as `/LDWDocID` in the Info dictionary and fell back to "the unique stored document with the same Signal count". (1) The key showed in any viewer's document properties and advertised the protection, inviting the rounding attack (C9). (2) The embedded id was trusted unchecked: a leaker who swapped in another stored document's id made tracing run against the wrong records, and with equal counts every score was ~0 and nobody was accused, without an error. (3) The count fallback could not tell apart documents with the same count: the same PDF broadcast twice always collided, and documents built from one template can. The fingerprint covers exactly what extraction depends on, so it is about as robust as tracing itself: equal for the original, the Syntax PDF and every copy (values never enter it), unchanged by deleting metadata, re-saving (linearized, object streams) or inserting a no-op `q Q` (instruction positions never enter it). Measured on `PIC.pdf`: 57 ms, one walk; the tracer walks a leaked file once for fingerprint, values and chains (`signal.read`). Candidate tracing resolves the remaining ambiguity with the records themselves: the leak correlates only with the document it was decrypted from, and the per-trace bound (A15) holds for each candidate's trace.
- **Alternatives:** A hash of every instruction (operators and non-Signal operands): in a prototype it survived metadata removal and re-saving but changed when a no-op `q Q` was inserted while extraction and tracing still worked, so it is evadable by no-op edits. Hashing the Syntax bytes (breaks on any re-save). Keeping `/LDWDocID` (visible and forgeable). Requiring `--doc-id` always (the tracer often does not know which document leaked). Matching by Signal count (ambiguous, see above).

### D6. Broadcaster store directory *(revised 2026-10-19: modes, exclusive creation, writable stores refused, user ids)*
- **Decision:** `config.json`, `public.key`, `master.key`, `signing.key` (D8), `users/<id>.key` (each user's credential, D9), `documents/<doc_id>/{signal.rec, original.bin, manifest.json, meta.json}`. Every secret is stored unencrypted; the store is trusted (`docs/THREAT_MODEL.md`, "Trust assumptions"; TODO.md, "Store security"). On disk:
  - **Modes:** every file 0600 and every directory 0700 (root, `users/`, `documents/`, each `documents/<id>/`), set explicitly so the umask does not matter.
  - **Writes:** every file is created once and never overwritten: written to a temporary file (`O_EXCL | O_NOFOLLOW`), fsynced, then hard-linked to its name, which fails if anything, a symlink included, is already there.
  - **Opening:** a store whose root, `users/` or `documents/` is writable by group or others is refused with the fix (`chmod go-w`); one that is only readable by them (0755, as stores were created before) opens, and its modes are left alone.
  - **User ids:** a letter or digit, then letters, digits, `_`, `.`, `-` (the whole string, so no trailing newline, no `.`, `..` or leading `-`).
- **Why:** Everything tracing needs (A13) in one place, plain files. The on-disk rules fix the implementation bugs of the store security study (TODO.md, "Store security"; 2026-10-19), which were verified on a scratch store:
  - **Modes:** under the umask the directories were 0755 and the metadata 0644, so any local user listed the user ids and read document names and fingerprints, and under umask 002 or 000 others could replace keys and tracing data (framing, D8 forgeries) without compromising the operator. User ids and document names are sensitive enough to be private like the keys.
  - **Writes:** `add_user` checked `exists()` (false for a dangling symlink) and then opened with `O_TRUNC`, so a planted symlink received the credential outside the store, two concurrent `add-user` for one id kept only the second key (the first user's leaks became untraceable), and a crash could leave a truncated key. `link()` makes the creation exclusive and atomic at once, and the temporary file is never reachable under the real name before it is complete.
  - **Opening:** refusing writable directories is ssh's StrictModes rule: a writable `users/` or `documents/` lets someone else frame users. Refusing only *writable* ones keeps existing stores usable.
  - **User ids:** `"dave\n"` passed `^…$` (a `$` matches before a final newline) and printed as an extra line in `trace` reports (report injection).
- **Alternatives:** A database (overkill for a prototype). Blobs are not encrypted at rest; protecting the store is the operator's job (the design findings of "Store security" are open). For the writes: `O_CREAT | O_EXCL | O_NOFOLLOW` directly on the target (exclusive and symlink-safe, but a crash leaves a truncated key under the real name); a temporary file and `os.replace` (atomic, but replaces whatever is there, so not exclusive: two concurrent `add-user` would both succeed). For the modes: relying on the operator's umask (what failed); tightening an existing store's modes when it is opened (silently changes a directory the operator may share on purpose; refusing writable ones and leaving the rest is enough); also refusing group- or world-readable stores (would reject every store created before; readable only leaks names, writable lets others frame users). For user ids: escaping them on output instead (every printer would have to remember).

### D7. Python package plus `ldw` CLI
- **Decision:** `middleware/` is a Python package `ldw` with a CLI: `init`, `add-user`, `encrypt`, `decrypt`, `trace`.
- **Why:** A usable end-to-end product for experiments and demos.
- **Alternatives:** Library only, with example scripts.

### D8. The broadcaster signs every payload (Ed25519); clients verify before decrypting *(2026-10-07)*
- **Decision:** Payload version 2 ends with an Ed25519 signature by the broadcaster over every byte before it. The store keeps the private key in `signing.key` (0600). `decrypt_document` verifies the signature before any lattice decryption and rejects version 1 (unsigned) payloads. A store without `signing.key` (created before this change) is rejected with a message to create a new one.
- **Why:** Chosen-ciphertext key recovery. The AES-GCM tag is keyed with K, which every recipient learns, so any recipient can re-tag a payload around a crafted `c_sig` (and if `public.key` is distributed, anyone can build fresh payloads). If the victim decrypts one crafted payload (about 16 blocks, e.g. c0 = t·eₖ and t·X·eₖ) and that PDF reaches the attacker, the published coordinates reveal `s_i` exactly; the attacker can then read all of user i's future documents and frame user i. GCM authenticates the Syntax against outsiders; only an asymmetric signature authenticates the broadcaster against insiders. A test builds exactly that forgery: it passes the GCM check and fails the signature.
- **Alternatives:** A MAC with a per-user key (needs a second per-user secret, and the broadcaster must make one tag per user, breaking the single broadcast payload). Signing only `c_sig` (the header and `c_key` would stay malleable; signing everything costs the same). Accepting unsigned v1 payloads for compatibility (would keep the attack open; the prototype has no deployed payloads). A post-quantum signature (ML-DSA): the attack needs a forgery *now*, against a key the broadcaster could rotate (no rotation mechanism exists yet: TODO.md, "Store security"), so classical Ed25519 suffices; revisit if payloads must stay unforgeable long-term. `cryptography` already provides Ed25519, so there is no new dependency.

### D9. The user's key file is a credential: user key + broadcaster verification key *(2026-10-07)*
- **Decision:** `ldw add-user -o` writes (mode 0600, never over an existing file, D6), and `ldw decrypt --key` reads, a credential file: magic `LDWK`, version, the broadcaster's raw Ed25519 public key (32 bytes), and the engine `UserSecretKey` blob. The store keeps each user's credential in `users/<id>.key`; `Store.user_key(id)` and `Store.iter_users()` return the bare engine keys (for tracing, in batches), `Store.credential(id)` and `Store.credentials()` the files.
- **Why:** The client must get the verification key from somewhere other than the payload (an attacker would just replace it). Bundling it with the secret key means one file per user, as before, and a client cannot hold a key without the means to check payloads: the check cannot be skipped by forgetting a flag.
- **Alternatives:** A separate `broadcaster.pub` file and a `--broadcaster` flag (keeps the user key file as the raw engine blob, but one more file to distribute, and an optional flag invites skipping the check). Embedding the verification key in the payload (useless: the forger substitutes their own).

---

## E. Tracing model

### E1. Digital leak only (for now)
- **Decision:** The tracer receives the leaked PDF file and re-extracts the Signal with the same traversal (C6).
- **Why:** Matches §6's model directly; print-and-scan needs coordinate estimation from images, a separate research problem.
- **Alternatives (later, `TODO.md`):** Estimating positions from rendered or scanned pages.

### E3. Score a leak in two domains: absolute positions and PDF operands *(implementer's choice, 2026-10-07; kept by the user, under further review)*
- **Decision:** `trace_document` scores the residual twice: as absolute positions (what the Signal encodes, C8) and in the operand domain, D r with (D r)_i = r_i − r_prev(i) along each text-line chain, i.e. the PDF's own `Td` operands in points. Each domain gets ε/2; a user above either threshold is accused. The operand-domain score is computed by the engine on the residual Dᵀ D r (⟨Dᵀ D r, w_j⟩ = ⟨D r, D w_j⟩) and rescaled by ‖Dᵀ D r‖² / ‖D r‖² so that a leaker scores ≈ 1. Its threshold is the per-trace bound of the residual the engine scores, `TraceThreshold(DᵀDr, record, n, ε/2)`, times the same rescaling factor (A15: `TraceDeviation(v)` is the parameter of `TraceScores(v)` for any v). Documents without chains use one domain with all of ε. *Until 2026-10-22* the threshold was `AccusationThreshold(M_op, n, ε/2, c_max)` with M_op = ⌊tr(DᵀD)² / tr((DᵀD)²)⌋, the number of values that gave an innocent operand-domain score the spread √(c/M_op) under the first A15's i.i.d. model (≈ 2M/3 for long chains); the per-trace bound accounts for the chain structure exactly, so M_op and `_operand_count` were removed.
- **Why:** An attacker edits the file, so noise lands in the operand domain. Rounding `Td` operands adds independent noise per operand, which accumulates down every text block in the absolute domain (a random walk): in X4, rounding PIC.pdf's operands to one decimal leaves the leaker at 1.3× the absolute-domain threshold but 7.8× the operand-domain one, and at whole units the operand score is still 10× the largest innocent one (0.078 vs 0.008), though below its threshold (0.110). Conversely, edits to absolute positions (X2) are best seen in the absolute domain. Splitting ε costs little: the thresholds grow by √(ln(4n/ε)/ln(2n/ε)) ≈ 2%.
- **Alternatives:** Absolute domain only (misses operand rounding, the most natural file-level attack). Operand domain only (differencing doubles the watermark's variance per value but also the independent noise, and loses to absolute-position edits). Combining the two scores into one statistic (a weighted sum needs the attack's noise model, which the tracer does not know).

---

## F. Environment and distribution *(2026-10-02)*

### F1. A multi-stage container: OpenFHE, dev, build, runtime
- **Decision:** One `Dockerfile` with four stages. `openfhe` compiles OpenFHE 1.5.1 from source into `/opt/openfhe`. `dev` is the development environment: compilers, CMake, Ninja, Python, uv, vim, ripgrep, tree, with the venv at `/opt/venv` always active. `build` makes the two wheels. `runtime` is a slim image (Python, libgomp, the wheels) whose entry point is `ldw`. `docker/compose.yaml` and the root `./dev` script drive it: the repo is mounted at the same absolute path as on the host, the container runs as the host user's UID/GID, and the venv and caches persist in named volumes.
- **Why:** The hardest dependency (OpenFHE built with MATHBACKEND=4, 64-bit, OpenMP) existed only on one machine; the Dockerfile reproduces it exactly, for co-authors, reviewers, CI and anyone reproducing the paper's experiments. The same path inside and out keeps compiler messages, `compile_commands.json` and editor files valid on both sides; the same UID keeps files in the repo owned by the user. The runtime image hands the tool out with nothing else to install.
- **Alternatives:** Only a dev image (no way to distribute the tool). Only a runtime image (development stays tied to the host's hand-built OpenFHE). A VS Code/JetBrains devcontainer (not used by the current developer; possible later, TODO.md). Mounting at `/workspace` (paths would differ between host and container).

### F2. OpenFHE linked statically into the engine module
- **Decision:** The image builds OpenFHE's static libraries (position-independent) next to the shared ones, and the engine links them when `LDW_OPENFHE_STATIC` is on (set in the dev image). On a host with only shared OpenFHE, the default stays shared.
- **Why:** The `ldw-engine` wheel becomes self-contained: it needs only libgomp and the C/C++ runtimes, so the runtime image needs no OpenFHE at all, and the wheel works anywhere with the same Python and a compatible glibc.
- **Alternatives:** Shared linking (the wheel then works only where OpenFHE is installed). Vendoring the shared libraries with auditwheel (needed later for manylinux wheels, TODO.md).

### F3. Ubuntu 22.04, Python 3.10, GCC 11 as the base
- **Decision:** All stages use `ubuntu:22.04` with its Python 3.10 and GCC 11.4, uv pinned to 0.9.26.
- **Why:** Identical to the machine the project was developed and measured on, so the migration changes nothing else.
- **Alternatives:** Ubuntu 24.04 with Python 3.12 and GCC 13 (newer, but possible new warnings or behaviour to chase during the migration; a separate step later, TODO.md).

### F4. Personal editor setup outside the shared configuration
- **Decision:** The dev image contains vim; each developer's own configuration is mounted through `docker/compose.override.yaml` (git-ignored, added automatically by `./dev`), documented by the committed `docker/compose.override.example.yaml` (`~/.vimrc`, `~/.vim`, `~/.gitconfig`). A committed `.syntastic_cpp_config` gives syntastic the container's include paths.
- **Why:** The developer works in vim with their own configuration, while the committed setup stays portable and never depends on anyone's dotfiles.
- **Alternatives:** Editing on the host with clangd against the host's OpenFHE (not portable). Baking an editor configuration into the image (imposes one person's setup on everyone).

### F5. Repository layout: one CMake file, `docker/`, `docs/`, one `build/` *(2026-10-02)*
- **Decision:** `engine/CMakeLists.txt` is the only CMake file (library, test, examples in `engine/examples/`, Python module); the C++ build is `cmake -S engine -B build/<host|container>`. All container files live in `docker/` (the Dockerfile with its own `Dockerfile.dockerignore`, `compose.yaml`, the entrypoint, the override template), with `./dev` as the single entry point at the root. `DECISIONS.md`, `TODO.md` and the paper live in `docs/`. Every generated file goes under the git-ignored `build/` (C++ builds, host wheel builds, pytest and ruff caches).
- **Why:** A tidy root that shows only what a newcomer needs (README, LICENSE, CLAUDE.md, the uv workspace files, `dev`, and five directories). CMake is still required, because scikit-build-core drives CMake rather than replacing it, but nothing needed four files: the root and examples CMakeLists existed only to add the examples, which belong to the engine. One `build/` makes cleaning `rm -rf build`.
- **`evaluation/` (2026-10-07):** the experiment scripts (G1) and the security estimate (A22) are a sixth top-level directory: they are neither part of a package nor documentation.
- **`corpus/` (2026-10-12):** the test corpus (F7), a seventh: real PDFs with their sources, generator and manifest, shared by the tests and the evaluation.
- **`scripts/` (2026-10-17):** developer tools that are neither tests nor experiments, an eighth: the coverage run (F10) and the CI steps (`ci.sh`, F11). `.github/` holds the CI workflows (F11).
- **What stays at the root, and why:** `pyproject.toml` and `uv.lock` (uv finds the workspace there), `README.md`, `LICENSE`, `CLAUDE.md` (expected there by people and tools), `.syntastic_cpp_config` (syntastic searches the edited file's parent directories), and the git/pre-commit dotfiles.
- **Alternatives:** Keeping a root `CMakeLists.txt` for a `cmake -S .` build (one more file for no gain). Container files at the root (six files of clutter). A separate build directory per tool (three ignored directories in different places).

### F6. Module tests: one test file or executable per module, no monolith *(2026-10-07)*
- **Decision:** Tests mirror the code's modules. The C++ engine has one plain executable per area (`test_config`, `test_scheme`, `test_tracing`, `test_serialization`, `test_production`), each registered with CTest and sharing `engine/tests/test_util.hpp`; every executable builds its own small fixture. The middleware has one pytest file per `ldw` module (`test_signal`, `test_payload`, `test_credential`, `test_store`, `test_client`, `test_broadcast`, `test_trace`, `test_cli`), with shared fixtures and helpers in `conftest.py`; the bindings keep `test_bindings.py`.
- **Why:** The user dislikes monolithic tests: a single `test_engine` reported one pass/fail for 60 checks and shared state across sections, and `test_end_to_end.py` had become a catch-all for six modules. Per-module tests localize failures, run independently (`ctest -R tracing`, `pytest middleware/tests/test_trace.py`) and in parallel (`ctest -j`), and make it obvious where a new test belongs.
- **Alternatives:** A C++ test framework (Catch2 or GoogleTest): test cases, fixtures and filtering for free, but a new build dependency (FetchContent needs network at configure time, or vendoring), for checks that are mostly straight-line; possible later (TODO.md). Keeping the monolith with better section names (no isolation).

### F8. Fast and slow test tiers *(2026-10-12)*
- **Decision:** pytest has a `slow` marker, excluded by default through `addopts = ["-m", "not slow"]` in `pyproject.toml` (`uv run pytest -m slow` runs the slow tier, `-m ""` everything). CTest tests carry the label `fast` or `slow` (`ctest -L fast`, `ctest -L slow`); the five areas of F6 are fast, and `test_statistics` (production parameters, many records) is slow, with a 600 s timeout. A test is slow when it takes more than about a second: multi-block corpus documents, the seeded simulations that check the statistics helpers, and production-size statistics.
- **Why:** The default run should stay short enough to run after every edit (about 10 s for pytest, 4 s for CTest), while checks that need many samples, real document sizes or production parameters still exist and run before a merge. Labels and markers keep each test in its module (F6) instead of moving slow ones into a separate suite.
- **Alternatives:** Separate directories for slow tests (breaks one file per module). An environment variable that enlarges fixtures (the same test means different things). Running everything every time (the corpus and statistics made the default run 20 s and growing).

### F9. Every statistical assertion has a stated false-failure probability *(2026-10-12)*
- **Decision:** A test that checks a random quantity (watermark size, scores, maxima) derives its bound for a false-failure probability of at most 10⁻⁷ per assertion, i.e. z = 5.33 standard deviations, and says so in a comment. Shared helpers compute the pieces: the relative spread of a sample standard deviation from the kurtosis, √((κ − 1)/(4n)); the kurtosis of a watermark slot, 3(1 + 1/ℓ); the tail of a slot (Gaussian given e1, with a Gamma(ℓ, 1/ℓ) variance factor) the largest of n slots by a union bound; and how many of n independent events can occur, by the exact Binomial tail. Where no closed form is at hand, the bound comes from a recorded measurement (mean and std over 150 runs, dated in the comment). Seeded simulations are deterministic and need no bound.
- **Why:** OpenFHE's randomness cannot be seeded, and the ad-hoc margins had already produced three flaky checks: a maximum-shift bound (0.7 pt over about 10⁴ slots failed with probability 6·10⁻⁶ per run, 0.5 pt about once in 70), the key-path padding slots, and `CalibrateScale`'s ±10% (a 2.9σ bound at N = 2048, about once in 200). A stated probability makes a failure meaningful: below 10⁻⁶ per run, a failure is almost surely a bug.
- **Alternatives:** Seeding OpenFHE (not supported). Loosening margins by eye (the source of the flakes). Retrying failed tests (hides real failures).

### F7. A committed corpus of real PDFs, generated in its own image *(2026-10-12)*
- **Decision:** `corpus/` holds nine PDFs made by real producers from sources the project owns (`corpus/src/`): pdfLaTeX (two columns, tables, rotation, one Form XObject drawn many times), XeLaTeX (CJK), LuaLaTeX (an A0 page, beyond ±1024 pt), LibreOffice Writer (from a flat `.fodt`: tables, header, footer), Chromium print-to-PDF (CSS columns, rotation, CJK), ReportLab (whole-number coordinates, two ciphertext blocks), a Ghostscript re-distilled copy, slides re-rendered through cairo's PDF backend (poppler's `pdftocairo`: the font size in `Tm`, so `Td` operands have units k = 8–40 pt; added 2026-10-17), and an image-only scan. `corpus/generate.py` builds them in a dedicated image (`docker/corpus.Dockerfile`, Compose profile `corpus`); the PDFs (about 0.84 MB) and `corpus/manifest.json` are committed. The manifest records each file's producer and version, features, SHA-256, size, pages, and what the traversal finds (Signal count, blocks at N = 2¹⁵, the units k, the fraction of whole-number positions, coarse offsets, chained values, the fingerprint). `middleware/tests/test_corpus.py` checks every file against it and runs each through the pipeline; the evaluation's X2 and X4 use it instead of `PIC.pdf`.
- **Why:** The tests used only synthetic PDFs built by hand, and the evaluation used the paper itself, which is the specification, not a test document. Real producers write content streams in ways the synthetic fixtures don't (Chromium's scaled text spaces, Ghostscript's restructuring, LibreOffice's per-line positioning), so a traversal change that alters what real documents yield should fail a test. Committing the PDFs keeps the tests free of the generators, which are large; the manifest pins the expected results.
- **Why its own image, and Debian:** the producers add about 2.5 GB, which the dev image should not carry. Ubuntu 22.04 (the dev base, F3) ships Chromium only as a snap, which does not run in a container; Debian 12 has every producer as a package.
- **Reproducibility:** regenerating gives the same structure for every file (checked: identical manifest entries apart from SHA-256), and identical bytes for pdfLaTeX, XeLaTeX and ReportLab (`SOURCE_DATE_EPOCH`, ReportLab's invariant mode). LuaLaTeX, LibreOffice, Chromium and Ghostscript embed creation times or ids, so their bytes change; the manifest records the committed files.
- **Alternatives:** Downloading public PDFs (licenses, and their sources are not ours to regenerate). Generating at test time (every test environment would need the producers). Adding the producers to the dev image (2.5 GB for everyone). Synthetic fixtures only (they test what we thought of, not what producers do).

### F10. Coverage measured by one script, the engine through both test suites *(2026-10-17)*
- **Decision:** `scripts/coverage.py` builds the engine with gcov instrumentation (CMake option `LDW_COVERAGE`, Debug) in `build/coverage`, runs CTest and pytest, and writes line and branch reports: gcovr for `engine/src`, `engine/include` and `engine/python/module.cpp`, coverage.py (pytest-cov) for `middleware/ldw`. The Python tests run against the instrumented module, so the engine's numbers count what both suites execute: a small launcher removes scikit-build-core's editable import hook (which always loads the venv's module) and puts a copy of `ldw_engine` with the instrumented `_native` first on `sys.path`. `--all` adds the slow tiers. It is a tool to find untested code, not a gate: no minimum is enforced.
- **Why:** The middleware reaches most of the engine through the bindings, so C++-only coverage would undercount it (and `module.cpp` is reachable only from Python). One script keeps the build options, filters and report locations in one place. Reading the report, not the percentage, is what found the gaps (e.g. a format version never rejected, a coefficient ≥ q never tested, pikepdf's rounding of tiny operands).
- **Unreachable code, kept:** since A23, `CheckStructure` rejects any change to a structural byte before parsing, so `LoadTagged`'s cereal, `bad_alloc` and `length_error` handlers and `AdoptPoly`/`AdoptMatrix`'s ring, format, tower, modulus and shape checks cannot be reached through the public loaders. They stay as defence in depth (a template bug would otherwise go unnoticed), and the report shows them as uncovered.
- **Where:** `scripts/` is a new top-level directory (F5) for developer tools that are neither tests nor experiments.
- **Alternatives:** A CMake `coverage` target (cannot run pytest against the instrumented module without the same launcher). Rebuilding the editable wheel with coverage flags (it would replace the venv's module for every later run). llvm-cov (the project builds with GCC). Codecov or a CI gate (no CI yet; TODO.md "CI").

---

### F11. CI on GitHub Actions, in the dev container, with a nightly run only after new commits *(2026-10-19)*
- **Decision:** Three workflows in `.github/workflows/`, each running the same steps as `scripts/ci.sh` (so `./dev sh scripts/ci.sh fast|nightly` reproduces CI locally):
  - `lint.yml`, every push and pull request: `pre-commit run --all-files` (`pre-commit/action`).
  - `ci.yml`, every push and pull request that touches more than `docs/**` and `*.md`: in the dev container, pytest's fast tier, the CMake build (tests and `end_to_end`), `ctest -L fast`. A newer push to the same branch cancels a running one.
  - `nightly.yml`, at 03:00 UTC and on demand ("Run workflow"): pytest's slow tier, `ctest -L slow`, `evaluation/run.py --quick` and `scripts/coverage.py`, whose reports (and the quick evaluation's JSON) are kept 7 days as a run artifact. A scheduled run first asks the Actions API for the last completed nightly run on `main` and stops if `main` has not moved since (manual runs always run).
  - The dev image (F1) is built by `.github/actions/dev-image` for the runner's user id, with Buildx layers in the GitHub Actions cache (`type=gha`, `mode=max`): OpenFHE is compiled (about 30–40 min on the 2-core runners) only when the Dockerfile changes, and a normal run restores the image in a minute or two.
- **Why:** The tests ran only when someone remembered, on the host or in the container, and the coming threshold and written-precision changes are exactly where regressions are silent (wrong accusations, a leaked key). The container is the reference environment (F1), so CI uses it. The slow tiers take minutes and change rarely, so they run nightly, and only when there is something new to test (the user's request: no use rerunning an unchanged `main`). The repository is private on GitHub's Free plan: about 2,000 Actions minutes a month; at ~10 min per push and ~15 min per nightly run, 1–3 pushes a day stay around 900–1,400 minutes.
- **Not in CI (manual, recommended when relevant):** the full evaluation (X1–X7; X7 alone about 45 min), `evaluation/scale.py` (5,000 users, ~10 GB), the lattice estimator (SageMath image), corpus regeneration (2.5 GB image), the runtime image and wheels (TODO.md, "Distribution and environment").
- **Alternatives:** Publishing the dev image to GitHub's container registry (over 1 GB; a private repository's free package storage is about 500 MB). Running on the bare runner with OpenFHE installed from an `actions/cache` tarball (faster, but not the reference environment). A nightly run every night (wastes minutes on an unchanged `main`). Requiring CI before merging (branch protection is not available for private repositories on the Free plan; the workflow reports and emails instead).

## G. Evaluation

### G1. Evaluation experiments at production parameters, scripted and re-runnable *(2026-10-07)*
- **Decision:** A top-level `evaluation/` directory holds the experiments (X1 separation vs M, X2 quantization and noise vs Eq 9, X3 averaging coalitions vs Eq 10, X4 attacks on the real PDF). They run at production parameters through the public Python APIs (`ldw_engine`, `ldw`), write JSON to `build/evaluation/`, and `figures.py` draws the figures committed in `docs/evaluation/`; `docs/EVALUATION.md` reports and discusses them. matplotlib is a dev dependency. Attack randomness is seeded; lattice randomness (OpenFHE) is not.
- **Attack models:** X2 applies attacks to the Signal values (absolute positions in page points), which is what the tracer compares, with three variants: rounding to a grid with a random offset per value (Eq 9's model, where quantization noise is independent of the watermark), rounding to multiples of δ (a grid that contains round originals), and Gaussian noise with the same variance δ²/12. X4 applies attacks to the PDF file itself (fewer decimals in every operand, averaging PDFs), to check that the value-level model carries over.
- **Threshold:** every trace accuses with `AccusationThreshold` (A15): c_max = 1 for a single leaker (X1, X2), the true coalition size in X3 (which also records what the c_max = 1 threshold would have done to innocent users), and the number of copies combined in X4. Every trace records its false accusations. The threshold assumes an innocent spread of √(c/M) while √((1 + 1/ℓ) c/M) is measured, so the predictions use the measured spread and the report compares false accusations with ε.
- **Why:** The §6 bounds have unspecified constants (C_B) and heuristic steps (Eq 9 equates a standard deviation with the signal). Measured curves with closed-form predictions next to them show what holds, what the constants are, and where the paper's statements need correcting. Scripts rather than a notebook keep the runs reproducible from the command line and reviewable in git.
- **Alternatives:** A Jupyter notebook (interactive, but outputs in git and hidden state). Experiments in C++ (faster, but the Python API is the interface meant for this, B4). Smaller rings for speed (the numbers would not be the paper's).

### G2. Experiments are numbered X1, X2, …, not E1, E2, … *(2026-10-12)*
- **Decision:** The experiments are X1–X4 (X for experiment; later ones continue the numbering) everywhere: EVALUATION.md headings, cross-references, `run.py --only`, the result files (`build/evaluation/X3.json`) and the figures (`docs/evaluation/x3-collusion.png`). The letters A–G stay reserved for the sections of this file.
- **Why:** As E1–E4 they collided with this file's section E (tracing model): "E1" named both the digital-leak decision and the separation experiment, both about tracing and cited side by side in TODO.md. X is not used as a section letter, so an ID says by its letter alone which file it refers to.
- **Alternatives:** Renaming the decisions instead (breaks the A–G order of the sections). Merging section E into A next to A14/A15 (tracing decisions would sit under "Cryptographic engine"). Spelled-out "Exp 1–4" (longer in tables and code).

### G3. Calibrating the threshold with many innocent scores, outside the default run *(2026-10-12; revised 2026-10-22 for the per-trace threshold)*
- **Revision (2026-10-22, A15):** X7 and `test_calibration.py` now check the per-trace threshold. Each innocent score is normalized by its trace's `TraceDeviation` (z, std 1 if the sampler meets its specification), false accusations are counted against τ = D·√(2 ln(n/ε)), and the tail of |z| is compared with N(0, 1) and with the bound 2·exp(−t²/2). The a-priori normalization √((1 + 1/ℓ) c/M) is kept as `z_apriori` for the estimate. Coalitions no longer need c_max. The rest of this entry describes the design, unchanged.
- **Decision:** X7 measures how often `AccusationThreshold` accuses innocent users over about 10⁵ innocent scores at production parameters: 1,000 users, 40 fresh records at M = 256 and at M = 4,096 (single leaker), and 40 at M = 4,096 for 4-user averaging coalitions with c_max = 4. Users are reused across records (key generation dominates: 13 minutes for 1,000 keys) and live in an on-disk store kept between runs (`build/evaluation/X7-store`). All residuals are prepared first, then the users are streamed once in batches (`Store.iter_users`), so each key is loaded once. Every innocent score is kept, normalized by the threshold's assumed spread √(c/M), for a tail comparison. X7 runs only with `run.py --only X7` (about 50 minutes). A smaller version runs in the slow pytest tier (`engine/python/tests/test_calibration.py`, N = 2048, 200 users, about 10⁴ scores), and a manual script (`evaluation/scale.py`) measures time and memory with 5,000 users (about 10 GB of keys, deleted afterwards).
- **Why:** At ε = 10⁻⁶ false accusations are unobservable, so the threshold's calibration can only be checked through the tail of the innocent distribution and at large ε (10⁻², 10⁻³), where the documented 1 + 1/ℓ excess spread should show. Ten thousand users (TODO's first plan) would need about 20 GB of keys; reusing 1,000 users across many records gives the same number of scores, and the scale script covers the memory question separately at a size the machine can hold.
- **Alternatives:** Part of the default run (would triple it). Fresh users per record (keygen-bound, 0.8 s per user). Simulated scores (would test the model, not the engine).

### G4. X8 measures coalitions near both bounds, with a scoring shortcut *(2026-10-22)*
- **Decision:** X8 (`experiments.coalition_bounds`) samples averaging coalitions densely around c\*/4 and c\* (A14) at M = 1,024 and 4,096, with one pool of 200 users scored in every trace and 100 records per M. It is not in the default full run (`--only X8`, about 15 min), but it is in the default `--quick` run, which the nightly CI executes (user's choice). At c\*/4 it reports an upper bound on the per-member miss rate (0 misses in K scores: below 3/K at 95%). As an extra, it checks the lower tail of the members' normalized scores against the Gaussian member model (user's choices). X3 stays as it is and points to X8. M = 16,384 is not measured: about one more hour, for no added value.
- **Scoring shortcut (user's choice):** each user's expected watermark is computed once per record, and every coalition is scored from it with TraceScores' formula, ⟨w, w_exp⟩/⟨w, w⟩. The threshold still comes from the engine's `trace_deviation`. On the first record of each M the shortcut is checked against `common.trace` and must agree; the reasoning is in the experiment's docstring.
- **Why:** The model predicts a miss rate of about 10⁻¹⁰ at c\*/4, which no affordable run can observe. Testing the model where misses are frequent, plus its tail, is the strongest available evidence. Calling `trace_scores` once per coalition would recompute the same 200 watermarks 16 times per record: about 3 h per run instead of 13 min, which would also rule out a useful nightly quick run.
- **Alternatives:** 100× more records (about 22 h; the bound would improve only to 0.0013%). Scoring every coalition through the engine (exact by construction, but 3 h). Folding X3 into X8.

---

## Open decisions (to be taken)
- How to protect integer-coordinate documents without a visible dither (C9; EVALUATION.md X5–X6; TODO.md); with the per-trace threshold (A15) the dither gets the leaker accused, so only its visibility keeps it off by default.
- Untrusted-input limits for payloads (see `TODO.md`, "Hostile inputs"); blob sizes are covered by A23.
- Thread policy and parallelism (A19, A21).
- Whether to watermark `TJ` kerning or annotations later (C1, C5).
- Written precision: about 6 decimals at k = 1 today (C7) vs at most 3 decimals with a 0.01 pt step cap and error feedback (measured; TODO.md, "Written precision: fewer decimals").
