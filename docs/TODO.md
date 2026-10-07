# TODO

## High-level tasks

### Decide the dither default (open decision)
The grid dither (DECISIONS.md C9) keeps the watermark from A = 1 pt but moves every copy by 0.29 pt RMS (EVALUATION.md X5). With `AccusationThreshold` it does not get the leaker accused at ordinary document sizes (0.5× the threshold at M ≈ 5,000; the per-trace bound of "Rigorous accusation threshold" would catch it from A = 1 pt). Choose the default: off (current), always 1 pt, or automatic for documents whose coordinates lie on a grid, once the threshold question is settled. Then state the assumption in §6.2.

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
- §6.2 / Eq 9 and §7.2: the quantization threshold equates a standard deviation with the signal and ignores both the union bound and the fact that a fixed threshold does not follow the noise. Against `AccusationThreshold` (A15), tracing survives up to δ* = σ_w √(12 (√M/z − 1)), z² = 2 ln(2n/ε), which grows as M^(1/4), not √M: 1.16 pt, not 54 pt, for M = 10⁵, n = 10⁴, ε = 10⁻⁶; measured 0.5–0.6 pt for PIC.pdf (Eq 9: 11.7 pt), see docs/EVALUATION.md (X2). A threshold that adapts to the leak would give about σ_w √(12M)/z ("Rigorous accusation threshold").
- §6.3 / Eq 10, Eqs 25–27: with A15's threshold the constant is C_B = √2 (√(2(1 + 1/ℓ)) ≈ 1.5 with the measured innocent spread); half an averaging coalition is caught at c* = M/(2 ln(2n/ε)) and Eq 27's factor 4 asks for every member: c* ≈ 2,100 and c_max ≈ 530 for the paper's example (EVALUATION.md, X3). ℓ does enter (weakly) through 1 + 1/ℓ, contrary to §6.3's remark. State that c_max must be fixed in advance: tracing a larger coalition with a smaller c_max accuses innocent users (2–33% of them in X3).
- §7.1 should state the concrete security (EVALUATION.md, "Security estimate"): all instances beyond the estimator's range; encryption and the trapdoor keep 128 bits down to N = 4,096.
- Address key leakage from published approximate decryptions (IND-CPA^D; see "Completed": the key-leakage entry). §4–§6 should give the passive argument (published coordinates are linear equations in `s_i` whose only noise is the written rounding, DECISIONS.md C7) and state that ciphertexts must be authenticated by the broadcaster, not only by a key every recipient knows (D8).
- Optionally adopt the concrete accusation threshold (DECISIONS.md A15) in place of Eq 25's unspecified C_B, once it is rigorous (see "Rigorous accusation threshold").

## Precise tasks

### Rigorous accusation threshold (A15 is a calibration, not a proof)
`AccusationThreshold` assumes innocent scores are N(0, c/M). Unconditionally, a score is a sum of products of Gaussians, which has heavier tails; that is why the paper uses Bernstein. Measured at N = 2048 (400 users, 8 fresh records each, M = 1024 and 200), the tails look Gaussian (kurtosis 3.0, max |z| 3.7 over 3,200 scores), but the spread is √(1.12/M) rather than √(1/M), in every record. The cause: given `e1`, the slot variance of w_j is proportional to Σ_c |σ(e1_c)_k|², a chi-square with 2ℓ = 16 degrees of freedom, which inflates the variance by 1 + 2/(2ℓ) ≈ 1.125. ℓ = 8 at production too. The effective z is therefore about 6% lower than claimed, and the false-accusation bound ε is off by up to a factor of (2n/ε)^0.11 (≈ 3× for n = 100, ε = 0.01). The slack in the Chernoff tail probably still covers that in practice, but nothing proves it.
Fix (better than Bernstein): condition on what the tracer knows. Given `e1` (the record) and w_leak, an innocent score is linear in g_j: S_j = <Lᵀ w_leak, g_j> / ‖w_leak‖², where L is the known map g ↦ −Re σ(<e1, g>)/Δ. Up to GaussSamp's statistical distance, g_j is a discrete Gaussian of parameter s on the full-rank coset lattice, which is sub-Gaussian with parameter s (MP12). So P(|S_j| ≥ t) ≤ 2·exp(−π t² ‖w_leak‖⁴ / (s² ‖Lᵀ w_leak‖²)) holds exactly. That gives a per-trace threshold that the engine can compute with one adjoint multiply per component.
- Add the computation, e.g. `TraceThreshold(leakedResidual, signalRecord, n, ε)`. Keep `AccusationThreshold` as the a-priori estimate (with the 1.125 factor, or 1 + 1/ℓ), and update A15.
- Test it: across many records, the empirical innocent tail stays below the bound.
- The evaluation (EVALUATION.md, X2) shows what else it would buy: the a-priori threshold does not narrow when an attacker adds noise, so quantization escapes it at δ* ∝ M^(1/4) (0.55 pt for PIC.pdf), where a per-trace bound would follow the noise to δ* ≈ σ_w √(12M)/z (about 2 pt). It would also remove the need to fix c_max in advance (X3).
- Paper: Eq 25 can then become this explicit bound, with no unspecified C_B.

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
Tracing no longer holds every user key at once (see "Completed": streaming user keys); peak memory is about batch_size × 2 MB. What remains for very large stores: the key files on disk are still n × 2 MB (≈ 20 GB for 10,000 users), and every trace reads all of them. A compact key storage is possible future work, e.g. storing each user's GaussSamp seed instead of s_i and re-deriving keys on demand (needs a deterministic, seedable sampler) or compressing the offsets g_i (small coefficients, far below q). Do not cache all loaded keys in `Store`: that would make the n × 2 MB peak permanent.

