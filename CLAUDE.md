# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository. Area-specific guidance loads from `engine/CLAUDE.md`, `middleware/CLAUDE.md`, `evaluation/CLAUDE.md` and `corpus/CLAUDE.md` when working there.

## Project

Traitor tracing for PDF documents. Decryption with a lattice scheme leaves a personal spread-spectrum watermark in the document's layout coordinates. Each user holds a personalized secret key `s_i = s + g_i`, where `g_i` lies in the nullspace of the public key. Decrypting with it gives the plaintext plus the user-specific noise `-<e1, g_i>/Δ`, and that noise is the watermark. The core is written in C++17 on top of **OpenFHE**, using its `DCRTPoly` ring arithmetic and the MP12 trapdoor utilities in `lattice/trapdoor.h`.

**`docs/PIC.pdf` is the spec** ("Natively Embedding Spread-Spectrum Watermarks via Approximate Lattice Decryption"). It is tracked in git (since `e109a0c`). Section and equation numbers in code comments refer to it. It is 29 pages: read it with the Read tool's `pages` parameter, or extract the text with `uv run python -c "import pymupdf; print(''.join(p.get_text() for p in pymupdf.open('docs/PIC.pdf')))"`. §4: the Approximate PKE scheme (Eqs 1–3); §5: Signal/Syntax split and the broadcast payload; §6: tracing and collusion bounds; §7: parameterization; §8: implementation architecture; Appendix A: proofs.

## Documents to keep current

- **`docs/DECISIONS.md`**: every design decision, with its reasons and the rejected alternatives (referenced as A1, C2, … in code comments). Add or update an entry whenever a decision is made.
- **`docs/THREAT_MODEL.md`**: actors, guarantees, what a leaker can do, trust assumptions, out of scope. Update it in any change that moves one of its lines.
- **`docs/TESTS.md`**: what every test and C++ check does. Update it in the same change that adds, removes or renames a test.
- **`docs/EVALUATION.md`**: the evaluation report; update it when a re-run changes conclusions.
- **`docs/PAPER_CORRECTIONS.md`**: the complete list of corrections the paper needs; never edit `PIC.pdf`.
- **`docs/dev-logs/`**: development records (DECISIONS.md F12), history and reasoning, never shipped (no wheel contains `docs/`, the Docker build excludes `docs/dev-logs/`). Where a log disagrees with the docs or the code, the docs and the code are right.

## Build & test

Two environments give identical results (stores and payloads are interchangeable):

- **The dev container (the reference, DECISIONS.md F1):** `./dev` opens a shell in it (`./dev <cmd>` runs one command; `./dev --build` rebuilds the image after Dockerfile changes). OpenFHE 1.5.1 built from source in `/opt/openfhe` (static and shared), venv `/opt/venv` always active, runs as the host user with the repo at the same absolute path. The entrypoint runs `uv sync --all-packages` on every start (rebuilding `ldw-engine` after C++ edits). Personal mounts go in the git-ignored `docker/compose.override.yaml` (template: `docker/compose.override.example.yaml`), which `./dev` adds automatically. All container files are in `docker/`; the build context is always the repo root. Runtime image: `docker build -f docker/Dockerfile --target runtime -t ldw .`, then `docker run --rm -u "$(id -u):$(id -g)" -v "$PWD":/data ldw <command>`.
- **The host:** OpenFHE must be installed system-wide (`find_package(OpenFHE)`); the engine then links it shared.

All generated output goes under the git-ignored `build/`: C++ builds in `build/host` (host) or `build/container` (container), so the CMake caches never mix; host wheel builds in `build/wheel/` (the container uses `~/.cache/ldw-engine-build` via `SKBUILD_BUILD_DIR`).

```bash
uv sync --all-packages                     # build ldw-engine (scikit-build-core) + install ldw and dev tools
uv run pytest                              # fast Python tier: engine/python/tests + middleware/tests
cmake -S engine -B build/host && cmake --build build/host -j   # C++: engine, tests, end_to_end (Release by default)
ctest --test-dir build/host --output-on-failure                # the engine's test executables
uv run python scripts/coverage.py          # coverage of the engine and middleware (--all: slow tiers too)
uv run python scripts/check_docs.py        # the documents against the code (tests in TESTS.md, DECISIONS ids, X labels)
./dev sh scripts/ci.sh fast                # what CI runs on every push (nightly, wild: the other jobs)
uv run pre-commit run --all-files          # lint/format (only sees files git knows about)
```

