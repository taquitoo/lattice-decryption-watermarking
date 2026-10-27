# Written precision: the X10 measurement (2026-10-27)

Branch `experiment/precision` (worktree `build/wt-precision`). A measurement for the open decision in TODO.md, "Written precision: fewer decimals": how writing fewer decimals affects fidelity, tracing and detectability across real documents. The user leans toward matching the document's own precision, within limits to be studied, plus error feedback. **No decision is taken here**; the product code (`middleware/ldw`, `engine`) is unchanged and every rule is prototyped inside the experiment. The design of the experiment is DECISIONS.md G5; the summary is EVALUATION.md, X10.

## Method

- **Pipeline.** Production parameters (N = 2^15, σ_w = 0.05 pt), a store of 20 users (kept in `build/evaluation/X10-store`), `encrypt_document` → `decrypt_document` (the leaker's copy) → `trace_document` (both domains, per-trace threshold, ε = 10⁻⁶ split ε/2 per domain). Leakers rotate over the users.
- **Documents.** The nine corpus PDFs and `docs/PIC.pdf`. 6 records per document, 15 for documents with M < 500 (xelatex-cjk, lualatex-a0, writer-report, chromium-page, cairo-slides, scan).
- **One decrypted copy per record, rewritten under every rule.** The experiment also decrypts the same `c_sig` with the engine, which gives the raw doubles the client injects; adding the manifest's coarse offsets (C3) gives the target positions. Every rule rewrites the client's copy from those same targets with the public API (`signal_values`, `format_operand`, `rewrite_signal` with exact `Decimal`s; C10). So differences between rules are the rounding alone, not lattice noise.
- **Rules.**
  - **R0** today: the client's copy itself (C7: step in [10⁻⁶, 10⁻⁵) pt, no error feedback).
  - **R1** 3 decimals of the operand unit, no feedback: each `Td`/`TD` operand is the rounded difference of the targets, so errors add up along a chain.
  - **R2** 3 decimals with error feedback: each chained difference is computed from the previous position *as it will be read back* (chain links from `SignalValue.prev`), so every position carries one rounding error.
  - **R3** match the document: D = the maximum decimals of the *original's* Signal operands, with feedback; cap: never a step coarser than 0.01 pt in page points (extra decimals when k·10⁻ᴰ > cap); floor: never a step below C7's 10⁻⁶ pt.
  - **R4** as R3, with D per operator class (`Td`/`TD`, `Tm`, `cm`).
  - **Limits sweep.** R3 with caps 0.001, 0.002, 0.005, 0.01 (= R3), 0.02, 0.05 pt; "D3 cap c": R2's fixed 3 decimals with feedback under the same caps (the TODO's candidate design, and how a cap meets large units k); "R3 floor 1e-9": R3 with the security floor 10⁻⁹ pt instead of C7's step, so a many-decimal producer (Chromium, up to 7) is matched in full.
- **Metrics per document × rule.** Added error = read-back position − target (RMS, max, RMS/σ_w); the std of the residual as traced ("shown std", copy − original); the leaker's score and margin (score/threshold) in both domains, caught, false accusations, untraceable; written decimals of the copy against the original: share of operands with more decimals than the original's maximum (overall and per operator class), the decimal histogram, the share of whole numbers and zeros; added error by chain depth (R0, R1, R2); how often the cap or the floor overrides the match.
- **Sanity checks, asserted on every record and rule.** `inject` of the raw doubles reproduces the client's copy byte for byte (R0 is exactly today's client). Rewriting and extracting gives back the positions the rule meant to write (within 10⁻⁹ pt). With feedback, every read-back position is within half a step of its target. Identical rewritten bytes reuse one trace.
- **Runtime.** 918 s wall (15.3 min; 3,085 s CPU, 346% CPU, 364 MB peak RSS), the 20 users reused from the interrupted first attempt. Per record: 1.5 s (lualatex-a0) to 46 s (reportlab-integer, M = 17,920, two blocks); PIC 17 s. Quick run (`--quick`: 3 documents, 1 record, 4 users): 11 s.
- **Code.** `evaluation/experiments.py` (`written_precision` and helpers), `run.py` (X10 in FULL and QUICK; not in the default full run, in the default `--quick`), `figures.py` (`docs/evaluation/x10-precision.png`, `x10-limits.png`). Raw results: `build/evaluation/X10.json`.

## The documents

"D" is the maximum decimals the original writes in its Signal operands; "D per class" by operator class. Chain depth = the longest `Td` chain.

| document | M | records | k | max chain depth | D (doc) | D per class | original decimals |
|---|---:|---:|---|---:|---:|---|---|
| `latex-article` | 1908 | 6 | 1 | 56 | 3 | Td 3, cm 3 | 3: 64%, 0: 33%, 2: 2% |
| `xelatex-cjk` | 82 | 15 | 1 | 32 | 3 | cm 0, Td 3 | 3: 61%, 0: 35%, 2: 2%, 1: 1% |
| `lualatex-a0` | 56 | 15 | 1 | 0 | 3 | Tm 3, cm 3 | 3: 91%, 0: 9% |
| `writer-report` | 324 | 15 | 1 | 0 | 3 | Td 3 | 3: 50%, 1: 25%, 0: 25% |
| `chromium-page` | 310 | 15 | 0.24–1 | 20 | 7 | cm 5, Tm 6, Td 7 | 0: 56%, 6: 25%, 3: 9%, 5: 5%, 7: 2% |
| `reportlab-integer` | 17920 | 6 | 1 | 0 | 0 | cm 0, Tm 0 | 0: 100% |
| `gs-redistilled` | 846 | 6 | 0.1–1 | 12 | 5 | cm 0, Tm 4, Td 5 | 3: 33%, 0: 32%, 4: 29%, 5: 4%, 2: 2% |
| `cairo-slides` | 328 | 15 | 1–39.8262 | 29 | 6 | cm 3, Tm 6, Td 6 | 0: 39%, 6: 37%, 4: 16%, 5: 5%, 3: 3% |
| `scan` | 2 | 15 | 1 | 0 | 0 | cm 0 | 0: 100% |
| `PIC` | 4532 | 6 | 1 | 89 | 3 | Td 3, cm 3 | 3: 78%, 0: 17%, 2: 4% |

