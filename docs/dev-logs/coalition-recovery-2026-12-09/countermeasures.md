# Key pooling: why it is structural, and the possible answers (2026-12-09)

Analysis only: nothing here is decided or built. The estimates are rough hand estimates (`estimate.py`), to be confirmed before any choice.

## 1. Why no small change removes it

- **The equations are exact.** For two members, the difference of their decryptions is ⟨c0, δ⟩ mod q with δ = s_i − s_j. Since ⟨a, δ⟩ ≡ 0, this equals ⟨e1, δ⟩, an exact integer linear function of the payload's small randomness e1.
- **It cannot be made to wrap mod q.** The value (≈ 3·10¹¹ at N = 2^15) *is* the watermark difference times Δ. It reaches q/2 only if the watermark reaches q/(2Δ) ≈ 1,267 pt, about 25,000 σ_w, while decryption itself needs it far below that. So this quantity is not a parameter that can be enlarged.
- **So it comes down to counting.** Each extra member adds N exact equations, and e1 has W·N small unknowns (W = 8, the key width). W + 1 members solve it outright. Below that, the leftover freedom is a lattice problem, which gets easier as members join.
- **This holds for every scheme of this shape.** That means one broadcast payload, decryption linear in the key, and the watermark carried by the decryption noise. In all of them, the key-pooling ceiling is set by the width of the payload's randomness, which is roughly the payload's size in polynomials. A change that leaves the payload's size unchanged can add only a constant number of members to the ceiling.

## 2. Below W + 1 (rough)

Primal uSVP on the kernel lattice {x : D x = 0} (rank (W − k)N, det^(1/d) ≈ (σ_g√(WN))^(k/(W−k))); 128-bit core-SVP ≈ β 440:

| N | members 5 | 6 | 7 | 8 |
|---|---|---|---|---|
| 2^15 | β 18,900 | 7,600 | 2,300 | **290** |
| 4,096 | 1,800 | 650 | **144** | **< 50** |
| 2,048 | 790 | **254** | **< 50** | **< 50** |

So today's useful ceiling is about **7 at N = 2^15**. A larger N raises it, a smaller one lowers it. To confirm with the lattice estimator, including the extra mod-q information that c0 gives.

## 3. The options

| | Change | What it buys | Cost / caveat |
|---|---|---|---|
| A | **Widen the key** (smaller gadget base b, or extra random columns in a with offsets solved through the trapdoor) | Ceiling W + 1, safe up to about W − 1: b = 2^5 → W ≈ 14, about 13 members; b = 2^2 → W ≈ 31, about 29 members | Payload ∝ W + 1 polynomials: about 3.8 MB and 8 MB per block (2.4 MB today). Δ, q, σ_g and the calibration change. The watermark gets lighter tails (kurtosis 3(1 + 1/W)). Reverses A5's reason for b = 2^10 |
| B | Offsets only approximately in the nullspace (⟨a, g_i⟩ = small t_i) | u joins the unknowns: + 1 member | Adds user noise u·t_i; not worth doing alone |
| C | Wider e1 | Hardens the 2 to W range only (longer target); same W + 1 | Larger Δ, so q or the value range must give way (q is capped near 2^60) |
| D | **Independent public keys per group** of at most the safe size | Pooling needs that many members of one group | One payload per group: total ≈ (n / group)·(W + 1) polynomials, close to per-user cost when groups are small |
| E | Keys sealed in a trusted viewer or service | Members cannot pool what they cannot read | A trust assumption, not cryptography |
| F | A collusion-secure code at the content level (variants encrypted separately, Tardos tracing) | Pooling yields only the variants the members hold | A different scheme; its ceiling is also about √M (below) |

## 4. Context: copy coalitions have a ceiling of the same order

The c\* bounds (thousands) assume plain averaging. If c members average and add noise of about σ_w (invisible), a member's score stands only about √M / (c√(1 + 1/ℓ)) deviations above the innocents. The ceiling becomes about √M / 5 at n = 1,000 and ε = 10⁻³: 3 at M = 500, 7 at 2,000, 10 at 4,000, 22 at 16,000. **Measured by X3b** (EVALUATION.md, same day): half the members caught at ≈ 10 (M = 4,096) and ≈ 20 (16,384) for noise of σ_w, as predicted. This is the classical limit for any watermark, O(√(M / ln M)) colluders (Ergün, Kilian, Kumar, Eurocrypt 1999).

So today's key-pooling ceiling of about 7 is of the same order as what an informed copy coalition already achieves on ordinary documents. Option A with W ≈ 31 would stop key pooling from being the binding limit for documents up to about 26,000 values.

## 5. Checks before a decision

1. Run the lattice estimator for 2 to 8 members, and for the widened keys.
2. Measure averaging plus noise (a variant of the averaging experiment X3).
3. If option A is chosen: verify the attack at the new width (expect exactly W + 1), and recalibrate Δ.
