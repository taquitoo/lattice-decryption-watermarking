# engine/CLAUDE.md

Guidance for the C++ engine (`crypto_engine`: `src/engine.cpp`, `src/serialization.cpp`) and the `ldw_engine` Python bindings. The API is in `engine/include/` and `python/ldw_engine/_native.pyi`; the tests are described in `docs/TESTS.md`.

## Gotchas

- **OpenFHE `Matrix`:** `Matrix::operator=` copies the data but not the zero-allocator, and neither does cereal's `load`. A matrix without an allocator throws `std::bad_function_call` at its first arithmetic operation. Build matrices with `EvalZeroAllocator()` and create structs by aggregate construction, never by assigning into a default-constructed struct. Allocators capture the ring params by value, because matrices can outlive the engine.
- **`PKEConfig::balanced` must stay `false`:** `GaussSamp` always uses non-balanced gadget digits. With a balanced trapdoor, `<a, g_i>` is about 5e8 instead of 0 (and balanced also adds a column).
- **Polynomial format:** sampled in `COEFFICIENT`, converted to `EVALUATION` (NTT) for arithmetic; everything stored in structs is `EVALUATION`. `Decode` switches to `COEFFICIENT` for centering.
- **Slots:** all plaintexts are in the slot domain (N/2 real values, CKKS-encoded via `DiscreteFourierTransform::FFTSpecialInv`; coefficient `i` = Re(z_i)·Δ, `i+N/2` = Im(z_i)·Δ). Slot k is the polynomial at ζ^(5^k), verified against a naive evaluation. The constructor calls `DiscreteFourierTransform::Initialize(M, N/2)`, a process-wide cache.
- **Width:** `Width()` = ⌈log₂q / log₂base⌉ + 2; `Setup` checks that OpenFHE's trapdoor agrees.
- **OpenFHE in CMake:** its config sets `OpenFHE_*` variables (mixed case; `OPENFHE_*` is empty); its imported targets carry no include dirs, so the engine target lists them; `MATHBACKEND=${OpenFHE_BACKEND}` must match the installed library. Single-config builds default to `Release` (otherwise our code compiles at -O0). `CMAKE_POSITION_INDEPENDENT_CODE` is on so the static engine links into the pybind11 module.
- `engine/CMakeLists.txt` is the project's only CMake file. `engine/examples/end_to_end.cpp` is a walkthrough at production parameters: keep it compiling when the API changes (not run by CTest).

## Tracing internals

- `TraceScores` gives S_j = <w_leak, w_exp,j>/<w_leak, w_leak>: about 1 for a single leaker and for each member of an averaging coalition (members' scores sum to exactly c), innocent users about N(0, (1 + 1/ℓ) f c/M).
- `TraceDeviation` D = s‖Lᵀw‖/⟨w, w⟩, s = `OffsetSigma()` (= `SPECTRAL_BOUND`, also what `UserKeyGen` samples with), L the map g ↦ −Re σ(⟨e1, g⟩)/Δ (closed form via `Embed`). D is the parameter of `TraceScores(v)` for *any* v, so rescaled scores of a transformed residual take the same factor.
- **Several blocks (A14):** f = `CrossBlockFactor(M)` = 1 + Σ_k B_k(B_k − 1)/(2(ℓ + 1)M) (1 + (B − 1)/18 for B full blocks): every block is decrypted with the same offset, so watermarks at the same slot of different blocks correlate. c\* levels off for long documents at ≈ 8,800 (n = 3, ε = 10⁻⁶) whatever M; per-block keys would lift it and are not adopted (DECISIONS.md A28).
- A-priori planning: c\* = M/(2(1 + 1/ℓ) f ln(n/ε)) catches about half a coalition, c\*/4 every member (≈ 34 for PIC.pdf at n = 3, ≈ 480 for the paper's example).

## Serialization

- A blob is a type tag, `kFormatVersion`, the parameters block (`EngineParams`: N, q, base, σ, Δ) and a cereal archive. Blobs are not encrypted at rest; protecting them is the caller's job.
- `ldw::CheckParams` (A17): keys must match N, q, base and σ; ciphertexts and records also Δ (exactly). Base 2^11 has the same width as 2^10, so without this a master key from the other base passed every shape check and issued broken users. Errors name the parameter and both values.
- `CheckStructure` (A23) compares the blob with cached templates of its shape before anything is allocated, so a forged size is rejected with no memory growth. Then shapes, ring params, `EVALUATION` format and coefficient ranges are checked, and polynomials and matrices are rebuilt on the engine's ring params and allocator.

## Python bindings (DECISIONS.md B1, B2, F2)

- Keys, ciphertexts and records are opaque objects that remember their `EngineParams`; every method rejects an object whose parameters differ (keys survive a recalibrated Δ, B2). `std::invalid_argument` becomes `ValueError`.
- Docstrings document every argument and `_native.pyi` (with `py.typed`) holds the stubs; a test keeps them in sync with the module. Update both when the API changes.
- In the uv workspace `ldw-engine` is an editable install: Python files and stubs load from `engine/python/ldw_engine/`, the compiled `_native*.so` from the venv; `[tool.uv] cache-keys` lists the C++ sources so `uv sync` rebuilds. In the container the wheel links OpenFHE statically and needs only libgomp.

## C++ tests

One plain executable per area under `tests/`, sharing `test_util.hpp` (`Check`, `Finish`, `SmallConfig()`, `Centered(poly)`, the statistics helpers `TwoSidedZ`, `RelStdOfSampleStd`, `SlotKurtosis`, `SlotTail`, `ChiSquareStdWindow`, `FStdWindow`). Each registers with CTest under the area's name with a tier label (60 s timeout for `fast`, 300 s in the coverage build, where gcov alone makes `test_serialization` take 70 s; every test process runs with `OMP_NUM_THREADS=1`). `ctest -j` is safe: the engine is single-threaded per process.