## Results per document × rule

Columns: added error (read-back − decrypted target; RMS, the largest over all records, RMS as a share of σ_w = 0.05 pt); the std of the traced residual; the leaker's mean score (absolute domain); the leaker's margin = score/threshold, mean (lowest record), in the absolute and operand domains (– where the document has no chains); records whose leaker was accused; false accusations summed over records; operands written with more decimals than the original's maximum, overall and per class; cap overrides (share of values whose decimals the cap raised); the copy's decimal histogram (≥ 1%).
### `latex-article` (M = 1908, 6 records)

| rule | added RMS (pt) | max (pt) | RMS / σ_w | shown std | score | margin abs (min) | margin op (min) | caught | false acc. | > orig. max | > class max | cap overrides | decimals written |
|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|---|
| R0 | 1.1e-06 | 6.4e-06 | 0.002% | 0.0502 | 1 | 6.98 (6.78) | 5.73 (5.51) | 6/6 | 0 | 100% | Td 100%, cm 100% | – | 6: 89%, 5: 10%, 4: 1% |
| R1 | 0.0011 | 0.0068 | 2% | 0.0502 | 0.9996 | 6.98 (6.77) | 5.73 (5.51) | 6/6 | 0 | 0% | Td 0%, cm 0% | – | 3: 90%, 2: 9% |
| R2 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0502 | 1.0001 | 6.98 (6.78) | 5.73 (5.51) | 6/6 | 0 | 0% | Td 0%, cm 0% | – | 3: 90%, 2: 9% |
| R3 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0502 | 1.0001 | 6.98 (6.78) | 5.73 (5.51) | 6/6 | 0 | 0% | Td 0%, cm 0% | 0% | 3: 90%, 2: 9% |
| R4 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0502 | 1.0001 | 6.98 (6.78) | 5.73 (5.51) | 6/6 | 0 | 0% | Td 0%, cm 0% | 0% | 3: 90%, 2: 9% |

### `xelatex-cjk` (M = 82, 15 records)

| rule | added RMS (pt) | max (pt) | RMS / σ_w | shown std | score | margin abs (min) | margin op (min) | caught | false acc. | > orig. max | > class max | cap overrides | decimals written |
|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|---|
| R0 | 1.1e-06 | 4.1e-06 | 0.002% | 0.0493 | 1 | 1.44 (1.23) | 1.21 (1.04) | 15/15 | 0 | 100% | Td 100%, cm 100% | – | 6: 91%, 5: 9% |
| R1 | 7.9e-04 | 0.0036 | 2% | 0.0493 | 0.9997 | 1.44 (1.23) | 1.21 (1.04) | 15/15 | 0 | 0% | Td 0%, cm 100% | – | 3: 89%, 2: 10%, 1: 1% |
| R2 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0493 | 0.9999 | 1.44 (1.23) | 1.21 (1.04) | 15/15 | 0 | 0% | Td 0%, cm 100% | – | 3: 90%, 2: 9%, 1: 1% |
| R3 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0493 | 0.9999 | 1.44 (1.23) | 1.21 (1.04) | 15/15 | 0 | 0% | Td 0%, cm 100% | 0% | 3: 90%, 2: 9%, 1: 1% |
| R4 | 5.1e-04 | 0.0048 | 1% | 0.0493 | 0.9997 | 1.44 (1.23) | 1.21 (1.04) | 15/15 | 0 | 0% | Td 0%, cm 87% | 2% | 3: 87%, 2: 11%, 1: 1% |

### `lualatex-a0` (M = 56, 15 records)

| rule | added RMS (pt) | max (pt) | RMS / σ_w | shown std | score | margin abs (min) | margin op (min) | caught | false acc. | > orig. max | > class max | cap overrides | decimals written |
|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|---|
| R0 | 2.8e-07 | 5.0e-07 | 0.0006% | 0.0478 | 1 | 1.18 (0.96) | – | 12/15 | 0 | 100% | Tm 100%, cm 100% | – | 6: 90%, 5: 9%, 4: 1% |
| R1 | 3.0e-04 | 5.0e-04 | 0.6% | 0.0478 | 0.9998 | 1.18 (0.96) | – | 12/15 | 0 | 0% | Tm 0%, cm 0% | – | 3: 88%, 2: 10%, 1: 1% |
| R2 | 3.0e-04 | 5.0e-04 | 0.6% | 0.0478 | 0.9998 | 1.18 (0.96) | – | 12/15 | 0 | 0% | Tm 0%, cm 0% | – | 3: 88%, 2: 10%, 1: 1% |
| R3 | 3.0e-04 | 5.0e-04 | 0.6% | 0.0478 | 0.9998 | 1.18 (0.96) | – | 12/15 | 0 | 0% | Tm 0%, cm 0% | 0% | 3: 88%, 2: 10%, 1: 1% |
| R4 | 3.0e-04 | 5.0e-04 | 0.6% | 0.0478 | 0.9998 | 1.18 (0.96) | – | 12/15 | 0 | 0% | Tm 0%, cm 0% | 0% | 3: 88%, 2: 10%, 1: 1% |

