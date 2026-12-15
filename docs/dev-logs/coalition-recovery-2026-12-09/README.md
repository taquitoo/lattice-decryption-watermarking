# Coalition recovery of e1 (2026-12-09)

Found while preparing the "coalition non-recovery" regression test that Fable review 1 (finding 1, §4.4) asked for. The review had concluded that a coalition cannot recover e1 by differencing copies ("structurally blocked"). It can, with ℓ + 1 = 9 members and without any copy.

**Argument.** For members i, j: δ = s_i − s_j = g_i − g_j satisfies ⟨a, δ⟩ ≡ 0 mod q, so ⟨c0, δ⟩ ≡ u⟨a, δ⟩ + ⟨e1, δ⟩ ≡ ⟨e1, δ⟩ mod q. Its size (≈ 10¹⁰ at N = 2,048) is far below q/2 ≈ 1.4·10¹⁷, so centering gives the integer value exactly. Eight differences give eight ring equations D e1 = y in the eight unknowns e1_j. Mod q the system is singular (D a ≡ 0), which is the "rank deficiency" of the review, whose simulation placed the offsets in the real nullspace of a. Over ℚ, ⟨a, δ⟩ = q·t with t ≠ 0, and D is generically invertible: solve slot by slot in the canonical embedding, return to coefficients, round. Then u = c0_0 − e1_0 (a0 = 1) and c1 − u·b = Δm + e2.

**Probe** (`coalition_probe.cpp`; build against `build/host/libcrypto_engine.a` with `test_scheme`'s flags plus `-I engine/tests`, run with `OMP_NUM_THREADS=1`). SmallConfig (N = 2,048, Δ = 1.815e12), one key per member, one ciphertext of random A4 coordinates. Output of the run:

```
max |y| = 1.46419e+10 (q/2 = 1.44115e+17)
e1 coefficients wrong after rounding: 0 of 16384, max |recovered - true| = 1.44462e-11
recovered u: max |coef| = 11
attacker's clean plaintext: max |m' - m| = 1.79774e-10 pt
user 0's copy: max |copy - m| = 0.169862 pt
```

**Second, exact check (same day, at N = 2,048 and 2^15).** `exact_dump.cpp` only writes raw coefficients (nine keys, public key, payload, and the true e1 and coordinates for grading); `exact_attack.py` (`uv run python exact_attack.py dump.bin`) computes every product over ℤ by CRT, solves the system modulo two 30-bit primes (not q, where it is singular) and decodes with its own FFT. Production output:

```
identity centered(<c0,d> mod q) == <e1,d> over Z: holds for all 8 differences; max |y| = 3.06e+11 vs q/2 = 1.44e+17
<a, delta_0> mod q all zero: True ; over Z nonzero: True
e1 solved mod [1073479681, 1072496641]: two primes agree: True; coefficients != true e1: 0 of 262144
recovered u: max |coef| = 14 (small => consistent)
clean plaintext: max |m' - m| = 1.4e-11 pt
decoder check vs engine copy: 6.82e-13 pt; user 0 copy watermark: max |copy - m| = 0.252 pt
```

`estimate.py`: the rough lattice estimate for fewer members and the averaging-plus-noise ceiling (`countermeasures.md`).

Nothing in the argument depends on N, as the check at 2^15 confirms.

**Open:** coalitions of 2 to 8 members (a rough estimate only) and the choice of countermeasure: `countermeasures.md`, TODO.md "Coalitions".
