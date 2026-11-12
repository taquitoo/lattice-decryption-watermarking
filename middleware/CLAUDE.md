# middleware/CLAUDE.md

Guidance for the `ldw` package (paper §5, §8). Per-test descriptions are in `docs/TESTS.md`.

## signal.py (the core)

- A deterministic traversal of pages and their Form XObjects (each at its first `Do`) locates the Signal: e, f of `cm` and `Tm`, tx, ty of `Td`, tx of `TD`. It tracks only the *linear* parts of the CTM and the text line matrix, because those stay exact in the Syntax.
- **Units (C2):** each value is normalized to page points with k = the row norm of the linear map to default user space (× `/UserUnit`). Values with k < 1e-6 stay in the Syntax.
- **Text-line chains (C8):** each `Td` is encoded as the running position since the last `BT`/`Tm`/`cm`/`q`/`Q`, so noise does not accumulate; `inject` writes back differences (with error feedback), `extract` re-accumulates.
- **Range (C3):** |p| > 1024 gets a coarse offset (a multiple of 1024) in the manifest.
- **Written precision (C7, revised 2026-10-27), a security invariant:** `split` stores the original's decimals per operator class (`Td`/`TD`, `Tm`, `cm`) in the manifest (`MANIFEST_FORMAT` 2), and a copy writes each value with its class's decimals, clamped so the step k·10⁻ᵈ lies between `decimals_for(k)` (from `WRITE_STEP`, [1e-6, 1e-5) pt) and `MAX_WRITE_STEP` = 0.001 pt (`matched_decimals`), with error feedback along chains. A format-1 manifest keeps the former rule. A leaked copy gives linear equations in the user key whose only noise is that rounding; a step below ~1e-9 pt (`MIN_SAFE_STEP`, or publishing the raw `decrypt_signal` doubles) makes the key recoverable. Copies still lose the originals' exact zeros (TODO.md).
- **File-level properties (C11), a security invariant:** every write goes through `_save`, which keeps the input's header and comment lines byte for byte, its version, both /ID strings, linearization and zlib level. Only the latest, reachable objects are written (qpdf's full rewrite), never an earlier revision or an orphan, which can hold the clean coordinates.
- `fingerprint` (D5) is the SHA-256 of the walk's shape (stream index, operator, operand index, k, chain link per slot). Nothing is written into the PDF's metadata.
- **Reading and rewriting values (C10):** code outside `signal.py` uses only `signal_values`, `rewrite_signal` and the C7 helpers (`decimals_for`, `format_operand`, `operator_class`, `written_decimals`, `class_decimals`, `matched_decimals`), never a `signal._*` name.

## Other modules

- **`payload.py`:** everything before `C_syn` is AES-GCM associated data; the Ed25519 signature covers every byte before it (D8). **The signature is what authenticates a payload:** every recipient knows K, so the GCM tag alone lets any of them forge a payload around a crafted `c_sig`, and one decryption of it, leaked, reveals their key. `Payload.verify` must run before any lattice decryption.
- **`credential.py`:** the user's key file holds the broadcaster's Ed25519 public key plus the user key (D9); the client takes the verification key only from here.
- **`store.py` (D6):** every file 0600 and every directory 0700 whatever the umask; each file created once through `_write_private` (a temporary file hard-linked into place: never follows a symlink, never overwrites, never left truncated); opening refuses a store whose root, `users/` or `documents/` is writable by group or others. Every secret is unencrypted; the store is trusted (TODO.md "Store security"). A loaded user key is about 2 MB, so never load all of them at once: use `iter_users(batch_size)`. `fingerprints()` rejects a document without a current fingerprint (re-encrypt it).
- **`broadcast.py`:** `dither` (C9) is a secret uniform offset per coordinate against rounding to round originals; off by default (decided 2026-10-07: the shift is visible), `--dither 1` deprecated 2026-11-09 (the enlarged watermark does better at equal visible cost). `encrypt_document` warns (`UntraceableDocumentWarning`, D14) when the a-priori threshold for a single leaker among the store's users is at least 1, and still encrypts. An invisible offset cannot replace it: anything that keeps the layout's alignment can be undone just as invisibly by snapping aligned elements back to their grid (X6). Without it, a document with integer coordinates loses its watermark completely if a copy is rounded back to whole units.
- **`client.py`:** checks the signature first; then a key slot outside 0–255 or a failed GCM check means a wrong key or tampering.
- **`trace.py`:** scores users in batches (peak memory ≈ 100 MB + 6 MB × batch_size; time linear in users, 110 s for 5,000 at M = 1,908), thresholds computed once for the total user count. It finds the document by `--doc-id` or by structural fingerprint (k matches: each traced at ε/k; an error if several accuse). Two domains at ε/2 each (E3): absolute positions, and operands via the residual DᵀD·w_leak (D = differences along chains), scores and threshold rescaled by ‖DᵀDw‖²/‖Dw‖². No coalition size is needed. `TraceResult.untraceable` says when every threshold is ≥ 1. `e_sys` is not subtracted.
- **`cli.py`:** `add-user -o` writes the credential like the store does (0600, refusing an existing file) and says it is a secret to deliver confidentially. `init` warns below N = 4,096 (D15) and `encrypt` prints the D14 warning, both on stderr with exit status 0.

## Testing notes

- `tests/conftest.py` holds the small store, the standard document, payload and copies (module-scoped: each test file gets its own store), PDF builders (`make_pdf`, `text_document`, `raw_pdf`) and `round_operands`. `stat_bounds.py` holds the F9 helpers (`leaker_score_band`: a leaker's score is 1 only up to C7's rounding).
- **Text extraction caveat:** a 0.05 pt shift can flip PyMuPDF's space-insertion heuristic next to superscripts ("M −1/2" vs "M−1/2"); the glyphs are identical. Compare text ignoring whitespace on real documents.

## Measured on `PIC.pdf` (29 pages, LaTeX, production parameters, 2026-10-22)

4,532 Signal values (1 block). The payload is 5.2 MB, mostly the 2.4 MB `c_key` and `c_sig` blocks. Each CLI operation takes about 0.2–0.3 s. Absolute shifts σ = 0.050 pt (x), 0.052 pt (y), max 0.19 pt. The leaker scores 1.000, others at most about 0.035; per-trace thresholds 0.088 (absolute) and 0.106 (operands), each at ε/2 (n = 3).
