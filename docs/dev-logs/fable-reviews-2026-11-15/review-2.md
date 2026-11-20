# Fable review 2: the parameters, and a critical judgement of the decisions

*Reviewer: Fable. Date: 2026-11-15. Repo state: branch `chore/review-fixes` @ `9da3c23`. Nothing tracked was changed; this file is under the git-ignored `build/`, next to review 1. The scripts I ran are in the session scratchpad and are reproduced in the appendix, because the scratchpad does not survive a reboot.*

*What I verified myself and what I did not:* I recomputed the parameter chain (σ_g, Δ, no-wrap, tails, c\*, δ\*, the design-space table) and simulated one design alternative. I read OpenFHE's `GaussSamp` source to check the sampler widths. I did **not** rerun the lattice estimator (it needs the SageMath image); I cross-checked its results against the Homomorphic Encryption Standard tables only. I used no subagent.

---

## Summary

### Parameter changes I recommend

1. **No change to N, q, the base, σ_err, σ_w or Δ before February.** The set is internally consistent: I recomputed every link and found no contradiction (budget table in §1.2). Changing any of them invalidates the frozen evaluation for little gain.
2. **Change how N is justified, and evaluate one smaller ring.** N = 2^15 is not required by security (128 bits holds down to N = 4,096). It buys packing and collusion capacity, and it costs a payload floor of 4.7 MB (144× a 33 kB report). N = 2^13 would cut keys and blocks to a quarter. Present N as a size-versus-collusion-ceiling choice, and add N = 2^13 as a second measured row in X16.
3. **Fix the stated envelope.** "99.7% of shifts within 0.15 pt" (Eq 12) is false for this watermark: the true share is 99.5%, because a slot's variance is itself random. The median largest shift in a full block is 0.24 pt. State the measured distribution, not the Gaussian 3σ rule.
4. **Argue ε from a lifetime budget**, not as a bare 10⁻⁶: for example "at most one false accusation in a thousand over a thousand traces". The value can stay.
5. **Put K in the Signal block's spare slots** (optional, small): the separate `c_key` block is half of the payload floor.

### Decisions to revisit or reverse, ranked

| # | Decision | Verdict | Why it matters |
|---|---|---|---|
| 0 | C6/D5/E1: the Signal is read back by the file's structure only | **Revisit (new finding, tested)** | Re-distilling a copy (`pdftocairo -pdf`, `mutool convert`, even `mutool clean -s`) makes `ldw trace` stop with an error, although the watermark is still in the glyph positions (I measured a correlation of 0.59 to 1.00). This is "print to PDF", the most ordinary thing a leaker does, and no doc mentions it. |
| 1 | Sampler fix "not now" (A1/A15, decided 2026-11-12) | **Reverse** | The headline guarantee carries an asterisk that a finished patch on a branch removes. Finding and fixing two OpenFHE bugs is a contribution, not a chore. |
| 2 | A11, σ_w = 0.05 pt justified by Eq 12 and the PDF Reference | **Revisit (the reason, not the value)** | The citation does not support the claim. Invisibility is the central claim and has no evidence section. Needs the blind study. |
| 3 | A22, the leak-based key-recovery instance | **Revisit** | The model is described as generous to the attacker, but its sample cap is not. The margin probably survives; it must be re-estimated and worded as a heuristic. |
| 4 | A8, slot (CKKS) encoding | **Revisit as discussion only** | The recorded reason is weak. Coefficient encoding would double capacity, remove the heavy tails and the (1 + 1/ℓ) factor. Too late to change; must be discussed honestly. |
| 5 | A4/A5 reasons | **Keep, rewrite the reason** | The single limb costs nothing: I show the size does not improve with a larger modulus. Say that, instead of "the paper's efficiency claim". |
| 6 | D6, unencrypted online store | **Keep for the thesis, finish the parked review** | Acceptable for a prototype if stated; `store/wave1` should be merged or dropped, not left parked. |
| 7 | Scope: perceptual shaping research | **Freeze** (as review 1 said) | It competes with writing and with items 1–2, which are worth more to the jury. |

Everything else on your list is a **keep**; details in Part 2.

### Verdict

A strong engineering dissertation with one really good theoretical idea (the per-trace bound) and an unusually honest evaluation. Its weak points are that the central claim, invisibility, is the least measured one, and that the tracing guarantee stops at an attacker who knows the scheme. Before February: (1) decide what to do about re-distilled leaks, at least by stating the limit and ideally by reading the leak's positions instead of its structure; (2) apply the sampler patch and rerun X7; (3) run the blind visibility study; and stop the shaping research to write.

---

## Part 1: the chosen parameters

### 1.0 The chain in plain words

The parameters are not independent. Three are chosen, and the rest follow.

**Chosen:** the ring size N = 32,768, the gadget base b = 1,024, and the watermark size σ_w = 0.05 pt. Also chosen, by convention: σ_err = 3.19.

**Derived, in this order:**

1. **Digits and width.** A 58-bit number written in base 1,024 has ⌈58/10⌉ = 6 digits. OpenFHE's trapdoor adds 2 columns, so every key and ciphertext vector has 8 polynomials.
2. **The offset size σ_g.** The key sampler needs its output to be wide enough to hide the trapdoor. OpenFHE fixes that width by the formula

   `s = 1.8 · (b + 1) · SIGMA² · (√(N·k) + √(2N) + 4.7)`

   Piece by piece: `b + 1 = 1025` is the cost of the gadget base (a larger base means larger digits to hide). `SIGMA = 4.578` is OpenFHE's own "safe Gaussian width" constant. The bracket is an upper bound on how much the trapdoor matrix can stretch a vector: √(32768·6) + √65536 + 4.7 = 443.4 + 256 + 4.7 = 704.1. The factor 1.8 is OpenFHE's safety margin. Result: 1.8 × 1025 × 20.96 × 704.1 = **2.72 × 10⁷**. I recomputed it: 27,229,082. It matches the measured value.
3. **The scale Δ.** One slot of the watermark is a sum of 8 products of an error polynomial (size 3.19) and an offset polynomial (size 2.72e7), evaluated at a root of unity. Its standard deviation is `N · √(ℓ/2) · σ_err · σ_g` = 32768 × 2 × 3.19 × 2.72e7 = 5.69 × 10¹². To make that equal 0.05 pt, divide by 0.05: **Δ = 1.1385 × 10¹⁴**. The calibrated value is 1.136 × 10¹⁴: they agree to 0.2%.
4. **The modulus q.** A coordinate v is stored as Δ·v and must stay below q/2 or it wraps around. For v up to 1,267 pt: 2 × 1,268 × 1.136e14 = 2.88 × 10¹⁷ ≈ 2^58. So **q must be 58 bits**. This closes the loop with step 1: 58 bits is what gave 6 digits.

So the honest statement is: **N, b and σ_w are the free choices; σ_g, Δ and q are forced by them.** The thesis should present it that way (§1.4).

### 1.1 Each parameter: where it comes from and how well it is supported

