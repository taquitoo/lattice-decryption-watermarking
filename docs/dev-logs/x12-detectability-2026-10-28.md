# X12: detectability of a copy from one file (2026-10-28)

Branch `experiment/x12-detectability` (worktree `build/wt-x12`), from main at 5e66e08 (C7's revision included). Design: DECISIONS.md G7; results: EVALUATION.md X12. Every number below was recomputed on this main; no earlier figure (X10's zero shares, the exposure study, the wild survey) was reused.

## What was built
- `evaluation/detectability.py`: features of one file (structure, syntax, values; `FEATURES` lists each with its direction and class), simulated copies (`split` + `inject` with seeded 0.05 pt noise: matched, legacy manifest, exact zeros exempt), a sandboxed worker per wild file (`python -I`, 2.5 GB address space, 600 s, the 11 files known to exceed the limits skipped), the corpus through the real pipeline, and the analysis (per-feature AUC within families, family-relative ridge logistic regression with 5-fold CV by file, tiers, false alarms on the wild originals, Signal prefixes).
- Hooks: `run.py --only X12` (named only, also not in `--quick`); `figures.py` draws `docs/evaluation/x12-auc.png` and `x12-size.png`.
- No middleware change. No new test: the helpers are analysis code, checked against the real pipeline (simulated vs real copies agree) rather than unit-tested.

## Runs
- Trial on 30 wild files (38 s), then the standard sample: 14,966 s with 2 workers next to another wild run and X11 (2.5 s per file at first, about 7.5 s per file under load). 1,966 ok, 16 unsupported, 11 skipped, 5 damaged (pikepdf cannot find a trailer), 1 over 2.5 GB (`3080408.pdf`), 1 timeout (`5214695.pdf`).
- `run.py --only X12`: corpus 33 s (3 users, 10 documents), analysis 88 s.

## Decisions taken while measuring
- **Family-relative ranks** instead of raw features in the combined detector: one model for 34 families, and "unusual for this producer" is what a careful attacker tests. A copy is never ranked against its own original.
- **Directions fixed a priori** for single-feature AUCs (`FEATURES`), so an AUC below 0.5 shows a feature moving the other way in a family.
- **Cross-page consistency** has no direct measure: `SignalValue` has no page or stream index (C10), and adding one is a middleware change. The proxy is unchained anchors repeated exactly (running heads and aligned blocks repeat their `Tm`/`cm` origins).
- **Size dependence on prefixes** of the same files (first m values) rather than across documents of different sizes; whole documents binned by M are reported too. The prefixes stop at 10 values; smaller ones were not computed.

## Observations
- The qpdf header comment alone is a near-perfect detector; PIC.pdf itself carries it (it was linearized by qpdf), as do 25% of the Chrome family's and 9% of TeX's web files.
- Simulated and real copies agree on every value feature (EVALUATION.md X12), so the wild results stand for real copies.
- The detection rate at 1% false alarms falls for prefixes of 3,000 values (76%) while binned whole documents show no drop: most likely composition (514 long files from a few families, compared only with long originals of their family), not size.
- The error messages of damaged files carry a Python object address (`<_io.BytesIO object at 0x…>`), harmless but noisy.

## Left open
- Exempting all predictable values (not only zeros) and its cost in M and tracing (X11's snapping is the attack that reads them).
- The cosmetic fixes (TODO.md, "The protection is still detectable") and whether they are worth doing: the user's decision.
- The threat model's wording "not provided" for hiding is a measured fact; whether to aim for undetectability is a policy question left to the user.
