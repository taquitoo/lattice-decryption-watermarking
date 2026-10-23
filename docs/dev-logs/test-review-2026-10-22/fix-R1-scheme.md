# Fix log: R1-2, R1-3, R1-8 (test_scheme.cpp, test_production.cpp)

Worktree build/wt-test-review. Only these two files were edited. (`git diff --stat` also shows test_config.cpp, which another fixer changed.)

## R1-2: the key path is flaky (F9). Verdict: CONFIRMED
- I integrated the slot model myself (given e1, slot ~ N(0, σ²v), v ~ χ²_16/16, ℓ = 8; same formula as stat_bounds.slot_tail). At σ_w = 0.082, P(|slot| > 0.5) = 8.1e-7. Over the 32 key slots a check fails with probability 2.6e-5, about 260× the 1e-7 budget. (The reviewer's "~700×" seems to count both users' checks or a looser rounding; either way the bound is far too high.)
- Change: the key path now runs on its own engine, `SmallConfig()` with `scale = 2^44` (σ_w ≈ 0.005), with its own Setup and 2 fresh **user** keys through `DecryptKey`. The check is now stricter: all 1,024 slots must round exactly, the 32 bytes of K and 0 in every padding slot. Message: "user N recovers K exactly (padding slots round to 0)".
- Derivation (in the code comment): P(|slot| > 0.5) = E_v[erfc(0.5/(σ_w √(2v)))] ≈ 5e-162 at σ_w = 0.005. Over 1,024 slots that is ≈ 5e-159 per check. The margin is large: even σ_w = 0.02 (Δ = 2^42) gives 8e-35 per slot. Note: `stat_bounds.slot_tail` cuts v off at 10, which underestimates tails this deep (it gives 2e-245). I integrated v up to 200.
- **For the test_serialization.cpp fixer (consistency):** use the same approach there. Build a separate engine with `SmallConfig()` and `scale = std::ldexp(1.0, 44)`, keep a user key with `DecryptKey`, check all N/2 slots (K followed by zeros), and cite the ≈ 5e-162 per-slot tail. Keys load across Δ, but ciphertexts do not: encrypt with the Δ = 2^44 engine.
- Side effect: CLAUDE.md says each C++ test "builds its own fixture at N = 2048, Δ = 2^40". test_scheme now also has a Δ = 2^44 engine for the key path (and so might test_serialization). That CLAUDE.md line needs a note; I did not edit it, because that file is outside my scope.

## R1-3: the padding comment is wrong. Verdict: CONFIRMED
- At N = 2048 there are 1,024 slots per user: 1,024 × 8.1e-7 = 8.3e-4 per user, 1.7e-3 for 2 users, i.e. about 1 run in 600 rather than "1 in ~40". The comment also implied the 32 key slots were safe.
- Change: the comment is replaced by the derivation above. The padding slots are now checked too, because at Δ = 2^44 they are safe.

## R1-8: stale numbering and dead code. Verdict: CONFIRMED
- Removed the "2." / "3." / "7." / "5." section numbers in test_scheme.cpp and the "6. ... (Sec 7)" in test_production.cpp. The Input validation comment was dropped because the `[+]` print already names the section.
- Removed the unused `keyRecord` (now `.first`) and `leaker`. The main engine now generates 1 user (`user`) instead of 6. The signal, blocking and validation checks used users[0] and users[1] independently, and one user tests the same things. The key engine generates its 2 users inline.
- The rng is still seeded 42 and draws the key bytes before the coordinates, as before.

## Verification
- clang-format was applied. `cmake -S engine -B build/fix-scheme && cmake --build build/fix-scheme -j4 --target test_scheme test_production` built with no warnings.
- test_scheme passed 6 runs (all 11 checks). test_production passed (σ_w = 0.0505).
