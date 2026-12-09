# Lattice Decryption Watermarking

Traitor tracing for PDF documents, where **the decryption noise is the watermark**.

A broadcaster encrypts a document once and sends every user the same payload. Each user decrypts with a personal secret key, and the lattice decryption error leaves a unique, invisible spread-spectrum watermark in the document's layout coordinates: shifts of about 0.05 pt. If a copy leaks, correlating its layout against each user's expected watermark identifies who leaked it.

> **Status: research prototype.** The C++ engine, the Python bindings and the PDF middleware work end to end: encrypt a PDF, decrypt a personally watermarked copy, and trace a leaked copy back to its user. Tracing has been measured against the paper's bounds ([docs/EVALUATION.md](docs/EVALUATION.md)); hardening is still open (see [docs/TODO.md](docs/TODO.md)). Known limits, all measured: a leaker who knows the scheme can remove the watermark from small or regular documents (EVALUATION.md X11), rounding erases it from documents with whole-number coordinates (X5), and a copy is recognizable as protected (X12); see [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md). The code has not been audited; do not use it to protect real documents.

## How it works

- **Approximate lattice PKE.** A Rank-1 Module-LWE scheme over `Z_q[X]/(X^N + 1)`. Values are CKKS-encoded, but there is no homomorphic evaluation.
- **Personal keys from a trapdoor.** Each user key is `s_i = s + g_i`. The offset `g_i` is sampled with an MP12 trapdoor so that it lies in the public key's nullspace (`<a, g_i> = 0`). Every user therefore decrypts correctly, but with their own error term `−<e1, g_i>/Δ`.
- **Signal/Syntax split.** A PDF's exact content (fonts, streams, text) is encrypted with AES-256-GCM. The AES key and the layout coordinates are encrypted with the lattice scheme. When decrypting the key, the noise is rounded away. When decrypting the layout, it is kept, and becomes the watermark.
- **Tracing.** The broadcaster keeps a small record per ciphertext. From a leaked copy, the normalized correlation score is about 1 for the leaker and about 0 for everyone else.

Default parameters: N = 2^15 (16,384 coordinates per ciphertext), a 58-bit modulus that fits in a single 64-bit word, and σ_w = 0.05 pt, so 99.7% of shifts are under 0.15 pt.

## Repository layout

| Path | Contents |
|---|---|
| `engine/` | The engine: C++17 library (`crypto_engine`), its test, examples and Python interface; `engine/CMakeLists.txt` is the only CMake file |
| `engine/include/engine.hpp` | C++ API |
| `engine/python/` | Python package `ldw_engine` (pybind11 module), built as the `ldw-engine` wheel |
| `middleware/` | Python package `ldw`: PDF Signal/Syntax split, payload, store, tracing, and the `ldw` command |
| `dev` | Opens the development container |
| `docker/` | The container setup: Dockerfile (OpenFHE build, dev and runtime images), the corpus generator image, Compose file, editor-mount template |
| `evaluation/` | Experiments measuring tracing against the paper's §6 bounds at production parameters ([report](docs/EVALUATION.md)) |
| `corpus/` | Nine real PDFs (LaTeX, XeLaTeX, LuaLaTeX, LibreOffice, Chromium, ReportLab, Ghostscript, cairo, a scan), with their sources and a manifest, used by the tests and the evaluation |
| `docs/` | `DECISIONS.md` (every design decision and its alternatives), `THREAT_MODEL.md` (what is and is not guaranteed), `TESTS.md` (what every test checks), `TODO.md` (remaining work), `EVALUATION.md` (measured tracing results and security estimate), `PAPER_CORRECTIONS.md` (what the paper must change), and the paper (`PIC.pdf`) |
| `pyproject.toml`, `uv.lock` | uv workspace tying the two Python packages together, with pinned dependencies |
| `CLAUDE.md` | Detailed design notes, parameters and implementation gotchas |
| `build/` | All generated output (git-ignored): `host/` and `container/` C++ builds, wheel builds, caches |

## Working in the repository

### Requirements

