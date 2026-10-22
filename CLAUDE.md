# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Traitor tracing for PDF documents. Decryption with a lattice scheme leaves a personal spread-spectrum watermark in the document's layout coordinates. Each user holds a personalized secret key `s_i = s + g_i`, where `g_i` lies in the nullspace of the public key. Decrypting with it gives the plaintext plus the user-specific noise `-<e1, g_i>/Δ`, and that noise is the watermark. The core is written in C++17 on top of **OpenFHE**, using its `DCRTPoly` ring arithmetic and the MP12 trapdoor utilities in `lattice/trapdoor.h`.

**`docs/PIC.pdf` is the spec** ("Natively Embedding Spread-Spectrum Watermarks via Approximate Lattice Decryption"). It is tracked in git (since `e109a0c`). Section and equation numbers in code comments refer to it. It is 29 pages: read it with the Read tool's `pages` parameter, or extract the text with `uv run python -c "import pymupdf; print(''.join(p.get_text() for p in pymupdf.open('docs/PIC.pdf')))"`. Where to find what:
- §4: the Approximate PKE scheme (Setup, UserKeyGen, Encrypt, Decrypt; Eqs 1–3)
- §5: Signal/Syntax split and the broadcast payload
- §6: tracing and collusion bounds
- §7: parameterization
- §8: implementation architecture
- Appendix A: proofs

## Build & test

Two environments work and give identical results (stores and payloads are interchangeable):

- **The dev container (the reference, DECISIONS.md F1):** `./dev` opens a shell in it (`./dev <cmd>` runs one command; `./dev --build` rebuilds the image after Dockerfile changes). It has OpenFHE 1.5.1 built from source in `/opt/openfhe` (static and shared), the venv at `/opt/venv` always active, vim, ripgrep and tree, and runs as the host user with the repo mounted at the same absolute path. The entrypoint runs `uv sync --all-packages` on every start (rebuilding `ldw-engine` after C++ edits). Personal mounts (vim config, gitconfig) live in the git-ignored `docker/compose.override.yaml` (template: `docker/compose.override.example.yaml`), which `./dev` adds automatically. All container files are in `docker/` (`Dockerfile`, its `Dockerfile.dockerignore`, `compose.yaml`, `dev-entrypoint.sh`); the build context is always the repo root. The runtime image: `docker build -f docker/Dockerfile --target runtime -t ldw .`, then `docker run --rm -u "$(id -u):$(id -g)" -v "$PWD":/data ldw <command>`.
- **The host:** OpenFHE must be installed system-wide (`find_package(OpenFHE)`); the engine then links it shared.

The same commands work in both. All generated output goes under the git-ignored `build/`: C++ builds in `build/host` (host) or `build/container` (container), so the CMake caches never mix; host wheel builds in `build/wheel/` (the container uses `~/.cache/ldw-engine-build` via `SKBUILD_BUILD_DIR`); pytest and ruff caches too.

```bash
uv sync --all-packages                     # build ldw-engine (scikit-build-core) + install ldw and dev tools
uv run pytest                              # all Python tests: engine/python/tests + middleware/tests
uv run ldw --help                          # the command line tool
cmake -S engine -B build/host && cmake --build build/host -j   # C++: engine, tests, end_to_end (Release by default)
ctest --test-dir build/host --output-on-failure                # the engine's test executables
uv run python scripts/coverage.py          # coverage of the engine and middleware (--all: slow tiers too)
./dev sh scripts/ci.sh fast                # what CI runs on every push (nightly: the slow tiers too)
```