| Parameter | Constraint it comes from | Argued, measured or assumed? | My judgement |
|---|---|---|---|
| σ_err = 3.19 | Security convention: the error width of the Homomorphic Encryption Standard (8/√(2π)) | **Assumed** (convention), nowhere recorded | Fine, but DECISIONS.md has no entry for it. It is also used for the trapdoor R, where OpenFHE itself would use 4.578. That is safe (it only needs RLWE hardness) and it is an implicit decision. |
| q, 58 bits, one limb | No-wrap (Eq 14) at the calibrated Δ | **Derived and tested** | Correct. See §1.3 on whether the single limb is worth it: it costs nothing. |
| b = 2^10, width 8 | Size (fewer polynomials) against σ_g ∝ b pushing q past 60 bits | **Argued**, and I confirm it by the table in §1.3 | Correct. It is the largest base that fits OpenFHE's 60-bit native limit with margin. |
| σ_g = 2.72e7 | The sampler must hide the trapdoor | **Taken from OpenFHE**, checked by measurement | Correct, with 2.6× margin (below). |
| Δ = 1.136e14 | σ_w = 0.05 pt | **Measured**, and the corrected formula agrees to 0.2% | Correct. A10's reason ("σ_g is only known approximately") is now weaker than the facts: the formula is exact enough. Keep the calibration, but present the formula as the derivation and the measurement as its check. |
| σ_w = 0.05 pt | Visibility | **Assumed.** The paper's citation does not support it | The value is plausible; the justification is not. See below. |
| No-wrap 1,267 pt | A3 pages (1,191 pt) | **Derived, tested** | Correct. With C3's coarse offsets (multiples of 1,024) a bound of about 520 pt would do, so there is one spare bit. Not worth using. |
| Write step 10⁻⁶ to 10⁻³ pt | Key secrecy (fine end), fidelity and detectability (coarse end) | Fine end **modelled** (heuristic LWE); coarse end **measured** (X10) | The decision is right. The security model needs a correction (below). |
| ε = 10⁻⁶ | Tolerated false-accusation probability | **Assumed**, hard-coded as `DEFAULT_EPSILON`, no DECISIONS entry | Value fine, reason missing (below). |
| N = 2^15 | Packing, and the collusion ceiling | **Asserted** ("chosen for packing"), not weighed against its cost | The weakest-argued parameter. See §1.3. |

#### σ_w = 0.05 pt and the 0.15 pt envelope

**The citation.** The paper says deviations above 0.1–0.2 pt "disrupt sub-pixel font rendering and critical kerning pairs" and cites [36]. I checked: [36] is the *PDF Reference, sixth edition*. That document defines the file format. It contains no perceptual tolerance, and I am confident it does not make this claim. Your doubt is right. A jury member who opens the reference will not find the sentence.

**The argument is also about the wrong thing**, as PAPER_CORRECTIONS item 29 already says: the scheme never moves a glyph against its neighbour. It moves whole lines and blocks. Kerning is irrelevant.

**The "99.7%" figure is wrong for this watermark.** The rule "3σ covers 99.7%" holds for a Gaussian. A watermark slot is Gaussian only once the encryption error e1 is fixed, and its variance then differs from slot to slot (a χ² with 16 degrees of freedom). The mixture has heavier tails. I integrated it:

| Shift larger than | Gaussian rule | This watermark |
|---|---|---|
| 3σ = 0.15 pt | 0.27% | **0.49%** |
| 5σ = 0.25 pt | 0.00006% | 0.0022% (38× more) |
| 10σ = 0.5 pt | 10⁻²³ | 2.5 × 10⁻¹² |

So 99.5% of shifts are within 0.15 pt, not 99.7%. The median largest shift is 0.22 pt in a document of 4,532 values and 0.24 pt in a full block of 16,384. This matches your measured 0.25–0.29 pt.

**Is the visibility claim defensible? Yes, but on different grounds, and only after measuring.** A first-principles argument that a jury can follow:

- 0.05 pt is 18 micrometres. 0.25 pt is 88 micrometres.
- On a 96 dpi screen at 100% zoom one pixel is 0.75 pt. The typical shift is 1/15 of a pixel and the largest about 1/3 of a pixel. Anti-aliasing turns this into a slight change of grey levels at an edge.
- On a 600 dpi printer one dot is 0.12 pt. The typical shift is below one dot; the largest is two dots.
- The eye's ordinary resolution at 40 cm is about 0.33 pt (one arc-minute). But the eye is much better at detecting *misalignment* between two edges (vernier acuity, 5–10 arc-seconds), which at 40 cm is about 0.03–0.06 pt. That is the same size as σ_w.

