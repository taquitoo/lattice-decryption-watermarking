# Design decisions

Every design decision in the project, why it was taken, and the alternatives that were considered. Section and equation numbers refer to the paper (`PIC.pdf`). When a decision changes, edit its entry (and note the change) rather than adding a contradicting one.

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
- **Decision:** `TraceScores` returns S_j = ⟨w_leak, w_exp,j⟩ / ⟨w_leak, w_leak⟩: ≈ 1 for a single leaker and for each member of an averaging coalition, ≈ N(0, c/M) for innocents.
- **Why:** Independent of σ_w and Δ, so one threshold works for any parameters.
- **Alternatives:** The paper's S_j / M (≈ σ_w² for the traitor, Eq 8): depends on σ_w.

### A15. Concrete accusation threshold instead of Eq 25
- **Decision:** `AccusationThreshold(M, n, ε, cMax)` = √(2 ln(2n/ε)) · √(cMax/M) (Gaussian tail + union bound).
- **Why:** Eq 25's constant C_B is unspecified; this gives the same scaling as Eq 10 with explicit constants.
- **Alternatives:** Using Eq 25 with a guessed C_B.

### A16. The baseline error e_sys is not subtracted
- **Decision:** Tracing correlates the raw residual; e_sys is ignored.
- **Why:** It is independent of every g_j and only adds a centered background term (§6.1).
- **Alternatives:** Estimating and subtracting e_sys (needs u, e0, e2, s; no measurable gain).

### A17. Tagged, versioned binary serialization with hardened loading
- **Decision:** `ldw::Serialize` = type tag + `kFormatVersion` + cereal binary archive. `Deserialize*` checks tag, version, matrix shapes, and every polynomial's ring params, format, tower count, length, modulus and coefficient range, then rebuilds it on the engine's ring; any failure is `std::invalid_argument`.
- **Why:** Blobs cross process and language boundaries (bindings, files); a blob from another ring or a corrupted one must fail loudly rather than crash or decrypt garbage.
- **Alternatives:** OpenFHE's own `Serial::` JSON (large, no type tags, no ring checks). Raw coefficient dumps (no versioning).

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

---

## B. Python bindings

### B1. pybind11 module built by the project's CMake
- **Decision:** `bindings/` builds a pybind11 module `ldw._native`, written into `middleware/ldw/`. pybind11 is found from the project virtualenv (`.venv`, pybind11 3.x) rather than fetched.
- **Why:** pybind11 is already installed in `.venv`; one `cmake --build` builds engine, tests and module together.
- **Alternatives:** FetchContent of pybind11 (the first setup, `d295e92`: needs network at configure time). scikit-build-core packaging (cleaner wheels, but much more setup for a prototype). nanobind (less familiar, no gain here).

### B2. Bytes in, bytes out *(implementer's choice, from TODO.md)*
- **Decision:** Every key, ciphertext and record crosses into Python as `bytes` produced by `ldw::Serialize`; each binding method deserializes its inputs.
- **Why:** One representation for memory, disk and network; the hardened loader (A17) validates everything coming from Python; no OpenFHE types leak into Python.
- **Alternatives:** Opaque Python classes wrapping the C++ structs (avoids re-deserializing, ~2.4 MB per block, but more binding code and lifetime issues). Deferred until profiling says it matters (A21).

### B3. GIL kept held
- **Decision:** Binding calls do not release the GIL.
- **Why:** The engine is not thread-safe (A19); holding the GIL serializes all calls for free.
- **Alternatives:** Releasing the GIL for long calls (needs A19 solved first).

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

### C5. Coverage: page content streams and Form XObjects
- **Decision:** Watermark every page's content (multiple `/Contents` streams concatenated into one) and every Form XObject drawn via `Do`, recursively, tracking the inherited CTM and `/Matrix`. A Form XObject used several times is processed once, with k taken from its first use. Annotation appearance streams are left untouched.
- **Why:** Some generators put whole pages of text in Form XObjects; skipping them loses coordinates. Annotations are not document body and are often regenerated by viewers.
- **Alternatives:** Page streams only (simplest, misses XObject text). Everything including annotations (more code, little gain).
- **Known limitation:** For a shared XObject drawn at different scales, the physical σ_w is exact only for its first use.

