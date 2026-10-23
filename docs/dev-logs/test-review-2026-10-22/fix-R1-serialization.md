# Fix log: R1 findings in engine/tests/test_serialization.cpp

File changed: `engine/tests/test_serialization.cpp` (in the worktree `build/wt-test-review`) (only this file; not committed).

## R1-2 (flaky key rounding) — agreed, fixed
- Verified: lines 79-83 issued a new user from the reloaded msk and compared DecryptKey(newUser, fresh ciphertext) with K at sigma_w ~ 0.08 (32 roundings, ~2.5e-5 failure per run). The earlier round-trip checks (DecryptKey/DecryptSignal/ExpectedWatermark identical before/after reload) are already bit-for-bit and deterministic.
- Before: `Check(std::equal(keyBytes..., DecryptKey(newUser, freshCt)...), "deserialized MasterSecretKey issues a working new user")`.
- After, two checks:
  1. Exact, no statistics: `(pk2.a * (newUser.s_i - msk2.s))(0,0)` equals the zero polynomial ("issues a new user with <a, s_new - s> = 0 exactly") — the property decryption relies on.
  2. The reloaded public key encrypts for that user: `MaxAbs(DecryptSignal(newUser, EncryptSignal(pk2, longCoords)) - longCoords - ExpectedWatermark(record, newUser, msk2)) < 1e-4` (same tolerance as test_scheme.cpp:79).
- Derivation (in a comment): the difference is the master-key noise, ~1.4e3 per coefficient at N = 2048, so ~32 x 1.4e3 / 2^40 ~ 4e-8 pt per slot; 1e-4 pt is > 2,000 standard deviations, far below the 1e-7 budget.

## R1-6 (messages claim deeper guards) — agreed, messages made honest + error text asserted
- Verified in serialization.cpp: CheckStructure compares the blob size with a template of the engine's shape before parsing; a forged-parameter N=2048 key loaded by an N=4096 engine, and width-6 pk/msk loaded by a width-8 engine, all differ in size -> "its size does not match its shape". A same-size forgery would hit "a declared size or structural field differs" instead; AdoptPoly/AdoptMatrix guards are unreachable through the loaders, as DECISIONS.md F10 states. So no deeper-reaching blob was built.
- Before: `ThrowsInvalid(...)`, "with forged matching parameters, its polynomials are still rejected"; "a public/master key of the wrong width is rejected (shape)".
- After: `rejectedWith("does not match its shape", ...)`; messages "with forged matching parameters, the structure check rejects its size" and "... wrong width is rejected (its size)"; comments cite A23 and F10 (guards are defence in depth). `rejectedWith` moved to the top of main (and takes std::string) so these checks can use it.

## R1-7 ("naming both" checked only a prefix) — agreed, fixed
- Before: `rejectedWith("expected a", ...)`.
- After: a `tagOf(blob)` helper reads the blob's tag (u64 length + chars); the check requires the exact text `"expected a " + tagOf(blob) + " blob, got '" + tagOf(other) + "'"` (exact delimiters, so ldw.Ciphertext can't match inside ldw.SignalCiphertext). The version-patch offset now uses `tagOf(blob).size()`.

## R1-8 (stale numbers, unused users) — agreed, fixed
- Removed "8." and "12." from the section comments.
- 6 users + `leaker = 1` -> one `UserSecretKey user`; all `users[leaker]` -> `user`. (Saves 5 KeyGens.)

## Verification
- `cmake -S engine -B build/fix-serial && cmake --build build/fix-serial -j4 --target test_serialization`: no warnings; `./build/fix-serial/test_serialization` run 3x: all 31 checks PASS each time.
- `uv run pre-commit run clang-format --files engine/tests/test_serialization.cpp` (pinned v17.0.6): Passed.
- No helper or engine change needed.