- The host `.venv` is managed by uv (it has no `pip`). Inside the container `uv` uses `/opt/venv` (`UV_PROJECT_ENVIRONMENT`), never the host's `.venv`.
- Add a dependency with `uv add --package ldw <pkg>` (or `--package ldw-engine`, or `--dev`); `uv.lock` pins everything.
- CMake options: `BUILD_ENGINE_TESTS` (default ON, OFF in wheel builds), `BUILD_EXAMPLES`, `LDW_BUILD_PYTHON` (the module in a plain CMake build), `LDW_OPENFHE_STATIC` (default from the environment variable; ON in the container), `LDW_COVERAGE`.

**Tests (DECISIONS.md F6, F8, F9):** module tests next to the code (one file per module, shared fixtures in one place, no monolithic test); `docs/TESTS.md` describes each.
- **Tiers:** pytest's `slow` marker is excluded by default (`--strict-markers`, `xfail_strict = true`): `uv run pytest` is the fast tier (about 15 s), `-m slow` the slow one (about 70 s), `-m ""` everything. CTest: `ctest -L fast` (five areas, about 2 s) and `ctest -L slow` (`test_statistics`, about 60 s); every test process runs with `OMP_NUM_THREADS=1`. Mark a test slow when it takes more than about a second.
- **Test rings:** N = 2048 with Δ = 1.815e12 (`kSmallScale`, `SMALL_CONFIG`), calibrated like production to σ_w = 0.05 pt (F9; the former Δ = 2^40 misrounded a key slot with probability 9e-7). Derive σ-dependent bounds at 0.05.
- **Statistical checks:** OpenFHE's randomness cannot be seeded, so every statistical bound is derived for a false-failure probability of at most 1e-7 per assertion (z = 5.33), with a comment giving the distribution. Use the helpers (`middleware/tests/stat_bounds.py`, `engine/tests/test_util.hpp`). A watermark slot is Gaussian given e1 with a χ²_{2ℓ} variance (kurtosis 3(1 + 1/ℓ), heavier tails): use `max_abs_bound`, not a fixed multiple of σ. Seeded simulations are deterministic and need no bound.
- **CI (F11):** `lint.yml` (every push), `ci.yml` (fast tiers in the dev container; pushes that touch more than `docs/**` and `*.md`), `nightly.yml` (slow tiers, `evaluation/run.py --quick`, coverage; 03:00 UTC when `main` moved), `wild.yml` (wild corpus `small`, Mondays). Steps live in `scripts/ci.sh`. Not in CI, run by hand when relevant: the full evaluation (see `evaluation/CLAUDE.md`), `evaluation/scale.py`, the lattice estimator, corpus regeneration.

## Rules that apply everywhere

- **The engine is not thread-safe.** OpenFHE fills process-wide caches lazily and without locks; two engines with different rings hung intermittently from two threads. Use engines from one thread at a time; the Python bindings keep the GIL held. Read `docs/TODO.md` ("Thread safety") before adding any parallelism.
- **Namespace:** everything is in `ldw`; `lbcrypto` has its own `PublicKey` and `Ciphertext`, so never put `using namespace lbcrypto` at global scope next to engine types.
- **Sign convention:** follow §4 (`b = <a,s> + e0`, decrypt as `c1 - <c0,s_i>`). The CKKS background in §2.4 uses `b = -a·s + e`; do not use it.
- **Accusation is per trace (A15):** the threshold `TraceThreshold` = D·√(2 ln(n/ε)) bounds false accusations by ε for any leak, coalition size or number of values, **given that OpenFHE's sampler meets its specification**, which is measured, not proven (THREAT_MODEL.md). Never call it exact without that assumption. `AccusationThreshold` is only the a-priori estimate, for planning.
- **Security invariants of the middleware** (details in `middleware/CLAUDE.md`):
  - Written precision (C7): a copy writes each value with its class's matched decimals (step between ~1e-6 and 0.001 pt). A step below ~1e-9 pt, or publishing the raw `decrypt_signal` doubles, makes the user key recoverable.
  - File writes (C11): only the latest, reachable objects are written, never an earlier revision or an orphan (they can hold the clean coordinates).
  - Payloads: `Payload.verify` (the Ed25519 signature, D8) must run before any lattice decryption; the GCM tag alone lets any recipient forge a payload and leak their key.
- **A change updates everything it touches (the user, 2026-12-09):** a new feature or decision updates, in the same piece of work, the code, the tests, the docs and the experiments it affects. Port every experiment to the new behaviour, never pin one to the old (a rerun must measure what ships), and mark the published numbers it changes as measured before it until the rerun.
- **Wild corpus PDFs:** never commit or redistribute them (Common Crawl and Digital Corpora terms); reports hold identifiers and aggregates only.