### Distribution and environment (later)
- **Portable wheels:** build manylinux wheels (cibuildwheel, or auditwheel on the `build` stage) so `ldw-engine` installs with pip on any Linux, not only Ubuntu 22.04-compatible systems.
- **CI:** build the Docker image and run CTest and pytest inside it on every push.
- **Base image upgrade:** move from Ubuntu 22.04 / Python 3.10 / GCC 11 to 24.04 / 3.12 / GCC 13 as a separate step, re-checking warnings, timings and the calibrated Δ (DECISIONS.md F3).
- **Editor containers for collaborators:** a `.devcontainer/devcontainer.json` (VS Code, JetBrains) built from the `dev` stage, if someone needs it (F1).

## Completed

Each entry: what was done, how, and where (branch; DECISIONS entries; tests).

### Key leakage from approximate decryptions: payload signatures and a rounding invariant (2026-10-07, `feature/payload-signing`)
A leaked PDF is an approximate decryption of the public `c_sig`. Re-encoding its coordinates gives `c1 − <c0, s_i>`, linear equations in `s_i` mod q (Li–Micciancio 2021; Guo et al. 2024), and `e1` cancels out of them. Two attacks followed, and both are closed:
- **Active (chosen ciphertexts), fixed by signing (DECISIONS.md D8, D9).** The GCM tag is keyed with K, which every recipient knows, so a recipient could re-tag a payload around a crafted `c_sig`; one decryption of it, leaked, revealed `s_i` exactly. Now the store holds an Ed25519 signing key (`signing.key`), `encrypt_document` signs every byte of the payload (format version 2: a signature section after `C_syn`), and `decrypt_document` verifies the signature before any lattice decryption. The client gets the verification key from its credential file (`ldw/credential.py`, magic `LDWK`), which bundles it with the user key, so it never comes from the payload. Version 1 payloads and stores without `signing.key` are rejected. Tests: a recipient's forgery that passes the GCM check but fails the signature, a forgery signed with another key, a v1 payload, the credential round trip and malformed credentials, a flipped bit in the signature.
- **Passive (honest ciphertexts), fixed by a precision invariant (C7, revised).** The rounding of the written coordinates is the only noise in those equations. The client used to write 6 decimals of the operand unit, so the step in points depended on k and dropped to 10⁻⁹ pt in spaces scaled down 1000×. Now every value is written with a step in [10⁻⁶, 10⁻⁵) pt (`signal.WRITE_STEP`, `signal._decimals`); values with k < 10⁻⁶ stay in the Syntax. That leaves about 2^18 of error per coefficient, i.e. Module-LWE/LWR in dimension 2^18 with q = 2^58. A test checks the step for k = 0.01, 1 and 12 and that it stays above `MIN_SAFE_STEP` = 10⁻⁹ pt. The engine header and the `decrypt_signal` docstring warn never to publish the raw doubles.

