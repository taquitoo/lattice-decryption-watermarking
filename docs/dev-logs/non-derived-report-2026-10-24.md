# Non-derived leak report: development log (2026-10-23/24, `feature/non-derived-report`)

How the tracer came to report leaks that are not derived from a watermarked copy, and to trace partly re-set leaks on their derived values. This log covers the variants tried, the flaws found, and what is still open. The final design is DECISIONS.md E4. The measurements are EVALUATION.md X9. Where this log disagrees with them, they are right.

## The problem

Tracing assumes the leak was derived from a recipient's copy. A re-typeset, retyped or recognized layout carries nothing of the leaker's key, so the tracer accuses nobody (except with probability ε), and it used to print only "No user accused." An operator could read that as "the leaker is not among the users" (TODO.md, "Report leaks that are not derived from a watermarked copy").

Partial re-sets cause a second problem. A few values moved far (hundreds of points) dominate ‖r‖², so the leaker's score in the absolute and operand domains drops to about 0, although most values still carry the watermark.

## Decisions, in order

1. **2026-10-23/24, the user: the first design (v1).**
   - Classify each value by its absolute residual: restored (|r| ≤ 10⁻⁵ pt), shifted (≤ T = 1 pt), moved far (> T).
   - Verdict from the moved fraction: ≤ 5% "derived", > 90% "not derived", "partly derived" in between.
   - For "partly derived" only, a third domain scores v = r·1{|r| ≤ T} with the per-trace bound; ε is split in thirds (halves without chains).
   - Report the verdict and the fractions in `TraceResult` and in the CLI.
2. **2026-10-24, the user, after v1's X9 run.**
   - (a) Run the third domain whenever at least one value moved far, decoupled from the verdict.
   - (b) Judge "moved far" so that rounding is not taken for re-typesetting. The user specified that both the absolute and the operand residual must exceed T, and that the mask uses the same rule (v2).
3. **2026-10-24, Claude, the user having delegated the rule after v2's X9 run (v3, final).**
   - Classification: a value is moved far if its operand residual |(D r)_i| > T, or if an earlier value of its chain is moved far. Chain starts use r_i.
   - The mask stays absolute: v = r·1{|r| ≤ T}.
   - The domain runs whenever anything moved far, as in decision 2(a).

## Variants and their X9 runs

All runs use production parameters on `latex-article` (M = 1,908; 416 chain starts and values without a chain), with 20 users, ε = 10⁻⁶, 10 seeded repetitions per re-set fraction, and one trace for "none" and each rounding. Re-set values go to random positions uniform over the document's range. A margin is score / threshold; above 1 accuses. No variant ever accused an innocent user (largest innocent margin 0.62 overall).

### v1: absolute residual for classification and mask; the domain only for "partly derived"

| attack | verdict | restored / shifted / moved | accused | margin: abs / ops / derived-only | derived-only had it run |
|---|---|---|---:|---|---:|
| none | derived | 0.05 / 99.95 / 0% | 1/1 | 6.84 / 5.59 / – | 6.76 |
| re-set 1% | derived | 0.02 / 99.0 / 0.99% | **0/10** | 0.07 / 0.01 / – | 6.69 |
| re-set 5% | derived | 0.02 / 95.0 / 4.98% | **0/10** | 0.03 / 0.00 / – | 6.60 |
| re-set 10% | partly | 0.02 / 90.0 / 10.0% | 10/10 | ≈0 / ≈0 / 6.36 (6.07–6.58) | |
| re-set 30% | partly | 0.02 / 70.0 / 29.9% | 10/10 | ≈0 / ≈0 / 5.46 (4.83–5.77) | |
| re-set 50% | partly | 0.02 / 50.0 / 50.0% | 10/10 | ≈0 / ≈0 / 4.48 (3.17–5.00) | |
| re-set 70% | partly | 0.02 / 30.1 / 69.9% | 10/10 | ≈0 / ≈0 / 3.15 (2.69–3.83) | |
| re-set 90% | partly | 0.01 / 10.2 / 89.9% | 8/10 | ≈0 / ≈0 / 1.26 (0.88–1.72) | |
| re-set 100% | not derived | 0 / 0.12 / 99.88% | 0/10 | ≈0 / ≈0 / – | |
| operands to 0.1 | derived | 1.1 / 98.9 / 0% | 1/1 | 3.08 / 5.30 / – | 3.05 |
| operands to whole units | **partly** | 1.2 / 89.0 / 9.8% | 0/1 | 0.22 / 0.57 / 0.22 | |

