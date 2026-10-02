# TODO

## High-level tasks

### Tracing and evaluation experiments
End-to-end tracing from a leaked PDF works (`ldw trace`). What remains is measuring it against the §6 bounds on real documents: the gap between innocent and guilty users as M grows, quantization attacks (Eq 9) and averaging collusion (Eq 10).

### Rounding to the original grid (open issue, paper and validation)
Real PDFs often store round coordinates (`72 740 Td`, `0 -13 Td`). The watermark is small (|w| < 0.3 pt), so rounding every coordinate to the nearest point recovers the clean originals exactly and erases the watermark. That is a 1 pt quantization, far below the δ ≈ 54 pt of Eq 9, which assumes the attacker's grid is unrelated to the original values. Possible mitigation: the broadcaster adds a secret, per-value sub-point dither before encryption, so the originals are no longer on any simple grid. Evaluate it, and state the assumption in §6.2.

### Print-and-scan leaks
Tracing currently assumes a digital leak: the leaked PDF file, re-parsed with the same traversal (DECISIONS.md E1). Recovering coordinates from a printed or rendered copy needs position estimation from images.

### Paper corrections
Update PIC.pdf to match what the implementation showed:
- Eq 13 misses the √(N/2) factor from the slot domain, and should use the actual width ℓ + 2 = 8.
- Eq 7 and Eq 11 miss the minus sign from Eq 3.
- §8.1 says the modulus is 50 bits; it should say 58.
- §7.3 should state that the public key and `c0` hold ℓ + 2 = 8 polynomials; §8's "ℓ + 1 polynomials" per ciphertext is ℓ + 3 = 9; the "88% reduction" figure becomes about 85%.
- §8.2 names PyMuPDF for content-stream parsing; the implementation uses pikepdf (DECISIONS.md C4).
- §8.2 should describe the units normalization (C2), the coarse offsets (C3) and the absolute encoding of text lines (C8).
- Optionally adopt the concrete accusation threshold (DECISIONS.md A15) in place of Eq 25's unspecified C_B.

## Precise tasks

### Security-level estimate
Run the lattice estimator (Albrecht et al.) on the three hardness assumptions the scheme relies on, and record the results in CLAUDE.md and the paper:
- the public key: Module-LWE in `s`, rank 8 over N = 2^15, q ≈ 2^58, σ = 3.19
- encryption: Ring-LWE in the ephemeral `u`
- the MP12 trapdoor: Ring-LWE in `r` and `e`

Also state explicitly that colluders can average their keys ((1/c)·Σ s_i = s + g̅, with g̅ ~ σ_g/√c), and that this is exactly the averaging attack the §6.3 bound covers.

### Middleware coverage gaps
- A Form XObject drawn at several scales gets k from its first use only, so its physical σ_w is exact only there (DECISIONS.md C5).
- `TJ` kerning, annotation appearance streams and path coordinates are not watermarked (C1, C5).
- Text drawn with `T*`, `'` and `"` after a `TD` moves by the exact leading, so those lines carry only the noise of the operands before them.
- Test on real-world PDFs from several generators (LaTeX, Word, browsers, scanners with OCR layers).

### Hostile inputs (residual)
- `LoadTagged` turns impossible declared sizes (`std::bad_alloc`, `std::length_error`) into `std::invalid_argument`. A blob that declares a size that is huge but still allocatable can still cause a memory spike before it fails. The fix would be to check declared sizes against the blob's byte length before allocating.
- The payload parser checks lengths against the file size, but a malicious PDF inside a valid payload is parsed by pikepdf as-is. This only matters if payloads or leaked PDFs come from untrusted sources.

### Thread safety (later, together with efficiency work)
The engine is declared single-threaded (see the note above `CryptoEngine` in `engine.hpp`). What was found, so any future parallelism starts from it:
- **Symptom:** two engines with different rings (N = 1024 and N = 2048), each doing Setup, UserKeyGen, Encrypt and DecryptKey in its own `std::thread`, hung intermittently: 3 of 6 runs. There was no crash, just a spin at 100% CPU. Engines with the same N concurrently passed 3 of 3 trials, which is too few to call safe.
- **What was tried:** a `std::shared_mutex` around OpenFHE's special-FFT cache (a unique lock for `DiscreteFourierTransform::Initialize` in the constructor, shared locks around `FFTSpecial`/`FFTSpecialInv`). It did not fix the hang and was removed.
- **Suspected cause:** OpenFHE's other process-wide caches, which are filled lazily without locks, especially the NTT precomputation tables built on the first `SetFormat` for a ring, and possibly the trapdoor sampler's precomputation and the PRNG. The stacks could not be captured because ptrace is blocked in this environment, so this is unconfirmed.
- **Red herring:** the first attempt used N = 4096 with the test's fixed Δ = 2^40. That fails even sequentially, because σ_w ≈ 0.23 is too large for `DecryptKey`'s rounding. It is not a threading issue; use `CalibrateScale` for other N.
- **Options for later:** one global lock around every engine call (safe, no parallel gain); or pre-building every lazy OpenFHE table under an exclusive lock and taking shared locks elsewhere (fragile, since it depends on knowing all hidden caches); or one process per engine.

### Benchmark and tune OpenMP threading (later, efficiency)
OpenFHE parallelizes with OpenMP internally, and at N = 2^15 that slows the small operations. At the default of 12 threads, Encrypt takes about 90 ms and Decrypt about 13 ms; with `OMP_NUM_THREADS=1`, about 55 ms and 7 ms. KeyGen gains slightly from threads. Benchmark on a quiet machine (WSL2 timings are noisy), then choose a thread policy, especially for the client, where decryption runs.

### Bindings overhead (later, efficiency)
Every binding call deserializes its `bytes` arguments (about 2.4 MB per ciphertext block or key), and tracing deserializes the master key and every user key on each call. If that shows up in profiles, expose opaque key and ciphertext handles (DECISIONS.md B2).

### Engine Python API design pass
The bindings are now the engine's public Python interface (`ldw_engine`, DECISIONS.md B4), but their shape (bytes in and out, B2) was chosen for the middleware's convenience. Before other code depends on it (e.g. the evaluation experiments), review it: opaque key and ciphertext objects, type stubs (`.pyi`), docstrings for every argument.

### Distribution and environment (later)
- **Portable wheels:** build manylinux wheels (cibuildwheel, or auditwheel on the `build` stage) so `ldw-engine` installs with pip on any Linux, not only Ubuntu 22.04-compatible systems.
- **CI:** build the Docker image and run CTest and pytest inside it on every push.
- **Base image upgrade:** move from Ubuntu 22.04 / Python 3.10 / GCC 11 to 24.04 / 3.12 / GCC 13 as a separate step, re-checking warnings, timings and the calibrated Δ (DECISIONS.md F3).
- **Editor containers for collaborators:** a `.devcontainer/devcontainer.json` (VS Code, JetBrains) built from the `dev` stage, if someone needs it (F1).