- **Container (recommended):** Docker with Compose. Everything else, including OpenFHE 1.5.1 built from source, is in the image.
- **Host (optional):** CMake ≥ 3.20, a C++17 compiler (tested with GCC 11.4), OpenMP, [uv](https://docs.astral.sh/uv/), and [OpenFHE](https://github.com/openfheorg/openfhe-development) 1.5.x installed system-wide (`find_package(OpenFHE)`, default 64-bit native backend).

### Enter the development container

```bash
./dev                     # shell in the container (the first time builds the image: ~15 min, mostly OpenFHE)
./dev <command>           # run one command instead, e.g. ./dev uv run pytest
./dev --build             # rebuild the image after changing docker/Dockerfile
exit                      # leave; your files, the Python environment and caches are kept
```

- The repository is mounted at the same path as on your machine, not copied: edit files as usual, inside or outside, and the container sees every change. Files it creates belong to you.
- The Python environment is always active in the container, and it is synced (and the engine rebuilt if C++ changed) every time you enter.
- **Your editor configuration:** copy `docker/compose.override.example.yaml` to `docker/compose.override.yaml` (git-ignored) and adjust the mounts (by default `~/.vimrc`, `~/.vim`, `~/.gitconfig`). `./dev` picks it up automatically.
- **Git** works the same inside and outside. Push from your machine, where your SSH keys are.

### Everyday commands

These work inside the container and on the host. The only difference is the C++ build directory: `build/container` inside, `build/host` outside, so the two never mix.

| Task | Command |
|---|---|
| Sync the Python environment (rebuilds the engine after C++ edits) | `uv sync --all-packages` |
| Python tests | `uv run pytest` (fast tier, about 15–25 s); `uv run pytest -m slow` for the slow tier |
| The command line tool | `uv run ldw --help` (in the container also just `ldw`) |
| Python with the packages | `uv run python` → `from ldw_engine import Engine`, `import ldw` |
| Configure + build the C++ engine, test and examples | `cmake -S engine -B build/container && cmake --build build/container -j` |
| C++ engine tests | `ctest --test-dir build/container -L fast --output-on-failure` (`-L slow` for production-size statistics) (one executable per area, e.g. `./build/container/test_tracing` prints every check) |
| C++ walkthrough at production parameters | `./build/container/end_to_end` |
| Format and lint | `uv run pre-commit run --all-files` (once: `uv run pre-commit install`) |
| Add a Python dependency | `uv add --package ldw <pkg>` (or `--package ldw-engine`, or `--dev`) |
| Build the two wheels | `uv build --all-packages --wheel -o build/dist` |
| Clean generated output | `rm -rf build/host build/container build/wheel build/coverage build/pytest_cache build/ruff_cache` (never `rm -rf build`: it also holds git worktrees and evaluation results) |

C++ build options: `-DCMAKE_BUILD_TYPE=Debug`, `-DBUILD_ENGINE_TESTS=OFF`, `-DBUILD_EXAMPLES=OFF`, `-DLDW_BUILD_PYTHON=ON` (also build the Python module).

### The runtime image

To use the tool without the development setup, or to give it to someone:

```bash
docker build -f docker/Dockerfile --target runtime -t ldw .
docker run --rm -u "$(id -u):$(id -g)" -v "$PWD":/data ldw trace store leaked.pdf
```

The image contains only Python and the two wheels with their dependencies (the engine links OpenFHE statically; pypdfium2, which renders pages for `ldw trace --identify render`, adds about 9 MB); the current directory is visible as `/data`.

## Usage: the `ldw` command

In the dev container `ldw` is on the path; on the host use `uv run ldw`, and with the runtime image `docker run … ldw`.

```bash
ldw init store                                  # broadcaster: Setup (production parameters)
ldw add-user store alice -o alice.key           # one credential per user (key + broadcaster's signature key)
ldw encrypt store report.pdf -o report.ldw      # the payload every user receives
ldw decrypt report.ldw --key alice.key -o alice.pdf   # client: Alice's watermarked copy
ldw trace store leaked.pdf                      # tracer: scores every user, accuses the leaker
```

- `ldw trace` traces the leak against every stored document with its number of layout values (protected PDFs carry no id or other marker), closest values first, and stops at the first one that produces an accusation; it says whether that document was identified by its structure (the exact match of its content streams) or by its values alone (its structure changed). The probability bound covers all of them. `--identify layout` compares layouts (page sizes and text positions; `--identify render` compares rendered pages instead) only to name the probable document when nothing can be accused, e.g. for a re-distilled copy; it is slower and never changes what is traced. `--doc-id` names the document instead (its id, a unique id prefix or its stored name). A copy whose content streams were rewritten (printed to PDF, re-distilled) matches no stored document, and the error suggests `--identify layout`, with which it is identified by its layout and the report says that such copies cannot be traced yet. A copy with part of the document cut off, deleted or replaced, or with pages added, keeps its content streams but matches no stored number of layout values: it is aligned with the stored documents by the shapes of their values and traced on the values it still shares with them, each document it aligns with taking its share of the bound (DECISIONS.md D18). The probability of accusing any innocent user is at most `--epsilon` (default 1e-6), whatever the leakers did: the threshold is computed for each leak (DECISIONS.md A15), so no coalition size has to be declared. That bound assumes OpenFHE's key sampler meets its specification, which is checked by measurement, not proven; one small measured deviation is described in [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md). When a leak is too small or too noisy for even a single leaker to be accused, the report says so. For coalitions that averaged their copies, at least one member is accused whenever the threshold is below 1; every member is reliably accused only while it stays below about 1/2, since each member's score fluctuates around 1.
- If a document's coordinates are round numbers (many generators write `72 740 Td`), rounding a copy back to whole points removes the watermark. No invisible defence exists for that case yet (see [docs/EVALUATION.md](docs/EVALUATION.md), X5–X6). `ldw encrypt --dither 1` adds a secret offset of up to ±0.5 pt to every coordinate, which gets the leaker of a rounded copy accused, but the shift is visible on close inspection: it is off by default and deprecated (DECISIONS.md C9), kept for the experiments that measure it.
- For a different ring size, run `ldw init store --n 16384`, which recalibrates Δ.
- Every payload is signed by the broadcaster, and `ldw decrypt` refuses a payload whose signature doesn't match the broadcaster key in the user's credential.
- The store directory holds the master key, the signing key and every user key unencrypted, so protect it. `ldw` creates its files 0600 and its directories 0700, and refuses to use a store whose directories others can write to.
- `ldw add-user -o` writes the credential with mode 0600 and never over an existing file. It is the user's secret key: deliver it over a confidential, authenticated channel, then delete the copy.

The same operations are available from Python: `ldw.Store`, `ldw.encrypt_document`, `ldw.decrypt_document`, `ldw.trace_document`. The engine alone is `ldw_engine.Engine`, for code that doesn't handle PDFs:

```python
from ldw_engine import Engine

engine = Engine()                                   # production parameters
pk, msk = engine.setup()                            # PublicKey, MasterKey objects
alice = engine.user_keygen(pk, msk)
ct, record = engine.encrypt_signal(pk, layout)      # SignalCiphertext, SignalRecord
marked = engine.decrypt_signal(alice, ct)           # layout + Alice's watermark
blob = alice.to_bytes()                             # to disk; engine.load_user_key(blob) reloads it
```

Every method is documented (`help(Engine.trace_scores)`), and the package ships type stubs.

## Usage: the C++ engine

`end_to_end` (built from `engine/examples/end_to_end.cpp`) runs the whole flow with production parameters. It provisions three users, broadcasts a key and a 40,000-coordinate layout, decrypts as one user, and traces a leaked copy back to its owner. In outline:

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
// Per-trace threshold: P[any innocent user accused] <= epsilon, whatever the
// leakers did (DECISIONS.md A15)
double tau = engine.TraceThreshold(leakedResidual, sigRecord, users.size(),
                                   1e-6 /* false accusation */);
// accuse every user j with scores[j] > tau

// Persistence: every key, ciphertext and record serializes to bytes, with the
// engine parameters it needs; another engine rejects it if they differ
std::string blob = engine.Serialize(pk);
ldw::PublicKey pk2 = engine.DeserializePublicKey(blob);
```

Notes:
- Coordinates must satisfy |x| ≤ `engine.MaxAbsValue()` (about 1267 pt). The middleware guarantees this with coarse offsets.
- The default Δ is calibrated for the default parameters. If you change N, the gadget base or σ, set `config.scale = CryptoEngine::CalibrateScale(config)`.
- The engine is not thread-safe: use it from one thread at a time (OpenFHE's internal caches are not synchronized).

## Development notes

- Formatting and linting run through [pre-commit](https://pre-commit.com/): clang-format for C++, ruff for Python, plus whitespace and YAML checks.
- Every design decision is recorded in [docs/DECISIONS.md](docs/DECISIONS.md); remaining work is in [docs/TODO.md](docs/TODO.md).

## License

[MIT](LICENSE) © 2026 Pedro Vieira
