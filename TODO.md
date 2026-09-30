# TODO

## High-level tasks

### Python bindings
Bring back the pybind11 module (`bindings/`, previous setup in commit `d295e92`) and expose the engine to Python: `Setup`, `UserKeyGen`, `Encrypt`/`EncryptSignal`, `DecryptKey`/`DecryptSignal`, `ExpectedWatermark`, `TraceScores`/`AccusationThreshold`, `CalibrateScale`, and `Serialize`/`Deserialize*`, with keys and ciphertexts passed as `bytes`.

### PDF Signal/Syntax split
Python middleware that uses PyMuPDF/pikepdf to separate a PDF into its Syntax (fonts, streams, strings: must be recovered exactly) and its Signal (transformation matrices and text-positioning coordinates). The coordinates are centered, for example on the page, so they fit within ±`MaxAbsValue()` ≈ ±1267 pt (§5, §8.2).

### Broadcast and client decryption
Build the payload `C_syn` (AES-256-GCM under K), `c_key` (K encrypted with ApproxPKE) and `c_sig` (the Signal, encrypted with `EncryptSignal`). On the client side, recover K exactly, decrypt the Syntax, decrypt the Signal with the watermark kept, and rebuild a readable PDF (§5, §8.3–8.4).

### Tracing and evaluation experiments
Run end-to-end tracing from a leaked PDF (Eqs 6–8), then measure against the §6 bounds: the gap between innocent and guilty users as M grows, quantization attacks (Eq 9) and averaging collusion (Eq 10).

### Paper corrections
Update PIC.pdf to match what the implementation showed:
- Eq 13 misses the √(N/2) factor from the slot domain.
- Eq 7 misses the minus sign from Eq 3.
- §8.1 says the modulus is 50 bits; it should say 58.
- §7.3 should state that the public key and `c0` hold ℓ + 2 = 8 polynomials.

## Precise tasks

### Security-level estimate
Run the lattice estimator (Albrecht et al.) on the three hardness assumptions the scheme relies on, and record the results in CLAUDE.md and the paper:
- the public key: Module-LWE in `s`, rank 8 over N = 2^15, q ≈ 2^58, σ = 3.19
- encryption: Ring-LWE in the ephemeral `u`
- the MP12 trapdoor: Ring-LWE in `r` and `e`

Also state explicitly that colluders can average their keys ((1/c)·Σ s_i = s + g̅, with g̅ ~ σ_g/√c), and that this is exactly the averaging attack the §6.3 bound covers.

### Hostile blob allocations (residual)
`LoadTagged` now turns impossible declared sizes (`std::bad_alloc`, `std::length_error`) into `std::invalid_argument`. A blob that declares a size that is huge but still allocatable can still cause a memory spike before it fails. This only matters if blobs come from untrusted sources; the fix would be to check declared sizes against the blob's byte length before allocating.

### Thread safety (later, together with efficiency work)
The engine is declared single-threaded (see the note above `CryptoEngine` in `engine.hpp`). What was found, so any future parallelism starts from it:
- **Symptom:** two engines with different rings (N = 1024 and N = 2048), each doing Setup, UserKeyGen, Encrypt and DecryptKey in its own `std::thread`, hung intermittently: 3 of 6 runs. There was no crash, just a spin at 100% CPU. Engines with the same N concurrently passed 3 of 3 trials, which is too few to call safe.
- **What was tried:** a `std::shared_mutex` around OpenFHE's special-FFT cache (a unique lock for `DiscreteFourierTransform::Initialize` in the constructor, shared locks around `FFTSpecial`/`FFTSpecialInv`). It did not fix the hang and was removed.
- **Suspected cause:** OpenFHE's other process-wide caches, which are filled lazily without locks, especially the NTT precomputation tables built on the first `SetFormat` for a ring, and possibly the trapdoor sampler's precomputation and the PRNG. The stacks could not be captured because ptrace is blocked in this environment, so this is unconfirmed.
- **Red herring:** the first attempt used N = 4096 with the test's fixed Δ = 2^40. That fails even sequentially, because σ_w ≈ 0.23 is too large for `DecryptKey`'s rounding. It is not a threading issue; use `CalibrateScale` for other N.
- **Options for later:** one global lock around every engine call (safe, no parallel gain); or pre-building every lazy OpenFHE table under an exclusive lock and taking shared locks elsewhere (fragile, since it depends on knowing all hidden caches); or one process per engine.

### Benchmark and tune OpenMP threading (later, efficiency)
OpenFHE parallelizes with OpenMP internally, and at N = 2^15 that slows the small operations. At the default of 12 threads, Encrypt takes about 90 ms and Decrypt about 13 ms; with `OMP_NUM_THREADS=1`, about 55 ms and 7 ms. KeyGen gains slightly from threads. Benchmark on a quiet machine (WSL2 timings are noisy), then choose a thread policy, especially for the client, where decryption runs.
