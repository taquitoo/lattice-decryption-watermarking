# Lattice Decryption Watermarking

Traitor tracing for PDF documents, where **the decryption noise is the watermark**.

A broadcaster encrypts a document once and sends every user the same payload. Each user decrypts with a personal secret key, and the lattice decryption error leaves a unique, invisible spread-spectrum watermark in the document's layout coordinates: shifts of about 0.05 pt. If a copy leaks, correlating its layout against each user's expected watermark identifies who leaked it.

> **Status: research prototype.** The C++ engine, the Python bindings and the PDF middleware work end to end: encrypt a PDF, decrypt a personally watermarked copy, and trace a leaked copy back to its user. Evaluation, security estimates and hardening are still open (see [TODO.md](TODO.md)). The code has not been audited; do not use it to protect real documents.

## How it works

- **Approximate lattice PKE.** A Rank-1 Module-LWE scheme over `Z_q[X]/(X^N + 1)`. Values are CKKS-encoded, but there is no homomorphic evaluation.
- **Personal keys from a trapdoor.** Each user key is `s_i = s + g_i`. The offset `g_i` is sampled with an MP12 trapdoor so that it lies in the public key's nullspace (`<a, g_i> = 0`). Every user therefore decrypts correctly, but with their own error term `−<e1, g_i>/Δ`.
- **Signal/Syntax split.** A PDF's exact content (fonts, streams, text) is encrypted with AES-256-GCM. The AES key and the layout coordinates are encrypted with the lattice scheme. When decrypting the key, the noise is rounded away. When decrypting the layout, it is kept, and becomes the watermark.
- **Tracing.** The broadcaster keeps a small record per ciphertext. From a leaked copy, the normalized correlation score is about 1 for the leaker and about 0 for everyone else.

Default parameters: N = 2^15 (16,384 coordinates per ciphertext), a 58-bit modulus that fits in a single 64-bit word, and σ_w = 0.05 pt, so 99.7% of shifts are under 0.15 pt.

## Repository layout

| Path | Contents |
|---|---|
| `engine/` | C++17 engine (`crypto_engine` static library) and its test |
| `engine/include/engine.hpp` | Public API |
| `examples/` | Runnable usage examples |
| `bindings/` | pybind11 module `ldw._native` |
| `middleware/` | Python package `ldw` (PDF Signal/Syntax split, payload, store, tracing) and the `ldw` CLI |
| `DECISIONS.md` | Every design decision, its reasons and the alternatives |
| `TODO.md` | Remaining work |
| `CLAUDE.md` | Detailed design notes, parameters and implementation gotchas |

## Requirements

- CMake ≥ 3.20 and a C++17 compiler (tested with GCC 11.4)
- [OpenFHE](https://github.com/openfheorg/openfhe-development) 1.5.x, installed system-wide (`find_package(OpenFHE)`), built with the default 64-bit native backend
- OpenMP

## Build and test

```bash
cmake -S . -B build          # Release by default
cmake --build build -j
ctest --test-dir build --output-on-failure
```

- For a debug build, add `-DCMAKE_BUILD_TYPE=Debug` to the configure command.
- To skip the tests, the examples or the Python module, add `-DBUILD_ENGINE_TESTS=OFF`, `-DBUILD_EXAMPLES=OFF` or `-DBUILD_BINDINGS=OFF`.
- To see every individual check, run `./build/engine/test_engine`.
- The build writes the Python module into `middleware/ldw/`. CTest also runs the Python tests (`middleware/tests/`, pytest).

The Python side needs Python ≥ 3.10 with `pybind11`, `pikepdf`, `pymupdf`, `cryptography` and `pytest` (the project's `.venv`). Install the `ldw` command with `uv pip install --python .venv/bin/python -e middleware` (or `pip install -e middleware`).

## Usage: the `ldw` command

```bash
ldw init store                                  # broadcaster: Setup (production parameters)
ldw add-user store alice -o alice.key           # one key per user
ldw encrypt store report.pdf -o report.ldw      # the payload every user receives
ldw decrypt report.ldw --key alice.key -o alice.pdf   # client: Alice's watermarked copy
ldw trace store leaked.pdf                      # tracer: scores every user, accuses the leaker
```

- `ldw trace` finds the document by an id embedded in the PDF, or by its structure if the id was stripped. `--c-max 3` also detects coalitions of up to 3 users that averaged their copies.
- For a different ring size, run `ldw init store --n 16384`, which recalibrates Δ.
- The store directory holds the master key and every user key unencrypted, so protect it.

The same operations are available from Python: `ldw.Store`, `ldw.encrypt_document`, `ldw.decrypt_document`, `ldw.trace_document`.

## Usage: the C++ engine

`./build/examples/end_to_end` runs the whole flow with production parameters. It provisions three users, broadcasts a key and a 40,000-coordinate layout, decrypts as one user, and traces a leaked copy back to its owner. In outline:

```cpp
#include "engine.hpp"

ldw::CryptoEngine engine;                         // production parameters
auto [pk, msk] = engine.Setup();                  // broadcaster keys
ldw::UserSecretKey alice = engine.UserKeyGen(pk, msk);

// Broadcaster: encrypt the AES key bytes and the (centered) layout
auto [cKey, keyRecord] = engine.Encrypt(pk, keyBytes);
auto [cSig, sigRecord] = engine.EncryptSignal(pk, layout);

// Client: exact key, watermarked layout
std::vector<int64_t> key = engine.DecryptKey(alice, cKey);
std::vector<double> marked = engine.DecryptSignal(alice, cSig);

// Tracer: score every user against a leaked copy (leaked layout - original)
std::vector<double> scores = engine.TraceScores(leakedResidual, sigRecord, users, msk);
double tau = ldw::CryptoEngine::AccusationThreshold(layout.size(), users.size(),
                                                    1e-6 /* false accusation */, 3 /* max colluders */);
// accuse every user j with scores[j] > tau

// Persistence: every key, ciphertext and record serializes to bytes
std::string blob = ldw::Serialize(pk);
ldw::PublicKey pk2 = engine.DeserializePublicKey(blob);
```

Notes:
- Coordinates must satisfy |x| ≤ `engine.MaxAbsValue()` (about 1267 pt). The middleware guarantees this with coarse offsets.
- The default Δ is calibrated for the default parameters. If you change N, the gadget base or σ, set `config.scale = CryptoEngine::CalibrateScale(config)`.
- The engine is not thread-safe: use it from one thread at a time (OpenFHE's internal caches are not synchronized).

## Development

Formatting and linting run through [pre-commit](https://pre-commit.com/): clang-format for C++, ruff for Python.

```bash
pre-commit install
pre-commit run --all-files
```

## License

[MIT](LICENSE) © 2026 Pedro Vieira