Re-typesetting was not in the experiment yet. Classified offline under v1's rule, it is 99.9% moved: "not derived".

### v2: both residuals beyond T to classify, the same rule for the mask; the domain whenever anything moved

| attack | verdict | restored / shifted / moved | accused | margin: abs / ops / derived-only (range) |
|---|---|---|---:|---|
| none | derived | 0.05 / 99.9 / 0% | 1/1 | 6.96 / 5.82 / – |
| re-set 1% | derived | 0.02 / 99.0 / 1.0% | 10/10 | 0.08 / 0.11 / 6.89 (6.67–7.07) |
| re-set 5% | derived | 0.02 / 95.0 / 5.0% | 10/10 | 0.04 / 0.04 / 6.77 (6.65–6.94) |
| re-set 10% | partly | 0.02 / 90.0 / 10.0% | 10/10 | ≈0 / ≈0 / 6.57 (6.35–6.73) |
| re-set 30% | partly | 0.01 / 70.1 / 29.9% | **8/10** | ≈0 / ≈0 / 4.59 (−0.04–6.01) |
| re-set 50% | partly | 0.01 / 50.1 / 49.9% | **8/10** | ≈0 / ≈0 / 3.62 (0.09–4.97) |
| re-set 70% | partly | 0.01 / 30.1 / 69.9% | **4/10** | ≈0 / ≈0 / 1.29 (−0.05–3.91) |
| re-set 90% | partly | 0.01 / 10.2 / 89.8% | **4/10** | ≈0 / ≈0 / 0.63 (−0.14–1.62) |
| re-set 100% | not derived | 0 / 0.3 / 99.7% | 0/10 | ≈0 / ≈0 / −0.08 |
| operands to 0.1 | derived | 0.63 / 99.4 / 0% | 1/1 | 3.75 / 5.58 / – |
| operands to whole units | derived | 1.21 / 98.8 / 0% | 0/1 | 0.14 / 0.59 / – |

Classified offline under v2's rule, re-typesetting that keeps the leading is only 21.7% moved ("partly derived"), and so is a block moved with the copy's operands (21.8%).

On the test store (N = 2048), the half-re-set leak (±U(2, 30) pt per value) fell from a derived-only margin of 3.84 ± 0.10 to 0.08 ± 0.17 over 30 runs. The leaker was never caught.

### v3 (final): operand residual propagated down chains to classify, absolute mask; the domain whenever anything moved

