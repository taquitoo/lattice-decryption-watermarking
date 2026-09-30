# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Traitor tracing for PDF documents. Decryption with a lattice scheme leaves a personal spread-spectrum watermark in the document's layout coordinates. Each user holds a personalized secret key `s_i = s + g_i`, where `g_i` lies in the nullspace of the public key. Decrypting with it gives the plaintext plus the user-specific noise `-<e1, g_i>/Δ`, and that noise is the watermark. The core is written in C++17 on top of **OpenFHE**, using its `DCRTPoly` ring arithmetic and the MP12 trapdoor utilities in `lattice/trapdoor.h`.

**`PIC.pdf` is the spec** ("Natively Embedding Spread-Spectrum Watermarks via Approximate Lattice Decryption"). It is git-ignored and kept only in the local checkout, so it may be missing from a fresh clone. Section and equation numbers in code comments refer to it. It is 29 pages: read it with the Read tool's `pages` parameter, or extract the text with `.venv/bin/python -c "import pymupdf; print(''.join(p.get_text() for p in pymupdf.open('PIC.pdf')))"`. Where to find what:
- §4: the Approximate PKE scheme (Setup, UserKeyGen, Encrypt, Decrypt; Eqs 1–3)
- §5: Signal/Syntax split and the broadcast payload
- §6: tracing and collusion bounds
- §7: parameterization
- §8: implementation architecture
- Appendix A: proofs

## Build & test

OpenFHE must be installed system-wide so that `find_package(OpenFHE)` works.

```bash
cmake -S . -B build                        # add -DBUILD_ENGINE_TESTS=OFF to skip the test binary
cmake --build build -j
ctest --test-dir build --output-on-failure # or run ./build/engine/test_engine directly
```

`test_engine` is the only test: a plain executable (exit 0 on success, 1 on mismatch) registered with CTest. It runs at N=2048 with Δ=1e12 and checks two things. On the key path, `DecryptKey` must recover the plaintext exactly for two users. On the signal path, each user's `DecryptSignal − pt` residual must be non-zero and below 0.5, and the two users' residuals must be uncorrelated (|corr| < 0.1, where ≈ 1/√N ≈ 0.02 is expected). Production defaults in `PKEConfig` use N=32768, which is much slower.

Building needs `MATHBACKEND=4` and `-fopenmp` to match the installed OpenFHE. The engine target sets both, along with OpenFHE's include dirs, because OpenFHE's imported CMake targets don't carry them. OpenFHE's config sets `OpenFHE_*` variables (mixed case); `OPENFHE_*` is empty.

Lint/format runs through pre-commit (`pre-commit run --all-files`): clang-format for C/C++, ruff and ruff-format for Python, plus whitespace and YAML checks. The Python virtualenv is `.venv/`.

## Engine architecture (current code)

- `engine/`: builds the `crypto_engine` static library. `engine.hpp` defines, in namespace `ldw`, `PKEConfig`, the key and ciphertext structs, and `CryptoEngine`. The namespace is needed because `lbcrypto` has its own `PublicKey` and `Ciphertext`, so never put `using namespace lbcrypto` at global scope next to engine types:
  - `Setup()`, which returns `{PublicKey, MasterSecretKey}`: `TrapdoorGen` produces the public row `a` (1×l) and trapdoor `T`. The master secret `s` (l×1) comes from the narrow Gaussian, and `b = <a,s> + e0`.
  - `UserKeyGen`: `GaussSamp` with a zero syndrome samples a short `g_i` with `a·g_i = 0`, and the result is `s_i = s + g_i`.
  - `Encrypt`: `c0 = u·a + e1`, `c1 = u·b + e2 + Δ·pt`.
  - Decryption has two paths. Both go through the private `DecryptScaled`, which computes `c1 - c0·s_i`, centers each coefficient mod q and divides by Δ:
    - `DecryptKey` (Eq 4) rounds the result and returns the exact `DCRTPoly`. Use it for the AES key.
    - `DecryptSignal` (Eq 5) returns the `std::vector<double>` without rounding, so the residual is the watermark. Use it for layout coordinates.
  - The constructor rejects `numTowers != 1`: centering mod q assumes a single limb.
