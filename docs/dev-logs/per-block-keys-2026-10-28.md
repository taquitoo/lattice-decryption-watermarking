# Per-block keys against the collusion ceiling: a prototype (2026-10-28)

Branch `experiment/per-block-keys` (worktree `build/wt-perblock`), from `feature/apriori-multiblock`. An experiment the user allowed if time was left; no product code changed. Context: TODO.md, "Collusion ceiling of long documents".

**Question.** Every block is decrypted with the same offset, so innocent scores spread with the cross-block factor f = 1 + Σ_k B_k(B_k − 1)/(2(ℓ + 1)M), and c\* = M/(z²(1 + 1/ℓ) f) levels off for long documents. Would K public keys (block b under key b mod K, one offset per key and user) remove the cross terms between blocks under different keys, as the derivation says?

**How** (`evaluation/perblock.py`, no engine change). K independent `Setup`s; the signal's blocks are grouped by key, each group encrypted as one signal under its key and decrypted with the leaker's key for it. Innocent scores are sums of independent per-key terms, so the whole leak's deviation is D = √(Σ_key (D_key ‖w_key‖²)²)/‖w‖², with D_key = `trace_deviation` of the key's group. Compared with the closed form √((1 + 1/ℓ) f_K/M), f_K counting only same-key pairs. Production parameters, one leaker per key, 5 records per point (about 4 min).

**Results** (D over the prediction with f_K, mean ± sd over 5 records; the c\* gain is f_1/f_K):

| blocks B | K = 1 | K = 2 | K = 4 | K = 8 |
|---|---|---|---|---|
| 2 | f 1.056, 1.0057 ± 0.0027 | f 1.000, 0.9996, gain 1.06× | f 1.000, 1.0016, 1.06× | f 1.000, 0.9988, 1.06× |
| 5 | f 1.222, 1.0027 ± 0.0017 | f 1.089, 1.0003, 1.12× | f 1.022, 1.0022, 1.20× | f 1.000, 1.0013, 1.22× |
| 18 | f 1.944, 1.0036 ± 0.0004 | f 1.444, 1.0018, 1.35× | f 1.198, 1.0011, 1.62× | f 1.074, 1.0006, 1.81× |
| 36 | f 2.944, 1.0040 ± 0.0007 | f 1.944, 1.0019, 1.51× | f 1.444, 1.0011, 2.04× | f 1.198, 1.0006, 2.46× |

- The prediction with f_K holds to within 0.6% everywhere, so separate keys remove exactly the cross terms between their blocks, and the c\* gain is f_1/f_K as derived. At K = 1 this also checks the cross-block factor itself up to 36 blocks (f = 2.94) at production.
- The small positive offset at K = 1 (0.3–0.6%) is common to every B with the same fixed leaker and shrinks as K grows; X13, which rotates the leaker, finds 1.000 ± 0.001. A user-specific offset energy (one key per point here) is the likely reason; not investigated further.
- With K keys the ceiling grows about K-fold: c\* for a 36-block document is 2.46× higher with K = 8, and K = 4 gives a 36-block document the f a 9-block document has today.

**Costs** (from the design in TODO.md; not measured here): credential K × 2 MB, KeyGen K × about 0.9 s per user, master and public keys K-fold; payload, decryption and tracing time unchanged. The prototype shows the statistics, not the engineering: the signal ciphertext would have to name each block's key, and the store and credential formats would change.

**Conclusion for the decision:** the fix works as derived. Whether it is worth its costs is the user's decision (TODO.md); the recommendation stays "not now", because the ceiling matters only for documents above about 5 blocks against averaging coalitions of thousands.