### `writer-report` (M = 324, 15 records)

| rule | added RMS (pt) | max (pt) | RMS / σ_w | shown std | score | margin abs (min) | margin op (min) | caught | false acc. | > orig. max | > class max | cap overrides | decimals written |
|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|---|
| R0 | 2.9e-07 | 5.0e-07 | 0.0006% | 0.0504 | 1 | 2.94 (2.72) | – | 15/15 | 0 | 100% | Td 100% | – | 6: 90%, 5: 9% |
| R1 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0504 | 1 | 2.94 (2.72) | – | 15/15 | 0 | 0% | Td 0% | – | 3: 90%, 2: 9% |
| R2 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0504 | 1 | 2.94 (2.72) | – | 15/15 | 0 | 0% | Td 0% | – | 3: 90%, 2: 9% |
| R3 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0504 | 1 | 2.94 (2.72) | – | 15/15 | 0 | 0% | Td 0% | 0% | 3: 90%, 2: 9% |
| R4 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0504 | 1 | 2.94 (2.72) | – | 15/15 | 0 | 0% | Td 0% | 0% | 3: 90%, 2: 9% |

### `chromium-page` (M = 310, 15 records)

| rule | added RMS (pt) | max (pt) | RMS / σ_w | shown std | score | margin abs (min) | margin op (min) | caught | false acc. | > orig. max | > class max | cap overrides | decimals written |
|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|---|
| R0 | 4.8e-06 | 2.8e-05 | 0.01% | 0.0504 | 1 | 2.83 (2.67) | 2.36 (2.20) | 15/15 | 0 | 0% | Td 0%, Tm 0%, cm 30% | – | 5: 90%, 4: 8% |
| R1 | 4.6e-04 | 0.0026 | 0.9% | 0.0504 | 0.9999 | 2.83 (2.67) | 2.36 (2.20) | 15/15 | 0 | 0% | Td 0%, Tm 0%, cm 0% | – | 3: 91%, 2: 8% |
| R2 | 2.1e-04 | 4.9e-04 | 0.4% | 0.0504 | 1 | 2.83 (2.67) | 2.36 (2.20) | 15/15 | 0 | 0% | Td 0%, Tm 0%, cm 0% | – | 3: 91%, 2: 9% |
| R3 | 2.1e-06 | 3.7e-06 | 0.004% | 0.0504 | 1 | 2.83 (2.67) | 2.36 (2.20) | 15/15 | 0 | 0% | Td 0%, Tm 0%, cm 30% | 0% | 5: 90%, 4: 8% |
| R4 | 2.2e-06 | 5.0e-06 | 0.004% | 0.0504 | 1 | 2.83 (2.67) | 2.36 (2.20) | 15/15 | 0 | 0% | Td 0%, Tm 0%, cm 0% | 0% | 5: 91%, 4: 8% |

### `reportlab-integer` (M = 17920, 6 records)

| rule | added RMS (pt) | max (pt) | RMS / σ_w | shown std | score | margin abs (min) | margin op (min) | caught | false acc. | > orig. max | > class max | cap overrides | decimals written |
|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|---|
| R0 | 2.9e-07 | 5.0e-07 | 0.0006% | 0.0502 | 1 | 21.69 (21.34) | – | 6/6 | 0 | 100% | Tm 100%, cm 100% | – | 6: 90%, 5: 9% |
| R1 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0502 | 1 | 21.69 (21.34) | – | 6/6 | 0 | 99% | Tm 99%, cm 99% | – | 3: 90%, 2: 9% |
| R2 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0502 | 1 | 21.69 (21.34) | – | 6/6 | 0 | 99% | Tm 99%, cm 99% | – | 3: 90%, 2: 9% |
| R3 | 0.0029 | 0.005 | 6% | 0.0503 | 0.9968 | 21.66 (21.31) | – | 6/6 | 0 | 92% | Tm 92%, cm 92% | 100% | 2: 90%, 0: 8%, 1: 2% |
| R4 | 0.0029 | 0.005 | 6% | 0.0503 | 0.9968 | 21.66 (21.31) | – | 6/6 | 0 | 92% | Tm 92%, cm 92% | 100% | 2: 90%, 0: 8%, 1: 2% |

### `gs-redistilled` (M = 846, 6 records)

| rule | added RMS (pt) | max (pt) | RMS / σ_w | shown std | score | margin abs (min) | margin op (min) | caught | false acc. | > orig. max | > class max | cap overrides | decimals written |
|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|---|
| R0 | 3.7e-07 | 3.0e-06 | 0.0007% | 0.0493 | 1 | 4.58 (4.37) | 3.90 (3.67) | 6/6 | 0 | 66% | Td 90%, Tm 98%, cm 100% | – | 6: 66%, 5: 30%, 4: 3% |
| R1 | 3.3e-04 | 0.0019 | 0.7% | 0.0493 | 1.0002 | 4.58 (4.37) | 3.90 (3.67) | 6/6 | 0 | 0% | Td 0%, Tm 0%, cm 100% | – | 3: 89%, 2: 9% |
| R2 | 2.5e-04 | 5.0e-04 | 0.5% | 0.0493 | 1.0001 | 4.58 (4.37) | 3.90 (3.68) | 6/6 | 0 | 0% | Td 0%, Tm 0%, cm 100% | – | 3: 89%, 2: 9% |
| R3 | 2.5e-06 | 5.0e-06 | 0.005% | 0.0493 | 1 | 4.58 (4.37) | 3.90 (3.67) | 6/6 | 0 | 0% | Td 0%, Tm 90%, cm 100% | 0% | 5: 90%, 4: 9% |
| R4 | 0.0016 | 0.005 | 3% | 0.0494 | 0.9988 | 4.58 (4.37) | 3.90 (3.67) | 6/6 | 0 | 0% | Td 0%, Tm 0%, cm 89% | 29% | 5: 36%, 4: 32%, 1: 23%, 0: 3%, 2: 3%, 3: 3% |