- **OpenFHE `Matrix` gotcha:** `Matrix::operator=` copies the data but not the zero-allocator. A default-constructed matrix that is later assigned into throws `std::bad_function_call` at its first arithmetic operation. Build matrices with an allocator (`EvalZeroAllocator()`) and create key structs by aggregate construction, never by assigning into a default-constructed struct. Allocators capture the ring params by value, because matrices can outlive the engine.
- **`PKEConfig::balanced` must stay `false`:** `GaussSamp` always uses non-balanced gadget digits. With a balanced trapdoor, `<a, g_i>` is about 5e8 instead of 0, and the user noise grows about 25×.
- **Measured noise at N=2048 (58-bit q, base 1024):** `g_i` coefficients have RMS ≈ 7e6. Raw decryption noise is about 1.4e3 RMS with the master `s` and about 2.8e9 RMS (max about 1e10) with `s_i`, which matches √(N·ℓ)·σ·σ_g.
- **Polynomial format:** polynomials are sampled in `COEFFICIENT` format and converted to `EVALUATION` (NTT) before arithmetic. Decrypt switches back to `COEFFICIENT` for the per-coefficient scaling. Mixing the two formats is the most likely source of bugs.
- **Sign convention:** follow §4 (`b = <a,s> + e0`, decrypt as `c1 - <c0,s_i>`). The CKKS background in §2.4 uses `b = -a·s + e`; do not use it.
- **Top-level `CMakeLists.txt`:** sets `CMAKE_POSITION_INDEPENDENT_CODE` so the static engine can later be linked into a pybind11 module. `add_subdirectory(bindings)` is commented out. Commit `d295e92` has the earlier pybind11 setup (fetched with FetchContent, module output routed to `middleware/`).

## End-to-end target system (paper §5, §8)

- **Broadcast payload:** every user receives the same payload, with three parts:
  - `C_syn`: the PDF "Syntax" (fonts, streams, strings, which must be recovered exactly), encrypted with AES-256-GCM under a random key K.
  - `c_key`: K, encrypted with ApproxPKE.
  - `c_sig`: the layout "Signal" (transformation matrices and text-positioning coordinates), encrypted with ApproxPKE in D blocks of N/2 slots each.
- **Client decryption:**
  - `c_key`: decrypt, then round to recover K exactly (Eq 4).
  - `c_sig`: decrypt and keep full floating-point precision. That noise is the watermark (Eq 5), so it must not be rounded away.
- **Python middleware (`middleware/`, not yet written):** PDF parsing and rewriting with PyMuPDF and pikepdf, AES with `cryptography`, and orchestration. It calls the C++ engine through pybind11 (`bindings/`) and exchanges polynomials by binary serialization. These packages are already installed in `.venv`.
- **Tracing (§6):**
  - For each block, the leaked noise is `w_leak = P̃_sig - P_sig`.
  - For each user j, the expected noise is `w_exp,j = <e1^(d), g_j>/Δ`, and the score is `S_j = Σ_d <w_leak, w_exp,j>` (Eqs 6–8).
  - The broadcaster must therefore keep every ciphertext's `e1` and every user's `g_j`.
  - The baseline error `e_sys` does not need to be subtracted.

## Parameter constraints (paper §7)

- N = 2^15, gadget base b = 2^10, and q ≈ 2^58 on a **single 64-bit RNS limb**. Keeping q < 2^64 is a core design goal: no CRT, no multi-limb arithmetic.
- Watermark size: σ_w ≤ 0.05 pt, so that 3σ ≤ 0.15 pt (the typographic tolerance, Eq 12).
- Δ ≈ √(N·ℓ)·σ_err·σ_g / 0.05 (Eq 13). Raising the gadget base raises σ_g, which raises Δ, which in turn requires a larger q.
- No-wrap condition: q > 2(Δ·‖P_sig‖∞ + ‖<e1,g_i>‖∞), with ‖P_sig‖∞ ≈ 10^3 pt (Eq 14).

## Known gaps between code and paper

- There is no CKKS canonical encoding yet: `Encrypt` multiplies a raw integer polynomial by an integer Δ. The paper encodes m ∈ ℂ^{N/2}.
- `PKEConfig::scale` is a fixed 1e9 rather than being derived from Eq 13.
- `Encrypt` discards `e1`, and `UserSecretKey` stores only `s_i`, so tracing is not yet possible.
- OpenFHE's `TrapdoorGen` returns `a` with k+2 columns, and `UserKeyGen` passes `k = cols - 2` to `GaussSamp`. With 58 bits and b = 1024 the measured width is ℓ = 9, where the paper says ℓ = 6.
- §8.1 of the paper says the modulus is 50-bit, while §7.3 and `PKEConfig` use 58-bit.