That last point matters. It says σ_w = 0.05 pt sits **at** the threshold of the most sensitive visual task, which is exactly the task a ragged left margin presents. So the honest claim is not "far below visibility". It is "at the limit of human alignment acuity under ideal conditions, and below the resolution of ordinary screens and printers". The physiological figures here are from my memory of the vision literature; verify them and cite a source (Westheimer's work on hyperacuity is the standard one) before using them.

**What evidence would make the claim solid:**

1. **A blind forced-choice study** (the one you already planned in TODO.md, "A methodical visibility study"). The minimum design: pairs of pages, each pair either original/copy or original/original; the judge says "same" or "different"; at 100% zoom and at 400%; several producers. Report the detection rate against the 50% guess rate with a confidence interval. Even 3 judges and 40 pairs each gives a usable number. This is the single most valuable missing experiment in the thesis.
2. **An objective measure next to it:** the pixel difference between the rendered original and copy at 100% and at 300 dpi. It costs an afternoon and gives a number that does not depend on a person.
3. **State the tail.** Report the measured distribution (0.5% above 0.15 pt, largest about 0.25 pt) and judge the *worst* line in the study, not the average one.

**BUDGET0 and BUDGET1.** BUDGET0 inherits Eq 12's problem: it is "the only number the paper has", which is a reason to use it as a default but not evidence that it is invisible. BUDGET1 = 0.2 pt RMS was chosen by one person in 15 minutes knowing which copy was which. G9 says this honestly. It is enough to rank defences, and not enough to write "acceptable" in a thesis. Both budgets should be restated after the blind study, as its outcome.

#### The security level

I take the five estimator instances in turn. Remember that I checked them by reasoning and against the standard tables, not by rerunning the estimator.

**Public key (Module-LWE in s, rank 7).** Correct. Because the first entry of `a` is the constant 1, the first secret polynomial simply adds to the error, leaving 7 unknown polynomials. One thing the thesis must add: `a` is not uniform. Its entries are themselves RLWE samples hiding the trapdoor. So the argument has two steps: first the trapdoor instance makes `a` look random, then the public key is hard. The docs treat them as separate rows; say that the first is a premise of the second.

**Encryption (RLWE in u, "9 samples").** Correct in substance, with a detail the docs miss. The first ciphertext component is `c0₀ = u·1 + e1₀`: the ephemeral secret plus a small error, in the clear. That looks alarming and is not. Substituting u = c0₀ − e1₀ into the other components turns the system into RLWE with secret e1₀ and **8** samples instead of 9. Secret and error have the same distribution, so nothing is lost but one sample, and the sample count does not affect the estimate. The thesis should state this in one sentence, because a reader who notices a₀ = 1 will ask.

**MP12 trapdoor (RLWE in rᵢ).** Correct. The six gadget columns share the same `â` with different secrets; each is one sample. Right instance.

**The modulus-to-noise ratio.** q/σ ≈ 2^56 is large, and that is the thing that weakens RLWE. The standard's table allows log q up to 881 at N = 32,768 for 128 bits. You use 58. The docs' halving figures are consistent with the table: at N = 4,096 the limit is 109 bits (you are well inside, hence 239 bits), and at N = 2,048 it is 54 bits (you are slightly outside, hence under 128). So the margin on the encryption side is honest, and large: **8× in dimension**.

**Key recovery from published copies.** This is the instance I would not sign as written. Three points.

1. *The sample cap contradicts the description.* The script's docstring says the model allows "as many samples as the attacker wants (an upper bound on what leaks provide)". The code sets m = 8N, exactly as many equations as unknowns. EVALUATION.md calls the model "generous to the attacker". On this point it is the opposite. Here is why it matters: the unknown key has large coefficients (2.7e7) and the rounding error is smaller (2^18 ≈ 2.6e5). When an attacker has more equations than unknowns, a standard rewriting makes the large secret count as if it were only as large as the error, which makes the problem easier. With m capped at 8N that rewriting is not available to the estimator. A leaker who publishes many documents gives more equations than 8N. My rough estimate is that this lowers the bit count at a given dimension by 15–20%, so "192 bits at dimension 1,024" becomes roughly 160. The conclusion (far out of range at production size) very likely survives. But it has to be rerun with m = 2·8N or more, and the text corrected.
2. *It is generous in another way that the docs do not claim.* A published copy contains only the real part of each slot, so one full block gives N/2 equations, not N. The attacker needs 16 full blocks from the same user for a square system (your "58 PIC-sized documents" is this count). This is worth saying: it is a real, structural reason the attack needs many leaks.
3. *It is not literally an LWE instance.* The equations are real-valued combinations (through the embedding) with deterministic rounding error, not uniform samples modulo q. Treating it as LWE with Gaussian noise is the usual heuristic. Say "heuristic model" in the thesis, never "reduces to".

Two things from review 1 belong in the same paragraph. A coalition does not get an easier instance (finding 1, the structural argument). And shaped copies expose the raw value at step/κ, so the true fine limit is 10⁻⁶/20 = 5 × 10⁻⁸ pt (finding 5), which the estimator has never been run at. Run it there: it is the step that production actually exposes when shaping is on.

**Are the margins honest overall?** For encryption and the trapdoor: yes. For the leak instance: the direction of one modelling choice is misdescribed and the binding step (5 × 10⁻⁸) is not the one estimated. I expect both to come out fine. Until rerun, the thesis should say "estimated under a heuristic model" and give the instance exactly.

#### The sampler width and the smoothing parameter

Two different things are easy to confuse here, and A15 gets the first right.

**(a) Is the tail bound valid for the ideal distribution?** A15 uses the fact that a discrete Gaussian centred on a lattice point is sub-Gaussian with its own width, for any lattice, with no smoothing condition (MP12, Lemma 2.8). The user offsets are sampled with a zero syndrome, so they are centred on the lattice itself. **This is correct, and it is the reason the bound is clean.** No condition on the width is needed for this step.

**(b) Does the sampler actually produce that distribution?** This is where the width matters. The sampler adds a "perturbation" whose covariance is `s²·I − c²·R·Rᵀ`: the target width minus what the trapdoor contributes. This must be a valid (positive) covariance, which requires `s > c · (stretch of R)`. I computed both sides:

- c = (b + 1) × SIGMA = 1025 × 4.578 = 4,693 (the gadget sampler's width);
- stretch of R ≤ 3.19 × 704.1 = 2,246;
- product: 1.054 × 10⁷;
- s = 2.72 × 10⁷.

**The margin is 2.58×.** OpenFHE designs for 1.8×; you get more because the trapdoor is drawn at 3.19 instead of 4.578. So the width condition holds comfortably. The gadget sampler's own width c is also far above the smoothing parameter of its lattice.

So the theory is satisfied with room to spare, and the known deviation is not a parameter problem. It is the two implementation bugs you found (the per-slot covariance of components 0 and 1). That is important for the thesis: **the parameters are right; the code that consumes them had a bug.** See Part 2, A1.

*A small code finding.* `UserKeyGen` (engine.cpp:120) computes `c = (base + 1) · config.sigma`, i.e. with 3.19, and builds `dggLargeSigma` from it. OpenFHE's `GaussSamp` internally uses `c = (base + 1) · SIGMA`, with 4.578. The two disagree. It has no effect, because OpenFHE ignores `dggLargeSigma` whenever the width is above 300 (`KARNEY_THRESHOLD`) and recomputes it itself; at every ring size you use the width is in the millions. But the line is wrong as written, and review 1's statement that the two match was not accurate. Fix the constant or delete the dead parameter's computation when you next touch the engine.

*A second small point.* OpenFHE's SIGMA is defined for rings up to N_MAX = 16,384. You use 32,768. The effect is that the sampler's statistical error is about 2⁻⁷⁹ instead of 2⁻⁸⁰. Negligible, but a careful reader of `dgsampling.h` will see the constant, so mention it.

#### ε = 10⁻⁶ and the user count n

**What they mean operationally.** Each time the tracer examines one leak, the probability that it accuses *any* innocent user among the n in the store is at most ε. The threshold contains √(2·ln(n/ε)): for n = 1,000 and ε = 10⁻⁶ this is √(2 × 20.7) = 6.44. It means "an innocent score must be 6.44 standard deviations high to cross".

**Why the exact value barely matters.** ε sits inside a logarithm. From my table:

| n | ε | z | smallest traceable M | c\* at M = 4,532 | δ\* |
|---|---|---|---|---|---|
| 1,000 | 10⁻³ | 5.26 | 31 | 146 | 2.21 pt |
| 1,000 | 10⁻⁶ | 6.44 | 47 | 97 | 1.80 pt |
| 1,000 | 10⁻⁹ | 7.43 | 62 | 73 | 1.56 pt |
| 1,000 | 10⁻¹² | 8.31 | 78 | 58 | 1.39 pt |
| 3 | 10⁻⁶ | 5.46 | 34 | 135 | 2.13 pt |
| 10,000 | 10⁻⁶ | 6.79 | 52 | 87 | 1.71 pt |

A thousand times stricter ε costs 25% of the collusion bound. So ε can be chosen for its meaning, not for performance.

**A better-argued choice.** ε is per trace. What an operator cares about is the whole life of the system. If the tracer runs T traces, the chance of ever accusing an innocent user is at most T·ε. So: *pick the lifetime risk and the expected number of traces, and divide.* "At most 10⁻³ over 1,000 traces" gives ε = 10⁻⁶. That is the same number with a reason attached. For a forensic setting you could argue for 10⁻⁹ (the order of magnitude quoted for DNA matches) at a cost of 25%.

**Three things to state next to it:**

1. The real rate is below ε (about ε/15 if scores are Gaussian, as X7 suggests), because the sub-Gaussian bound is not tight.
2. **Every look at a leak is a trace.** The ε/2 split over two domains and ε/k over candidate documents are handled. But if an operator re-traces the same leak with different options (with and without `--doc-id`, different preprocessing, a shaping map), each run spends ε again. The docs do not say this. It is the standard "multiple comparisons" trap and belongs in THREAT_MODEL.md.
3. n is the store's count at trace time. Users added later raise later thresholds. That is correct; state it.

#### The write step (C7)

**The trade-off in plain words.** A published copy is a decryption result. The finer it is written, the more exactly it reveals the decryption, and with enough exact decryptions the key can be solved for. The coarser it is written, the further each value moves from what the decryption gave. So the step is squeezed from both sides.

**The budget:**

| Step | What happens |
|---|---|
| below about 4 × 10⁻¹² pt | rounding error under 1 per coefficient: the key solves by linear algebra |
| 10⁻⁹ pt (`MIN_SAFE_STEP`) | error about 2^8: estimated out of range |
| 5 × 10⁻⁸ pt | the true floor with shaping at κ = 20 (not estimated) |
| 10⁻⁶ pt (`WRITE_STEP`) | error about 2^18: the finest step written without shaping |
| 10⁻³ pt (`MAX_WRITE_STEP`) | the coarsest: costs 2.9 × 10⁻⁴ pt RMS, 0.6% of σ_w |
| 0.05 pt | the watermark itself |

I checked the conversion: a rounding step of 10⁻⁶ pt has standard deviation 2.9 × 10⁻⁷ pt, times Δ is 3.3 × 10⁷ in a slot, divided by √N = 181 is 1.8 × 10⁵ ≈ 2^17.5 per coefficient. The docs' 2^18 is right.

**Judgement.** There are three decades between the finest written step and the stated floor, and nearly five between the coarsest step and the watermark. The fidelity cost is negligible at both ends. The decision is sound and well measured (X10). The margin on the security side is real but rests on the heuristic model above, so I would describe it as "three decades above the estimated floor", not "safe".

One conceptual point for the thesis: matching the original's decimals was introduced for *detectability*, which you have since declared not a goal. The rule still earns its place (it costs nothing and removes a trivial giveaway), but its stated motivation is now a non-goal. Say "cheap resemblance", as C11 does.

### 1.2 Are the parameters consistent with each other? The budget

One set of numbers has to satisfy everything at once. It does. Where the margin is large and where it is thin:

| Requirement | Needed | Have | Margin |
|---|---|---|---|
| Encryption and trapdoor ≥ 128 bits | N ≥ 4,096 at 58 bits | N = 32,768 | **large** (8× in dimension) |
| Public key ≥ 128 bits | N ≥ 256 | N = 32,768 | very large |
| Sampler covariance valid | s > 1.05 × 10⁷ | 2.72 × 10⁷ | 2.6× |
| No wrap for an A3 page | 1,191 pt | 1,267 pt | **thin** (6%), but C3 catches anything larger |
| Modulus fits a native word | ≤ 60 bits (OpenFHE) | 58 bits | 2 bits |
| K decrypts correctly | noise below 0.5 | σ = 0.05, so 10σ | 2.5 × 10⁻¹² per slot, **8 × 10⁻¹¹ per decryption** (heavy tails included) |
| Key secrecy of copies | step ≥ 10⁻⁹ pt (heuristic) | ≥ 10⁻⁶, or 5 × 10⁻⁸ shaped | 3 decades; 1.7 shaped |
| A single leaker traceable | M ≥ 47 (n = 1,000) | median web PDF: 616 | fine for 88% of documents; **12% untraceable** |
| Collusion | c ≤ c\*/4 ≈ 24 (M = 4,532, n = 1,000) | | thin by nature; set by M, not by any parameter |
| False accusation ≤ ε | sampler meets spec | measured, with a known per-slot deviation | **the one unproven link** |

Comments on the rows that deserve one:

- **Key-slot misrounding.** K is stored as 32 byte values one unit apart, and the same noise that makes the watermark (σ = 0.05) is added. A slot is misread if the noise exceeds 0.5, which is 10σ. With a plain Gaussian that is 10⁻²³. With the real heavy-tailed distribution it is 2.5 × 10⁻¹², so about 8 × 10⁻¹¹ per decryption. That is still fine: one failure per 12 billion decryptions, and a failure is caught by AES-GCM, never silent. But notice that the heavy tail cost eleven orders of magnitude. If you want the margin back for free, store K with a spacing of 16 instead of 1 (multiply the byte by 16): the bound allows up to 1,267.
- **The thin no-wrap margin is not a risk**, because C3 moves anything beyond 1,024 pt into a coarse offset. It is thin by design: q was sized to it.
- **Nothing in the parameter set limits collusion resistance for ordinary documents.** c\* is M/(z²(1 + 1/ℓ)): it depends on the document's size and on ε, n and ℓ, not on N, q, Δ or σ_w. The ring only enters through the ceiling (8,800 at n = 3), which matters for documents beyond about 5 blocks, 1.6% of the wild sample.

**Conclusion: consistent.** The only link that is not either derived or measured to a stated precision is the sampler meeting its specification, and that one has a fix waiting on a branch.

### 1.3 Is it the right point in the design space?

I computed the consequences of each alternative from the same formulas. "Block" is one ciphertext block; the payload holds two at minimum today (one for K, one for the Signal). The ceiling is for n = 1,000, ε = 10⁻⁶.

| Alternative | Width | σ_g | q needed | Block | User key | Slots per block | Ceiling | What it buys or costs |
|---|---|---|---|---|---|---|---|---|
| **As implemented** (N = 2^15, b = 2^10) | 8 | 2.7e7 | 58.0 bits | 2.25 MB | 2.0 MB | 16,384 | 6,300 | |
| N = 2^14 | 8 | 1.9e7 | 56.5 | 1.12 MB | 1.0 MB | 8,192 | 3,200 | half the size and time; still far above 128 bits |
| N = 2^13 | 8 | 1.4e7 | 55.0 | 0.56 MB | 0.5 MB | 4,096 | 1,600 | a quarter; 2× the security minimum |
| N = 2^12 | 8 | 9.7e6 | 53.5 | 0.28 MB | 0.25 MB | 2,048 | 790 | an eighth; at the security minimum, no margin |
| N = 2^16 | 8 | 3.8e7 | 59.5 | 4.5 MB | 4.0 MB | 32,768 | 12,600 | doubles everything; modulus at the 60-bit limit |
| b = 2^8 | 10 | 7.5e6 | 56.3 | 2.75 MB | 2.5 MB | 16,384 | 7,900 | 22% larger; ceiling +25%; (1 + 1/ℓ) from 1.125 to 1.10 |
| b = 2^12 | 7 | 1.0e8 | 59.8 | 2.0 MB | 1.75 MB | 16,384 | 5,500 | 11% smaller; modulus at the 60-bit limit, no room left |
| b = 2^15 | 7 | 8.2e8 | 62.8 | | | | | does not fit a native word in OpenFHE |
| σ_w = 0.1 pt | | | 57 bits | same | same | | same | δ\* doubles; c\* unchanged; visibility doubles |
| ε = 10⁻⁹ | | | | same | same | | 4,700 | c\* −25%, δ\* −13%, smallest M from 47 to 62 |

(The block sizes are the raw polynomial sizes; the measured 2.36 MB includes serialization overhead.)

**What each lever really does:**

- **The base** is at its sweet spot. Going to 2^12 saves one polynomial in nine and uses up all the headroom below 60 bits. Going to 2^8 costs two polynomials for a slightly better collusion constant. A5 is right.
- **σ_w** buys robustness to noise and rounding in direct proportion (δ\* ∝ σ_w) and nothing against collusion. It is purely a visibility-versus-rounding dial. This is why the enlarged watermark helps against rounding and is the right thing to study if you study anything.
- **The K needed against restoration** (several public keys, review 1's item) only raises the ceiling. It does nothing for an ordinary document, whose limit is M.
- **N** is the interesting one.

**Is the single 64-bit limb worth what it costs? It costs nothing.** This is worth understanding, because A4 defends it as "the paper's core efficiency claim", which invites the question of what was given up. Nothing was. The offset size σ_g grows in proportion to the base b, so Δ grows with b, so q must grow with b. The number of digits is log q / log b. So a larger base needs a proportionally larger modulus and the two effects cancel: the ciphertext, measured in bits, does not shrink. A two-limb modulus would let you use a base of 2^20, but each polynomial would then be twice as wide and you would have about as many of them. The single limb is not a compromise; it is simply where the optimum already lies, and it is faster. **Rewrite A4's reason to say that.** It is a stronger argument than the one recorded.

**N is over-sized for security and under-argued.** EVALUATION.md already says it plainly: "N = 2^15 is 8× more than 128-bit security needs at this modulus; N was chosen for packing … not for security". What the docs do not do is weigh the cost. The facts:

- The median web PDF has 616 Signal values. A block holds 16,384. 92% of documents fit in one block, and most use 4% of it.
- The payload floor is 4.7 MB. For the 33 kB report that is 144 times the document.
- Each user key is 2 MB and takes a second to generate. Five thousand users are 10 GB.
- What N = 2^15 buys in exchange: fewer documents spill into a second block (which costs 5% of c\* through the cross-block factor), and a ceiling of 6,300 colluders instead of 1,600. But at M = 4,532 the collusion bound is 24–97. The ceiling is only reached by documents of tens of thousands of values attacked by thousands of colluders.

So for the typical document, N = 2^13 gives the same tracing power at a quarter of the size and time, with twice the security minimum. For large documents the total size is the same either way (bytes per value are constant once blocks are full).

**Would I change it? Not in the code before February.** Every experiment is frozen at 2^15, the test rings are calibrated, and a parameter change so late risks more than it gains. What I would do:

1. Present N as a free parameter with exactly this trade-off, and justify 2^15 as "the largest practical ring: one block for 92% of documents and the highest collusion ceiling".
2. Add one row to X16 at N = 2^13 (sizes and times only: it is a ten-minute run and `CalibrateScale` exists for this). Then the thesis can say "a compact parameter set costs a quarter and loses only the ceiling" with measured numbers. This also answers the jury question "why is a 33 kB document a 4.7 MB payload?" before it is asked.
3. Note that D15's `MIN_SECURE_N = 4,096` has no margin: it is the smallest ring above 128 bits. A recommended minimum of 8,192 would be easier to defend.

**The cheap win on size, independent of N:** K occupies 32 slots of its own 2.36 MB block. The Signal block of a typical document has 15,000 unused slots. Putting K in the last 32 slots of the first Signal block halves the payload floor. The two decryption paths (round for K, keep the noise for the Signal) already work per slot. This is a format change, so it is optional; but record the choice of a separate block in DECISIONS.md, because today it is implicit (D3 mentions only that "one ciphertext holds 16,384 slots anyway").

### 1.4 How the thesis should present the parameter selection

A jury follows a derivation where each step has one reason. I suggest this order, one short subsection each, ending in the budget table of §1.2.

1. **What is fixed from outside.** σ_err = 3.19 (the standard error width for RLWE; cite the Homomorphic Encryption Standard). Target security 128 bits. Machine word 64 bits, of which OpenFHE's native arithmetic allows 60.
2. **The visibility requirement fixes σ_w.** State the argument from display and print resolution and alignment acuity; state the measured shift distribution (99.5% within 0.15 pt, largest about 0.25 pt); give the blind study's result. Conclude σ_w = 0.05 pt.
3. **The gadget base fixes the width and σ_g.** Show the trade-off: a larger base gives fewer polynomials but wider offsets. Give the formula for s with its four factors explained, and the worked number 2.72 × 10⁷. State the 2.6× margin over what the sampler requires.
4. **σ_w and σ_g fix Δ.** The corrected Eq 13, derived in three lines (the slot is a sum of ℓ products; evaluating at a root of unity multiplies the size by √N; the real part halves the variance). Worked number 1.1385 × 10¹⁴. Then: "we calibrate by measurement and obtain 1.136 × 10¹⁴, within 0.2%."
5. **Δ and the page size fix q.** Eq 14, worked: 2 × 1,268 × Δ ≈ 2^58. Close the loop: 58 bits in base 2^10 is 6 digits, as assumed in step 3. Then the argument that the single word is the optimum, not a restriction.
6. **Security fixes a minimum N; size and collusion choose the actual N.** The estimator table with the halving margins; N ≥ 4,096. Then the N trade-off table (2^12 to 2^16) and the choice.
7. **The tracing parameters.** ε from the lifetime budget; n; the resulting z. Then what a document of M values gets: smallest traceable M, c\*, c\*/4, δ\*, and the ceiling.
8. **The write step.** The two-sided squeeze, the budget of §"The write step", the heuristic nature of the lower limit.
9. **The budget table**: every requirement, what is needed, what is available, the margin, and whether it is derived, measured or assumed.

Two presentational rules. First, mark every number as *derived*, *measured* or *assumed*: your docs already think this way, and a jury trusts a table that admits which cells are assumptions. Second, give the paper's original values next to the corrected ones once (Δ, the width 6 versus 8, the 50-bit modulus), in a single "differences from the PIC" table, and do not mix the two anywhere else.

---

## Part 2: a critical judgement of the important decisions

For each decision: the verdict, the reasoning, what it costs the thesis if it stays, and what to do with an effort estimate when the verdict is not "keep". Effort is my estimate for you working with an assistant, not a measurement.

### 2.0 The new finding first: a re-distilled copy cannot be traced (C6, D5, E1)

**What I tested.** At production parameters I created a store with three users, encrypted the corpus's `latex-article.pdf` (1,908 values), decrypted it as "bob", and traced five versions of bob's copy:

| Leak | Result of `ldw trace` |
|---|---|
| the copy as decrypted | bob accused (0.9999 against a threshold of 0.135) |
| `mutool clean` (plain re-save) | bob accused, identical scores |
| `mutool clean -s` (rewrites the content streams, changes nothing visible) | **error: no stored document matches this file's structure** |
| `pdftocairo -pdf` (what "print to PDF" does) | **the same error** |
| `mutool convert` to PDF | **the same error** |

With `--doc-id` given, the error becomes "1848 layout values found, 1908 expected".

**Is the watermark still there? Yes.** I extracted the position of the first glyph of every text span from the original, from bob's copy and from each re-distilled file, matched them, and compared displacements:

| Leak | Spans matched | Correlation between the leak's displacement and bob's watermark |
|---|---|---|
| `mutool clean -s` | 9,215 of 9,215 | 1.000 |
| `mutool convert` | 8,976 of 9,215 | 0.83 |
| `pdftocairo -pdf` | 9,213 of 9,215 | 0.59 |

So the evidence survives almost intact, and the tracer cannot read it. This is one document, one run, and a quick position match of my own: treat the numbers as an indication, and repeat it properly.

**Why it happens.** C6 finds each Signal value by walking the file in a fixed order, and D5 recognizes a document by a hash of that walk (which stream, which operator, which operand). A tool that rewrites content streams merges or splits operators. The walk then yields a different list, and nothing lines up. The mechanism is by design; only its consequence was never recorded.

**Why it matters more than snapping.** X11's attacker must know the scheme and write a snapping tool. This one needs no knowledge and no intent: "Print → Save as PDF" in any viewer. THREAT_MODEL.md lists "re-save the PDF" as in scope and "re-typesetting, OCR, print-and-scan" as out of scope *because the leak carries no watermark*. A re-distilled copy sits in between: it is a trivial re-save, and it does carry the watermark. D5 claims the fingerprint is "about as robust as tracing itself"; that is true only because both fail together.

**Verdict: revisit.** Options, cheapest first:

1. **State it** (one day). Add to THREAT_MODEL.md, under traceability: the leak must keep the content-stream structure; a re-distilled copy is not traced today although it carries the watermark. Add the table above to EVALUATION.md as an experiment. This is the minimum, and it is not optional: a jury member can find this in five minutes with a PDF viewer.
2. **Read positions instead of structure** (my estimate: one to two weeks). Extract the absolute position of each text-showing operation from the original and from the leak, match them by page, text and order, and compute the residual in page points. Each Signal value's effect on those positions is a known linear map, and A15 already says the per-trace bound holds for *any* transformed residual ("Any vector"). So the engine does not change: this is a third tracing domain in the middleware, beside the two of E3. It would also be the natural first step toward E1's print-and-scan case.
3. Replace the fingerprint by a content-based one (text and page count) so that the right document is at least found. Needed by option 2 anyway.

If time allows only one piece of new work before February, I would choose option 2 over any further shaping research. It closes a hole an ordinary user falls into; shaping defends against an expert.

### 2.1 Cryptographic engine

**A1. Build on OpenFHE. Keep; reverse the "sampler fix not now" decision.**
The choice was right: writing a trapdoor sampler yourself would have been worse. But the recorded reason says OpenFHE "ships audited implementations of both". You have since found two bugs in exactly that code. The trapdoor module is a little-used corner inherited from PALISADE, and the reason should say so: "maintained and fast; we validated its sampler ourselves and found two defects".
On the fix: the decision of 2026-11-12 was "not now". I would reverse it, for three reasons. The fix exists (branch `investigate/openfhe-sampler`, measured exact at production). It removes the asterisk on the one guarantee you lead with, and also the open question about what offsets reveal of the trapdoor. And "we found, diagnosed and fixed two bugs in a widely used library's Gaussian sampler" is a result in its own right. TODO.md itself says the patch must land before the final evaluation run, so delaying only moves the rerun later.
*Cost if it stays:* every statement of the guarantee carries "given the sampler meets its specification, which we know it does not exactly".
*Work:* apply the patch in the container's OpenFHE build, rerun the offset probe and X7, then do the final full evaluation run once. A few days, mostly machine time. The host build would need the same patched library, or the container becomes the only supported environment; say which.

**A2. Custom approximate PKE, no homomorphic evaluation. Keep.**
Correct and well reasoned. One sentence to add for the jury: this is why the scheme is *not* CKKS, only CKKS's encoding. It leads directly to A8.

**A4 and A5. Single limb, base 2^10. Keep; rewrite the reason.**
See §1.3: the single limb is the optimum, not a sacrifice, because the modulus must grow in step with the base. The recorded reason ("the paper's core efficiency claim") is weaker than the decision deserves.

**A6. `balanced = false`. Keep.**
Forced by OpenFHE's sampler. The record is fine. Make sure a test asserts ⟨a, g_i⟩ = 0 exactly, since the failure was silent garbage.

**A8. Slot (CKKS) encoding. Revisit as a discussion; do not change.** *(Not on your list; flagged because the recorded reason is weak.)*
The reason given is that the paper encrypts CKKS-style and that slots "spread the watermark evenly". Slot packing exists so that homomorphic multiplication acts value by value. This scheme never multiplies ciphertexts (A2). So the slot domain buys nothing functional here, and it costs four things:

- **Half the capacity.** A block carries N/2 real values. Writing the coordinates directly as the polynomial's coefficients would carry N.
- **Heavy tails.** In the slot domain each value's variance is random (the χ² effect), which gives the 0.25–0.29 pt outliers, the (1 + 1/ℓ) factor in c\*, and the eleven lost orders of magnitude in the key-slot margin. I simulated both encodings on a toy ring (N = 1,024, ℓ = 8, Gaussian offsets): the watermark's kurtosis is 3.38 in the slot domain, exactly the predicted 3(1 + 1/ℓ), and 3.00 in the coefficient domain. Its per-position variance varies by a factor of about 10 across slots and is flat across coefficients.
- **Seven bits of modulus.** Coefficient noise is smaller by √(N/2) = 128, so Δ and q would shrink accordingly.
- **A floating-point transform** in the encoding path (review 1's precision note).

In the coefficient domain the watermark's values are slightly correlated with each other instead of independent, which the per-trace bound handles (it conditions on the whole linear map).
*I have only simulated the statistics. I have not built it, and the tracing code, Δ, every test bound and every experiment assume slots.* So changing it now would be reckless. But it must appear in the thesis as a design alternative with these four points, because a reader who knows CKKS will ask why a scheme without homomorphic operations uses its encoding. "The paper prescribed it; the coefficient encoding is a promising simplification we did not evaluate" is an honest answer. *Work:* half a page of text.

**A10. Δ calibrated empirically. Keep; present the formula first.**
The corrected formula now agrees with the measurement to 0.2%. In the thesis, derive Δ and then say the measurement confirms it. A parameter that is "measured instead of derived" reads as not understood; this one is understood.

**A11. σ_w = 0.05 pt. Revisit the justification.** See §1.1. *Work:* the blind study, about a week including the protocol; the pixel-difference measure, an afternoon.

**A14. Score normalized by ⟨w, w⟩. Keep in the code; present it differently.**
The normalization makes a leaker score about 1 on any parameters, which gives the neat rule "a threshold of 1 or more means untraceable". Its price is a threshold that changes with every leak, which you then have to explain. The same test can be stated as: *divide the score by its deviation D; accuse above z = √(2 ln(n/ε))*. That is one fixed number (6.44 for a thousand users) and reads as "the score is so many standard deviations from what an innocent user gives". It is identical mathematically. Use that form in the thesis's statement of the theorem and keep the "score about 1" form for the tables.

**A15. The per-trace threshold. Keep. It is the best decision in the project.**
Conditioning on what the tracer knows replaced a calibration with a bound and removed four separate failures at once. The recorded reasoning is thorough. Two additions: the multiple-traces point of §1.1 (every re-run on the same leak spends ε again), and, once the patch is in, the removal of the per-slot caveat.

**A16. e_sys is not subtracted. Keep; strengthen the reason.**
The record says e_sys is "independent of every g_j and only adds a centered background term". The stronger fact is its size. I computed it: e_sys has a standard deviation of about 7 × 10⁵ per slot against the watermark's 5.7 × 10¹², a ratio of 10⁻⁷. Subtracting it could not change any score in the seventh digit. Say that.

**A19. Single-threaded engine. Keep.**
Correct for a thesis. X16 shows threads slow every operation but key generation anyway. The cost is tracing time at scale (110 s for 5,000 users), which separate processes solve without touching the engine. State it as a limitation of OpenFHE's lazily filled caches, which it is.

**A22. The security estimate. Revisit.** See §1.1. Concretely:
- rerun the two leak instances with more samples than unknowns (m = 2·8N and 4·8N), and add the shaped floor 5 × 10⁻⁸ pt;
- correct "generous to the attacker" and the docstring;
- call the leak instance a heuristic model, and note the real-part point (N/2 equations per block);
- add one sentence the jury will recognize: "the Homomorphic Encryption Standard allows a modulus of up to 881 bits at N = 32,768 for 128-bit security; we use 58";
- add the a₀ = 1 remark for encryption (8 effective samples, no loss).

The halving method itself is fine as a relative statement. *Work:* one or two hours of estimator time, an hour of text.

### 2.2 PDF middleware

**C1. Only translations are Signal. Keep.**
Kerning (`TJ`) would multiply M, which is what short documents lack (12% of web PDFs are untraceable). But kerning values come from the font's tables, so an informed attacker restores them exactly, and they are the one place where Eq 12's glyph-collision argument would really apply. The decision is right; add the font-table argument to the record, it is stronger than "another unit conversion".

**C2 and C8. Page-point units; text lines as absolute positions. Keep both.**
Both are well argued and measured (the random walk of 0.38 pt). They are also exactly what makes option 2 of §2.0 natural: the watermark already lives in absolute page positions.

**C7. Written precision as a security invariant. Keep.**
Sound, tested and measured. Corrections to the reasoning only (§1.1): the lower limit is heuristic, the shaped floor is 5 × 10⁻⁸ pt, and the motivation for matching decimals is cheap resemblance, since detectability is no longer a goal.

**C9. The dither, deprecated. Keep the deprecation; consider removing the feature.**
The comparison with the enlarged watermark is fair and measured. A deprecated option that is still in the CLI and the tests is surface to maintain and to explain. For the thesis it belongs in "alternatives considered", with X5 and X6 as its evidence. Removing the code is optional.

**C11. Copies look like the original. Keep; split the entry.**
This entry mixes two unlike things. One is cosmetic (header bytes, /ID, zlib level), justified by a goal you have dropped, and its effect was "not re-measured". The other is a real confidentiality invariant: never write an earlier revision or an orphan object, because they can hold the clean coordinates. The invariant deserves its own entry and its own line in the security chapter. For the cosmetic part, either rerun X12's structure detector or say plainly that it is unmeasured.

**C12. Structure-preserving watermark rejected. Keep.**
The check was small (two records, twenty users), but the argument does not depend on sample size: whatever preserves the layout's regularity can be estimated from that regularity. Present it as a negative result with its limited evidence stated.

### 2.3 Payload, keys, storage

**D5. Structural fingerprint, no marker. Revisit.** See §2.0. Removing the visible `/LDWDocID` was right. The replacement is fragile in a way the record does not acknowledge.

**D6. An unencrypted online store with every secret. Keep for the thesis; close the parked branch.**
For a research prototype, a trusted store is a normal assumption, and THREAT_MODEL.md states it with unusual clarity (the table of what each file's theft breaks is very good). The cost to the thesis is one predictable question: why is the master key online when encryption needs only the public and signing keys? The honest answer is "it should not be; separating them is future work". What I would not leave as is: `store/wave1` has been parked unreviewed since 2026-11-11 and reserves decision ids. Either merge the cheap hardening or delete the branch. Unfinished security work in a side branch is the worst of both.

**D8. Ed25519 signatures, verified before decryption. Keep. Second-best decision in the project.**
You found a real chosen-ciphertext weakness that the paper lacks, fixed it with the right primitive, and tested the exact forgery. Bundling the verification key in the credential (D9) so the check cannot be skipped is good design. One sentence to add on why a classical signature is acceptable beside lattice encryption: a forgery must happen now, while confidentiality must last.

### 2.4 Tracing model

**E1. Digital leaks only. Keep, but redraw the boundary.**
Print-and-scan is rightly out of scope. But "digital leak" today silently means "digital leak with the same content-stream structure". After §2.0 the boundary should be stated in three levels: same structure (traced), same positions but re-distilled (watermark present, not yet read), re-typeset or scanned (no watermark, or a separate research problem).

**E3. Scoring in two domains. Keep.**
It is justified by a measured case (operand rounding: 1.3× against 7.8× the threshold), and the cost is 2%. With the per-trace bound the operand threshold is exact. If you add the position domain of §2.0, the split becomes ε/3 at a further cost of about 1%.

### 2.5 Scope

**Undetectability is not a goal. Keep.**
The right call, and X12 is what makes it credible: 92% detection from the values alone means no amount of cosmetic work could have delivered it. State it in the introduction.

**Matched detection is evidence only, never an accusation. Keep.**
Correct: anything outside the per-trace bound has no false-accusation guarantee. Keeping accusation tied to the one statistic with a proof is what makes the guarantee meaningful.

**The informed attacker (snapping, drift) is out of scope. Keep, with review 1's framing.**
Agreed with review 1: present it as a characterized frontier. I add one point. After §2.0 the order of the weakness story should be: first what an ordinary user can do (re-distill), then what an expert can do (snap). Today the docs tell only the second.

**The current research direction: perceptual shaping. Freeze.**
I agree with review 1 and would go further. Shaping trades visible cost for resistance to an expert attacker, on a budget (BUDGET1) set by one unblinded judge. Its returns are uncertain and it has already produced several studies, maps and parked decisions. Three items in this review are cheaper and worth more to a jury: the sampler patch, the visibility study, and reading re-distilled leaks. Keep map 9 opt-in as it is, do the one owed visual check, and stop.

### 2.6 Decisions that were made implicitly and are not recorded

1. **K travels in its own ciphertext block.** It doubles the payload floor (§1.3). D3 only hints at it.
2. **σ_err = 3.19, for the trapdoor as well.** No entry gives its origin. OpenFHE's own default for the trapdoor is 4.578.
3. **ε = 10⁻⁶** (`DEFAULT_EPSILON`), and n taken as the store's user count at trace time. No entry, no reasoning.
4. **Only the real part of each slot carries data.** The imaginary parts are unused capacity. This is part of A8 but never stated as a choice.
5. **`MIN_SECURE_N = 4,096`** has no margin above 128 bits (D15 records the warning, not the choice of threshold).
6. **The engine's `c` in `UserKeyGen`** uses 3.19 where OpenFHE uses 4.578 (§1.1). Harmless today; wrong as written.
7. **Which leaks count as "the same document"** (§2.0): the structural match is an implicit definition of the threat model.

### 2.7 Where the recorded reason is weaker than the decision deserves

| Decision | Recorded reason | The stronger reason |
|---|---|---|
| A4 | "the paper's core efficiency claim" | the modulus grows with the base, so more limbs cannot shrink the ciphertext |
| A10 | "σ_g is only known approximately" | the formula matches to 0.2%; the measurement is a check |
| A16 | "a centered background term" | it is 10⁻⁷ of the watermark |
| C1 | kerning needs "another unit conversion" | kerning is restored exactly from the font's tables |
| A1 | "audited implementations" | not so for the trapdoor module; you validated it yourself |

And one where the reason is weaker than the decision *needs*: **A8** and **A11**, both justified by "the paper says so".

---

## Verdict on the project as a whole

**Strongest points.**

- **The per-trace bound (A15).** A real theoretical improvement on the paper: a false-accusation guarantee that holds for any leak, coalition and noise, computed from what the tracer knows. It is correct, and the reasoning that led to it (four observed failures of the first threshold) is itself good material.
- **The security work the paper did not have:** the signature against chosen-ciphertext key extraction (D8) and the written-precision invariant (C7). You found two real weaknesses in the published design and closed them with tests that build the actual attack.
- **The honesty of the evaluation.** X11 and X12 measure the scheme's own failures at production parameters, on real web PDFs. The sampler investigation is the same attitude applied to a dependency. Few dissertations document their limits this well.
- **The engineering.** A complete, tested pipeline that ran correctly on 1,974 real documents and 17 million values.

**Weakest points.**

- **Invisibility, the claim in the title, has the least evidence.** One citation that does not say what it is cited for, and one person's unblinded judgement.
- **Tracing is fragile outside the cooperative case.** An expert removes the watermark by snapping (known). An ordinary user defeats the tracer by printing to PDF (new, §2.0), even though the watermark survives.
- **The cost is high for what an ordinary document needs:** a 4.7 MB payload and a 2 MB key for a median document of 616 values, from a ring sized for a collusion ceiling almost no document reaches.
- **Too many open fronts for three months:** shaping maps, a parked store branch, an unmerged sampler fix, an unmerged leak report, frozen-but-not-final evaluation data.

**The changes in direction I would make before February 2027.**

1. **Close fronts instead of opening them.** Merge the sampler patch, then do the single final evaluation run. Freeze shaping. Merge or delete `store/wave1`. Every open branch is a paragraph you cannot write yet.
2. **Spend the remaining research time on the two gaps a jury finds without expertise:** the blind visibility study, and re-distilled leaks (at least stated and measured, ideally read through positions).
3. **Reframe the contribution around what is solid.** Not "an invisible watermark that traces leakers", which invites both weak points, but "a lattice scheme whose decryption noise is a personal fingerprint, with a provable bound on false accusations, and a measured map of where tracing holds". The parameter chain of §1.4, the budget table of §1.2 and the three-level boundary of E1 are the pieces that make that framing concrete.

---

## Appendix: what I ran

All in the session scratchpad (`/tmp/claude-1000/-home-taco-lattice-decryption-watermarking/7d46b447-83d3-4356-89af-7f9c2071eff9/scratchpad/`), which a reboot clears. Copy what you want to keep.

- **`params.py`**: OpenFHE's `SPECTRAL_BOUND` recomputed (27,229,082); Δ from the corrected Eq 13 (1.1385e14); the no-wrap bound; the sampler margin (c = 4,693, stretch of R ≤ 2,246, ratio 2.58); the slot tail as a Gaussian with χ²₁₆ variance, integrated numerically (0.49% beyond 3σ, 2.2e-5 beyond 5σ, 2.5e-12 beyond 10σ; median maximum 4.43σ over 4,532 values and 4.88σ over 16,384); z, smallest M, c\*, δ\* and the ceiling for eight (n, ε) pairs; the design table over N = 2^12…2^16 and bases 2^8…2^15, iterating the digit count until the modulus is self-consistent.
- **`coef.py`**: toy ring N = 1,024, ℓ = 8, integer Gaussian e1 (3.19), Gaussian offsets, 400 users × 6 records. Kurtosis 2.998 (coefficients) against 3.376 (real slots; predicted 3.375). Per-position variance max/min 1.6 (coefficients, sampling noise) against 9.7 (slots).
- **`rt/`**: the re-distillation test. `ldw init`, three users, `encrypt` of `corpus/pdf/latex-article.pdf`, `decrypt` as bob, then `mutool clean`, `mutool clean -s`, `pdftocairo -pdf`, `mutool convert`, each traced with and without `--doc-id`. The position comparison used PyMuPDF's first-character origin of each span, matched to the nearest span of the original on the same page within 1 pt.
- **Read, not run:** `evaluation/security_estimate.py`; OpenFHE 1.5.1's `GaussSamp` (`trapdoor-dcrtpoly.cpp` line 153, `trapdoor-impl.h` lines 181–190), `dgsampling.h` (SIGMA, N_MAX, SPECTRAL_BOUND) and `KARNEY_THRESHOLD = 300`; `engine.cpp` lines 84–127 and 411–417.

**Not done, and worth doing:** rerunning the lattice estimator with the corrected leak instances; checking the vision-science figures in §1.1 against a source; repeating the re-distillation test on more producers and with a proper matcher; building the coefficient encoding.
