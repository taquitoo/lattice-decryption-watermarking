# Tests added by the coverage pass (Charlie), and what to review

Written 2026-10-23, after the critical review of the merged suite (`../critic-review-2026-10-23/`). The full list, with the B-items each test covers and its derived bounds, is in `COMPARISON.md`, section (b). This file groups those tests by how much they still deserve a human look.

## Already corrected by the critical review (re-checked; no further action unless you want to see the fix)

| Test | Problem found | Finding |
|---|---|---|
| `test_tracing`: concentrated residual, S/D std 1 | The same 4 slots in every record made the scores dependent: about 3.6e-5 per run | C-E1 |
| `test_config`: CalibrateScale ratio; Eq 13 against the calibrated Δ | Symmetric window on a ratio whose denominator is one calibration (≈ 6e-7) | C-E2 |
| `test_tracing` / `test_bindings`: estimate against τ | Single-block derivation in the comments (multi-block gap; see TODO.md) | C-E3 |
| `test_scheme`: copied keys keep their allocators | Could not detect an allocator-less key | C-E4 |
| `test_scheme`: no-wrap message | The value in the message was never checked | C-E11 |
| χ² windows in `test_tracing`, `test_statistics`, `test_scheme` | Slightly over 1e-7 per side | C-E7 |
| `test_payload`: the payload carries nothing in clear | A 4-byte search pattern matched by chance (6e-5 per run) | C-M1 |
| `test_broadcast`: dither offsets not stored | Could not detect stored offsets | C-M3 |
| `test_store`: umask 077 case | Umasks that never strip owner bits could not catch a missing chmod | C-M4 |
| `test_trace`: accused best first | Passed with nobody accused; did not tell sorting by margin from sorting by score | C-M7 |
| `test_signal`: no private signal name | Missed `from … import _x` forms | C-M12 |

## Recommended for your own review (core guarantees or long derivations; the critics found them correct)

| Test | Why it matters |
|---|---|
| `test_tracing`: brute-force s‖Lᵀw‖/⟨w, w⟩ (now one and two blocks) | It is the only check of A15's closed form against the definition, and it caught the multi-block bug |
| `test_tracing`: offsets centered and `OffsetSigma == SPECTRAL_BOUND` | The guard for A15's assumption that the sampler meets its specification |
| `test_tracing`: noise narrows D | Delta-method bound (about 27%); it is the basis for the δ\* claim |
| `test_tracing`: untraceable at M = 2 | A rigorous bound by Cauchy–Schwarz, worth a second pair of eyes |
| `test_client`: signature checked before any lattice decryption | D8's security ordering; it relies on instrumenting the engine |
| `test_store`: concurrent `add_user` in two processes (slow) | D6's exclusivity under real concurrency |
| `test_serialization`: header byte flips and the 300-flip fuzz | A17/A23 hardening |
| `test_statistics` (slow): tail beyond 0.15 pt, kurtosis 3(1 + 1/ℓ), production recalibration | Long statistical derivations at production size |
| `test_calibration` (slow): the coalition member spread | Backs the c\*/4 margin (A14) |

## Straightforward (exact or error-path checks; low risk)

Everything else in `COMPARISON.md` (b):
- configuration edges and defaults;
- key shapes, a₀ = 1, ⟨a, g⟩ = 0;
- block edges;
- re-serialization, header layout and mismatch messages;
- binding types, properties and stubs;
- Signal traversal rules, units, chain resets, offsets, precision constants, immutability and round trips;
- payload layout, magics, versions and signature regions;
- credential layout;
- store ids, modes and document files;
- client determinism;
- dither defaults and limits;
- trace result fields;
- CLI options.
