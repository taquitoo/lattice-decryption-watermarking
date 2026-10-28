# Development logs

These are development records of the project: the logs of review and coverage passes over the code and tests, kept for their reasoning (what was found, what was changed, how each bound was derived, what was left for a decision). They are not product documentation. For the scheme, the decisions and the threat model read `docs/PIC.pdf`, `docs/DECISIONS.md`, `docs/THREAT_MODEL.md` and `docs/EVALUATION.md`; where a log and those documents disagree, those documents and the code are right, since a log describes the code as it was when it was written.

They are not shipped: the wheels contain only the `ldw_engine` and `ldw` packages (no `docs/`), and `docker/Dockerfile.dockerignore` excludes `docs/dev-logs/` from every image (DECISIONS.md F12).

| Directory or file | What |
|---|---|
| `test-review-2026-10-22/` | A review of the test suite in rounds (C++ engine tests; engine Python tests and helpers; signal, payload, credential, store; client, broadcast, trace, CLI, corpus). `LOG.md` is the index; `round*-findings.md` are the reviewers' reports and `fix-*.md` the fixers' logs. |
| `coverage-2026-10-22/` | A spec-coverage pass: `ALICE.md` lists what the tests assert (read from the tests only), `BOB.md` what the specification requires (read from the paper and the docs only), `COMPARISON.md` maps one onto the other, lists the tests added, and the code findings fixed in c031353. |
| `test-merge-2026-10-23.md` | Merging both onto main after c031353: conflict resolution, the σ_w = 0.05 calibration of the test rings, the tests for the c031353 fixes. |
| `critic-review-2026-10-23/` | A critical review of the merged tests: `MIDDLEWARE.md` (middleware tests and the pytest configuration, findings C-M1 to C-M14). The fixes are logged in `test-merge-2026-10-23.md`. |
| `non-derived-report-2026-10-24.md` | The non-derived leak report (implemented on branch `feature/non-derived-report`, not merged; DECISIONS.md E4 there): the decisions in order, the three variants with their X9 tables, the flaws found and the open questions. |
| `precision-measurement-2026-10-27.md` | X10, written precision (branch `experiment/precision`): the rules R0–R4 and the limits of matching measured on the corpus and PIC.pdf, full tables per document, the cap statistics and the observations for the open decision (TODO.md, "Written precision: fewer decimals"). |
| `wild-corpus-2026-10-27.md` | The wild corpus (DECISIONS.md F13): the source and its terms, the sampling decisions, the text check's allowances for MuPDF's extraction, the runs and the triage of every failure. |
| `x11-snapping-2026-10-28.md` | X11, blind regularity snapping (branch `experiment/x11-snapping`): the attacks as built and the bugs met on the way (single linkage chaining, TeX's alternating 11.955/11.956 leading, watermarked baselines in the metric attack), the full per-document tables, the wild per-family stage, and the reasoning behind the proposed threat-model wording. |
| `x12-detectability-2026-10-28.md` | X12, detectability of a copy from one file (branch `experiment/x12-detectability`): what was built, the runs and their failures, the choices made while measuring (family-relative ranks, the anchor proxy for cross-page consistency, prefixes), observations and what is left open. |
| `apriori-multiblock-2026-10-28/` | The a-priori estimate on multi-block leaks (branch `feature/apriori-multiblock`): the derivation of the cross-block factor f for clean leaks, coalitions, noise and members' spread, the saturation of c\*, `simulate.py` (a seeded slot-domain simulation), X13's raw output, and the offset probes (`offset_probe.cpp` and its analyses, `gadget_probe.cpp`, `zsamplef_probe.cpp`) that found the per-slot covariance of OpenFHE's offsets. |

Paths inside the logs are relative to the repository root unless they name a worktree (`build/wt-test-review`, `build/wt-coverage`), which no longer exist.
