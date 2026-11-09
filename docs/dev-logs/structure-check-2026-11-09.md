# D0: structure-preserving watermark, feasibility check (2026-11-09)

Track D0, a cheap offline check: does a watermark that keeps the layout's own
structure resist X11's blind snapping better than today's per-value one?
Harness only: `evaluation/structure.py`, nothing in `ldw/` or `engine/`.
Result: **no**. Neither variant beats the per-value design on any document
class, except where it is only a larger amplitude.

## Setup

- Variants, simulated on the leaker's real decrypted copy (watermark replaced,
  written with `snapping.write`: the copy's decimals, error feedback):
  - **current:** today's w_i.
  - **D-only:** every exact alignment group of the original (same axis, same
    absolute position; repeat groups are subsets of these) shares the
    watermark of its first member's slot. M_eff = groups + singletons.
  - **D+c b:** a·w_i + b·w_g, with w_g from a second record's expected
    watermark (one slot per group). Equal visibility on grouped values,
    a² + b² = 1, b ∈ {0.5, 0.7}. "free": a = b = 1 (σ_total = 0.07 pt).
- Scoring: every domain is a linear functional ⟨u, W_j⟩ of one record, so
  `trace_threshold(u)` rescaled is valid (A15). current and D-only: absolute
  and operand domains at ε/2 each (ε = 10⁻⁶). D+c: per-value absolute and
  operand domains (record 1) at ε/4 each, the group domain (record 2) at ε/2.
  A group slot collects its members' residuals averaged (`--weight mean`, the
  default: every group counts once). Summing them (`--weight sum`) gave
  lower D-only and group margins: the largest groups (left margins) dominate.
- `bench.DOCS_QUICK`, 2 records, 20 users; X14's rounding, X11's step / align /
  repeat, C2–C4, and two inter-group attacks: **anchor g** (X6's block snap:
  per attacker cluster, the circular mean of the fractional parts on a g pt
  grid removed when below 0.2 pt) and **gapsnap g** (each cluster's distance
  to the most populated cluster rounded to a multiple of g when within
  0.2 pt). About 6.5 min per run with `OMP_NUM_THREADS=2`.

## Results (`build/evaluation/D0.json`, mean weighting)

M_eff: integer 59 of 4,960; reportlab-integer 60 of 17,920; writer-report 86
of 324; chromium-page 123 of 310; xelatex-cjk 46 of 82; latex-article 676 of
1,908.

Best-domain leaker margin (score/threshold, mean of 2 records; < 1: not
accused). Clean cost in B0 units (rms/B0): current 0.93–1.00, D-only
0.87–1.23, D+c 0.5/0.7 0.93–1.09, D+c free 1.18–1.55.