### `cairo-slides` (M = 328, 15 records)

| rule | added RMS (pt) | max (pt) | RMS / σ_w | shown std | score | margin abs (min) | margin op (min) | caught | false acc. | > orig. max | > class max | cap overrides | decimals written |
|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|---|
| R0 | 5.8e-06 | 4.3e-05 | 0.01% | 0.0498 | 1 | 2.86 (2.63) | 2.34 (2.11) | 15/15 | 0 | 46% | Td 53%, Tm 0%, cm 99% | – | 6: 49%, 7: 46%, 5: 5% |
| R1 | 0.012 | 0.057 | 24% | 0.0513 | 0.9442 | 2.79 (2.54) | 2.34 (2.11) | 15/15 | 0 | 0% | Td 0%, Tm 0%, cm 0% | – | 3: 88%, 2: 5%, 0: 4%, 1: 2% |
| R2 | 0.005 | 0.02 | 10% | 0.0500 | 0.9921 | 2.85 (2.61) | 2.33 (2.08) | 15/15 | 0 | 0% | Td 0%, Tm 0%, cm 0% | – | 3: 89%, 2: 5%, 0: 4%, 1: 2% |
| R3 | 4.8e-06 | 2.0e-05 | 0.01% | 0.0498 | 1 | 2.86 (2.63) | 2.34 (2.11) | 15/15 | 0 | 0% | Td 0%, Tm 0%, cm 99% | 0% | 6: 90%, 5: 9% |
| R4 | 7.2e-05 | 5.0e-04 | 0.1% | 0.0498 | 1 | 2.86 (2.63) | 2.34 (2.11) | 15/15 | 0 | 0% | Td 0%, Tm 0%, cm 0% | 0% | 6: 84%, 5: 8%, 3: 6% |

### `scan` (M = 2, 15 records)

| rule | added RMS (pt) | max (pt) | RMS / σ_w | shown std | score | margin abs (min) | margin op (min) | caught | false acc. | > orig. max | > class max | cap overrides | decimals written |
|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|---|
| R0 | 2.7e-07 | 5.0e-07 | 0.0005% | 0.0167 | 1 | 0.20 (0.02) | – | 0/15 | 0 | 100% | cm 100% | – | 6: 97%, 5: 3% |
| R1 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0167 | 1.0027 | 0.20 (0.02) | – | 0/15 | 0 | 100% | cm 100% | – | 3: 80%, 2: 20% |
| R2 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0167 | 1.0027 | 0.20 (0.02) | – | 0/15 | 0 | 100% | cm 100% | – | 3: 80%, 2: 20% |
| R3 | 0.003 | 0.0049 | 6% | 0.0170 | 0.9676 | 0.20 (0.02) | – | 0/15 | 0 | 97% | cm 97% | 100% | 2: 97%, 0: 3% |
| R4 | 0.003 | 0.0049 | 6% | 0.0170 | 0.9676 | 0.20 (0.02) | – | 0/15 | 0 | 97% | cm 97% | 100% | 2: 97%, 0: 3% |

### `PIC` (M = 4532, 6 records)

| rule | added RMS (pt) | max (pt) | RMS / σ_w | shown std | score | margin abs (min) | margin op (min) | caught | false acc. | > orig. max | > class max | cap overrides | decimals written |
|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|---|
| R0 | 1.3e-06 | 6.3e-06 | 0.003% | 0.0503 | 1 | 10.74 (10.59) | 8.87 (8.71) | 6/6 | 0 | 100% | Td 100%, cm 100% | – | 6: 90%, 5: 9% |
| R1 | 0.0013 | 0.0069 | 3% | 0.0503 | 0.9991 | 10.74 (10.59) | 8.87 (8.71) | 6/6 | 0 | 0% | Td 0%, cm 0% | – | 3: 90%, 2: 9% |
| R2 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0503 | 0.9999 | 10.74 (10.59) | 8.87 (8.71) | 6/6 | 0 | 0% | Td 0%, cm 0% | – | 3: 90%, 2: 9% |
| R3 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0503 | 0.9999 | 10.74 (10.59) | 8.87 (8.71) | 6/6 | 0 | 0% | Td 0%, cm 0% | 0% | 3: 90%, 2: 9% |
| R4 | 2.9e-04 | 5.0e-04 | 0.6% | 0.0503 | 0.9999 | 10.74 (10.59) | 8.87 (8.71) | 6/6 | 0 | 0% | Td 0%, cm 0% | 0% | 3: 90%, 2: 9% |

## Chain accumulation (R0, R1, R2)

RMS added error (pt) by depth in a text-line chain (0 = an anchor or a value outside chains).