| attack | verdict | restored / shifted / moved | accused | by | margin: abs / ops / derived-only (range) |
|---|---|---|---:|---|---|
| none | derived | 0 / 100 / 0% | 1/1 | abs, ops | 6.89 / 5.70 / – |
| re-set 1% | partly | 0 / 87.4 / 12.6% | 10/10 | derived-only | −0.01 / −0.06 / 6.77 (6.59–6.87) |
| re-set 5% | partly | 0 / 59.1 / 40.9% | 10/10 | derived-only | −0.06 / −0.04 / 6.64 (6.58–6.71) |
| re-set 10% | partly | 0 / 44.8 / 55.2% | 10/10 | derived-only | 0.09 / 0.12 / 6.41 (5.90–6.60) |
| re-set 30% | partly | 0 / 22.8 / 77.2% | 10/10 | derived-only | 0.08 / 0.06 / 5.55 (5.24–5.85) |
| re-set 50% | partly | 0 / 14.0 / 86.0% | 10/10 | derived-only | −0.11 / −0.07 / 4.57 (3.69–4.92) |
| re-set 70% | not derived | 0 / 7.2 / 92.8% | 10/10 | derived-only | −0.01 / 0.10 / 3.07 (2.02–3.83) |
| re-set 90% | not derived | 0 / 2.4 / 97.6% | 10/10 | derived-only | −0.01 / −0.01 / 1.42 (1.15–1.83) |
| re-set 100% | not derived | 0 / 0 / 100% | 0/10 | – | −0.03 / 0.03 / 0.03 (ran in 9) |
| re-typeset keeping the leading | not derived | 0 / 0.3 / 99.7% | 0/10 | – | −0.05 / −0.09 / −0.20 (ran in 3) |
| blocks moved, copy's operands kept | not derived | 0 / 0.1 / 99.9% | 0/10 | – | −0.01 / −0.02 / −0.03 (ran in 5) |
| operands to 0.1 | derived | 0.89 / 99.1 / 0% | 1/1 | abs, ops | 3.24 / 5.41 / – |
| operands to whole units | derived | 1.21 / 98.8 / 0% | 0/1 | – | 0.16 / 0.62 / – |

The full run took 213 s, with 103 traces and no false accusation. On the test store, over 160 runs each: half the pages re-set gives a margin of 3.82 ± 0.11; 1% and 5% re-set at random give 5.37 ± 0.11 and 5.22 ± 0.10.

## Flaws found, and what fixed them

- **The 1–5% gap (v1).** Below the 5% cut-off the third domain did not run, and 19 re-set values of 1,908 hid the leaker in every trace. The masked residual would have given a margin of 6.6–6.7. Fixed by decision 2(a): the domain runs whenever anything moved far.
- **Rounded copies called "partly derived" (v1).** Rounding operands to whole units changes each by at most 0.5 pt, but the errors accumulate down a chain, and 9.8% of the absolute positions passed 1 pt. Fixed by classifying on the operand residual (v2 and v3).
- **The both-residuals mask drowning the domain (v2).** A value with |r| ≫ T but a small operand residual stayed in the mask. This happens with neighbouring re-set lines that landed within 1 pt of each other relative to the original, or with the tail of a moved block. One such value at 15 pt outweighs 10⁵ watermarked values. Fixed in v3 by keeping the mask absolute.
- **Re-typesetting that keeps the leading (v2).** The chain starts move but every later operand is unchanged, so v2 called about 78% of the layout shifted. Fixed by v3's propagation: a line placed relative to a moved line has moved.

## Consequences of the final rule to keep in mind

- **The verdict measures how much of the layout moved, not how many values were edited.** 1% of the values re-set at random moves 12.6% of the article's layout, and 70% re-set already reads "not derived" while the leaker is still accused. Tracing does not use the verdict; the CLI says that an accusation on a "not derived" leak rests on the derived values.
- **A shifted value can sit far from its original** (the tail of a chain whose operands drifted). That is why the mask is absolute.

## Open questions

- **The margin at 90% re-set values (about 1.4; in v1 2 of 10 traces missed).** Values that land within T = 1 pt of their original by chance stay in the mask with residuals up to 1 pt. A smaller T, or a mask weighted by |r|, would keep fewer of them (TODO.md, "Derived-only domain: chance values and moved blocks").
- **Blocks moved with the copy's own operands escape.** The watermark is in every operand but the chain starts, and those starts' large operand residuals drown the operand domain. An operand-domain mask (drop operands beyond T) would likely trace it. It needs a fourth domain or a change to the third, and its own ε share.
- **The cut-offs (5%, 90%) under propagation.** They were chosen for counts of edited values. With propagation they count moved layout, so a reader may expect "partly derived" where the tool says "not derived". Consider reporting the fraction of chain starts moved, or the edited operands, next to the moved fraction.
- **T = 1 pt is fixed.** For documents with large operand units (cairo, k = 8–40) or coarse rounding by a leaker (to 2 pt), operands can move by more than T without re-typesetting. X9 covers only the LaTeX article.