| document | encoding | none | align x | repeat | step y | anchor 1 | C2 | C3 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| integer | current | 11.2 | 7.8 | 1.5 | 6.6 | 11.1 | 0.31 | erased |
| | D-only | 1.19 | 1.19 | 1.19 | 0.20 | erased | 0.20 | 0.20 |
| | D+c 0.7 | 8.3 | 5.0 | 1.17 | 5.7 | 10.9 | 0.20 | erased |
| reportlab-integer | current | 21.6 | 15.2 | 1.6 | −0.07 | 21.6 | −0.07 | −0.07 |
| | D-only | 1.27 | 1.27 | 1.27 | −0.03 | erased | −0.03 | −0.03 |
| | D+c 0.7 | 16.8 | 10.0 | 1.25 | 0.10 | 21.1 | 0.08 | 0.08 |
| writer-report | current | 2.87 | 2.15 | 2.87 | 0.70 | 1.93 | 0.09 | 0.03 |
| | D-only | 1.61 | 1.61 | 1.61 | 0.22 | 1.23 | 0.21 | 0.06 |
| | D+c 0.7 | 2.18 | 1.56 | 2.18 | 0.46 | 1.52 | 0.29 | 0.28 |
| chromium-page | current | 2.84 | 2.45 | 2.68 | 1.65 | 2.54 | 0.76 | 0.54 |
| | D-only | 1.80 | 1.76 | 1.79 | 1.27 | 1.59 | 0.84 | 0.86 |
| | D+c 0.7 | 2.41 | 2.02 | 2.18 | 1.24 | 2.19 | 0.66 | 0.53 |
| xelatex-cjk | current | 1.53 | 1.33 | 1.53 | 1.00 | 0.98 | 0.68 | 0.60 |
| | D-only | 1.19 | 1.19 | 1.19 | 0.85 | 1.00 | 0.83 | 0.75 |
| | D+c 0.7 | 1.34 | 1.17 | 1.34 | 0.91 | 0.93 | 0.59 | 0.54 |
| latex-article | current | 7.00 | 5.01 | 6.52 | 4.43 | 5.73 | 1.35 | 0.80 |
| | D-only | 4.16 | 4.16 | 4.12 | 1.60 | 3.17 | 1.40 | 1.01 |
| | D+c 0.7 | 5.74 | 3.97 | 5.31 | 3.67 | 4.59 | 1.07 | 0.72 |

D+c 0.5 lies between current and D+c 0.7. C4 and the rounding attacks escape
every encoding (margins ≤ 0.9, mostly erased), except round absolute g=0.5 on
the two integer documents under D+c free (caught in 1 of 2 records, 1.56 and
1.22): the larger amplitude (0.07 pt), not the structure. No false
accusation in any trace (both weightings).

Group-domain margin of D+c (record 2 alone, at ε/2): 1.2–1.7 clean on
integer, reportlab-integer and latex-article, 0.1–1.05 on the small
documents; unchanged by align and repeat (the cluster median keeps the common
w_g, as predicted), but 0.0–0.6 under step, C2, C3, C4 and rounding, the
attacks that already defeat the per-value domains.

## Findings

1. **D-only loses.** Clean margins fall with √(M_eff/M) (to 1.2–1.3 on the
   integer documents, 60 groups). It survives align and repeat by
   construction, but current already does. Anchor snapping erases it on
   whole-number documents, as X6 predicted: the shared offset of a group on
   a grid is exactly what the attacker estimates and removes. It is never
   better than current where current fails.
2. **D+complement adds nothing where it matters.** Its group component
   survives exactly the attacks (align, repeat, anchor, gapsnap) that the
   per-value component also survives. The attacks that break today's design
   (step snapping on regular documents, C2–C4, rounding) also remove w_g:
   step and progressions move whole groups, and rounding returns them to
   the grid. With equal visibility it costs 10–25% of the per-value margin
   (a = 0.71–0.87 and ε/4 instead of ε/2) and adds a second record per
   document.
3. **Inter-group attacks are harmless to the per-value design.** Removing
   each cluster's common offset or snapping cluster gaps lowers current's
   margin by 1–36% (the most on writer-report and xelatex-cjk at anchor
   1 pt; xelatex-cjk, M = 82, dips just below 1 in one record). They matter
   against group-coherent offsets, not against independent ones.
4. Side note: on reportlab-integer, step y g=0.15 and C2–C4 displace the
   copy by 29–537 B0 RMS (current: 65 for step, 37 for C2–C4): the step
   attack misplaces absolute lines there. These rows are escapes at a
   visible cost, not real escapes (X11's harness; worth a look before X14
   is reported).

## Caveats

- 2 records per cell; margins move by about 10% between runs. The run with
  summed groups (`build/evaluation/D0-sum.json`) gives the same conclusions.
- Groups are the original's *exact* alignment groups. An implementation
  would need them from the Syntax, and their structure is then public to a
  leaker who decrypts.
- Not tested: a group component on groups the attacker cannot see (e.g.
  secret random partitions); X6's argument suggests it would only add noise.