| document | rule | 0 | 1 | 2-4 | 5-9 | 10-19 | 20-49 | 50+ |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `latex-article` | R0 | 2.9e-07 | 4.1e-07 | 5.8e-07 | 8.1e-07 | 1.2e-06 | 1.7e-06 | 2.4e-06 |
| `latex-article` | R1 | 2.9e-04 | 4.0e-04 | 5.8e-04 | 7.7e-04 | 0.001 | 0.0016 | 0.0022 |
| `latex-article` | R2 | 2.9e-04 | 2.8e-04 | 2.9e-04 | 2.9e-04 | 2.9e-04 | 2.9e-04 | 2.9e-04 |
| `xelatex-cjk` | R0 | 3.1e-07 | 4.4e-07 | 5.9e-07 | 7.9e-07 | 1.2e-06 | 1.6e-06 |  |
| `xelatex-cjk` | R1 | 3.0e-04 | 4.2e-04 | 4.7e-04 | 7.0e-04 | 8.8e-04 | 0.0011 |  |
| `xelatex-cjk` | R2 | 3.0e-04 | 2.8e-04 | 2.9e-04 | 3.0e-04 | 3.0e-04 | 2.9e-04 |  |
| `lualatex-a0` | R0 | 2.8e-07 |  |  |  |  |  |  |
| `lualatex-a0` | R1 | 3.0e-04 |  |  |  |  |  |  |
| `lualatex-a0` | R2 | 3.0e-04 |  |  |  |  |  |  |
| `writer-report` | R0 | 2.9e-07 |  |  |  |  |  |  |
| `writer-report` | R1 | 2.9e-04 |  |  |  |  |  |  |
| `writer-report` | R2 | 2.9e-04 |  |  |  |  |  |  |
| `chromium-page` | R0 | 2.1e-06 | 3.0e-06 | 4.3e-06 | 6.4e-06 | 8.9e-06 | 1.2e-05 |  |
| `chromium-page` | R1 | 2.1e-04 | 2.8e-04 | 4.0e-04 | 5.3e-04 | 8.8e-04 | 0.0011 |  |
| `chromium-page` | R2 | 2.1e-04 | 2.2e-04 | 2.1e-04 | 2.1e-04 | 2.2e-04 | 2.1e-04 |  |
| `reportlab-integer` | R0 | 2.9e-07 |  |  |  |  |  |  |
| `reportlab-integer` | R1 | 2.9e-04 |  |  |  |  |  |  |
| `reportlab-integer` | R2 | 2.9e-04 |  |  |  |  |  |  |
| `gs-redistilled` | R0 | 2.9e-07 | 4.1e-07 | 5.5e-07 | 7.8e-07 | 1.0e-06 |  |  |
| `gs-redistilled` | R1 | 2.3e-04 | 4.0e-04 | 5.5e-04 | 7.2e-04 | 7.9e-04 |  |  |
| `gs-redistilled` | R2 | 2.3e-04 | 2.9e-04 | 2.8e-04 | 2.9e-04 | 3.2e-04 |  |  |
| `cairo-slides` | R0 | 8.2e-07 | 1.8e-06 | 2.5e-06 | 3.9e-06 | 7.7e-06 | 1.3e-05 |  |
| `cairo-slides` | R1 | 0.0039 | 0.0097 | 0.013 | 0.015 | 0.012 | 0.015 |  |
| `cairo-slides` | R2 | 0.0039 | 0.0073 | 0.0069 | 0.0052 | 0.0031 | 0.0026 |  |
| `scan` | R0 | 2.9e-07 |  |  |  |  |  |  |
| `scan` | R1 | 3.0e-04 |  |  |  |  |  |  |
| `scan` | R2 | 3.0e-04 |  |  |  |  |  |  |
| `PIC` | R0 | 2.9e-07 | 4.1e-07 | 5.6e-07 | 7.9e-07 | 1.1e-06 | 1.6e-06 | 2.1e-06 |
| `PIC` | R1 | 2.8e-04 | 4.0e-04 | 5.7e-04 | 8.1e-04 | 0.0012 | 0.0016 | 0.0022 |
| `PIC` | R2 | 2.8e-04 | 2.9e-04 | 2.9e-04 | 2.9e-04 | 2.9e-04 | 2.9e-04 | 2.9e-04 |

R0's error grows with depth because the client writes each `Td` difference without feedback (one C7 rounding, ≈ 3·10⁻⁷ pt RMS, per link); R1 grows as √depth from 2.9·10⁻⁴ to 2.2·10⁻³ pt on the TeX documents; R2 is flat. On `cairo-slides` the buckets mix units (the anchors at depth 0 have k = 1, the chained `Td` k = 8–40), so R2's error there follows k, not depth.

## The limits of matching

### The cap sweep

#### Matching (R3) under each cap

Each cell: added RMS (pt) · cap overrides · operands above the original's maximum · leaker margin relative to R0 (absolute domain).