### Engine Python API design pass (2026-10-07, `feature/python-api`)
The bindings passed every key, ciphertext and record as `bytes`, re-parsing them on each call. Now (DECISIONS.md B2, revised):
- **Opaque objects.** `module.cpp` wraps each C++ struct in a `Handle<T>` (the value plus its ring, N and q) registered as `PublicKey`, `MasterKey`, `UserKey`, `Ciphertext`, `SignalCiphertext`, `SignalRecord`, with no Python constructor, `to_bytes()` and a repr naming the ring. `Engine.load_*` run the hardened loaders; every method checks that its objects belong to the engine's ring (`ValueError` otherwise), and pybind11 rejects objects of the wrong class with `TypeError`.
- **Documentation.** Descriptive argument names, a docstring with Args/Returns/Raises for every method and property, `ldw_engine/_native.pyi` and `py.typed`; the stubs ship in the wheel, and a test checks that they declare exactly the module's classes and members.
- **Middleware.** `Store` holds loaded objects (`public_key`, `master_key`, the user keys, `document()` return objects; files stay bytes); `encrypt_document` serializes `c_key`/`c_sig` into the payload; `decrypt_document` loads them with the credential's user key.
- **Tests.** The binding tests cover types, the round trip of every type through bytes (also into a second engine), wrong types, wrong-ring objects and blobs, and the stubs.

### Engine parameter mismatches caught in objects and blobs (2026-10-12, `feature/python-api`)
Objects and blobs only recorded the ring (N, q), so engines with the same ring but another gadget base or Δ accepted each other's keys, ciphertexts and records: base 2^11 also gives width 8, so its master key issued broken users silently, and a record from another Δ decoded rescaled. How it was fixed (DECISIONS.md A17, B2, revised):
- **One check.** `ldw::EngineParams` (N, q, base, σ, Δ), `CryptoEngine::Params()`, and `ldw::CheckParams(object, engine, kind, what)`: keys compare N, q, base and σ, ciphertexts and records also Δ; the error names the parameter and both values.
- **Blobs.** Format version 2 writes the parameters block after the version; every `Deserialize*` checks it before the shapes. `engine.Serialize(obj)` uses the engine's parameters, `ldw::Serialize(obj, params)` explicit ones (used by the Python objects' `to_bytes()`).
- **Python objects.** Handles carry `EngineParams` instead of the ring; `Use()` applies `CheckParams`, and the repr shows the parameters. `decrypt_document` reports a credential from another store as such.
- **Tests.** C++: base 2^11 ↔ 2^10 blobs rejected both ways with the base named; keys load across Δ, ciphertexts and records do not; with forged matching parameters the width and ring checks still fire. Python: the same for objects and blobs between two engines, and a credential from a base-2^11 store rejected by `decrypt_document`.

### Streaming user keys while tracing (2026-10-12, `feature/python-api`)
A loaded `UserKey` is 8 polynomials × 32,768 coefficients × 8 bytes ≈ 2 MB, and `Store.users()` loaded every user into one dict for `trace_scores`, so tracing peaked at n × 2 MB (≈ 20 GB for 10,000 users). How it was fixed:
- **Store.** `user_ids()` and `user_count()` list users from the file names without reading keys; `user_key(id)` and `credential(id)` load one; `iter_users(batch_size=64)` yields `(id, UserKey)` lists in id order, without keeping a batch alive while the next one loads. `users()` is gone; `credentials()` stays for small stores, with a memory warning. `public_key` and `master_key` stay cached (one each).
- **Tracing.** `trace_document(..., batch_size=64)` scores each batch with `trace_scores`, merges the scores and releases the batch before the next; the threshold uses the total number of users (it does not depend on the keys). Peak memory ≈ batch_size × 2 MB.
- **Tests.** Batch sizes 1, 2 and all users give bit-identical scores, threshold and accused list; a tracking wrapper checks that each batch is released before the next one loads (it fails if the tracer keeps a reference); `user_ids`, `user_count`, batch shapes and invalid arguments.