- The `.venv` (host) is managed by uv (it has no `pip`); `uv run` uses it without activation. Inside the container `uv` uses `/opt/venv` (`UV_PROJECT_ENVIRONMENT`), never the host's `.venv`.
- `uv.lock` pins every Python dependency. Add one with `uv add --package ldw <pkg>` (or `--package ldw-engine`, or `--dev`).
- CMake options: `BUILD_ENGINE_TESTS` (default ON, OFF in wheel builds), `BUILD_EXAMPLES`, `LDW_BUILD_PYTHON` (build the module in a plain CMake build; Python and pybind11 come from the active venv or the repo's `.venv`), `LDW_OPENFHE_STATIC` (default from the environment variable of the same name; ON in the container), `LDW_COVERAGE` (gcov instrumentation, used by `scripts/coverage.py`).

Every design decision, with its reasons and the rejected alternatives, is in **`docs/DECISIONS.md`** (referenced as A1, C2, … in code comments). Add or update an entry whenever a decision is made.

**`docs/THREAT_MODEL.md`** states the actors, the guarantees, what a leaker can do, the trust assumptions (the store: which file breaks which guarantee) and what is out of scope. Update it in any change that moves one of its lines.

Tests are module tests next to the code they test (DECISIONS.md F6): one file per module, shared fixtures and helpers in one place, no monolithic test.

- **C++ (`engine/tests/`):** one plain executable per area, each registered with CTest under the area's name with a tier label (60 s timeout for `fast`; exit 0 when all its checks pass), sharing `test_util.hpp` (`Check`, `Finish`, `SmallConfig()`, vector helpers). Each builds its own fixture at N = 2048, Δ = 2^40 (σ_w ≈ 0.08), except `production` and `statistics`. The fast ones take about 10 s in total (`tracing` about 5 s); `ctest -j` runs them in parallel processes (safe: the engine is single-threaded per process).
  - `test_config`: each bad `PKEConfig` field is rejected; `CalibrateScale` gives σ_w = 0.05 pt over 8 fresh records, within the derived bound (about ±14%: the calibration itself measures only one record of 1,024 slots); a target σ ≤ 0 is rejected.
  - `test_statistics` (slow): at production parameters, 24 users and 30 records: σ_w = 0.05 pt within 1% + sampling, innocent scores spread as √((1 + 1/ℓ)/M), innocent S/`TraceDeviation` has std 1 and its maximum stays under the sub-Gaussian bound, every leaker scores 1.
  - `test_scheme`: the key path (the 32 key slots round exactly), the signal path (master-key baseline, small non-zero watermark), blocking into 3 ciphertexts, `Encrypt` input limits, a signal length that does not match its block count.
  - `test_tracing`: residual = `ExpectedWatermark`; the leaker scores highest; every component of the offsets g_i has std `OffsetSigma` (the guard for A15's sampler assumption); over 30 records innocent S/`TraceDeviation` has std 1 for a leak and for a random residual; `TraceThreshold` = D·√(2 ln(n/ε)); the a-priori `AccusationThreshold` is within 25% of it on a clean leak; `TraceScores` + `TraceThreshold` (ε = 10⁻⁷) accuse only a single leaker and exactly a 3-member averaging coalition; `TraceScores`, `TraceDeviation` and `TraceThreshold` reject bad inputs.
  - `test_serialization`: every type round-trips bit-identically into a second engine; wrong type, ring (N = 4096), width (base 2^15), truncated and impossible-size blobs are rejected; the parameters block rejects base 2^11 (same width) both ways and ciphertexts and records from another Δ, while keys load across Δ; with forged matching parameters the ring and width checks still fire; every type rejects another type's tag and another format version; σ and q mismatches are named; a coefficient equal to q is rejected; 20 shapes load through the bounded template cache.
  - `test_production`: N = 2^15 defaults: width 8, σ_w within 10% of 0.05 pt, the no-wrap bound covers A3, decryption = values + expected watermark.
- **Python (pytest, N = 2048, about 10 s for the fast tier):** `engine/python/tests/test_bindings.py` (the `ldw_engine` API), `engine/python/tests/test_calibration.py` (slow: 200 users × 75 records at N = 2048; the innocent spread is √((1 + 1/ℓ)c/M) and false accusations at ε = 10⁻² stay within a Poisson bound around that model; about 3 min) and `middleware/tests/`, one file per `ldw` module: `test_signal.py` (traversal rules, units, chains, XObjects, offsets, precision, unreadable instructions, operands written exactly, `signal_values` and `rewrite_signal`), `test_payload.py` (format, versions, each parser error, tampering, recipient forgery, a wrong Syntax key), `test_credential.py`, `test_store.py` (file and directory modes under umask 000 and 022, writable stores refused, reopening, user ids, planted symlinks, a second or concurrent `add_user`, listing users without loading keys, batches, pre-signing stores), `test_client.py` (exact Syntax, watermark size, per-user copies, wrong keys, a credential from a store with other parameters), `test_broadcast.py` (dither, which now gets the leaker accused after rounding; empty documents), `test_trace.py` (single leaker, coalition without a coalition size, stripped id, rounding to the grid with no innocent accused, the operand-domain identity and its threshold as the rescaled engine bound, identical results for any batch size, one batch of keys at a time, a leak accusing in two candidate documents, a store without users), `test_cli.py` (also the report's forms, the private `add-user -o` credential and `python -m ldw`), `test_corpus.py`, and `test_stat_bounds.py` (the statistics helpers). `conftest.py` holds the small store, the standard document, payload and copies (module-scoped: each test file gets its own store), PDF builders and `round_operands`.
- **The corpus (`corpus/`, DECISIONS.md F7):** nine real PDFs (pdfLaTeX, XeLaTeX with CJK, LuaLaTeX A0, LibreOffice, Chromium, ReportLab with whole-number coordinates over two blocks, a Ghostscript re-distill, slides re-rendered by cairo with the font size in `Tm` so that `Td` operands have units k = 8–40 pt, an image-only scan) with their sources and `corpus/manifest.json`. `middleware/tests/test_corpus.py` checks each against the manifest (hash, Signal count, units k, offsets, chains, fingerprint), re-injects it, and traces a leaked copy. Regenerate only after changing a source: `docker compose -f docker/compose.yaml --profile corpus run --rm corpus` (the `ldw-corpus` image, about 2.5 GB, Debian because Ubuntu's Chromium is a snap), then `uv run python corpus/manifest.py` and review the manifest diff. After an intended traversal change, rerun `corpus/manifest.py` only.
- **Tiers (DECISIONS.md F8):** pytest's `slow` marker is excluded by default (`addopts` in `pyproject.toml`): `uv run pytest` is the fast tier (about 10 s), `uv run pytest -m slow` the slow one (about 3 min, mostly the calibration test), `-m ""` everything. CTest labels: `ctest -L fast` (the five areas, about 10 s) and `ctest -L slow` (`test_statistics`: production-size statistics over 30 records, about 35 s, 600 s timeout). Mark a test slow when it takes more than about a second.
- **Statistical checks (DECISIONS.md F9):** OpenFHE's randomness cannot be seeded, so every statistical bound is derived for a false-failure probability of at most 1e-7 per assertion (z = 5.33), with a comment giving the distribution. Helpers: `middleware/tests/stat_bounds.py` (`Z`, `rel_std_of_std`, `slot_kurtosis`, `slot_tail`, `max_abs_bound`; tested in `test_stat_bounds.py`) and `engine/tests/test_util.hpp` (`TwoSidedZ`, `RelStdOfSampleStd`, `SlotKurtosis`). A watermark slot is Gaussian given e1 with a χ²_{2ℓ} variance, so its kurtosis is 3(1 + 1/ℓ) and its tails are heavier than a Gaussian's: use `max_abs_bound`, not a fixed multiple of σ. Seeded simulations are deterministic and need no bound.

`engine/examples/end_to_end.cpp` (target `end_to_end`, built unless `BUILD_EXAMPLES=OFF`) is a runnable walkthrough at production parameters: keys, `c_key`/`c_sig`, a user decryption, and tracing a leaked copy with `TraceScores`. Keep it compiling when the API changes; it is not run by CTest.

CMake notes:
- Single-config builds default to `Release`. Without that, our code would compile at -O0; only the prebuilt OpenFHE libraries are optimized.
- Our targets build with `-Wall -Wextra`, and OpenFHE's headers are `SYSTEM` includes so they don't add warnings.
- `compile_commands.json` is exported.
- `engine/CMakeLists.txt` is the project's only CMake file: library, test, examples and the Python module (scikit-build-core builds it directly for the wheel).
- The engine target links the imported targets `OPENFHEpke` and `OPENFHEcore`, or their `_static` variants with `LDW_OPENFHE_STATIC` (binfhe comes transitively), plus `OpenMP::OpenMP_CXX`.
- It defines `MATHBACKEND=${OpenFHE_BACKEND}` to match the installed OpenFHE.
- OpenFHE's imported targets don't carry include dirs, so the engine target lists them explicitly.
- OpenFHE's config sets `OpenFHE_*` variables (mixed case); `OPENFHE_*` is empty.

Lint/format runs through pre-commit (`uv run pre-commit run --all-files`; it only sees files git knows about): clang-format for C/C++, ruff and ruff-format for Python, plus whitespace and YAML checks.

CI (GitHub Actions, DECISIONS.md F11): `lint.yml` (pre-commit, every push), `ci.yml` (fast pytest tier, CMake build, `ctest -L fast` in the dev container; every push that touches more than `docs/**` and `*.md`) and `nightly.yml` (slow tiers, `evaluation/run.py --quick`, coverage; 03:00 UTC, only when `main` moved since the last nightly run; reports kept 7 days). The steps live in `scripts/ci.sh`: `./dev sh scripts/ci.sh fast` (or `nightly`) reproduces a run locally. The dev image is built by `.github/actions/dev-image` with its layers in the Actions cache, so OpenFHE is compiled only after a Dockerfile change. Not in CI, run by hand when relevant: the full evaluation (X7 alone ~45 min), `evaluation/scale.py`, the lattice estimator, corpus regeneration.

## Engine architecture (current code)

`engine/` builds the `crypto_engine` static library from `src/engine.cpp` (the scheme) and `src/serialization.cpp`. Everything is in namespace `ldw` (Lattice Decryption Watermarking). The namespace is needed because `lbcrypto` has its own `PublicKey` and `Ciphertext`, so never put `using namespace lbcrypto` at global scope next to engine types.

**The engine is not thread-safe.** OpenFHE fills process-wide caches lazily and without locks, and two engines with different rings hung intermittently when used from two threads. Use engines from one thread at a time. `docs/TODO.md` ("Thread safety") records the full investigation; read it before adding any parallelism.

- **Keys:**
  - `Setup()` returns `{PublicKey, MasterSecretKey}`. `TrapdoorGen` produces `a` (1×ℓ) and the trapdoor `T`, `s` (ℓ×1) comes from the narrow Gaussian, and `b = <a,s> + e0`.
  - `UserKeyGen` samples `g_i` with `GaussSamp` for a zero syndrome, so `a·g_i = 0` exactly, and returns `s_i = s + g_i`.
- **All plaintexts are in the slot domain:** N/2 real values per ciphertext, CKKS-encoded.
  - `Encode` computes the inverse canonical embedding with OpenFHE's `DiscreteFourierTransform::FFTSpecialInv`. Coefficient `i` holds Re(z_i) and coefficient `i+N/2` holds Im(z_i), each × Δ. `Decode` inverts it.
  - Slot k is the polynomial evaluated at ζ^(5^k). This was verified against a naive evaluation.
  - The constructor calls `DiscreteFourierTransform::Initialize(M, N/2)`, which fills a static, process-wide cache.
- **One block:**
  - `Encrypt(pk, values ≤ N/2)` returns `{Ciphertext, EncryptionRecord{e1}}`. The record is broadcaster-only.
  - `DecryptKey` (Eq 4) rounds each slot and returns `int64_t` values. Use it for the bytes of K.
  - `DecryptSignal` (Eq 5) returns the doubles `m + w_i`. Use it for layout coordinates.
  - `ExpectedWatermark(record, usk_j, msk)` returns `−<e1, g_j>/Δ` decoded to slots, deriving `g_j = s_j − s` from the master key.
- **A whole document:** `EncryptSignal` / `DecryptSignal` / `ExpectedWatermark` also have overloads that take a `SignalCiphertext` / `SignalRecord` (`{length, blocks}`). They split into D = ⌈length/(N/2)⌉ blocks and return exactly `length` values.
- **Tracing:**
  - `TraceScores(leakedResidual, signalRecord, users, msk)` returns S_j = <w_leak, w_exp,j>/<w_leak, w_leak> for each user. It is about 1 for a single leaker, and also about 1 for each member of an averaging coalition; innocent users get about N(0, (1 + 1/ℓ)c/M).
  - **Accusation (A15, revised 2026-10-22):** `TraceThreshold(residual, record, n, ε)` = D·√(2 ln(n/ε)) (one-sided), with D = `TraceDeviation(residual, record)` = s‖Lᵀw‖/⟨w, w⟩, s = `OffsetSigma()` (= `SPECTRAL_BOUND`, also what `UserKeyGen` samples with) and L the map g ↦ −Re σ(⟨e1, g⟩)/Δ (closed form via `Embed`, ℓ embeddings per block). Given the record and the leak, an innocent score is sub-Gaussian with parameter D because the offsets are MP12 discrete Gaussians, so P(any innocent accused) ≤ ε for any leak, coalition size or number of values. D is the parameter of `TraceScores(v)` for *any* v, so rescaled scores of a transformed residual take the same factor. **Assumption:** this holds given that OpenFHE's sampler meets its specification, which is measured, not proven (A15, THREAT_MODEL.md); never call it exact without that.
  - `AccusationThreshold(M, n, ε, cMax)` = √(2 ln(n/ε))·√((1 + 1/ℓ)cMax/M) is only the a-priori estimate of that threshold (a method, it needs ℓ), for planning: the M a document needs, c\* = M/(2(1 + 1/ℓ) ln(n/ε)), where about half a coalition's members are caught (their mean score meets the threshold), and c\*/4, up to which every member is (a member's score spreads around 1 with std ≈ √((1 + 1/ℓ)(c − 1)/M); Eq 26/27's margin, A14): ≈ 34 for PIC.pdf (n = 3), ≈ 480 for the paper's example. For a pure average, members' scores sum to exactly c, so below 1 at least one member is always accused.
- **Configuration:**
  - The constructor validates `PKEConfig` and throws `std::invalid_argument` for any of: `M ≠ 2N`, N not a power of two, `numTowers ≠ 1`, `bitSize` outside (log₂M, 60], a base that isn't a power of two, `sigma ≤ 0`, `balanced`, or `scale ≤ 0`.
  - `Width()` gives ℓ = ⌈log₂q / log₂base⌉ + 2. `Setup` checks that OpenFHE's trapdoor agrees.
  - `CalibrateScale(config, σ_target = 0.05)` measures σ_w at Δ = 1 and returns the Δ for the target. It takes about 1–2 s at N = 2^15; use it whenever N, the base or σ differ from the defaults.
- **Input limits:** `Encode` rejects more than N/2 values and any |value| > `MaxAbsValue()` (the no-wrap bound). The error names the offending index and value.
- **Serialization:**
  - `engine.Serialize(obj)` produces a byte string: a type tag, `kFormatVersion` (2), the parameters block (`EngineParams`: N, q, base, σ, Δ) and a cereal binary archive. `ldw::Serialize(obj, params)` is the same with explicit parameters (the Python objects pass the ones they carry). It works for `PublicKey`, `UserSecretKey`, `MasterSecretKey`, `Ciphertext`, `SignalCiphertext`, `EncryptionRecord` and `SignalRecord`.
  - `engine.Deserialize<Type>(bytes)` checks:
    - the type tag and format version
    - the parameters, with `ldw::CheckParams` (A17): keys must match N, q, base and σ; ciphertexts and records also Δ (compared exactly). Base 2^11 has the same width as 2^10, so without this a master key from the other base passed every shape check and issued broken users. The error names the parameter and both values.
    - every matrix's shape (width `Width()`; the trapdoor rows are 1×(ℓ−2))
    - every polynomial's ring params, `EVALUATION` format, and actual data (one tower, N coefficients, the engine's modulus, each coefficient < q)

    It then rebuilds each polynomial on the engine's `m_ringParams` and each matrix with the engine's allocator, and throws `std::invalid_argument` on any failure. Before any of that, `CheckStructure` (A23) compares the blob with cached templates of its shape: every byte outside the coefficients (tags, parameters, every declared size, moduli) must match, so a forged size is rejected before anything is allocated (a 2^26-element declaration is rejected with no memory growth).
  - Blobs are not encrypted at rest; protecting them is the caller's job.
- **OpenFHE `Matrix` gotcha:** `Matrix::operator=` copies the data but not the zero-allocator, and neither does cereal's `load`. A matrix without an allocator throws `std::bad_function_call` at its first arithmetic operation. Build matrices with `EvalZeroAllocator()` and create structs by aggregate construction, never by assigning into a default-constructed struct. Allocators capture the ring params by value, because matrices can outlive the engine.
- **`PKEConfig::balanced` must stay `false`:** `GaussSamp` always uses non-balanced gadget digits. With a balanced trapdoor, `<a, g_i>` is about 5e8 instead of 0 (and balanced also adds a column).
- **Polynomial format:** polynomials are sampled in `COEFFICIENT` format and converted to `EVALUATION` (NTT) for arithmetic. Everything stored in structs is in `EVALUATION`. `Decode` switches to `COEFFICIENT` for centering.
- **Sign convention:** follow §4 (`b = <a,s> + e0`, decrypt as `c1 - <c0,s_i>`). The CKKS background in §2.4 uses `b = -a·s + e`; do not use it.
- **PIC:** `CMAKE_POSITION_INDEPENDENT_CODE` is on so the static engine links into the pybind11 module; the container's static OpenFHE is built PIC for the same reason.

## Python packages (`engine/python/`, `middleware/`; DECISIONS.md B1, B4)

- A uv workspace (root `pyproject.toml`, members `engine` and `middleware`, one `uv.lock`) with two packages:
  - **`ldw-engine`** (`engine/pyproject.toml`, scikit-build-core): the engine's CMake builds the pybind11 module `ldw_engine._native` (`engine/python/module.cpp`, `engine/python/CMakeLists.txt`) and installs it into the `ldw_engine` package (`engine/python/ldw_engine/`). `[tool.uv] cache-keys` lists the C++ sources, so `uv sync` rebuilds after C++ edits; the scikit-build build dir is `engine/build/<wheel tag>` on the host and `~/.cache/ldw-engine-build` in the container (`SKBUILD_BUILD_DIR`).
  - **`ldw`** (`middleware/pyproject.toml`, hatchling, pure Python): depends on `ldw-engine`, pikepdf, cryptography; console script `ldw`. PyMuPDF is only a dev (test) dependency.
- `ldw_engine.Engine(N=, bit_size=, base=, sigma=, scale=)` (keyword-only, defaults = production). Keys, ciphertexts and records are opaque objects (DECISIONS.md B2): `PublicKey`, `MasterKey`, `UserKey`, `Ciphertext`, `SignalCiphertext` (`.length`, `.blocks`), `SignalRecord` (`.length`). Each has `to_bytes()`; `engine.load_public_key / load_master_key / load_user_key / load_ciphertext / load_signal_ciphertext / load_signal_record` turn bytes back into objects through the hardened loaders. Each object remembers the parameters of the engine that made it (`EngineParams`), and every method rejects one whose parameters differ: N, q, base and σ for keys, also Δ for ciphertexts and records (keys survive a recalibrated Δ; DECISIONS.md B2), with the parameter and both values in the error. `decrypt_document` adds that a credential from another store is the likely cause.
  - Methods: `setup`, `user_keygen`, `encrypt` (returns only the `Ciphertext`), `decrypt_key`, `encrypt_signal`, `decrypt_signal`, `expected_watermark`, `trace_scores`, `trace_deviation`, `trace_threshold`, `accusation_threshold` (the a-priori estimate), the `load_*`; static `calibrate_scale`; properties `slot_count`, `width`, `offset_sigma`, `max_abs_value`, `config`.
  - Docstrings document every argument; `ldw_engine/_native.pyi` (with `py.typed`) holds the stubs, and a test keeps them in sync with the module. Update both when the API changes.
  - In the uv workspace the package is an editable install: the Python files (and the stubs) load from `engine/python/ldw_engine/`, the compiled `_native*.so` from the venv.
- `std::invalid_argument` becomes `ValueError`. The GIL stays held (the engine is not thread-safe).
- `uv build --all-packages --wheel` makes both wheels; in the container the engine wheel links OpenFHE statically and needs only libgomp (DECISIONS.md F2).

## Middleware (`middleware/ldw/`, paper §5, §8)

- **`signal.py`** (the core): a deterministic traversal of pages and their Form XObjects (each at its first `Do`) that locates the Signal. The Signal is e, f of `cm` and `Tm`, tx, ty of `Td` and tx of `TD`. It tracks only the *linear* parts of the CTM and the text line matrix, because those stay exact in the Syntax.
  - **Units (C2):** each value is normalized to page points with k = the row norm of the linear map to default user space (× `/UserUnit`).
  - **Text-line chains (C8):** each `Td` is encoded as the running position since the last `BT`/`Tm`/`cm`/`q`/`Q`, so noise does not accumulate down a block. `inject` writes back differences, and `extract` re-accumulates.
  - **Range (C3):** |p| > 1024 gets a coarse offset (a multiple of 1024) in the manifest.
  - **Written precision (C7), a security invariant:** each value is written with a rounding step in [1e-6, 1e-5) page points (`WRITE_STEP`), whatever k. A leaked copy gives linear equations in the user key whose only noise is that rounding; a step below ~1e-9 pt (or publishing the raw `decrypt_signal` doubles) makes the key recoverable. Values with k < 1e-6 stay in the Syntax.
  - `split` (Syntax PDF with zeros, manifest, Signal), `inject`, `extract`, `count`, `chains`, `fingerprint` (D5: SHA-256 of the walk's shape, i.e. stream index, operator, operand index, k and chain link per slot; `FINGERPRINT_FORMAT`), and `read` (one walk: a `Layout` with fingerprint, positions and chains, for the tracer). A mismatched structure raises `ValueError`. Nothing is written into the PDF's metadata.
  - **Reading and rewriting values (C10):** `signal_values` (a frozen `SignalValue` per value: index, operator, operand position, k, chain link `prev`, `written` as a `Decimal`, `value`, `point` in page points), `rewrite_signal(pdf, fn)` (each operand becomes `fn(value)`, called with the original's values: None keeps it, a float is written with the C7 step, a `Decimal` exactly; the same write step as `split` and `inject`), and the C7 helpers `decimals_for(k)` and `format_operand(x, decimals)`. Code outside `signal.py` uses only these, never a `signal._*` name.
- **`payload.py`:** a single binary file (magic `LDWP`, version 2, engine config, doc id, `c_key`, `c_sig`, nonce, `C_syn`, Ed25519 signature). Everything before `C_syn` is AES-GCM associated data; the signature covers every byte before it (D8). The Syntax container is the manifest JSON plus the Syntax PDF.
  - **The signature is what authenticates a payload.** Every recipient knows K, so the GCM tag alone lets any of them forge a payload around a crafted `c_sig`, and one decryption of it, leaked, reveals their key. `Payload.verify` must run before any lattice decryption.
- **`credential.py`:** the user's key file (magic `LDWK`): the broadcaster's Ed25519 public key plus the engine user key (D9). The client takes the verification key only from here.
- **`store.py`:** the broadcaster's directory (D6: every file 0600 and every directory 0700 whatever the umask; each file created once through `_write_private`, a temporary file hard-linked into place, so it never follows a symlink, never overwrites, and is never left truncated; opening refuses a store whose root, `users/` or `documents/` is writable by group or others; user ids are a letter or digit, then letters, digits, `_.-`): `config.json`, `public.key`, `master.key`, `signing.key`, `users/<id>.key` (credentials: `user_ids()`/`user_count()` list them without reading keys, `user_key(id)` loads one, `iter_users(batch_size=64)` yields `(id, UserKey)` batches, and `credential(id)`/`credentials()` return the files; a loaded key is about 2 MB, so never load all of them at once), and `documents/<doc_id>/{signal.rec, original.bin, manifest.json, meta.json}` (every secret is unencrypted, the store is trusted: TODO.md "Store security"); `meta.json` holds the name, count (information only), dither and `fingerprint` `{format, shape}`, and `fingerprints()` rejects a document without a current one (re-encrypt it).
- **`broadcast.py`** `encrypt_document(store, pdf, name, dither=0)` (signs the payload; `dither` = width A in pt of a secret uniform offset per coordinate against rounding to round originals, C9, off by default), **`client.py`** `decrypt_document(payload, credential)` (checks the signature first; then a key slot outside 0–255 or a failed GCM check means a wrong key or tampering), **`trace.py`** `trace_document` (scores users in batches of `batch_size`, so peak memory is about 100 MB + 6 MB × batch_size (measured with 5,000 users: a key is 2 MB on disk, but its credential, blob and object coexist while it loads), and the time grows linearly with the users (110 s for 5,000 at M = 1,908, whatever the batch size), with the thresholds computed once for the total user count; finds the document by `--doc-id`, or the stored documents with the leak's structural fingerprint, D5: one is traced; with k > 1, each is traced at ε/k and the accusing one returned, `NoAccusation` if none accuses, an error if several do; no match is an error; scores the absolute positions and the operand domain, the differences along text-line chains from `signal.chains`, with ε/2 each, E3; reports a copy identical to the original as carrying no watermark).
- **`cli.py`:** `ldw init | add-user | encrypt | decrypt | trace` (also `python -m ldw`). `add-user -o` writes the credential like the store does (0600, refusing an existing file before adding the user) and says it is a secret to deliver confidentially.
- **Text extraction caveat:** a 0.05 pt shift can flip PyMuPDF's space-insertion heuristic next to superscripts ("M −1/2" vs "M−1/2"); the glyphs are identical. Compare text ignoring whitespace when checking the Syntax on real documents.
- **Tracing (§6):** `w_leak = P̃_sig − P_sig` over the extracted (absolute, normalized) values; the score is `TraceScores` (A14), and the threshold is the per-trace `trace_threshold(w_leak, record, n, ε/2)` (A15), in two domains (E3): absolute, and operands via the residual DᵀD·w_leak (D = differences along chains), whose scores and threshold are both rescaled by ‖DᵀDw‖²/‖Dw‖² so a leaker scores ≈ 1. No coalition size is needed (`c_max` is gone from `trace_document` and the CLI). It holds for small documents and concentrated residuals too; `TraceResult.untraceable` (and a CLI line) says when every threshold is ≥ 1, so not even a single leaker could be accused. `e_sys` is not subtracted.
- **Rounding to round originals:** a document with integer coordinates loses its watermark completely if a copy is rounded back to whole units; `--dither 1` keeps the watermark at 0.29 pt RMS displacement, and with the per-trace threshold the leaker is accused (test document: 2.2× the operand threshold; EVALUATION.md X5, C9). The shift is visible, so the dither is **off by default** (decided 2026-10-07). An invisible offset cannot replace it: anything that keeps the layout's alignment can be undone just as invisibly by an attacker who snaps aligned elements back to their grid (X6). Open research: TODO.md.
- **Measured on `PIC.pdf` (29 pages, LaTeX) at production parameters:** 4,532 Signal values (1 block). The payload is 5.2 MB, mostly the 2.4 MB `c_key` and `c_sig` blocks. Each operation takes about 0.2–0.3 s through the CLI. Absolute shifts are σ = 0.050 pt (x) and 0.052 pt (y), max 0.19 pt. The leaker scores 1.000, others at most about 0.035, and the per-trace thresholds are 0.088 (absolute) and 0.106 (operands), each at ε/2 (n = 3; measured 2026-10-22).

## Evaluation (`evaluation/`, `docs/EVALUATION.md`; DECISIONS.md G1)

- `uv run python evaluation/run.py [--quick] [--only X1 … X7]` runs the experiments (X7, the threshold calibration with 1,000 users, only when named: about 50 min, its store kept in `build/evaluation/X7-store`; G3) at production parameters through the Python APIs (~20 min full, ~20 s quick) and writes `build/evaluation/<X>.json`; `uv run python evaluation/figures.py` redraws `docs/evaluation/*.png`. `docs/EVALUATION.md` is the report; update it when a re-run changes conclusions. Experiments are X1, X2, … so they don't clash with DECISIONS.md section E (G2).
- Every trace accuses with the per-trace threshold (A15) and records its false accusations, with the a-priori estimate next to it. Closed-form predictions in `evaluation/common.py` match the measurements: innocent spread (= the expected per-trace deviation) σ_w √((σ_w²(1 + 1/ℓ)/c + v)/M) / (σ_w²/c + v) for a c-copy average plus noise of variance v; the threshold follows the noise, so quantization survives up to δ* = σ_w √(12 (M/z² − (1 + 1/ℓ))) ≈ σ_w√(12M)/z, z² = 2 ln(n/ε) (1.26 pt for the corpus's LaTeX article, 3.7–3.9 pt for a full block, ≈ 2.1 pt for PIC.pdf; Eq 9 says 7.6, 22 and 11.7; a fixed threshold gave 0.42–0.78); half a coalition is caught at c* = M/(z²(1 + 1/ℓ)). Run of 2026-10-22: no false accusation anywhere; X7's innocent S/D has std 1.001 over 119,760 scores.
- X2 and X4 use the corpus (`latex-article`, and `reportlab-integer` for whole-number originals), not `PIC.pdf`. X4 attacks the decrypted PDF itself with the public `signal.rewrite_signal` (C10), so it writes exactly as the client does.

## Parameters (paper §7, as implemented)

- **Ring and modulus:** N = 2^15, gadget base b = 2^10, and q ≈ 2^58 on a **single 64-bit RNS limb**. Keeping q < 2^64 is a core design goal: no CRT, no multi-limb arithmetic.
- **Width:** the paper's ℓ = 6 is the number of gadget digits (⌈58/10⌉). OpenFHE's MP12 ring trapdoor adds 2 columns, so `a`, `c0`, `s_i` and `e1` have width 8.
- **Watermark size:** σ_w = 0.05 pt, so that 3σ ≤ 0.15 pt (Eq 12), measured on the decoded coordinates.
  - The default `scale` Δ = 1.136e14 is calibrated empirically: the slot σ at Δ = 1 is 5.67e12 ± 1%.
  - The largest shift over the 16,384 slots of a ciphertext is about 5σ ≈ 0.25–0.29 pt.
  - Recalibrate with `CryptoEngine::CalibrateScale` if N, the gadget base or σ changes.
- **Security (lattice estimator, DECISIONS.md A22, EVALUATION.md):** every instance is beyond the estimator's range at production size. Margins: encryption and the MP12 trapdoor stay above 128 bits down to N = 4,096 (8× below production; the binding constraint, as in any RLWE scheme at q ≈ 2^58); the public key down to N = 256; key recovery from published copies down to dimension 1,024 at the 1e-6 pt rounding and 2,048 at the 1e-9 pt floor. `evaluation/security_estimate.py` reruns it in the `sagemath/sagemath` Docker image (repo mounted read-only; the estimator cloned into `build/lattice-estimator`).
- **No-wrap (Eq 14):** |value| ≤ q/2/Δ − 1 ≈ 1267 pt. A3 (1191 pt) fits; the middleware's coarse offsets (DECISIONS.md C3) handle anything larger.
- **Measured at N = 2^15:**
  - σ_g ≈ 2.7e7.
  - Coefficient-domain user noise ≈ 4.5e10 RMS; with the master key it is about 1.4e3 at N = 2048.
  - Times per operation (Release, noisy under WSL2):
    - KeyGen ≈ 0.75–0.95 s, Setup ≈ 0.1–0.17 s.
    - Encrypt ≈ 55–90 ms, Decrypt ≈ 7–13 ms, `ExpectedWatermark` ≈ 18 ms.
    - OpenMP threading slows the small operations: the low ends are with `OMP_NUM_THREADS=1`.
  - About 2.4 MB per ciphertext block or public key (9 polys × 256 KB).

## Corrections the paper needs

`docs/PAPER_CORRECTIONS.md` is the complete list (28 items, with replacement LaTeX and evidence); do not edit `PIC.pdf`. The ones that matter when reading the paper next to the code:
- **Eq 1** applies Δ twice; **Eq 13** misses the slot factor √(N/2) and uses the digit count instead of the width: Δ = N√(ℓ/2)σ_err σ_g/σ_w with ℓ = 8, which matches the calibrated 1.136e14.
- **Eqs 7 and 11** omit the minus sign of Eq 3 (the traitor's score would come out negative).
- **§4.1 / §8.1:** a is not uniform (a₀ = 1, gadget part pseudorandom); the modulus is 58-bit, not 50; a, c₀ have ℓ = k + 2 = 8 polynomials and a block 9. **§2.5** describes MP12's statistical instantiation (uniform Ā, Leftover Hash Lemma). OpenFHE uses the computational one, Ā = [1, â] and R = [e; r], pseudorandom by Ring-LWE; that 2-column Ā is the "+2".
- **§6.2 / Eq 9** equates a standard deviation with the signal: with the per-trace threshold δ* ≈ σ_w√(12M)/z, z ≈ 6 below Eq 9 (≈ 2.1 pt for PIC.pdf, not 11.7), and it assumes a grid unrelated to the originals; **§6.3 / Eq 25** becomes the per-trace sub-Gaussian bound (no C_B, no c_max), stated with its assumption that the sampler meets its specification; the a-priori estimate has C_B = √(2(1 + 1/ℓ)) ≈ 1.5.
- **Security gaps the paper must add:** published decryptions leak the key unless rounded (C7) and unless payloads are signed (D8).
