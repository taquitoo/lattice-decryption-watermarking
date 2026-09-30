# TODO

## High-level tasks

### Python bindings
Bring back the pybind11 module (`bindings/`, previous setup in commit `d295e92`) and expose the engine to Python: `Setup`, `UserKeyGen`, `Encrypt`/`EncryptSignal`, `DecryptKey`/`DecryptSignal`, `ExpectedWatermark`, and `Serialize`/`Deserialize*`, with keys and ciphertexts passed as `bytes`.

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

### Adopt: validate polynomial internals
`AdoptPoly` compares the polynomial's ring *parameters* with the engine's, but not the actual data: the number of towers, the length of each tower's coefficient vector (should be N), and each tower's modulus. A crafted blob could declare the correct parameters while holding shorter vectors, which would make `Decode` read out of bounds.

### Adopt: cross-object shape checks
The loaders check each matrix for internal consistency, but not the expected shapes: `a` and `c0` should be 1×ℓ, and `s`, `s_i` and `T` should match ℓ. A mismatch currently surfaces later as an OpenFHE exception inside `Matrix` multiplication, not as `std::invalid_argument` at load time.

### Adopt: reuse the engine's ring parameters
`AdoptPoly` returns the loaded polynomial with its own deserialized copy of the parameters, which are value-equal to the engine's but a separate object. Rebinding each polynomial to `m_ringParams` would avoid the duplicate copies. This is a minor memory issue.

### Hostile blob allocations
Cereal trusts the length prefixes inside a blob, so a malicious blob can force a huge allocation, which surfaces as `std::bad_alloc` rather than `std::invalid_argument`. Bound the sizes, or reject blobs whose declared sizes don't fit the actual byte length. This only matters if blobs come from untrusted sources.

### Encode: report the offending value
The no-wrap error in `Encode` (`engine/src/engine.cpp`) only says a value is out of range. Include the index and value that failed, so the middleware can report which coordinate needs centering.

### Benchmark and tune OpenMP threading
OpenFHE parallelizes with OpenMP, but at N = 2^15 threading slows the small operations. At the default of 12 threads, Encrypt takes about 90 ms and Decrypt about 13 ms; with `OMP_NUM_THREADS=1` they take about 55 ms and 7 ms. KeyGen gains slightly from threads. Benchmark properly on a quiet machine (WSL2 timings are noisy), then choose a thread policy for the engine and the client, where decryption runs.

### Thread safety of the DFT tables
`DiscreteFourierTransform::Initialize` fills a static, process-wide cache from the engine constructor. Creating engines concurrently, for example from Python threads, could race on it.
