# TODO

## High-level tasks

### Resist rounding to round originals without visible cost (research)
Documents with integer coordinates lose their watermark when a copy is rounded back to whole units. The dither (DECISIONS.md C9) keeps a trace but is visible, so it is off by default, and with `AccusationThreshold` that trace stays below the threshold at ordinary document sizes (EVALUATION.md X5). A rigid per-block offset is invisible but is undone by an attacker who snaps blocks back to the grid (X6). The underlying problem: any coordinate whose original the attacker can predict (grids, alignment, constant leading) can be restored invisibly. Directions to evaluate:
- **Measure the exposure** on real documents from several generators: done for the corpus (EVALUATION.md, "Exposure"): 45–72% of the values are predictable in TeX output (mostly repeated line starts and leading), 50–100% in LibreOffice, Chromium, Ghostscript and ReportLab output. Word and OCR-layer PDFs are still missing.
- **Watermark only unpredictable values**, or weight the score by predictability, so tracing relies on what an attacker cannot restore; this shrinks M.
- **A smaller dither aimed at the structure**: e.g. only on values that sit exactly on a grid, or only in y (leading) or x (indentation); quantify visibility with renders.
- **Re-typeset instead of perturbing**: the broadcaster derives a slightly different but regular layout (e.g. scaled leading, shifted margins by a secret fraction of a point, applied consistently) so the published regular grid differs from the original one; check whether an attacker can still infer the true grid (e.g. from fonts' natural metrics).
- **More Signal**: `TJ` kerning and word spacing (C1) add coordinates, but they are also integers in most files.
- **A threshold that adapts to the leak** ("Rigorous accusation threshold") would turn the dither's sub-threshold trace into an accusation (X5).
- **State the limitation in the paper** (PAPER_CORRECTIONS.md, item 15) whichever way this goes.

### Report leaks that are not derived from a watermarked copy
If a leaker re-sets the coordinates independently of the copy they received (re-typesets, retypes or OCRs the content), the leaked layout carries no information about their key: no tracer can identify them. `trace_document` then normally accuses nobody (such a leak moves coordinates by far more than σ_w, which only narrows the innocent spread below what `AccusationThreshold` assumes), but it reports only "no user accused". Make it say what happened: when the residual is far larger than the watermark (e.g. RMS ≫ σ_w, or most values moved by more than a few σ_w) and no score exceeds the threshold in either domain, report that the copy's layout was not derived from a watermarked copy, so that a "nobody accused" result is not mistaken for "the leaker is not among the users". Also report partial cases: the fraction of values that still look derived (residual within a few σ_w), since tracing keeps working on those. Add it to `TraceResult`, the CLI output, and a test with a re-typeset copy.

### Print-and-scan leaks
Tracing currently assumes a digital leak: the leaked PDF file, re-parsed with the same traversal (DECISIONS.md E1). Recovering coordinates from a printed or rendered copy needs position estimation from images.

### Structure-preserving watermark (future)
Independent per-coordinate shifts destroy the layout's regularity (constant leading, aligned line starts, repeated steps). That both reveals the watermark and lets a blind attacker restore the original by snapping values back onto the regular structure ("Experiments: blind regularity snapping and detectability"). A possible direction: shift whole lines or blocks coherently, so that line spacing and margins stay regular and leave nothing obvious to snap back. Trade-off: fewer independent watermarked values (a smaller M), so weaker tracing and smaller traceable coalitions (Eq 10). Related: "Resist rounding to round originals without visible cost", whose secret dither (C9) protects against rounding to a grid the attacker knows but not, by itself, against snapping to the layout's internal regularity; C9's "Why no invisible variant" and EVALUATION.md X6 show the same limit for rigid per-block offsets.

### Apply the paper corrections
`docs/PAPER_CORRECTIONS.md` lists 28 corrections to `PIC.pdf` with replacement text (LaTeX) and evidence. Apply them to the paper's source (the PDF in `docs/` is not edited); item 15 states the dither's limitation.

## Precise tasks

### Rigorous accusation threshold (A15 is a calibration, not a proof)
`AccusationThreshold` assumes innocent scores are N(0, c/M). Unconditionally, a score is a sum of products of Gaussians, which has heavier tails; that is why the paper uses Bernstein. Measured at N = 2048 (400 users, 8 fresh records each, M = 1024 and 200), the tails look Gaussian (kurtosis 3.0, max |z| 3.7 over 3,200 scores), but the spread is √(1.12/M) rather than √(1/M), in every record. The cause: given `e1`, the slot variance of w_j is proportional to Σ_c |σ(e1_c)_k|², a chi-square with 2ℓ = 16 degrees of freedom, which inflates the variance by 1 + 2/(2ℓ) ≈ 1.125. ℓ = 8 at production too. The effective z is therefore about 6% lower than claimed, and the false-accusation bound ε is off by up to a factor of (2n/ε)^0.11 (≈ 3× for n = 100, ε = 0.01). The slack in the Chernoff tail probably still covers that in practice, but nothing proves it.
Fix (better than Bernstein): condition on what the tracer knows. Given `e1` (the record) and w_leak, an innocent score is linear in g_j: S_j = <Lᵀ w_leak, g_j> / ‖w_leak‖², where L is the known map g ↦ −Re σ(<e1, g>)/Δ. Up to GaussSamp's statistical distance, g_j is a discrete Gaussian of parameter s on the full-rank coset lattice, which is sub-Gaussian with parameter s (MP12). So P(|S_j| ≥ t) ≤ 2·exp(−π t² ‖w_leak‖⁴ / (s² ‖Lᵀ w_leak‖²)) holds exactly. That gives a per-trace threshold that the engine can compute with one adjoint multiply per component.
- Add the computation, e.g. `TraceThreshold(leakedResidual, signalRecord, n, ε)`. Keep `AccusationThreshold` as the a-priori estimate (with the 1.125 factor, or 1 + 1/ℓ), and update A15.
- Test it: across many records, the empirical innocent tail stays below the bound.
- The evaluation (EVALUATION.md, X2) shows what else it would buy: the a-priori threshold does not narrow when an attacker adds noise, so quantization escapes it at δ* ∝ M^(1/4) (0.55 pt for PIC.pdf), where a per-trace bound would follow the noise to δ* ≈ σ_w √(12M)/z (about 2 pt). It would also remove the need to fix c_max in advance (X3).
- Paper: Eq 25 can then become this explicit bound, with no unspecified C_B.

### Review and improve the tests
The tests were split into module tests (DECISIONS.md F6), but not yet reviewed as a whole. Review them, for example:
- **Coverage:** measured and the gaps filled (DECISIONS.md F10, see "Completed"); rerun `scripts/coverage.py` after adding code, and read the report rather than the percentage. Branch coverage of the engine (73%) is the weakest number; most of what is left is defence in depth or gcov artifacts.
- **Statistical checks:** done (DECISIONS.md F9, see "Completed"); keep new checks to the same rule.
- **Slow checks:** the slow tier and `evaluation/run.py --quick` run nightly in CI (DECISIONS.md F11).
- **Real-world PDFs:** the corpus (DECISIONS.md F7) covers nine producers, large operand units included (cairo, k = 8–40); add more as gaps appear ("Middleware coverage gaps").
- **A test framework for C++** (Catch2 or GoogleTest), if test cases and filtering are wanted beyond one executable per area.

### Small documents: the threshold does not hold (decision for the user)
Found with the corpus (2026-10-12). For an innocent user, S_j = ⟨w_leak, w_j⟩/‖w_leak‖² is, given w_leak, normal with standard deviation σ_w/‖w_leak‖, and ‖w_leak‖² is σ_w² times a χ² with M degrees of freedom; so S_j·√M is a Student t with M degrees of freedom (under A15's i.i.d. model), not a standard normal, so `AccusationThreshold`'s Gaussian tail underestimates false accusations when M is small. Per innocent user, at z = 6.07 (n = 51, ε = 10⁻⁶): P = 8·10⁻⁶ at M = 16, 4·10⁻⁸ at M = 64, 2·10⁻⁹ at M = 256, against the 6·10⁻¹⁰ the Gaussian gives; the per-trace bound ε/2 = 5·10⁻⁷ is exceeded below M ≈ 100–200. The corpus's image-only scan has M = 2: an innocent score exceeds the threshold about 1.5% of the time (simulated), while the leaker (score ≈ 1, threshold ≈ 4) can never be accused. Options to decide:
- reject (or warn about) documents with fewer than a minimum number of values, e.g. the M where the threshold reaches 1 (≈ 2 ln(2n/ε)) or where the t and Gaussian tails agree within a factor of 2;
- use the Student-t quantile with M degrees of freedom (times √(1 + 1/ℓ)) in `AccusationThreshold`;
- both. A per-trace bound ("Rigorous accusation threshold") would also cover it.

### Concentrated residuals: partial erasure makes innocent users cross the threshold (decision for the user)
Found with the corpus (EVALUATION.md, X2, 2026-10-12). Rounding `reportlab-integer` (whole-number coordinates, M = 17,920) to multiples of 0.4 pt restores every value except the few whose watermark exceeds 0.2 pt, so the residual is carried by a handful of values. The leaker still scores about 0.53, but innocent scores become heavy-tailed ratios of a few terms, and 6–12 of 50 innocent users were accused in each of 3 traces. `AccusationThreshold` uses the document's M; the residual's effective count (e.g. ‖r‖⁴/Σ r_k⁴, computable from the leak without any key) is what governs the innocent spread. Options to decide (together with "Small documents"):
- compute the threshold from the effective count instead of M (per trace, but still a-priori in the keys);
- use a Student-t quantile with the effective count as degrees of freedom;
- refuse to accuse when the effective count is below a minimum, and report it;
- adopt the per-trace bound ("Rigorous accusation threshold"), which covers any residual.

### Measure coalition detection near both bounds
*Waits for the decision on the trace threshold ("Rigorous accusation threshold"): the bounds to measure depend on which threshold is used.*
X3 reports the fraction of members caught and the lowest member score, but `evaluation/common.py` predicts only the members' mean score (`guilty_mean`), not their spread. Add the predicted member std √((1 + 1/ℓ)(c − 1)/M) (DECISIONS.md A14, "Guilty users") and the every-member bound c*/4 = M/(8 ln(2n/ε)) next to c*. Then measure detection rates densely around both bounds, with enough records per point to estimate the miss rate at c*/4. Report "at least one member accused" separately: for an exact average it is guaranteed below c*. Update EVALUATION.md X3 and the figure.

### Written precision: fewer decimals (open decision)
Watermarked operands are written with about 6 decimals at k = 1 (C7: a step in [10⁻⁶, 10⁻⁵) pt), while pdfTeX writes at most 3 and a copy's /Producer still says pdfTeX: an easy giveaway (90% of PIC.pdf's written Signal operands have 6 decimals). Writing 3 decimals was measured (2026-10-09, scratch script with the real engine, same decrypted values for every variant):

| Case | Rule | Added error, RMS / max (pt) | Leaker score |
|---|---|---|---|
| PIC.pdf (all k = 1), production | today | 1.4e-6 / 5.8e-6 | 1.0000 |
| PIC.pdf | 3 decimals, no feedback | 1.5e-3 / 6.5e-3 | 0.9985 |
| PIC.pdf | 3 decimals, error feedback | 2.9e-4 / 5.0e-4 | 0.9999 |
| 300-line `Td` chain, k = 12 (N = 2048) | 3 decimals, no feedback | 5.8e-2 / 0.15 | 0.69 |
| 300-line `Td` chain, k = 12 | 3 decimals, error feedback | 3.5e-3 / 6.0e-3 | 0.998 |
| `cm 4` × `Tm 10`, k = 40 | 3 decimals, error feedback | 1.2e-2 / 2.0e-2 | 0.981 |

- **Findings.** Without error feedback, rounding each written difference independently makes the absolute error a random walk down a text-line chain (C8). With feedback (each difference computed from the previous position as it will be read back), every position carries one rounding error. The added error is then about k·10⁻³/√12, so a 0.005 pt budget (10% of σ_w) breaks above k ≈ 17; generators that put the font size in `Tm` and write `Td` in em units have k ≈ 8–30. The σ of the shifts is unchanged (0.0498 pt on PIC.pdf), and the written decimals go from {6: 90%} to {3: 90%, 2: 8%}, the shape of the original.
- **Candidate design** (preferred if adopted): at most D decimals (default 3), chosen by the broadcaster (`ldw encrypt --decimals`, carried in the Signal manifest with a MANIFEST_FORMAT bump, so every copy is written alike); never a step coarser than 0.01 pt (extra decimals for k > 10); never a step below C7's floor; `inject` with error feedback. Alternative: match each document's own precision automatically (the maximum decimals of the original's Signal operands).
- **Security.** Coarser rounding only adds noise to the passive key-leakage equations, so it is safer (C7's floor stays). The active, chosen-ciphertext attack does not depend on precision (the attacker scales the crafted ciphertext above any step) and stays closed only by the signature check before decryption (D8); precision never replaces it.
- **Before deciding:** measure the rules above on real documents. The corpus (DECISIONS.md F7) now has them, large units included: `cairo-slides` has 284 values at k = 8–40 (font size in `Tm`), where 3 decimals would break the 0.005 pt budget, so it is the case to measure first. The corpus also shows what each producer writes: pdfTeX, XeTeX and LuaTeX at most 3 decimals, LibreOffice 2–3, Chromium 0–7, Ghostscript up to 5, cairo up to 6 in units of the font size; ReportLab whole numbers (EVALUATION.md, "Exposure"). Error feedback is worth adopting either way: today it would remove the (≈ 10⁻⁶ pt) accumulation along chains.

### Experiments: blind regularity snapping and detectability
Next to quantization (Eq 9, X2) and averaging collusion (Eq 10, X3) in the experiments of "Tracing and evaluation experiments" (Completed), add an attack that needs no keys and no original:
- **Method.** For each operand type (e.g. `Td` tx, `Td` ty, `cm` e/f), group the leaked copy's values into clusters (sorted values with gaps below 0.15), and replace every cluster of at least 3 values by its median. Parameters: the gap and the minimum cluster size.
- **Preliminary result (PIC.pdf, Gaussian σ = 0.05 pt shifts standing in for the watermark; M = 4,532, n = 3, ε = 10⁻⁶, threshold 0.083).** The original has 744 of its 2,206 `Td` line steps exactly −11.955 (319 distinct values); a copy has 2,203 distinct. Snapping only the line steps (ty) dropped the leaker's score from 1.000 to 0.015, at a residual of 0.28 pt std (whole lines moving by about 0.1 mm); also snapping tx gave 0.000 at 1.8 pt.
- **To measure on real documents:** the leaker's score against the attacker's distortion, per operand type, in both tracing domains (E3), before and after any precision change ("Written precision: fewer decimals").
- **Detectability, to evaluate alongside:** metadata (removed, D5), number precision compared with the /Producer's usual output, and layout regularity (distinct values per operand type).
- **Threat model.** Unless these experiments show otherwise, the threat model should state that the scheme resists careless leakers, not an informed adversary with code (PAPER_CORRECTIONS.md item 27; "Structure-preserving watermark (future)").

### Middleware coverage gaps
- A Form XObject drawn at several scales gets k from its first use only, so its physical σ_w is exact only there (DECISIONS.md C5).
- `TJ` kerning, annotation appearance streams and path coordinates are not watermarked (C1, C5).
- Text drawn with `T*`, `'` and `"` after a `TD` moves by the exact leading, so those lines carry only the noise of the operands before them.
- Test on more real-world PDFs: the corpus (F7) has LaTeX, LibreOffice, Chromium, ReportLab and Ghostscript output; still missing are Word, PDFs with OCR layers and annotation-heavy files.

### The protection is still detectable from the content streams
Protected PDFs no longer carry `/LDWDocID` (DECISIONS.md D5), but the watermarked coordinates themselves give the protection away: they are written with a step of 10⁻⁶–10⁻⁵ pt (C7), i.e. 6 decimals in unscaled spaces (`72.023718 739.966035 Td`), unlike typical generator output (`72 740 Td`, or 2–4 decimals). Removing the id raises the bar for noticing, but anyone who opens a content stream sees it. Hiding it would need a write precision that mimics the generator (bounded below by C7's security invariant): see "Written precision: fewer decimals (open decision)", with measurements, and the layout-regularity giveaway in "Experiments: blind regularity snapping and detectability". Measured on the corpus (EVALUATION.md, "Exposure"): copies carry 6 decimals where TeX engines wrote at most 3, LibreOffice 2–3 and ReportLab none; only Chromium's own output (up to 7) hides them.

### Hostile inputs (residual)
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
Tracing no longer holds every user key at once (see "Completed": streaming user keys); peak memory is about 100 MB + 6 MB × batch_size (measured with 5,000 users, EVALUATION.md "Scale"): each key's credential bytes, blob and loaded object coexist while it loads. What remains for very large stores: the key files on disk are still n × 2 MB (≈ 20 GB for 10,000 users), and every trace reads all of them. A compact key storage is possible future work, e.g. storing each user's GaussSamp seed instead of s_i and re-deriving keys on demand (needs a deterministic, seedable sampler) or compressing the offsets g_i (small coefficients, far below q). Do not cache all loaded keys in `Store`: that would make the n × 2 MB peak permanent.

### Non-frameability and verifiable accusations (later, non-priority)
Tracing evidence rests on secrets only the broadcaster holds (the master key, every user's key, the encryption records), so the broadcaster could fabricate a "leaked" copy carrying any user's watermark: an accused user cannot prove innocence, and a third party must trust the broadcaster. Possible directions:
- **Signed receipts:** users sign an acknowledgement of each payload they receive (proves access, not leaking).
- **Verifiable tracing:** the broadcaster commits to (or escrows with a third party) the records and user offsets before any leak, and signs tracing results, so a judge can check the evidence was not made up afterwards.
- **Real non-frameability:** users contribute a secret part of their key the broadcaster never learns (asymmetric traitor tracing). This conflicts with trapdoor-sampled offsets g_i (the broadcaster samples them); joint generation is open research here.
- **Paper:** state the limitation (the scheme is symmetric: the tracer could frame users).

### Distribution and environment (later)
- **Portable wheels:** build manylinux wheels (cibuildwheel, or auditwheel on the `build` stage) so `ldw-engine` installs with pip on any Linux, not only Ubuntu 22.04-compatible systems.
- **CI for releases:** build the runtime image and the wheels in CI once releases exist (the tests already run there, DECISIONS.md F11).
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
- **Tracing.** `trace_document(..., batch_size=64)` scores each batch with `trace_scores`, merges the scores and releases the batch before the next; the threshold uses the total number of users (it does not depend on the keys). Peak memory ≈ batch_size × 2 MB (measured later with 5,000 users: about 100 MB + 6 MB × batch_size, see "Large populations, calibration and scale").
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

### Paper corrections drafted (2026-10-07, `docs/paper-corrections`)
Everything the implementation and the evaluation showed about the paper is in `docs/PAPER_CORRECTIONS.md`: 26 items in paper order, each with the quoted passage, replacement text in LaTeX, the reason and the evidence (DECISIONS entries, tests, EVALUATION.md). It supersedes the earlier list in this file, which it covers in full: Eq 13 (now with the closed form N√(ℓ/2)σ_err σ_g/σ_w, matching the calibrated Δ within 0.3%), the signs of Eqs 7 and 11, the 58-bit modulus, ℓ + 2 = 8 and the 85% figure, pikepdf and the middleware normalizations (C2, C3, C8), key leakage (IND-CPA^D), and the concrete accusation threshold. New items from steps 1–6: Δ applied twice in Eq 1, a not uniform (a₀ = 1), the payload signature, the rounding invariant, C_B made concrete by `AccusationThreshold` (C_B = √2, a calibration, with c_max declared in advance; the per-trace bound proposed as the rigorous fix), Eq 9 against a fixed threshold (δ* ∝ M^(1/4), ≈ 1.2 pt, not 54), the aligned-grid attack and the dither, two-domain tracing, the corrected modulus budget (≈ 2^52 baseline, +5.7 bits), the M = 16,384 misstatement, and the concrete security estimate. Applying them to the paper's source remains open ("Apply the paper corrections").

### Dither default decided (2026-10-07, `docs/review-followup`)
The user reviewed a rendered comparison (A = 1 pt: line starts 0.30 pt RMS / 0.64 pt max, line gaps change by 0.41 pt RMS) and kept the dither **off by default**; DECISIONS.md C9 records it. To check whether an invisible alternative exists, experiment X6 (`evaluation/experiments.py`, `invisible_offsets`) compared a rigid per-block offset with the per-value dither against naive rounding and against an attacker who snaps each block back to the grid: the invisible variant loses its trace against the snapping attacker (with `AccusationThreshold`, neither variant reaches the threshold at M = 4,000). The open question moved to "Resist rounding to round originals without visible cost". Two-domain tracing (E3) was kept by the user, pending further review.

### Module tests instead of monolithic ones (2026-10-07, `feature/test-refactor`)
The user asked to refactor the monolithic tests into module tests (DECISIONS.md F6). How:
- **C++:** `engine/tests/test_engine.cpp` (one executable, 13 sections sharing state) became five executables, `test_config`, `test_scheme`, `test_tracing`, `test_serialization` and `test_production`, each with its own fixture and registered with CTest under its area's name by a `foreach` in `engine/CMakeLists.txt`; helpers (`Check`, `Finish`, `SmallConfig`, `Dot`, `MaxAbs`, `Sub`, `ThrowsInvalid`) moved to `test_util.hpp`. The serialization check against a different ring now uses an N = 4096 engine instead of building the production one.
- **Python:** `middleware/tests/test_end_to_end.py` was split into one file per module (`test_payload`, `test_credential`, `test_client`, `test_broadcast`, `test_trace`, `test_cli`); the shared fixtures (`document`, `payload`, `copies`) and `round_operands` moved to `conftest.py`. New: `test_store.py` (file modes, reopening, user ids, stores without a signing key, unknown documents) and a broadcaster check for documents with nothing to watermark.
- **A flake found and fixed:** the key-path check required all 1,024 slots to round exactly; at σ_w ≈ 0.08 one slot exceeded 0.5 about once in 40 runs. It now checks the 32 slots that hold K, which is what the middleware uses.
- **Follow-up:** "Review and improve the tests".

### Guilty-user margin and the §2.5 trapdoor variant validated (2026-10-09, `docs/threat-model`)
The user asked to validate two suspected inaccuracies; both held up.
- **The threshold has no margin for guilty users.** The docs said coalition members are caught "while the threshold is below 1"; that only puts their *mean* score above it. Derived: a member's score spreads around 1 with variance (1 + 1/ℓ)(c − 1)/M, about the innocent spread, so every member is caught only while the threshold is at most 1/2 (c ≤ c*/4, Eq 26's margin); for an exact average the members' scores sum to c, so below 1 at least one is accused. Checked with a numpy model (25% of members caught at c*, 100% at c*/4) and the engine at N = 2048 (one member of 96 missed at threshold 0.68). Recorded in DECISIONS.md A14 ("Guilty users"; A15 itself unchanged); CLAUDE.md, README, EVALUATION.md X3, `engine.hpp` and `end_to_end.cpp` comments corrected; follow-up task "Measure coalition detection near both bounds".
- **§2.5 describes the other MP12 variant.** It describes the statistical instantiation (uniform Ā, Leftover Hash Lemma); OpenFHE v1.5.1's `TrapdoorGen` builds the computational one, a = [1, â | g − (â r + e)], so Ā = [1, â], R = [e; r], pseudorandom by Ring-LWE; that Ā is the "+2" of ℓ = k + 2. Recorded as PAPER_CORRECTIONS.md item 28.

### Structural fingerprint replaces the embedded document id (2026-10-09, `feature/shape-fingerprint`)
Protected PDFs carried the document id as `/LDWDocID` (visible, trusted unchecked, and the count fallback could not separate documents with equal counts). How it was replaced (DECISIONS.md D5, revised):
- **Fingerprint.** `signal.fingerprint` hashes the walk's shape (stream index, operator, operand index, k, chain link per slot); `signal.read` returns fingerprint, positions and chains from one walk, and `extract` uses it. `split` lost its `doc_id` parameter; `DOC_ID_KEY` and `document_id` are gone.
- **Store and broadcaster.** `encrypt_document` stores `{"format": 1, "shape": …}` in `meta.json`; `Store.fingerprints()` rejects documents without a current fingerprint (re-encrypt).
- **Tracing.** `find_document` returns every stored document with the leak's fingerprint; `trace_document` traces each at ε/k (the user's choice, so the bound still holds over all k traces) and returns the accusing one, `NoAccusation` (with the candidates and per-candidate results) when none accuses, or an error asking for `--doc-id` when several do. `TraceResult.candidates` lists the matches; the CLI prints both cases.
- **Tests.** Fingerprint equal for original, Syntax and every copy; robust to metadata removal and re-saving (linearized, object streams) and to an inserted `q Q` (the edited copy still traces); different for same-count documents (operator, k, chain links); the same PDF encrypted twice traced to the right document and user; `NoAccusation` for an unrelated layout; a file of another structure rejected; stores without a current fingerprint rejected; no id anywhere in a protected copy; candidate traces share ε. 70 tests pass; `evaluation/run.py --quick --only X4 X5` still runs.

### Test corpus (2026-10-12, `feature/test-corpus`)
The tests and the evaluation used synthetic PDFs and the paper itself. How a corpus was added (DECISIONS.md F7):
- **Producers in their own image:** `docker/corpus.Dockerfile` (Debian 12: TeX Live with XeTeX, LuaTeX and CJK, LibreOffice Writer, Chromium, Ghostscript, ReportLab, Noto CJK fonts), run as the Compose service `corpus` (profile `corpus`); `corpus/generate.py` builds the eight PDFs from `corpus/src/` and records the producers' versions.
- **The documents:** `latex-article` (12 pages, 1,908 values; two columns, tables, rotation, one Form XObject drawn many times), `xelatex-cjk`, `lualatex-a0` (30 coarse offsets), `writer-report`, `chromium-page` (four different units k), `reportlab-integer` (17,920 whole-number values, two blocks), `gs-redistilled` and `scan` (2 values: just the image's placement). 0.75 MB in total.
- **Manifest and tests:** `corpus/manifest.py` writes `corpus/manifest.json`; `middleware/tests/test_corpus.py` checks hashes and traversal results against it, re-injects every Signal (same decoded streams, same text), traces a leaked copy of each document to its user, checks that one Form XObject is drawn more than once, and that the scan cannot convict anyone.
- **Found on the way:** re-splitting an injected Chromium PDF reorders a stream dictionary's keys (same content, different bytes), so the test compares decoded streams; the Gaussian threshold does not hold for small documents ("Small documents", a decision for the user).
- **Evaluation:** X2 now uses `latex-article`, `reportlab-integer` (whole-number originals, so the aligned grid is the originals' grid) and a synthetic block; X4 uses `latex-article`. Both rerun in full (EVALUATION.md).

### Test tiers and explicit statistical bounds (2026-10-12, `feature/test-tiers`)
Every statistical check ran on each test run with ad-hoc margins, and three had flaked. How it was addressed (DECISIONS.md F8, F9):
- **Tiers:** pytest marker `slow` excluded by default (fast tier about 10 s, 94 tests; slow tier 5 tests: the multi-block corpus document and the helpers' seeded simulations); CTest labels `fast` (the five areas, about 4 s) and `slow`.
- **New slow test `test_statistics`:** production parameters, 24 users, 30 records: σ_w = 0.0501 pt (bound ±1.6%), innocent std 0.00828 against the model √((1 + 1/ℓ)/M) = 0.00829 (bound ±14%), every leaker at 1 within 2·10⁻⁹. About 35 s.
- **Helpers:** `middleware/tests/stat_bounds.py` (including `binomial_bound`, the exact Binomial tail; with `test_stat_bounds.py` checking them against seeded simulations) and the matching functions in `engine/tests/test_util.hpp`.
- **Every statistical assertion and its false-failure probability per run:**

  | check | before | now |
  |---|---|---|
  | `test_config`: CalibrateScale σ_w | ±10%, one record: ~5·10⁻³ (failed 1 in ~200) | 8 records, derived ±13.6%: 10⁻⁷ |
  | `test_production`: σ_w ±10% | ~16σ: < 10⁻¹⁵ | unchanged, comment added |
  | `test_scheme`: max |w| < 1 pt | ~3·10⁻¹² | unchanged, comment added |
  | `test_client`: 0.05 < σ < 0.12 | > 15σ | unchanged, comment added |
  | `test_client`: max shift < 0.7 pt (8 checks, ~10⁴ shifts) | 6·10⁻⁶ | `max_abs_bound` (≈ 0.8 pt): 10⁻⁷ |
  | `test_broadcast`: dither std rel 10% | 7.8σ: ~10⁻¹⁴ | derived ±6.8%: 10⁻⁷ |
  | `test_broadcast`: leaker operand score > 0.1, innocents < 0.05 | 3.6σ and 4.5σ: ~2·10⁻⁴ | measured mean/std ± 5.33σ (> 0.083, < 0.059): 10⁻⁷ each |
  | `test_trace`: leaker score ±0.15 | not statistical (std 5·10⁻⁷) | ±10⁻³, comment |
  | `test_trace`: rounding to the original grid, "alice not accused" | failed in ~7% of runs (21 of 300 copies had 1–2 operands off by one unit: a concentrated residual, see "Concentrated residuals") | no accusation asserted; the operand residual equals round(D w) exactly (deterministic), "no watermark" iff it is zero, and at most 2·`binomial_bound` (≈ 74 of 1,224) operands are off: 10⁻⁷ |
  | `test_bindings`: max residual < 1, decrypted value ±0.5 | > 12σ | unchanged, comments |
  | `test_trace` (M_op spread), `test_stat_bounds` | seeded | deterministic, comments |

### Large populations, calibration and scale (2026-10-12, `feature/threshold-calibration`)
How the threshold was calibrated and tracing measured at scale (DECISIONS.md G3):
- **X7** (`evaluation/experiments.py`, `run.py --only X7`, 41 min): 1,000 users in an on-disk store reused across 120 records (M = 256 and 4,096, single leakers and 4-user coalitions), every residual prepared first and the users streamed once. 119,760 innocent scores: their spread is 1.056–1.064 × √(c/M) (model √(1 + 1/ℓ) = 1.061), and their tail follows the model to about 10⁻⁴; one false accusation at ε = 10⁻² (M = 256), none at 10⁻³ or 10⁻⁶. EVALUATION.md, X7, with a figure.
- **Slow test** `engine/python/tests/test_calibration.py` (N = 2048, 200 users, about 3 min): the spread against the model and the false accusations at ε = 10⁻² against a Poisson bound, for single leakers and 4-user coalitions.
- **Scale** (`evaluation/scale.py`, manual): 5,000 users (9.8 GiB of keys, generated by 4 spawned processes in 21.5 min, deleted afterwards). A trace takes about 110 s whatever the batch size (about 220 s extrapolated to 10,000 users); peak memory 153 MB, 441 MB and 1.6 GB for batches of 16, 64 and 256, i.e. about 6 MB per key in a batch, three times the key's size on disk (CLAUDE.md, trace.py and "Bindings overhead" corrected).
- **Found on the way:** forking worker processes after the parent has created an engine deadlocks in OpenMP; the scale script spawns its workers instead.

### Exposure study on the corpus (2026-10-12, `feature/exposure-study`)
`evaluation/exposure.py` measures, per corpus document and without keys, the Signal values an attacker could predict (on whole points or tenths, shared x positions, the most common line step) and the decimals written by the producer and by the client. Results in EVALUATION.md ("Exposure"): 45–72% predictable in TeX output, 50–100% elsewhere; copies write 6 decimals where most producers write 0–3. It feeds the open decisions "Resist rounding to round originals without visible cost" and "Written precision: fewer decimals"; measurements only, no design change.

### Hostile blob sizes (2026-10-12, `fix/hostile-sizes`)
A blob declaring a huge but allocatable size made cereal allocate it before failing. How it was fixed (DECISIONS.md A23): `CheckStructure` reads each blob's header by hand and compares the blob with templates of its expected shape (three fills whose coefficient bytes differ), so every declared size and structural byte must match before parsing; multi-block types whose declared length cannot fit are rejected first. The structural runs are cached per shape, so loading costs what it did (a production user key 2.0 ms, a 2-block signal ciphertext 5.4 ms). Tests in `test_serialization`: a 2^26-element declaration is rejected with no growth of peak memory, and a signal record declaring 2^40 values is rejected; every existing round trip still loads.

### Large operand units in the corpus (2026-10-17, `feature/corpus-large-units`)
Every corpus value had k = 1 except Chromium's (0.24–1), so nothing real exercised the large units (font size in `Tm`) where the written-precision decision matters. How it was added (DECISIONS.md F7):
- **The producer:** cairo's PDF backend sets text with `1 Tf` and the font size in `Tm`, so its `Td` operands are in units of the font size. It is used by Firefox's print-to-PDF, Inkscape and poppler; the corpus image now has `poppler-utils`, and `corpus/generate.py` re-renders a pdfLaTeX source through `pdftocairo -pdf`. Ghostscript and groff were checked and keep the size in `Tf`.
- **The document:** `corpus/src/cairo-slides.tex`, one 960 × 540 pt slide per size (8, 10, 12, 14, 16, 20, 24, 28, 32, 36, 40 pt) filled with multi-line paragraphs: 11 pages, 328 values, 284 of them at k = 8–40, 262 chained.
- **Tests:** `test_corpus.py` runs it through the manifest, split/inject and tracing checks like every document; a new test checks that its large-unit shifts are σ_w in points (not k times larger) and that every written operand has at most the decimals of its unit (C7).
- **Exposure:** rerun with it (EVALUATION.md, "Exposure"): 68% predictable; cairo writes up to 6 decimals (median 4), copies up to 7.
- **Found on the way:** pikepdf writes a Python `Decimal` through a double, rounded to 6 decimals below 10⁻⁶ (10⁻⁷ became 0) and to 15 significant digits. `_write_back` re-serializes every operand of every walked stream, so a tiny matrix coefficient was zeroed (a degenerate `cm`) and a 7-decimal value at k ≥ 10 lost its last decimal. `_write_back` now hands pikepdf each number as its fixed-point text; tests in `test_signal.py`.

### Coverage measured and its gaps filled (2026-10-17, `feature/coverage`)
How (DECISIONS.md F10): `scripts/coverage.py` builds the engine with gcov (`-DLDW_COVERAGE=ON`, Debug) in `build/coverage`, runs CTest and pytest against the instrumented module (a launcher bypasses the editable install's import hook), and writes gcovr and coverage.py reports (`build/coverage/engine.txt`, `engine.html`, `python.txt`, `python-html/`). Dev dependencies `gcovr` and `pytest-cov`.
- **Fast tiers, before → after the new tests:** engine lines 90.4% → 92.6%, branches 62.8% → 72.9%, functions 100%; middleware 92% → 99% (statements and branches).
- **Engine tests added:** every type rejects another type's tag and another format version (the version check was never exercised); an unreadable tag length; σ and q mismatches named; a coefficient equal to q (not a structural byte, so only `AdoptPoly` catches it); 20 shapes through the bounded template cache; a signal whose length does not match its blocks; a zero residual in `TraceScores`; `CalibrateScale` with σ ≤ 0.
- **Middleware tests added:** each payload and credential parser error by name, and a wrong Syntax key (the hostile-payload paths); unreadable instructions (unmatched `Q`, malformed `cm`/`Td`, a space below `WRITE_STEP`, an inline image); resources inherited from the page tree; a Form XObject drawn at two scales takes its first unit (C5); malformed Signal manifests; a leak equal to the original against two candidates, a leak accusing in two candidate documents, a store without users; the CLI's report forms and `python -m ldw`.
- **Found:** pikepdf rounded tiny operands on write-back (fixed on `feature/corpus-large-units`, see "Large operand units in the corpus").
- **Left uncovered, on purpose:** `LoadTagged`'s exception handlers and `AdoptPoly`/`AdoptMatrix`'s structural checks, unreachable through the loaders since A23 (kept as defence in depth, F10); an internal `logic_error`; gcov artifacts (closing braces, `py::arg` lines, which are exception-cleanup paths). `signal._inherited`'s walk up the page tree is never reached because pikepdf copies inherited `/Resources` onto each page when it opens a file; the test checks the behaviour anyway.

### Public Signal API instead of private helpers (2026-10-19, `feature/signal-api`)
Tests, X4/X5, `evaluation/exposure.py` and `corpus/manifest.py` reached into `signal._walk`, `_operands`, `_positions`, `_format`, `_decimals`, `_write_back` and `_save`. How it was replaced (DECISIONS.md C10):
- **Reading:** `signal.signal_values(pdf)` returns a frozen `SignalValue` per value in walk order (index, operator, operand position, k, chain link, the written `Decimal`, its float value, the page-point position).
- **Rewriting:** `signal.rewrite_signal(pdf, fn)` replaces each operand by `fn(value)` (None keeps it; a float is written with the C7 step; a `Decimal` exactly), through the same write step as `split` and `inject`. The leaker of the tests and X4/X5 is now `rewrite_signal(pdf, lambda v: format_operand(v.value, d))`.
- **C7 helpers:** `_decimals` and `_format` became the public `decimals_for` and `format_operand` (no private aliases).
- **Checked:** every caller gives the same results as before on all nine corpus documents (`exposure.measure`, the manifest's `describe`, rounding to 0–3 decimals, `split`, `inject`; compared stream by stream, since qpdf's /ID changes with the time), `corpus/manifest.json` regenerates unchanged, and new tests in `test_signal.py` cover the API.

### Continuous integration (2026-10-19, `feature/ci`)
How (DECISIONS.md F11): three GitHub Actions workflows. `lint.yml` runs the pre-commit hooks on every push; `ci.yml` runs pytest's fast tier, the CMake build and `ctest -L fast` in the dev container on every push that touches more than documentation; `nightly.yml` runs the slow tiers, `evaluation/run.py --quick` and `scripts/coverage.py` at 03:00 UTC when `main` has moved since the last nightly run, and keeps the reports for 7 days. The dev image is built by a composite action (`.github/actions/dev-image`) with its layers in the GitHub Actions cache, so OpenFHE is compiled only after a Dockerfile change. `scripts/ci.sh fast|nightly` holds the steps, so `./dev sh scripts/ci.sh fast` reproduces a CI run locally.