### C6. Signal extraction by deterministic traversal; Syntax keeps zero placeholders *(implementer's choice)*
- **Decision:** The Signal is the ordered list of values found by a fixed traversal (pages in order, instructions in order, Form XObjects at their first `Do`). In the Syntax PDF each Signal operand is replaced by 0. The client and the tracer run the same traversal to know where each value goes or comes from.
- **Why:** No index tables needed: the structure itself is the index. The Syntax reveals nothing about the replaced values.
- **Alternatives:** Storing explicit (object, offset) positions in the manifest (fragile across rewrites). Keeping original values in the Syntax (would hand users clean coordinates and defeat the watermark).

### C7. Written precision: 6 decimals of the operand unit *(implementer's choice)*
- **Decision:** The client writes each watermarked value with 6 decimals.
- **Why:** Rounding error ≤ 5e-7 operand units, far below σ_w for any realistic k; keeps files compact.
- **Alternatives:** Full double precision (longer streams, no benefit).

### C8. Text lines encoded as absolute positions
- **Decision:** `Td` / `TD` operands are relative to the previous line. Each one is encoded as the line's position relative to its chain's anchor: the running sum of k·v since the last `BT`, `Tm`, `cm`, `q` or `Q`. The client decrypts these positions and writes back their differences; the tracer re-accumulates the leaked operands.
- **Why:** With per-operand encoding, each `Td` gets independent noise and line i lands at its position plus n₁ + … + n_i: a random walk of σ_w·√i (≈ 0.35–0.6 pt after 50 lines, measured 0.38 pt σ in the first test run). Absolute encoding gives every line an error of σ_w (σ_w·√2 with a noisy `Tm` anchor) and every gap σ_w·√2, with no accumulation. Security is unchanged: the user sees value + own noise either way, and converting between absolute and relative is public arithmetic; tracing uses the same M independent values, so the §6 bounds still apply.
- **Alternatives:** Per-operand (relative) encoding, accepting the drift (gaps perturbed by only σ_w, but absolute positions off by up to ~1–1.5 pt (3σ) at the bottom of long blocks). Leaving `Td` in the Syntax (no drift, but most text-heavy documents would lose most of their Signal).

---

## D. Payload, keys and storage

### D1. Single binary payload file, header bound as associated data
- **Decision:** Magic `LDWP`, format version, engine config, document id, then length-prefixed `c_key`, `c_sig` and the AES-GCM nonce, then `C_syn`. Everything before `C_syn` is AES-GCM associated data.
- **Why:** Compact (no base64 on ~2.4 MB blocks); tampering with any header field or lattice ciphertext makes AES-GCM fail.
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

### D5. Document id in the PDF Info dictionary; tracing falls back to signal length *(implementer's choice)*
- **Decision:** Each encrypted document gets a random id, written in the payload and in the Syntax PDF's Info dictionary. `ldw trace` uses it when present, else `--doc-id`, else the stored documents whose Signal length matches the leaked file.
- **Why:** Convenient lookup; a pirate can strip metadata, so tracing must not depend on it.
- **Alternatives:** Requiring `--doc-id` always (inconvenient). Hashing the Syntax (fragile if the leaker re-saves the PDF).

### D6. Broadcaster store directory
- **Decision:** `config.json`, `public.key`, `master.key` (mode 0600), `users/<id>.key`, `documents/<doc_id>/{signal.rec, original.bin, meta.json}`.
- **Why:** Everything tracing needs (A13) in one place, plain files.
- **Alternatives:** A database (overkill for a prototype). Blobs are not encrypted at rest; protecting the store is the operator's job.

### D7. Python package plus `ldw` CLI
- **Decision:** `middleware/` is a Python package `ldw` with a CLI: `init`, `add-user`, `encrypt`, `decrypt`, `trace`.
- **Why:** A usable end-to-end product for experiments and demos.
- **Alternatives:** Library only, with example scripts.

---

## E. Tracing model

### E1. Digital leak only (for now)
- **Decision:** The tracer receives the leaked PDF file and re-extracts the Signal with the same traversal (C6).
- **Why:** Matches §6's model directly; print-and-scan needs coordinate estimation from images, a separate research problem.
- **Alternatives (later, `TODO.md`):** Estimating positions from rendered or scanned pages.

---

## F. Open decisions (to be taken)
- How to resist rounding to the original grid: when original coordinates are integers (common), rounding every coordinate to 1 pt removes the whole watermark, far below the δ of Eq 9. A secret sub-point dither added by the broadcaster is one candidate (see `TODO.md`).
- Untrusted-input limits for payloads and blobs (see `TODO.md`, "Hostile blob allocations").
- Thread policy and parallelism (A19, A21).
- Whether to watermark `TJ` kerning or annotations later (C1, C5).
