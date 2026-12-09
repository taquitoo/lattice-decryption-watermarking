# Evaluation

Experiments that measure tracing against the paper's §6 bounds, at production parameters (N = 2^15, σ_w = 0.05 pt), through the `ldw_engine` and `ldw` Python APIs. The results and their discussion are in [docs/EVALUATION.md](../docs/EVALUATION.md); design choices are in docs/DECISIONS.md (G1, G2).

```bash
uv run python evaluation/run.py              # X1-X6 (~20 min at production parameters)
uv run python evaluation/run.py --quick      # small sizes, ~20 s: a smoke test
uv run python evaluation/run.py --only X2    # one experiment
uv run python evaluation/figures.py          # docs/evaluation/*.png from the results
```

| Experiment | What it measures | Paper |
|---|---|---|
| X1 `separation` | A single leaker's score, the largest innocent score and the per-trace threshold as the number of values M grows (16 to 65,536), 5 records each | §6.1, Eq 8 |
| X2 `quantization` | The leaker's score after rounding every value to a grid of step δ (unrelated grid, as Eq 9 assumes, and a grid aligned with round originals) or adding noise of the same variance, on two corpus Signals (a LaTeX article; a ReportLab document with whole-number coordinates) and a full synthetic block | §6.2, Eq 9 |
| X3 `collusion` | The fraction of an averaging coalition of c users that is accused (the tracer is not told c), c = 1 to 256, at M = 4,096 and 16,384, with the a-priori estimate for c next to the per-trace threshold | §6.3, Eq 10 |
| X4 `pdf_attacks` | The real pipeline on the corpus's LaTeX article: the leaker re-saves the PDF with fewer decimals, or 2–3 users average their PDFs | §5, §6 |
| X5 `dither` | An integer-coordinate PDF rounded back to its grid (operands or absolute positions), for dither widths A = 0 to 2 pt, with the displacement every copy pays | §6.2 (DECISIONS.md C9) |
| X6 `invisible_offsets` | Whether an offset that keeps every text block's internal alignment (a rigid shift per block, invisible) protects integer coordinates against rounding, and against an attacker who snaps each block back onto the grid | §6.2 (DECISIONS.md C9) |
| X7 `calibration` | Not in the default run (`--only X7`, about 35–50 min): false accusations of the per-trace threshold over about 10⁵ innocent scores (1,000 users reused across 120 records at M = 256 and 4,096, single leakers and 4-user coalitions), and the tail of the scores normalized by `TraceDeviation` against N(0, 1) and the sub-Gaussian bound | §6.3 (DECISIONS.md A15, G3) |
| X8 `coalition_bounds` | Not in the default full run (`--only X8`, about 15 min; in the default `--quick` run): averaging coalitions sampled densely around c\*/4 and c\* (200 users, M = 1,024 and 4,096, 100 records), the fraction of members caught against the Gaussian member model, the members' spread and their score tail | §6.3, Eqs 26–27 (DECISIONS.md A14, G4) |
| X10 `written_precision` | Not in the default full run (`--only X10`, about 15 min; in the default `--quick` run): candidate written-precision rules (today's C7 step, 3 decimals without and with error feedback, the original's own decimals per document and per operator) rewriting the same decrypted copy, on the nine corpus PDFs and PIC.pdf through the real pipeline (20 users): added error, leaker margins in both domains, false accusations, written decimals against the original's; the limits of matching (the coarsest step allowed swept from 0.001 to 0.05 pt, the 10⁻⁹ pt floor) | §5, §6 (DECISIONS.md C7, G5) |
| X11 `snapping.snapping` | Not in the default full run (`--only X11`, about 35 min; in the default `--quick` run): blind regularity snapping of a decrypted copy by an attacker with only that copy (zeros, line steps, alignments, grids, repeated elements, progressions, font-metric run starts, coherent drift after step snapping, combined pipelines; 169 configurations) on eight corpus PDFs and PIC.pdf (20 users): displacement and relative cost, leaker margins in both domains, false accusations, values restored, the watermark kept and the noise added. `snapping.py --wild` runs 15 of them on the wild per-family subset | §6 (DECISIONS.md G6) |
| X12 `detectability` | Not in any default run (`--only X12`, about 4 h with the wild sample, resumable): whether one file gives a protected copy away, against PDFs of the same producer: 25 features (file structure, content-stream syntax, Signal values), per-feature and combined (logistic, family-relative, cross-validated) detectors, on the corpus through the real pipeline and on simulated copies of the 2,000-file wild sample (today's rule, the legacy rule, exact zeros exempt), with detection against document size | §5 (DECISIONS.md C7, G7) |
| X13 `multiblock` | Not in the default run (`--only X13`, about 1 h; in `--quick`): the a-priori model on documents of 1 to 5 blocks: the per-trace deviation against the closed form with and without the cross-block factor f, the estimate over τ, innocent S/D and coalition members' spread, for clean, noisy, rounded and averaged leaks | §6 (DECISIONS.md A14, G8) |
| X16 `performance` | Not in the default run (`--only X16`, about 10 min, on a quiet machine; in `--quick`): the time of every engine operation (medians of 30 repetitions, at 1 and default OpenMP threads), the size of every key and ciphertext, and encrypt, decrypt and trace on four documents next to the same PDF handling without the lattice scheme and to AES-GCM (DECISIONS.md G10) | §7, §8 |

Experiments come in three kinds (DECISIONS.md G12):

**Evaluations of the scheme**: they measure the system as built, have a section in docs/EVALUATION.md, and most run from `run.py`.
- `common.py`: the population of users, tracing helpers, the corpus loader, and the closed-form predictions (innocent spread, δ*, c*).
- `experiments.py`: the experiments; `run.py` runs them and writes `build/evaluation/<X>.json` (git-ignored).
- `figures.py`: the figures in `docs/evaluation/`.
- `detectability.py`: X12's features, simulated copies, sandboxed wild workers and analysis (`--wild`, `--analyse` run its parts alone).
- `multiblock.py`: X13, the a-priori estimate on documents of several blocks.
- `performance.py`: X16, times and sizes.
- `exposure.py`: per corpus document, how many Signal values are predictable without keys (grids, shared line starts, constant leading) and the decimals written by producer and client (EVALUATION.md, "Exposure").
- `scale.py`: a manual scale test (not in `run.py`): a 5,000-user store (about 10 GB of keys, deleted afterwards), the time and peak memory of tracing with several batch sizes.
- `security_estimate.py`: the lattice-estimator run (SageMath, in Docker; instructions in its docstring), reported in EVALUATION.md, "Security estimate".
- Results: `run.py` writes to the git-ignored `build/evaluation/`; `scripts/freeze_results.py` keeps a compressed copy of a finished run in `docs/evaluation/data/`, which `figures.py` reads when there is no local result.

**Design studies**: evidence for a decision, kept on `main` and cited by that decision's DECISIONS.md entry, whether the decision was adopted or rejected. None runs from `run.py`.
- `bench.py`: the robustness harness (DECISIONS.md G9), a shared module for studies of defences against rounding and snapping, with `render.py`, the render study behind the visibility budgets; neither is an experiment of `run.py`.
- `shaping.py`: Track A1, perceptual shaping simulated offline (a public per-value scale κ; the `grid` and `line` rules at κσ_w = 0.1–0.3 pt) on the robustness harness, the κ scorer checked by brute force; `grid_values` classifies grid-valued originals (`build/evaluation/A1.json`; docs/dev-logs/shaping-a1-2026-11-09.md).
- `perceptual.py`, `grid_population.py`: the per-class classifier and renders (the user's per-class judgement, 2026-11-10; G9's budgets) and the class × whole-point shares over every corpus (`build/perceptual-render/`).
- `shaping_maps.py`: X15, the shaping-map study behind DECISIONS.md C13 (G11; maps 1–10, `--add-maps` resumes after an interrupted run).
- `rms_study.py`, `rms_study_measures.py`, `rms_study_viewer.html`: the blind RMS visibility study (2026-11-12). They run on import, from the wild corpus and the study's saved answers.
- `redistill.py`: X17, re-distilled leaks (not in `run.py`; several hours, host only, one process at a time under `X17_MEM_GB`): copies re-saved by nine PDF tools in the `ldw-redistill` image (`docker/redistill.Dockerfile`), traced, their glyph positions correlated with each user's copy, and the identification checks' survival; raw data and `REPORT.md` in `build/evaluation/x17/`.
- `truncation.py`: the study behind DECISIONS.md D18 (partial leaks; not in `run.py`, about 1 min for `trace` and 1–2 h for `candidates`, one process at a time under `TRUNC_MEM_GB`): partial copies of the corpus and `PIC.pdf` traced at production, and the candidates per leak over X17's 159 originals (key-free); output in `build/evaluation/truncation/` (`TRUNC_BUILD` names another build folder).
- `map_viewer.py`, `map_viewer.html`, `perceptual_viewer.html`: the viewers in which the user judges one X15 map (`--map 9` for the pending check) or the per-class renders.
- The raw data of X15 and these studies (2026-11-10 to 15) is in the worktree `build/worktrees/perceptual-render/build/`.
- `structure.py`: the D0 check behind DECISIONS.md C12 (no structure-preserving watermark): two group-coherent variants against the per-value watermark on the robustness harness (`build/evaluation/D0.json`; docs/dev-logs/structure-check-2026-11-09.md). Not an experiment of `run.py`.
- `perblock.py`: the prototype behind DECISIONS.md A28 (per-block keys, not adopted): K public keys against the collusion ceiling, the per-trace deviation against the closed form with the same-key factor f_K (`build/evaluation/perblock.json`; docs/dev-logs/per-block-keys-2026-10-28.md). Not an experiment of `run.py`.

**Explorations** stay on their own branch, with a dev log, until they become a design study or are dropped. They are listed in docs/TODO.md, "Experimental branches".

Every trace accuses with the per-trace threshold (DECISIONS.md A15) and records its false accusations; the a-priori `AccusationThreshold` is recorded where the predictions use it. Lattice randomness comes from OpenFHE and is not seeded, so numbers vary slightly between runs; the attacks' randomness is seeded. X2 and X4 use the test corpus (`corpus/`, DECISIONS.md F7).