| document | cap 0.001 pt | cap 0.002 pt | cap 0.005 pt | cap 0.01 pt | cap 0.02 pt | cap 0.05 pt |
|---|---|---|---|---|---|---|
| `latex-article` | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 |
| `xelatex-cjk` | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 |
| `lualatex-a0` | 3.0e-04 · 0% · 0% · 1.0001 | 3.0e-04 · 0% · 0% · 1.0001 | 3.0e-04 · 0% · 0% · 1.0001 | 3.0e-04 · 0% · 0% · 1.0001 | 3.0e-04 · 0% · 0% · 1.0001 | 3.0e-04 · 0% · 0% · 1.0001 |
| `writer-report` | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 |
| `chromium-page` | 2.1e-06 · 0% · 0% · 1.0000 | 2.1e-06 · 0% · 0% · 1.0000 | 2.1e-06 · 0% · 0% · 1.0000 | 2.1e-06 · 0% · 0% · 1.0000 | 2.1e-06 · 0% · 0% · 1.0000 | 2.1e-06 · 0% · 0% · 1.0000 |
| `reportlab-integer` | 2.9e-04 · 100% · 99% · 1.0000 | 2.9e-04 · 100% · 99% · 1.0000 | 2.9e-04 · 100% · 99% · 1.0000 | 2.9e-03 · 100% · 92% · 0.9987 | 2.9e-03 · 100% · 92% · 0.9987 | 2.9e-03 · 100% · 92% · 0.9987 |
| `gs-redistilled` | 2.5e-06 · 0% · 0% · 1.0000 | 2.5e-06 · 0% · 0% · 1.0000 | 2.5e-06 · 0% · 0% · 1.0000 | 2.5e-06 · 0% · 0% · 1.0000 | 2.5e-06 · 0% · 0% · 1.0000 | 2.5e-06 · 0% · 0% · 1.0000 |
| `cairo-slides` | 4.8e-06 · 0% · 0% · 1.0000 | 4.8e-06 · 0% · 0% · 1.0000 | 4.8e-06 · 0% · 0% · 1.0000 | 4.8e-06 · 0% · 0% · 1.0000 | 4.8e-06 · 0% · 0% · 1.0000 | 4.8e-06 · 0% · 0% · 1.0000 |
| `scan` | 2.9e-04 · 100% · 100% · 0.9990 | 2.9e-04 · 100% · 100% · 0.9990 | 2.9e-04 · 100% · 100% · 0.9990 | 3.0e-03 · 100% · 97% · 0.9934 | 3.0e-03 · 100% · 97% · 0.9934 | 3.0e-03 · 100% · 97% · 0.9934 |
| `PIC` | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 |

#### 3 decimals with feedback (D3) under each cap

Each cell: added RMS (pt) · cap overrides · operands above the original's maximum · leaker margin relative to R0 (absolute domain).

| document | cap 0.001 pt | cap 0.002 pt | cap 0.005 pt | cap 0.01 pt | cap 0.02 pt | cap 0.05 pt |
|---|---|---|---|---|---|---|
| `latex-article` | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 |
| `xelatex-cjk` | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 |
| `lualatex-a0` | 3.0e-04 · 0% · 0% · 1.0001 | 3.0e-04 · 0% · 0% · 1.0001 | 3.0e-04 · 0% · 0% · 1.0001 | 3.0e-04 · 0% · 0% · 1.0001 | 3.0e-04 · 0% · 0% · 1.0001 | 3.0e-04 · 0% · 0% · 1.0001 |
| `writer-report` | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 |
| `chromium-page` | 2.1e-04 · 0% · 0% · 1.0000 | 2.1e-04 · 0% · 0% · 1.0000 | 2.1e-04 · 0% · 0% · 1.0000 | 2.1e-04 · 0% · 0% · 1.0000 | 2.1e-04 · 0% · 0% · 1.0000 | 2.1e-04 · 0% · 0% · 1.0000 |
| `reportlab-integer` | 2.9e-04 · 0% · 99% · 1.0000 | 2.9e-04 · 0% · 99% · 1.0000 | 2.9e-04 · 0% · 99% · 1.0000 | 2.9e-04 · 0% · 99% · 1.0000 | 2.9e-04 · 0% · 99% · 1.0000 | 2.9e-04 · 0% · 99% · 1.0000 |
| `gs-redistilled` | 2.5e-04 · 0% · 0% · 1.0000 | 2.5e-04 · 0% · 0% · 1.0000 | 2.5e-04 · 0% · 0% · 1.0000 | 2.5e-04 · 0% · 0% · 1.0000 | 2.5e-04 · 0% · 0% · 1.0000 | 2.5e-04 · 0% · 0% · 1.0000 |
| `cairo-slides` | 1.9e-04 · 87% · 0% · 1.0000 | 3.1e-04 · 87% · 0% · 1.0000 | 5.0e-04 · 87% · 0% · 0.9999 | 1.6e-03 · 51% · 0% · 0.9993 | 2.9e-03 · 20% · 0% · 0.9979 | 5.0e-03 · 0% · 0% · 0.9949 |
| `scan` | 2.9e-04 · 0% · 100% · 0.9990 | 2.9e-04 · 0% · 100% · 0.9990 | 2.9e-04 · 0% · 100% · 0.9990 | 2.9e-04 · 0% · 100% · 0.9990 | 2.9e-04 · 0% · 100% · 0.9990 | 2.9e-04 · 0% · 100% · 0.9990 |
| `PIC` | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 | 2.9e-04 · 0% · 0% · 1.0000 |

No variant accused an innocent user (0 false accusations in all 1,938 trace results).