### Tracing and evaluation experiments (2026-10-07, `feature/evaluation`)
Tracing was measured against the §6 bounds at production parameters; the report with figures is `docs/EVALUATION.md`, the scripts are in `evaluation/` (DECISIONS.md G1; experiments numbered X1, X2, … by G2). How:
- **Experiments** (`evaluation/experiments.py`, run by `evaluation/run.py`, ~11 min): X1 separation for M = 16 to 65,536; X2 quantization (unrelated grid, aligned grid, Gaussian noise) on PIC.pdf's real Signal and a full synthetic block; X3 averaging coalitions up to c = 256 at M = 4,096 and 16,384; X4 attacks on the decrypted PDF itself (operands rounded to fewer decimals, 2–3 copies averaged). Everything goes through the public Python APIs; results are JSON in `build/evaluation/`, figures in `docs/evaluation/` (`evaluation/figures.py`, matplotlib as a dev dependency).
- **Threshold:** every trace accuses with `AccusationThreshold` (A15): c_max = 1 for a single leaker, the true c in X3 (plus the c_max = 1 threshold, to show a wrong guess), the number of copies in X4; every trace records its false accusations.
- **Predictions next to measurements** (`evaluation/common.py`): leaker score σ_w²/c ÷ (σ_w²/c + v), innocent spread σ_w √((σ_w²(1 + 1/ℓ)/c + v)/M) ÷ (σ_w²/c + v), δ* = σ_w √(12 (√M/z − 1)) and c* = M/z². They match the measurements within a few percent.
- **Findings:** no false accusation in 428 traces (21,180 innocent scores; ~2·10⁻⁵ expected with the measured spread, so the run cannot resolve ε); a leaker is caught from M ≈ 64; Eq 9's δ* is 20–45× too optimistic against a fixed threshold (0.55 pt for PIC.pdf); Eq 10's constant is C_B = √2 and half a coalition escapes at c* = M/z²; a c_max below the true coalition size accuses 2–33% of innocent users; averaging PDFs is caught exactly as predicted; rounding operands accumulates along text-line chains. Paper items were added under "Paper corrections".
- **Also:** the C++ example `end_to_end` now traces a 2-user averaging coalition (from the user's experiment), and X4 found a step-1 bug (`signal._format` with 0 decimals), fixed on `feature/payload-signing`.

### Rounding to the original grid (2026-10-07, `feature/grid-dither`)
When a document's coordinates are integers, rounding a copy back to whole units restored the clean original and removed the watermark (|w| < 0.5 pt). How it was addressed:
- **Dither (DECISIONS.md C9).** `encrypt_document(..., dither=A)` / `ldw encrypt --dither A` add a secret d ~ U(−A/2, A/2) pt per Signal value (system CSPRNG) before encryption; the store keeps m + d as the original and records A in `meta.json`. Off by default: the default is an open decision (see "Decide the dither default").
- **Two-domain tracing (DECISIONS.md E3).** Rounding a PDF's `Td` operands accumulates down text blocks in the absolute domain; `trace_document` now also scores the operand domain (differences along chains, via `signal.chains`) with ε/2 each, and the CLI prints both columns. The operand-domain threshold uses M_op = tr(DᵀD)²/tr((DᵀD)²) values (≈ 2M/3), which keeps its innocent spread at √(c/M_op) (unit test on simulated chains). In X4, one-decimal operand rounding scores 7.8× the operand threshold against 1.3× in the absolute domain.
- **No-watermark report.** When an attacked copy equals the original exactly, `trace_document` says so instead of failing inside the engine.
- **Evaluation X5** (`evaluation/experiments.py`, EVALUATION.md): an integer-coordinate PDF through the full pipeline, A from 0 to 2 pt, both rounding attacks. Without the dither the copy is erased; from A = 0.75–1 pt the watermark survives, but with `AccusationThreshold` the leaker reaches only 0.35–0.55× the threshold (M = 4,960), so it is not accused (limitation in C9); cost 0.29 pt RMS, ~0.6 pt max at A = 1.
- **Tests:** rounding the integer-coordinate test document erases the watermark without the dither; with `dither=1` the leaker's operand-domain score stands out from the innocent ones but stays below the threshold; the dither's distribution and validation; M_op against the simulated operand-domain spread.

### Security-level estimate (2026-10-07, `feature/security-estimate`)
The lattice estimator was run on the scheme's hardness assumptions at production parameters (DECISIONS.md A22; results in EVALUATION.md, "Security estimate"). How:
- **Script** `evaluation/security_estimate.py`, run with `sage -python` in the official `sagemath/sagemath` image with the repository mounted read-only, the estimator (commit `53da598`) cloned into `build/lattice-estimator`. Five instances: public key (MLWE rank 7: OpenFHE's MP12 `a` starts with the constant polynomial 1, checked on a real key, so s₀ joins the error), encryption (RLWE, 9 samples), the trapdoor (RLWE), and key recovery from published copies at the 1e-6 pt rounding (error 2^18) and the 1e-9 pt floor (2^8).
- **Results:** every instance is out of the estimator's range (∞). Re-estimating with halved dimensions gives the margin: encryption/trapdoor keep 128 bits down to N = 4,096 (93 bits at 2,048), the public key down to N = 256, leak-based key recovery down to dimension 1,024 (2,048 at the floor).
- **Stated explicitly:** colluders can average their keys into s + ḡ, which yields exactly the averaged watermark of §6.3 (EVALUATION.md); not a new attack.