## Parameters (paper §7, as implemented)

- **Ring and modulus:** N = 2^15, gadget base b = 2^10, q ≈ 2^58 on a **single 64-bit RNS limb**. Keeping q < 2^64 is a core design goal: no CRT, no multi-limb arithmetic.
- **Width:** the paper's ℓ = 6 is the number of gadget digits (⌈58/10⌉). OpenFHE's MP12 ring trapdoor adds 2 columns, so `a`, `c0`, `s_i` and `e1` have width 8.
- **Error width:** σ_err = 3.19 (HE Standard) for s, e0, u, e1, e2 and the trapdoor R; OpenFHE's preimage sampler uses its own SIGMA ≈ 4.578 for c and `SPECTRAL_BOUND` (DECISIONS.md A29).
- **Watermark size:** σ_w = 0.05 pt, so that 3σ ≤ 0.15 pt (Eq 12), measured on the decoded coordinates. The default Δ = 1.136e14 is calibrated empirically (slot σ at Δ = 1 is 5.67e12 ± 1%); the largest shift over 16,384 slots is about 5σ ≈ 0.25–0.29 pt. Recalibrate with `CalibrateScale` if N, the gadget base or σ changes.
- **Security (lattice estimator, A22, EVALUATION.md):** encryption and the MP12 trapdoor stay above 128 bits down to N = 4,096 (the binding constraint); the public key down to N = 256; key recovery from published copies down to dimension 2,048 at every rounding, with the attacker's best m ≥ 4n equations (233 bits at 1e-6 pt, only 130 at the 1e-9 pt floor). `evaluation/security_estimate.py` reruns it in the `sagemath/sagemath` image.
- **No-wrap (Eq 14):** |value| ≤ q/2/Δ − 1 ≈ 1267 pt. A3 (1191 pt) fits; coarse offsets (C3) handle anything larger.
- **Measured at N = 2^15:** σ_g ≈ 2.7e7; coefficient-domain user noise ≈ 4.5e10 RMS (about 1.4e3 with the master key at N = 2048); about 2.4 MB per ciphertext block or public key (9 polys × 256 KB). Times (medians of X16, EVALUATION.md; Release, noisy under WSL2; one thread – default 12 threads): KeyGen ≈ 1.1–0.9 s, Setup ≈ 0.12–0.21 s, Encrypt ≈ 65–89 ms, Decrypt ≈ 8–13 ms, `ExpectedWatermark` ≈ 11–16 ms; OpenMP threading slows every operation but KeyGen.

## Corrections the paper needs

`docs/PAPER_CORRECTIONS.md` is the complete list. The ones that matter when reading the paper next to the code:
- **Eq 1** applies Δ twice; **Eq 13** misses the slot factor √(N/2) and uses the digit count instead of the width: Δ = N√(ℓ/2)σ_err σ_g/σ_w with ℓ = 8, which matches the calibrated 1.136e14.
- **Eqs 7 and 11** omit the minus sign of Eq 3 (the traitor's score would come out negative).
- **§4.1 / §8.1:** a is not uniform (a₀ = 1, gadget part pseudorandom); the modulus is 58-bit, not 50; a, c₀ have ℓ = k + 2 = 8 polynomials and a block 9. **§2.5** describes MP12's statistical instantiation; OpenFHE uses the computational one, Ā = [1, â], which is the "+2".
- **§6.2 / Eq 9** equates a standard deviation with the signal: with the per-trace threshold δ* ≈ σ_w√(12M)/z (≈ 2.1 pt for PIC.pdf, not 11.7). **§6.3 / Eq 25** becomes the per-trace sub-Gaussian bound (no C_B, no c_max), stated with its sampler assumption; the a-priori estimate has C_B = √(2(1 + 1/ℓ)) ≈ 1.5.
- **Security gaps the paper must add:** published decryptions leak the key unless rounded (C7) and unless payloads are signed (D8).
- **Coalitions (item 31, found 2026-12-09):** ℓ + 1 = 9 recipients recover e1 from their keys and the public c0 (⟨c0, s_i − s_j⟩ centered mod q is ⟨e1, g_i − g_j⟩ exactly), hence the clean plaintext. Every collusion bound (c\*, A14) holds only below that size or against coalitions that only combine copies, and only for plain averaging: noise of RMS ρσ_w added to the average caps them at about √M/(zρ) (item 32, EVALUATION.md X3b).