- **At k = 1 the cap only has decades.** A written step is k·10⁻ᵈ, so with k = 1 every cap from 0.001 to 0.005 gives 3 decimals and every cap from 0.01 to 0.05 gives 2. The sweep's six caps collapse to two levels on every document except where k is not a power of ten (cairo-slides k = 7.97–39.8, gs-redistilled k = 0.1, chromium-page k = 0.24–0.75).
- **For matching, the cap binds only on whole-number originals.** Every producer that writes decimals writes at least 3 (D ≥ 3), so at k ≤ 1 the matched step is already ≤ 0.001 pt and the cap never overrides (0% on eight documents at every cap). On `reportlab-integer` and `scan` (D = 0) it overrides 100% of the values at every cap: 3 decimals for caps ≤ 0.005 (added error 2.9·10⁻⁴ pt, 99% of operands above the original's maximum) and 2 decimals for caps ≥ 0.01 (2.9·10⁻³ pt RMS, 5.0·10⁻³ max, 6% of σ_w, 92% above). The 8% left are values whose watermark is under half a step, |w| < 0.005 pt (P = 8% for σ_w = 0.05): they round back to the original whole number, so a 0.01 pt step on a whole-number document also erases the watermark from 8% of its values. The leaker's margin moves by 0.13% at most. **Matching cannot hide a whole-number document at any cap a watermark survives**: the watermark is ≈ 0.05 pt, so any copy needs at least 1–2 decimals there.
- **3 decimals with a cap (the TODO's candidate design) at large units.** On `cairo-slides` the cap is what holds the error: 1.9·10⁻⁴ pt at 0.001 (87% of the values get extra decimals), 5.0·10⁻⁴ at 0.005 (87%), 1.6·10⁻³ at 0.01 (51%), 2.9·10⁻³ at 0.02 (20%), 5.0·10⁻³ at 0.05 (0%, = R2; 10% of σ_w, max 0.020 pt, margin −0.5%). The extra decimals stay within cairo's own maximum (6), so detectability is 0% at every cap. On the other documents (k ≤ 1) "D3 cap c" equals R2 for every c.
- **Per operator class (R4), the cap binds on integer-only classes.** `xelatex-cjk`'s and `gs-redistilled`'s `cm` operands are whole numbers in the original (class D = 0). R4 then writes them with 2 decimals (xelatex, k = 1; cap overrides 2% of the document's values) or 1 decimal (gs, k = 0.1; 29% of the values), with errors up to 0.005 pt (gs: 1.6·10⁻³ pt RMS, 3% of σ_w), and 87–89% of those `cm` operands still have more decimals than their class ever had.

### The finest limit: matching below C7's step

The floor overrides matching on one document only: `chromium-page`, whose operands reach 7 decimals (D = 7, `Td` class) at k = 0.24–1, so the matched step k·10⁻⁷ is below 10⁻⁶ pt for 100% of its values. "R3 floor 1e-9" matches it in full.

| `chromium-page` | added RMS (pt) | above the original's max | leaker score | decimals written |
|---|---:|---:|---:|---|
| original | – | – | – | 0: 56%, 6: 25%, 3: 9%, 5: 5%, 7: 2% |
| R0 (today) | 4.8·10⁻⁶ | 0% | 1.000000 | 5: 90%, 4: 8% |
| R3 (floored at C7) | 2.1·10⁻⁶ | 0% | 1.000000 | 5: 90%, 4: 8% |
| R3 floor 1e-9 (matched in full) | 2.1·10⁻⁸ | 0% | 1.000000 | 7: 90%, 6: 9% |

No measurable difference in fidelity or tracing, and none in the max-decimals criterion: both are within Chromium's 7. What differs is the histogram, and neither resembles the original: Chromium writes mostly whole numbers and 6 decimals, the copies 5 (C7) or 7 (full match) decimals on 90% of the operands. Matching in full puts 90% of the operands at a count the original uses for 2%, and gives up two of C7's three decades of margin above the 10⁻⁹ pt key-recovery floor. On every other document the floor never binds (R3 = R3 floor 1e-9 byte for byte).

### Large units (cairo-slides, k = 8–40)

- Matching (R3) writes cairo's own 6 decimals: step ≤ 4·10⁻⁵ pt at k = 40, added error 4.8·10⁻⁶ pt RMS, no cap override, 0% of operands above the document's maximum. Large units are only a problem for a *fixed* low precision.
- R1 (3 decimals, no feedback) is the worst case of the whole run: 0.012 pt RMS (24% of σ_w), max 0.057 pt, the leaker's score 0.944 and the absolute margin −2.4% (lowest record 2.54 vs 2.63). R2 (feedback) halves it to 0.005 pt RMS (10% of σ_w), max 0.020 pt, score 0.992.
- Per class (R4) cairo's `cm` operands (k = 1, class D = 3) get 3 decimals: 7.2·10⁻⁵ pt RMS, max 5.0·10⁻⁴.

## Cap and floor statistics (share of a document's values whose decimals the cap raised or the floor lowered)

| document | R3 cap | R4 cap | D3 cap 0.001–0.005 | D3 cap 0.01 | D3 cap 0.02 | R3 floor (C7) |
|---|---:|---:|---:|---:|---:|---:|
| latex-article, xelatex-cjk (R3), lualatex-a0, writer-report, PIC | 0% | 0% (xelatex-cjk 2%) | 0% | 0% | 0% | 0% |
| chromium-page | 0% | 0% | 0% | 0% | 0% | 100% |
| reportlab-integer, scan | 100% | 100% | 0% | 0% | 0% | 0% |
| gs-redistilled | 0% | 29% | 0% | 0% | 0% | 0% |
| cairo-slides | 0% | 0% | 87% | 51% | 20% | 0% |

## Against October's single-PDF measurement (TODO.md, 2026-10-09)

| case | rule | October: RMS / max (pt), score | X10: RMS / max (pt), score |
|---|---|---|---|
| PIC.pdf | today | 1.4·10⁻⁶ / 5.8·10⁻⁶, 1.0000 | 1.3·10⁻⁶ / 6.3·10⁻⁶, 1.0000 |
| PIC.pdf | 3 decimals, no feedback | 1.5·10⁻³ / 6.5·10⁻³, 0.9985 | 1.3·10⁻³ / 6.9·10⁻³, 0.9991 |
| PIC.pdf | 3 decimals, feedback | 2.9·10⁻⁴ / 5.0·10⁻⁴, 0.9999 | 2.9·10⁻⁴ / 5.0·10⁻⁴, 0.9999 |
| synthetic 300-line chain, k = 12 / real cairo-slides k = 8–40 | 3 decimals, no feedback | 5.8·10⁻² / 0.15, 0.69 | 1.2·10⁻² / 5.7·10⁻², 0.944 |
| synthetic, k = 12 / cairo-slides | 3 decimals, feedback | 3.5·10⁻³ / 6.0·10⁻³, 0.998 | 5.0·10⁻³ / 2.0·10⁻², 0.992 |
| `cm 4` × `Tm 10`, k = 40 / cairo-slides | 3 decimals, feedback | 1.2·10⁻² / 2.0·10⁻², 0.981 | (as above) |

PIC.pdf reproduces October's numbers. The real large-unit document is milder than the synthetic 300-line chain without feedback (its chains are at most 29 deep, and many values have k = 1), and between the k = 12 and k = 40 synthetic cases with feedback, as its mix of units predicts (k·10⁻³/√12 = 3.5·10⁻³ at k = 12, 1.15·10⁻² at k = 40). October's PIC histogram ({6: 90%} → {3: 90%, 2: 8%}) is the same here.

## Findings

1. **For documents with k = 1 and 3-decimal producers (TeX engines, LibreOffice, PIC.pdf), R2, R3 and R4 are the same copy**: 2.9·10⁻⁴ pt RMS and 5.0·10⁻⁴ pt max (0.6% of σ_w), leaker margins unchanged to four digits in both domains, and the share of operands with more decimals than the original's maximum falls from 100% (today) to 0%.
2. **Error feedback is what makes fewer decimals free.** Without it the error is a random walk down each chain (√depth: 2.2·10⁻³ pt at depth ≥ 50 on PIC.pdf and the LaTeX article, 0.015 pt on cairo); with it, it is one rounding per position at every depth. Feedback also removes today's own ≈ 10⁻⁶ pt accumulation (R0 reaches 2.4·10⁻⁶ pt at depth ≥ 50).
3. **Matching handles large units by itself.** Cairo writes 6 decimals in em units, so matching gives a 4.8·10⁻⁶ pt error at k = 8–40, where 3 decimals with feedback cost 10% of σ_w and need a cap of ≤ 0.005 pt to get below 1%.
4. **Where matching cannot hide the watermark:** whole-number documents and whole-number operator classes. The cap (any value from 0.001 to 0.05 pt) forces 2–3 decimals onto every value of `reportlab-integer` and `scan` (92–100% of operands above an original maximum of 0), and per class onto the `cm` operands of xelatex-cjk and gs-redistilled.
5. **Document-wide matching leaves per-class giveaways.** With R3, operands of a class still exceed that class's own maximum: xelatex-cjk `cm` 100%, gs-redistilled `Tm` 90% and `cm` 100%, cairo-slides `cm` 99%, chromium-page `cm` 30%. R4 removes them except on integer-only classes, at the cost of the cap overriding there (gs: 29% of the values, error up to 0.005 pt).
6. **Tracing is insensitive to every rule measured.** Leaker margins move by less than 0.5%, except R1 on cairo-slides (−2.4%). No false accusation in 1,938 trace results. The untraceable cases (scan, M = 2; three lualatex-a0 records at M = 56) are untraceable under every rule.
7. **Matching below C7's step (Chromium) gains nothing measurable** (finest limit, above).

## Surprises

- **The zeros vanish under every rule.** The originals write 17–39% of their Signal operands as exact zeros (TeX's `0 -11.955 Td`, cairo, Ghostscript, PIC.pdf) and up to 100% as whole numbers. Every copy, today's and every candidate rule's, has 0–4% zeros, because a watermarked zero is no longer zero (a `Td` tx that was 0 becomes the difference of two independently shifted positions). Matching the number of decimals hides one statistic; the share of zeros (and of whole numbers) is a giveaway no precision rule can remove. It belongs with "Experiments: blind regularity snapping and detectability".
- **The max-decimals criterion is weak for producers that write many decimals.** Chromium's copies are "0% above the maximum" already today, yet their decimal histogram (5 decimals on 90%) is nothing like Chromium's (whole numbers on 56%).
- **The cap sweep is mostly flat.** Because decimal steps come in decades, five of the six caps are indistinguishable at k = 1; only units that are not powers of ten (cairo's em units, gs's 0.1 scale) see intermediate caps.
- **R4 is sometimes worse than R3 in fidelity** (gs-redistilled: 1.6·10⁻³ vs 2.5·10⁻⁶ pt RMS), because a class that wrote whole numbers gets the coarsest step the cap allows.

## Trade-offs for the decision (no decision taken)

- **Fidelity.** Every rule with feedback stays below 1% of σ_w on every document except: fixed 3 decimals at large units (10%, unless capped finer), and the cap itself on whole-number documents (6% at 0.01 pt, 0.6% at ≤ 0.005 pt).
- **Detectability.** Matching (R3/R4) removes the "more decimals than the producer" giveaway on the eight documents whose producers write decimals, and cannot remove it on whole-number documents. Neither removes the vanishing zeros. Per class (R4) is closer to the original than per document (R3), except on integer-only classes.
- **The cap.** Its value only matters for whole-number originals (and integer classes under R4): ≤ 0.005 pt costs 0.6% of σ_w with 3 decimals (99% detectable), 0.01–0.05 pt costs 6% with 2 decimals (92% detectable). Either way the copy is detectable there, so the cap trades fidelity for nothing on those documents.
- **The floor.** C7's step is never limiting except on Chromium, where going below it changes nothing measurable but the histogram and the security margin.
- **Security.** Every rule measured writes steps ≥ 10⁻⁶ pt except "R3 floor 1e-9" (chromium-page, ≥ 2.4·10⁻⁸ pt); coarser rounding only adds noise to the key-leakage equations (C7).
- **Open questions for the user.** Whether matching is per document or per operator class; what to write on whole-number documents (2 or 3 decimals, or a broadcaster override); whether the decimal histogram (not only its maximum) and the zeros should be part of the detectability goal.
