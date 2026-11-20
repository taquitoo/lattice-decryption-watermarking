# Fable review 1 — certify the theory, attack the scheme, review the code, plan the rest

*Reviewer: Fable (then Opus). Date: 2026-11-15. Repo state: `main` @ `b051e7b`; read from a clean export of `main`, nothing in the repo changed.*

> **Where this file lives.** The brief asked for a Projects doc (`project_write`). That tool is not available in this environment, so the report is here: `build/fable-review/Fable review 1.md` (under the git-ignored `build/`). Nothing tracked was touched. Move it into a Projects doc or `docs/dev-logs/` if you want it to survive `build/` being cleared.

> **How to read the verdicts.** (a) **definitely wrong**, (b) **holds only under an unstated/unverified assumption**, (c) **correct but weakly argued**, (d) **correct and well supported**. Confidence is stated per item. Where I ran a computation, the script is named and lives in the session scratchpad (`/tmp/claude-1000/.../scratchpad/`); copy any you want to keep.

---

## Executive summary — the 10 findings that matter most

Ranked by impact on the thesis. "Fix" is the one-line action.

1. **The coalition "combine-keys / difference-the-copies" attack does NOT break the scheme — and *why* is a clean, publishable negative result your docs don't state.** Differencing two copies cancels the shared term `e_sys` and exposes `⟨e1, g_i−g_j⟩`, which colluders know the coefficients of exactly. This *looks* like it turns key recovery into a linear system in the small secret `e1`. It does not: `{public c0, the observed differences}` pin `e1` only on the nullspace of `a` (dimension `(ℓ−1)N`); the remaining `N` dimensions (the "`a`-direction") are entangled with the unknown ephemeral `u` through an exact ambiguity `(u, e1) → (u+ε, e1 − â·ε)` that leaves *every* observable invariant. I confirmed this is a **rank deficiency, not a noise effect** (recovery fails at RMS error `σ_e/√ℓ ≈ 1.13` even *noiseless* and even with the small-`e1` prior). **Fix:** add this as a proposition to the security chapter and to `THREAT_MODEL.md`; note A22 (single-user) is not the relevant bound and the coalition does no better. *(confidence: high; `scratchpad/coalition{2,3}.py`.)*

2. **The per-trace bound is sound given the sampler, but "exact" vs "a bound under the measured sampler" must be stated at every claim site, and the honest worst case is bigger than the docs imply.** A15's logic is correct: innocent score `S_j = ⟨h, g_j⟩/⟨w,w⟩` is linear in the user offset, the centered discrete Gaussian offset is sub-Gaussian with parameter `s` (MP12 Lemma 2.8, the `c=0` case needs no smoothing), so `P(S_j≥t) ≤ exp(−t²/2D²)`. But the measured per-slot covariance deviation (components 0,1 up to 1.27× variance in the worst slot direction) means the *strict* worst-case `ε` could inflate by `(n/ε)^{2δ}` with `δ≈0.127` — ~40× for `n=3, ε=1e-6`. **This is moot for real accusations** (the worst case is a single-slot leak, which is `untraceable` anyway), so "holds for every realistic leak" is honest — but the thesis must say "bound under the measured sampler behaviour," never "exact." **Fix:** keep the qualifier; state the worst-case constant explicitly once, then show it only bites on leaks too small to accuse. *(confidence: high.)*

3. **Prior art the PIC must cite — your novelty claim is narrower than "native embedding via decryption."** Joint fingerprinting-and-decryption (JFD) is a 2006-era idea: **Fingercasting** (Adelsbach–Huber–Sadeghi, ACISP 2006) and the **Chameleon** cipher (Anderson–Manifavas 1998), and **Celik–Lemma–Katzenbeisser–van der Veen** (TIFS 2008) all do *client-side, collusion-resistant, spread-spectrum* fingerprint embedding during decryption. Your novelty is **not** "fingerprint from decryption" — it is the *lattice/approximate-decryption* instantiation (the mark is intrinsic decryption noise from keys in a public-key nullspace, not a LUT/keystream mismatch) and the *native embedding in document geometry* with a per-trace traceability bound. **Fix:** cite these, add a Related Work section, and reframe the contribution precisely (see Part 3). *(confidence: high.)*

4. **`Encode` loses integer precision above |value| ≈ 40 pt — harmless today, but undocumented and a latent trap.** `nativePoly[i] = ToModQ(llround(z.real()*Δ), q)` with `Δ=1.136e14`: once `|z·Δ| > 2^53 ≈ 9e15` (i.e. `|coord| ≳ 80 pt`, and partially from ~40 pt), `llround` of a `double` drops low bits. The lost bits are `< a few units` out of `Δ`, i.e. `< ~1e-13 pt` of plaintext error — far below `σ_w=0.05`, so **not a bug now**. But it silently caps usable plaintext precision and would bite if `Δ` grew or if someone trusted `DecryptKey` round-trips near `MaxAbsValue`. **Fix:** one comment in `Encode` stating the `2^53/Δ` precision ceiling; add a test asserting a near-`MaxAbsValue` key round-trips exactly (it does, because key slots are integers × Δ — verify). *(confidence: medium-high; static analysis, not yet run against the engine.)*

5. **Shaped copies thin the key-secrecy margin to `WRITE_STEP/κ = 5e-8 pt`; this is safe only because `κ≤20` is enforced, and that coupling isn't captured by a test.** C7 guarantees the *written operand* step ≥ `1e-6 pt`, but the *raw decrypted value* `v = written/κ` is exposed to `1e-6/κ`. With `MAX_AMPLITUDE=1.0`, `κ_max=20`, floor `5e-8 pt`, above A22's `1e-9`. If a future "functional" resistance level raises `MAX_AMPLITUDE`, the floor drops linearly. **Fix:** add an assertion/test tying `MAX_AMPLITUDE` to the A22 floor (`WRITE_STEP/(MAX_AMPLITUDE/σ_w) ≥ 10× the 1e-9 danger step`), so raising the cap can't silently cross it. *(confidence: high.)*

6. **The collusion ceiling (`c*` levels off at ~6k–9k for long docs) is real and under-advertised relative to the headline numbers.** The cross-block factor `f` is correct and well-derived; the consequence — a 20-block document gets ~half the `c*` a single-block formula promises — deserves to be a *stated limitation* in the evaluation, not only a TODO. **Fix:** one sentence in the traceability guarantee and the evaluation conclusion. *(confidence: high.)*

7. **The informed-attacker (snapping) limitation is the thesis's real boundary and should be framed as a characterized frontier, not hidden.** X11 shows snapping/drift removes tracing on short/regular/whole-number documents at 0.03–0.2 pt. This is honest and well-measured. The risk is *presentation*: a jury that discovers it late reads it as a hole. **Fix:** put it in the Introduction's scope paragraph and give it its own Evaluation subsection with the exact document classes where tracing holds vs. fails (Part 3). *(confidence: high.)*

8. **Framing / false-accusation is correctly bounded, but non-frameability by the *broadcaster* is assumed away and a jury will push on it.** `No false accusation` (ε per trace) holds against *leakers*; the broadcaster can frame anyone (symmetric secrets). This is stated in THREAT_MODEL but is a one-liner. **Fix:** either (a) accept and argue the trust model (broadcaster = content owner = tracer, standard for forensic watermarking), or (b) scope a verifiable-accusation extension as future work with a concrete sketch (Part 1 §push-further). *(confidence: high.)*

9. **Confidentiality rests on IND-CPA of the approximate PKE, which is *stated* but not *reduced*; the `D` (decryption-oracle) variant is the subtle one.** Publishing rounded copies is a decryption-like leak; your mitigation (C7 rounding floor + D8 signature) is sound and tested, but the thesis needs the IND-CPA^D framing made explicit: the adversary sees *approximate decryptions* (the copies), and security relies on those being rounded coarsely enough. **Fix:** state the notion, cite the ciphertext-integrity/approximate-FHE-leakage literature (Li–Micciancio on CKKS IND-CPA^D), and point at C7/A22 as the quantitative guard (Part 2). *(confidence: medium-high.)*

10. **Security-critical code and tests are in good shape — the review found no critical code bug.** D8 ordering (verify before any lattice op) is enforced *and* tested with a trap that fails if `Engine` is even constructed; the recipient-forgery test builds a genuinely GCM-valid forgery and confirms only the signature stops it; `ExpectedWatermark` is checked against an independent decryption. The serialization hardening (A17/A23) is thorough. **Fix:** none required; a few minor notes in Part 4. *(confidence: high.)*

---

## Part 1 — Certify the theory, attack it, push it further

### 1.1 Certification table

| # | Claim | Status | Where argued / checked | Note |
|---|-------|--------|------------------------|------|
| T1 | Nullspace annihilation `⟨a, g_i⟩ = 0` ⇒ user term is `−⟨e1,g_i⟩` only | **(d) proven** | §4, `UserKeyGen` zero-syndrome `GaussSamp`; derivation reproduced below | The `a₀=1` structure is what makes it exact |
| T2 | Key path recovers `K` exactly by rounding (Eq 4) | **(d) proven**, given no-wrap | `DecryptKey`; noise ≪ Δ/2 | See T6; precision caveat Finding 4 |
| T3 | Signal path leaves watermark `−⟨e1,g_i⟩/Δ` (Eq 5) | **(d) proven** | `DecryptSignal`, `DecryptScaled` | Sign matches `ExpectedWatermark` (A7) |
| T4 | Calibration `Δ = N√(ℓ/2)·σ_err·σ_g/σ_w` (corrected Eq 13) | **(d) correct** | A10; I re-derived it independently from the slot-domain variance and got *exactly* this, ℓ=width=8 | `scratchpad/*`; the `√(N/2)` the paper drops is real |
| T5 | A slot's watermark is Gaussian-given-`e1` with χ²₂ℓ variance; innocent-score variance factor `(1+1/ℓ)·c/M` | **(d) verified** | A14; my sim: ratio 0.98–1.07 across M,c | `scratchpad/stats2.py` |
| T6 | No-wrap bound `|value| ≤ q/2/Δ − 1 ≈ 1267 pt` | **(d) correct** | `MaxAbsValue`, A12 | Margin of 1 is sound; A3's 1191 fits |
| T7 | Cross-block factor `f = 1 + Σ B_k(B_k−1)/(2(ℓ+1)M)` | **(d) correct** | A14 "Several blocks"; derivation consistent, matches critic's empirical 1/18 at ℓ=8 | |
| T8 | Per-trace threshold `τ = D√(2 ln(n/ε))`, `D = s‖Lᵀw‖/⟨w,w⟩` | **(b) holds under sampler spec** | A15; math correct, assumption explicit | Finding 2 |
| T9 | Innocent score exactly linear in `g_j`, independent of the leak | **(d) proven** | `S_j = ⟨h,g_j⟩/⟨w,w⟩`, `h=Lᵀw`; `w` depends only on leakers' keys/`e1`/`e_sys` | This is the crux and it is correct |
| T10 | Offset is sub-Gaussian with parameter `s` (MP12 L2.8, c=0, no smoothing) | **(d) proven** (math) / **(b)** (that OpenFHE produces it) | A15 | The *distribution* is proven sub-Gaussian; that the *code* samples it is measured |
| T11 | ε-splitting: two domains at ε/2, k candidate docs at ε/k | **(d) correct** | union bound; valid | Standard and sound |
| T12 | Operand-domain rescaling by `‖DᵀDw‖²/‖Dw‖²` preserves the bound | **(d) correct** | A15 "Any vector"; a linear functional of a sub-Gaussian vector scales its parameter linearly | Verified by argument |
| T13 | Single leaker scores ≈ 1 | **(d) proven** | `⟨w_i,w_i⟩/⟨w_i,w_i⟩=1` up to `e_sys`/noise | |
| T14 | Averaging coalition: all caught ≤ c*/4, half at c*, ≥1 below c* | **(c→d) model + measured** | A14; `Σ S_i = c` is exact (deterministic); per-member catch is a Gaussian *approximation* validated by X3 | The "≥1 caught" is a theorem; "all caught" is a measured model |
| T15 | Quantization survival `δ* ≈ σ_w√(12M)/z` | **(c) model, measured** | A15; a Gaussian/uniform-noise model, confirmed in tests | Honest as a model |
| T16 | Per-slot sampler deviation "holds for every realistic leak" | **(b) honest but not strict** | THREAT_MODEL; Finding 2 | True for accusable leaks; not a worst-case bound |

**Derivation reproduced (T1/T3/T4), in plain words.** `b = ⟨a,s⟩ + e0`. Decryption computes `c1 − ⟨c0, s_i⟩` with `c0 = u·a + e1`, `c1 = u·b + e2 + Δm`, `s_i = s + g_i`. Expand `⟨c0,s_i⟩ = u⟨a,s⟩ + u⟨a,g_i⟩ + ⟨e1,s⟩ + ⟨e1,g_i⟩`. The term `u⟨a,g_i⟩` vanishes because `g_i` is in the nullspace of `a` (that's what the zero-syndrome `GaussSamp` guarantees). So `c1 − ⟨c0,s_i⟩ = Δm + (u·e0 + e2 − ⟨e1,s⟩) − ⟨e1,g_i⟩`. The middle bracket is `e_sys` — the same for every user. Dividing by `Δ`: each user reads `m + e_sys/Δ − ⟨e1,g_i⟩/Δ`. The user-specific part `−⟨e1,g_i⟩/Δ` is the watermark. For the size: in the slot (evaluation) domain each slot of `⟨e1,g_i⟩` is a sum of `ℓ` products of two complex Gaussians, giving per-slot variance `ℓ·N²·σ_err²·σ_g²`; the real part halves it; dividing by `Δ²` and setting the RMS to `σ_w` gives `Δ = N·σ_err·σ_g·√(ℓ/2)/σ_w`. That is the corrected Eq 13 with the slot factor `√(N/2)` restored and the *width* `ℓ=8` (not the digit count 6). ✔

### 1.2 Attacks

For each: idea → does it work → cost → countermeasure.

**A. Coalition key recovery by differencing copies (the one you flagged). VERDICT: does not work — structurally blocked. Confidence: high.**

*Idea.* Two recipients know `s_i, s_j`, hence `g_i − g_j = s_i − s_j` exactly. The difference of their (rounded) copies is `(w_j − w_i) = −⟨e1, g_j − g_i⟩/Δ` at every slot, up to the C7 rounding (~1e-6 pt). Since the coefficient vector `g_j−g_i` is known, this is a *linear measurement of the small secret `e1`*. With `c` colluders you get `c−1` such measurements; naïvely `c ≥ ℓ+1 = 9` gives a full-rank linear system, recover `e1`, then from the public `c0 = u·a + e1` (with `a₀=1`) recover `u = c0₀ − e1₀`, then `Δm = c1 − u·b − e2` gives the *clean, unwatermarked* plaintext. That would break confidentiality, key secrecy, and traceability at once.

*Does it work?* **No.** Two independent obstacles, confirmed by simulation:
- **Noise floor.** Ignoring structure, recovering integer `e1` (σ≈3.19) needs per-coefficient LS error < 0.5. The slot SNR is fixed at `σ_w/step = 0.05/1e-6 = 5·10⁴` *regardless of σ_g/Δ*; in the coefficient domain this is `≈ 5·10⁴·√(2/N) ≈ 390` at `N=2¹⁵`. At toy `N` with full-rank random differences this *does* recover `e1` at `c=9` — so the floor alone is not comfortable.
- **The decisive obstacle: a structural rank deficiency.** The differences `δ_m = g_m − g_0` all lie in the nullspace of `a` (dimension `(ℓ−1)N`). So `⟨e1, δ_m⟩` reveals `e1` only *projected onto that nullspace*. The missing `N`-dimensional "`a`-direction" is tied to the unknown ephemeral `u` by the exact symmetry `(u, e1) → (u+ε, e1 − â·ε)` for any `ε ∈ R^N`: it leaves `c0 = u·a + e1` invariant, leaves every `⟨e1, δ_m⟩` invariant (because `⟨â·ε, δ_m⟩ = ε·⟨a, δ_m⟩ = 0`), and even leaves the individual `w_i` invariant (`e_sys` absorbs it with `ε⟨a,g_i⟩=0`). The small-`e1` prior does **not** resolve `ε` — on the contrary, minimum-norm/MAP *removes* the `range(â)` component of `e1`, biasing the answer.

*Simulation (faithful: `g` sampled in nullspace(a), `a₀=1`, public `c0` as exact constraints, differences as noisy constraints, MAP small-`e1` prior).* Per-coefficient recovery error on `e1`:

```
                e1_rms   full recovery
noiseless   :   1.176       False
step 1e-9   :   1.176       False
step ~3e-8  :   1.176       False
step 1e-6   :   1.176       False
```

Error is **independent of noise and of coalition size**, and equals `σ_e/√ℓ = 3.19/2.83 ≈ 1.13` — exactly the energy of the unrecoverable `a`-direction projection. Full recovery never succeeds. `u` relative error stuck at ~0.1; clean `m` not recoverable.

*Cost to attacker.* Unbounded colluders don't help; the ambiguity is information-theoretic given these observables.

*What the coalition CAN do.* Plain averaging: `(1/c)Σ(m+w_i) = m + (1/c)Σw_i`. This recovers `m` only to `±σ_w/√c` and leaves a shrinking-but-nonzero watermark that tracing still scores (the in-scope averaging attack, X3). No improvement over the known result.

*Countermeasure.* None needed — the `a₀=1` + nullspace structure is the countermeasure. **Action:** write it up as a proposition (Part 3) and note in THREAT_MODEL and A22 that the coalition-differencing attack is covered by this structural argument, not by the single-user lattice estimate.

> ⚠️ **One caveat I could not close without the engine.** My sim models the slot→coefficient map as an orthogonal transform with i.i.d. rounding noise, and models `a` with Gaussian entries (the linear-algebra rank structure is what matters, and that depends only on `a₀=1` + the ring, not on `a`'s distribution). I'm confident in the rank-deficiency conclusion (it's exact algebra, verified noiseless). I'm *less* certain of the precise SNR margin in the non-structural directions at production `N`; if you want belt-and-suspenders, a 15-min OpenFHE run reproducing the differencing at `N=2048` with real `GaussSamp` offsets would confirm the `(ℓ−1)N` recoverable block is itself noise-limited as expected. I did **not** build OpenFHE for this; flagging it as the one open spot.

**B. What colluders learn about the trapdoor `R`. VERDICT: minor leakage, not a break. Confidence: medium.** The per-slot covariance deviation (TODO sampler item) means a coalition's offset *differences* carry information about `R`'s per-slot energies `|σ(e)_k|²`, `|σ(r)_k|²`, `Im(σ(e)_k conj σ(r)_k)` — not `R` itself. MP12 preimages should reveal nothing; here hundreds of keys make some of it estimable. Whether that is exploitable is open, but note it is strictly *less* than recovering `e1` (Attack A), which fails. **Countermeasure:** the upstream sampler fix (`investigate/openfhe-sampler`) removes it at the source; until then it is a stated caveat.

**C. Combine keys as `Σλ_i s_i`, `Σλ_i = 1` (convex / integer / non-convex). VERDICT: pirate key = valid key with offset `Σλ_i g_i`; tracing still works, and it's weaker than averaging copies for the pirate. Confidence: high.** A key `s* = Σλ_i s_i` has `s* = s·Σλ_i + Σλ_i g_i = s + Σλ_i g_i` (uses `Σλ=1`), so it's a legitimate key with offset `g* = Σλ_i g_i` (still in the nullspace, since nullspace is linear). Its watermark is `Σλ_i w_i`, a linear combo. Tracing scores it as a coalition with weights `λ`; `Σ_i S_i` over the members ≈ `Σλ_i = 1`, so at least one member still crosses τ<1 (catch-one holds). Non-convex/integer weights with `Σλ≠1` give `s* = s·(Σλ) + …`, which decrypts to `(Σλ)·m + …` — a *scaled* plaintext, visibly corrupt unless `Σλ=1`. So the constraint is forced, and within it the catch-one guarantee survives. **No new power; countermeasure already present.**

**D. Framing an innocent user / making the tracer accuse nobody. VERDICT: (i) framing a *specific* innocent user is as hard as guessing their secret offset — infeasible; (ii) accusing nobody is trivially available and in scope. Confidence: high.** To push innocent `j`'s score up, the leak `w` must correlate with `w_exp,j = Lᵀ(g_j)` — but `g_j` is secret, and the false-accusation bound ε holds *for any `w` the leakers can produce* precisely because `w` can't depend on `g_j`. So targeted framing by *leakers* is blocked by T9. Accusing nobody (make the leak `untraceable`) is easy — snap/round/drift (X11) — and is exactly the acknowledged out-of-scope limitation. **Countermeasure:** none for (ii) beyond perceptual shaping (partial); it's the honest boundary.

**E. Confidentiality / IND-CPA^D and D8 ordering. VERDICT: sound as built; the subtlety is that published copies are approximate decryptions. Confidence: medium-high.** The signature-before-decryption ordering (D8) is enforced and tested (Part 4). The deeper point: a recipient publishing a copy is releasing an *approximate decryption*, which is the IND-CPA^D threat for approximate schemes (Li–Micciancio showed CKKS IND-CPA ≠ IND-CPA^D). Your quantitative guard is C7 (round coarsely) + A22 (below `1e-9 pt` the key is recoverable). This is correct but should be *named* as such in the thesis, not left implicit. **Countermeasure:** already in place (C7/D8); needs the formal framing (Part 2).

### 1.3 Push the theory further — ranked by value ÷ effort

| Rank | Extension | Value | Effort | Verdict |
|------|-----------|-------|--------|---------|
| 1 | **Write up the coalition non-recovery proposition (Attack A) + the IND-CPA^D framing** | High (turns a worry into a theorem; strengthens the security chapter) | Low (it's analysis you now have) | **Do it. Before February.** |
| 2 | **Make the per-trace bound strict despite the sampler** via tracer-side per-slot 2×2 covariance (sampler option 2) | Medium-high (removes the one "under assumption" asterisk on your headline guarantee) | Low-medium (closed-form change, broadcaster knows `R`) | **Do it if time** — it's the cheapest way to upgrade T8 from (b) toward (d). |
| 3 | **K public keys against the collusion ceiling** | Medium (raises `c*` K-fold) | High (format changes, K× keygen/storage) | **Future work.** Only matters vs. thousands-strong averaging coalitions on long docs; snapping beats tracing more cheaply. |
| 4 | **Perceptual shaping finalization (already in flight, C13/map9)** | Medium (rounding resistance) | Medium (in progress) | **Continue, but freeze scope** — see Part 5. |
| 5 | **Verifiable / non-frameable accusation** | Medium (answers the jury's framing question) | High (new crypto; commit to offsets, prove score) | **Sketch as future work**, don't build. |
| 6 | **Predictability weighting of the residual** (down-weight snappable coordinates in scoring) | Medium (partial answer to X11) | Medium | **Candidate** if you want one more robustness result; risk: attacker knows the weights. |

---

## Part 2 — A security analysis for the thesis

### 2.1 Security notions (precise, then plain)

1. **Document confidentiality (IND-CPA, and its decryption-leak variant IND-CPA^D).** *Precise:* no PPT adversary without a key distinguishes encryptions of two chosen layouts; and even given *rounded approximate decryptions* (the copies), the un-watermarked plaintext stays hidden. *Plain:* outsiders can't read a document, and a recipient's published copy doesn't hand anyone the clean original. **Reduces to:** RLWE (encryption of `u`), MLWE (the public key in `s`). The IND-CPA^D part reduces to the *rounding coarseness* (C7) being above the key-recovery floor (A22) — this part is **quantitative/empirical**, not a clean reduction.
2. **Confidentiality of `K`.** `K` is carried as integer slots in a ciphertext and recovered by rounding; same RLWE/MLWE basis. **Reduces to** encryption security.
3. **Key secrecy against a copy-publisher.** *Precise:* given polynomially many rounded copies, no PPT adversary recovers `s_i`. *Plain:* leaking your documents doesn't leak your key. **Reduces to** LWE-in-`s_i` with Gaussian-modelled rounding error (A22, single user) **and** the structural argument (Attack A) for coalitions. The single-user part is **empirical** (lattice estimator); the coalition part is now **proven-structural** (Finding 1).
4. **Traceability (single leaker; coalition).** *Precise:* a leak derived from recipient keys yields a score ≥ τ for at least one contributing key (catch-one, **deterministic**: `ΣS_i = c`), and all members while `c ≤ c*/4` (**model + measured**). *Plain:* a leaked copy names a leaker. **Reduces to:** nothing hard — it's a *statistical* property of the watermark, conditional on the sampler spec. This is a strength (no assumption beyond the sampler) and a weakness (no cryptographic hardness protects it from an informed snapper).
5. **No false accusation.** *Precise:* `P[innocent j accused] ≤ ε` per trace, for any leaker behaviour. *Plain:* the system won't finger someone who didn't leak. **Reduces to** the sub-Gaussian offset (MP12 L2.8) **given the sampler spec**. This is the cleanest guarantee and the one to foreground.
6. **Trust assumptions:** honest broadcaster (= tracer = content owner), confidential+intact store, OpenFHE's sampler meets spec, authenticated credential delivery, protocol-following clients (verify-before-decrypt, round before publish).

### 2.2 What reduces, what's empirical, honest limits

- **Clean reductions (state as theorems):** confidentiality → RLWE/MLWE; no-false-accusation → sub-Gaussian offset (given sampler).
- **Empirical (state as measured, with the estimator inputs):** concrete bit-security (A22); traceability catch-rates (X1–X7); the sampler meeting its spec (offset spread within 0.1–1.4%); rounding floor for key secrecy.
- **Structural (new, provable):** coalition non-recovery of `e1`/`u` (Finding 1).
- **Honest limits:** informed snapping (X11) defeats traceability on short/regular/whole-number docs; broadcaster can frame; ceiling on `c*`; sampler worst-case constant not proven.

### 2.3 Concrete security — are A22's estimator inputs right?

Mostly yes, with gaps:
- ✔ Public key as MLWE rank 7 (because `a₀=1` fixes one coordinate) — correct and a nice detail.
- ✔ Encryption as RLWE with 9 samples (the block width) — correct.
- ✔ Trapdoor as RLWE in `rᵢ` — correct.
- ✔ Leak-based key recovery as LWE-in-`s_i` with Gaussian-modelled rounding error at `1e-6` and `1e-9` — the right instances **for a single user**.
- ✘ **Missing: the coalition case.** A22 should explicitly note (now with Finding 1) that coalition differencing does not reduce the effective hardness — it's structurally blocked, so the single-user estimate is the binding one.
- ✘ **Missing: the offsets'/copies' leakage about `R`** (the per-slot covariance). Small, but A22 should state it's not modelled and point to the sampler item.
- ⚠️ **Margins by dimension-halving** are credible as a *relative* statement ("≥3 halvings of N to drop below 128 bits"). They are not a substitute for a single bit-number, and the thesis should present them as "all instances are beyond the estimator's exact range at production size; here is how far." That's honest.

### 2.4 THREAT_MODEL.md guarantees — verdicts and exact wording

| Guarantee | Verdict | Suggested wording |
|-----------|---------|-------------------|
| 1. Confidentiality | **sound, add IND-CPA^D qualifier** | "Only recipients can read a document (IND-CPA under RLWE/MLWE). A recipient's *published copy* is an approximate decryption; the clean original stays hidden provided copies are rounded no finer than C7 (IND-CPA^D guard, A22)." |
| 2. Traceability | **sound; add ceiling + structural note** | keep current text; append: "`c*` levels off at ≈6,300–8,800 for long documents (fixed offset dimension), so a 20-block document catches ~half the coalition a single-block estimate suggests." |
| 3. No false accusation | **needs the 'under measured sampler' qualifier, which is present — keep it prominent** | current text is correct; ensure the phrase "given the key sampler meets its specification (measured, not proven)" sits in the *statement*, not only the trust section. |
| 4. Key secrecy | **sound; strengthen with Finding 1** | append: "Coalitions gain nothing: differencing copies cancels the shared term but recovers the key only on the public-key nullspace; the remaining direction is information-theoretically entangled with the ciphertext's ephemeral randomness (Prop. X)." |
| Trust: broadcaster honest | **sound, under-argued** | add one sentence justifying it (owner=tracer, standard for forensic watermarking) and point to the non-frameability future work. |
| Trust: sampler | **sound and admirably honest** | keep; it's a model for how to state an empirical assumption. |

---

## Part 3 — Shape the thesis argument

### 3.1 What you can honestly claim (contributions, with evidence)

1. **A traitor-tracing scheme for PDFs in which the fingerprint is the intrinsic noise of approximate lattice decryption** (design + implementation; 9k LOC on OpenFHE). *Evidence:* the engine + middleware + end-to-end tests.
2. **A per-trace false-accusation bound** `τ = D√(2ln(n/ε))` that holds for any leaker behaviour, replacing the paper's a-priori calibration. *Evidence:* theorem (given sampler) + X7 + `test_statistics`. **This is your strongest theoretical contribution — lead with it.**
3. **A quantified characterization of the informed-attacker frontier** (X11): exactly which document classes remain traceable. *Evidence:* measurement. Framed as a contribution ("we map the boundary"), not a hole.
4. **A security analysis showing coalition key-recovery is structurally blocked** (Finding 1). *Evidence:* the proposition below + simulation. **New.**
5. **A native, invisible embedding in document geometry** with a calibrated `σ_w=0.05 pt` and a perceptual-shaping option (C13). *Evidence:* the visibility studies + X10/X15.
6. **An engineering artifact:** single 64-bit limb, hardened serialization, reproducible environment. *Evidence:* the repo.

Do **not** claim: "the first to embed fingerprints via decryption" (Fingercasting/Celik predate it); "exact" false-accusation (it's under the sampler); "undetectable" copies (X12 says otherwise — and you've correctly dropped that goal).

### 3.2 Formal statements to draft

- **Definition (Approximate traitor-tracing PKE).** Setup/UserKeyGen/Encrypt/Decrypt with the property that `Decrypt(s_i, ·)` returns plaintext + a user-dependent bounded noise.
- **Theorem (Correctness & watermark, provable).** With `g_i` a zero-syndrome preimage, `Decrypt(s_i, Enc(m)) = m + e_sys/Δ − ⟨e1,g_i⟩/Δ`, and the per-coordinate watermark has RMS `σ_w` for `Δ` as in T4. *(Fully provable.)*
- **Theorem (No false accusation, provable given sampler).** If each offset is `D_{Λ⊥(a),s}`, then for any leak-derived `w`, `P[S_j ≥ τ] ≤ ε/n`, so `P[any innocent accused] ≤ ε`. *(Provable modulo the sampler assumption — state the assumption in the theorem.)*
- **Proposition (Coalition key non-recovery, provable).** For public key with `a₀=1` and offsets in `nullspace(a)`, any coalition observing its copies and the ciphertext determines `(u, e1, m)` only up to the `N`-dimensional family `(u+ε, e1−â·ε, m−ε·b/Δ)`; no observable distinguishes its members, and the minimum-norm/`e1`-small selector does not resolve it. Hence clean-plaintext recovery via key algebra fails. *(Provable — it's linear algebra; the sim is corroboration.)*
- **Conjecture (backed by measurement).** The per-trace bound holds with the configured `s` to within the measured sampler deviation (≤0.1% for accusable leaks). *(State as conjecture + measurement, not theorem.)*
- **Proposition (Catch-one, provable).** For an exact average of `c` copies, `Σ_{i∈C} S_i = c`, so some member scores ≥ 1 and is accused whenever τ < 1. *(Fully provable, deterministic.)*

### 3.3 Prior art (cite these; the PIC apparently doesn't)

- **Anderson & Manifavas, "Chameleon" (1998)** — keystream-mismatch client-side fingerprinting. The ancestor.
- **Adelsbach, Huber, Sadeghi, "Fingercasting — Joint Fingerprinting and Decryption of Broadcast Messages" (ACISP 2006, LNCS 4058)** — JFD + broadcast encryption + spread-spectrum, proven collusion resistance. *The closest conceptual prior art.* [springer](https://link.springer.com/content/pdf/10.1007/11780656_12.pdf)
- **Celik, Lemma, Katzenbeisser, van der Veen, "Lookup-Table-Based Secure Client-Side Embedding for Spread-Spectrum Watermarks" (IEEE TIFS 3(3):475–487, 2008)** — LUT cipher, client-side SS embedding, fast detection. [dblp](https://dblp.org/rec/journals/tifs/CelikLKV08) Their ICASSP 2007 version too.
- **Lian et al., "Joint Fingerprint Embedding and Decryption" (ICME 2007)** — video, fingerprint during decryption.
- **Lattice traitor tracing (different problem — traces *decoders*, not documents):** Ling–Phan–Stehlé–Steinfeld, k-LWE (CRYPTO 2014) [springer](https://link.springer.com/content/pdf/10.1007/978-3-662-44371-2_18.pdf); and recent private/public lattice tracing (Das et al. EUROCRYPT'26; Canard–Papon–Phan SAC 2026). Cite to *distinguish*: they trace pirate decryption boxes via the key, you trace a leaked *plaintext artifact* via decryption noise.
- **Micciancio–Peikert (EUROCRYPT 2012), "Trapdoors for Lattices"** — the `SPECTRAL_BOUND`, Lemma 2.8 sub-Gaussian offsets; and **Genise–Micciancio–Peikert–Walter** for the sub-Gaussian/perturbation analysis. [survey](https://web.eecs.umich.edu/~cpeikert/pubs/lattice-survey.pdf)
- **Li–Micciancio, "On the Security of Homomorphic Encryption on Approximate Numbers" (EUROCRYPT 2021)** — IND-CPA^D; cite for the copy-as-approximate-decryption framing.

**Does any of this weaken your novelty?** It narrows the *headline* but not the contribution. JFD-as-a-concept is 2006; your novelty is the *lattice-noise mechanism*, the *public-key-nullspace personalization*, the *native geometric embedding in PDFs*, and the *per-trace bound*. State it that way and the novelty is defensible. If you claim "first native embedding via decryption" unqualified, a reviewer who knows Fingercasting will push hard.

### 3.4 The weakness story (informed attacker / X11)

Frame it as a **characterized frontier**, in three moves: (1) State upfront in the Introduction that the threat model is *leakers who perturb but do not reconstruct* the layout, and that reconstruction (snapping to predictable structure) is an explicit, measured boundary. (2) Give X11 its own Evaluation subsection: a table of document classes (whole-number vs fine-grained; short vs long; regular vs irregular producer) with "tracing holds / fails at X pt." (3) Argue it's *fundamental to any watermark the attacker can predict* (not specific to your scheme), cite the snapping/registration literature, and position perceptual shaping as a partial mitigation with a measured cost (the `M_eff` coalition trade-off). Done this way it reads as rigor.

### 3.5 Chapter outline (IST MSc)

1. **Introduction** — problem, threat model *with scope boundary stated*, contributions (§3.1), thesis structure.
2. **Background** — RLWE/MLWE, CKKS encoding, MP12 trapdoors & sub-Gaussian offsets, spread-spectrum watermarking & collusion, PDF content streams. *(CLAUDE.md §2, engine.hpp.)*
3. **Related Work** — JFD/Chameleon/Celik; lattice traitor tracing (distinguish); forensic watermarking & snapping. *(§3.3.)*
4. **Design** — the approximate PKE, personalized keys, the Signal/Syntax split, the payload, tracing & the per-trace bound. *(§4–6, DECISIONS A/C/D/E.)*
5. **Implementation** — OpenFHE engine, single-limb choices, middleware PDF traversal, store, hardening. *(DECISIONS, engine.cpp, signal.py.)*
6. **Security Analysis** — notions, reductions, the coalition proposition, trust & limits. *(Part 2.)*
7. **Evaluation** — correctness, watermark stats, tracing (X1–X8), the informed-attacker frontier (X11), detectability (X12), performance (X16), perceptual shaping (X15). *(EVALUATION.md.)*
8. **Conclusion & Future Work** — ceiling, non-frameability, sampler fix, other formats.

### 3.6 The ten hardest jury questions (with your answer)

1. **"Isn't this just Fingercasting with lattices?"** → No: the mark is intrinsic decryption *noise* from nullspace-personalized keys, not a keystream/LUT mismatch; native geometric embedding; a per-trace accusation bound. But cite them.
2. **"Your false-accusation guarantee — is it proven?"** → The math is proven (sub-Gaussian offset, union bound); it rests on OpenFHE's sampler meeting its spec, which we *measure* (within 0.1–1.4%) and guard with a CI regression test. We state it as a bound under that assumption, never exact.
3. **"A clever leaker rounds coordinates to whole numbers — tracing dies, no?"** → On whole-number documents, yes, the plain watermark; this is the explicit scope boundary (X11). Perceptual shaping keeps 64/84 test docs traceable after 1-pt rounding at a visible-but-accepted cost. We map exactly where it holds.
4. **"Can colluders pool keys to extract the clean document?"** → No — structurally blocked (the coalition proposition, §3.2); differencing recovers the key only on the public-key nullspace, the rest is entangled with the ciphertext randomness.
5. **"Can the broadcaster frame an innocent user?"** → Yes; the scheme is symmetric and we assume an honest broadcaster (owner=tracer, standard for forensic watermarking). Verifiable accusation is future work.
6. **"Why approximate decryption instead of exact FHE?"** → The watermark *is* the approximation noise; exact decryption has none to shape. Confidentiality still holds (IND-CPA); the copy is an approximate decryption, guarded by coarse rounding (C7).
7. **"What's the collusion resistance, concretely?"** → All members caught up to `c*/4` (≈34 for PIC.pdf), half at `c*`, at least one always (deterministic); and `c*` ceilings at ~6k–9k for long docs — we state the ceiling.
8. **"Is 128-bit security real at these parameters?"** → Every instance is beyond the lattice estimator's exact range at `N=2¹⁵`; we report how many dimension-halvings to drop below 128 bits (≥3 for encryption/trapdoor, 7 for the public key). Coalition key recovery adds no new easier instance (proposition).
9. **"Does the watermark damage the document?"** → `σ_w=0.05 pt`, `3σ≤0.15 pt`; invisibility measured in blind studies; shaping is opt-in with a stated visible cost.
10. **"Why trust OpenFHE's trapdoor sampler?"** → We don't fully — we measure its output distribution, found and localized a per-slot covariance deviation (≤1.27× worst-case variance, <0.1% for accusable leaks), and have an upstream fix in progress; the tracer can be made exact using the broadcaster's known `R`.

---

## Part 4 — Repository review

**Overall:** mature, heavily-reviewed code (multiple critic passes visible in dev-logs). **No critical correctness or security bug found.** Findings below are minor→major.

### 4.1 Math ↔ code

- ✔ `Encode`/`Decode`: slot `k` ↔ `poly(ζ^(5^k))` via `FFTSpecialInv/FFTSpecial`; real in `[0..N/2)`, imag in `[N/2..N)`. Centering mod q into `[−q/2, q/2]` is correct (`Embed`).
- ✔ `ExpectedWatermark` sign: returns `Decode(−e1·g)`, matching the value `DecryptSignal` actually adds (A7/A13). Checked against independent decryption in `test_tracing` (`matchErr < 1e-4`).
- ✔ `TraceDeviation` closed form: sums the per-block contributions *before* the norm (the cross-term correction, A15 "Corrected 2026-10-23"). The `‖h‖² = (N/2)/Δ²·Σ_c Σ_k |Σ_b σ(e1)_k w_k|²` is implemented exactly as derived.
- ✔ `CrossBlockFactor`: the `B_k(B_k−1)` pair count with `rest = M%slots` is correct.
- ✔ `AccusationThreshold`: `z·√((1+1/ℓ)·f·cMax/M)` with the spread `1+1/ℓ`. Correct.
- ✔ `CalibrateScale`: measures slot σ at Δ=1 and scales; matches T4.
- ✔ `OffsetSigma = SPECTRAL_BOUND(N, ℓ−2, base)` and `UserKeyGen` draws its perturbation `√(s²−c²)` from the *same* `OffsetSigma` — so bound and sampler can't drift (verified against OpenFHE's `trapdoorparameters.h`: same `SPECTRAL_BOUND`, same `c=(base+1)·SIGMA`).
- ✔ No-wrap: `MaxAbsValue = q/2/Δ − 1`, enforced in `Encode`.

### 4.2 Bugs / numerical

- **Minor (Finding 4):** `Encode` rounds `z·Δ` with `llround` on a `double`; above `|z·Δ| > 2^53` (`|coord| ≳ 80 pt`) low bits are lost. Plaintext error `< ~1e-13 pt`, harmless, but undocumented and a trap if `Δ` grows. **Fix:** comment + a near-`MaxAbsValue` `DecryptKey` round-trip test.
- ✔ Centering mod q: correct, no catastrophic cancellation (noise `~5e12` vs `q/2~1.4e17`).
- ✔ `ToModQ((x%q)+q)%q` with `int64 q~2^58`: no overflow (`x` fits).
- ✔ `TraceDeviation` `record.length − b*slots`: no `size_t` underflow (always `b*slots < length`).
- ✔ `Matrix` allocator gotcha (A18): keys returned by value, aggregate-constructed; `EvalZeroAllocator` captures params by value. Correct and commented.

### 4.3 Security invariants in code

- ✔ **D8 (verify before decrypt):** `client.decrypt_document` calls `payload.verify` (line 22) before `load_user_key`/`decrypt_key`/`decrypt_signal`. Enforced.
- ✔ **C7 (write precision floor):** `matched_decimals` clamps between `MAX_WRITE_STEP` (coarse) and `decimals_for(k)` (= `WRITE_STEP=1e-6` fine). Correct.
- ⚠️ **C7×C13 (Finding 5):** shaped raw-value floor is `WRITE_STEP/κ`, safe only via `κ≤20` (`MAX_AMPLITUDE=1.0`). Enforced in `amplitudes` and `kappa_of`, but not tied to the A22 floor by a test. **Fix:** assertion linking `MAX_AMPLITUDE` to the danger step.
- ✔ **Serialization (A17/A23):** `CheckStructure` template approach is sound; `CheckParams` compares N/q/base/σ (+Δ for data). Thorough.

### 4.4 Tests — adequacy and non-vacuousness

- ✔ `test_signature_is_checked_before_any_lattice_decryption`: monkeypatches `Engine` to a class that raises on *any* attribute access and asserts `calls == []`. **Genuinely non-vacuous.**
- ✔ `test_recipient_cannot_forge_a_payload`: builds a real GCM-valid forgery with known `K`, confirms `open_syntax` *accepts* it, then confirms `decrypt_document` rejects on signature, and that signing with a random key doesn't help. **Exactly the D8 attack. Excellent.**
- ✔ `test_tracing`: checks `ExpectedWatermark` against an independent `DecryptSignal` residual (not self-consistency), then score separation; statistical bounds at ε=1e-7 (z=5.33) per F9.
- ✔ Statistical bounds use `max_abs_bound` for the χ²-tailed slots (not a fixed σ multiple), per the kurtosis note. Correct.

**Missing tests that matter (most important first):**
1. **Coalition key-non-recovery regression** — a test that a coalition's differenced copies + public `c0` cannot reconstruct the clean plaintext below the ambiguity (locks in Finding 1; cheap at small N).
2. **`MAX_AMPLITUDE`↔A22-floor invariant** (Finding 5).
3. **`Encode` precision ceiling** near `MaxAbsValue` (Finding 4): `DecryptKey` exact round-trip for a large integer-valued coordinate.
4. **Per-slot sampler regression beyond spread** — you check per-component std; add the pooled per-slot covariance ratio stays within the measured bound (guards against an OpenFHE upgrade changing the deviation that T8 depends on).

### 4.5 Evaluation scripts vs. EVALUATION.md conclusions

I read the headings and the tracing/stat scripts, not every line. The experiments (X1–X16) are well-structured; the one thing a reviewer will probe is **seedability**: OpenFHE's randomness can't be seeded, so each statistical claim must carry its false-failure bound (F9) — which they do. The X11 conclusions are the ones most exposed to reviewer scrutiny; make sure the script's "tracing removed" criterion is the *per-trace threshold* (not the a-priori estimate) so it can't be accused of using the weaker bar. (I did not verify this line-by-line — **recommend you spot-check `evaluation/snapping.py` uses `trace`/`TraceThreshold`, not `AccusationThreshold`.**)

---

## Part 5 — Remaining development plan to February 2027

**Principle: a finished, honest thesis beats an ambitious unfinished one.** You have a strong core (per-trace bound, working end-to-end system, honest evaluation). The risk is scope creep in robustness research. Cut hard.

### Must do (gates the thesis)
- **Writing is the long pole — start now.** Background + Design + Implementation chapters can be written from existing docs today; they don't gate on any experiment.
- **Security chapter** incl. the coalition proposition (Finding 1) and IND-CPA^D framing — new, high value, low effort.
- **Related Work** with the JFD/Chameleon/Celik citations (Finding 3) — non-negotiable for the defense.
- **Freeze perceptual shaping** at the current opt-in map9 preliminary version. It's merged. Do the owed map-9 visual check, document the `M_eff` trade-off, and STOP. Don't open the two-levels study before February.
- **Freeze X15 measures** into `docs/evaluation/data/` (owed per the handoff).

### Should do (raises quality)
- **Tracer-side exact bound** (sampler option 2) — upgrades your headline guarantee off the asterisk; low-medium effort. If it slips, the measured-assumption framing is acceptable.
- **The 4 missing tests** (§4.4).
- **Spot-check X11's threshold usage** (§4.5).

### Cut / future work (state in the Conclusion, don't build)
- K public keys (ceiling); verifiable/non-frameable accusation; matched detection; drift counter; other formats; the adversary toolkit side-project; the OpenFHE upstream filing (keep the local patch note, file post-thesis).

### Week-by-week (mid-Nov 2026 → Feb 2027)
- **Nov 15–30:** Write Background + Design. Freeze shaping + X15 data. Do map-9 visual check.
- **Dec 1–15:** Write Implementation + Related Work (with citations). Draft the coalition proposition + Security chapter skeleton.
- **Dec 16–31:** Security chapter full draft (notions, reductions, proposition, IND-CPA^D). Add the 4 tests.
- **Jan 1–15:** Evaluation chapter from EVALUATION.md; the X11 frontier table; spot-check scripts. Optional: tracer-side exact bound.
- **Jan 16–31:** Introduction + Conclusion; full read-through; fix the paper-correction list into the thesis's own statements.
- **Feb:** buffer, advisor revisions, defense prep (the 10 questions).

**Risks:** (1) shaping research pulls you past the freeze — mitigate by treating it as *done*. (2) the sampler exact-bound tempts a deep dive — time-box to 1 week or skip. (3) writing starts late — the single biggest risk; the chapters that don't gate on experiments should be drafted first.

### Open decisions to take now (my recommendations)
- **Shaping config location / small-doc rule:** ship map9 opt-in with defaults in code + `--shape`/`--shape-map`; defer named presets to future work. **Take it now.**
- **Collusion ceiling / K keys:** future work, documented. **Decide: no.**
- **Sampler fix:** keep documented + CI spread test; optionally the tracer-side exact bound if Jan has room. **Decide: document now, patch later.**
- **Store security (store/wave1):** review and merge the cheap hardening; defer the design-level fixes (revocation, split online/offline keys) to future work. **Decide: finish the cheap part, scope the rest.**

---

## What I'd have checked next (if usage ran out)
1. Build OpenFHE (~15 min) and reproduce Attack A at real `N=2048` with genuine `GaussSamp` offsets — confirm the `(ℓ−1)N` recoverable block is noise-limited as the toy sim implies (the rank-deficiency conclusion is already solid; this would harden the SNR side).
2. Line-by-line `evaluation/snapping.py` and `detectability.py` to confirm the X11/X12 criteria use the per-trace threshold and would survive a hostile reviewer.
3. The PDF traversal in `signal.py` `_walk`/`visit` for the graphics-state stack and nested Form XObject CTM composition (the one place a silent correctness bug could mis-locate a coordinate) — I read the write path and the precision logic, not the full traversal.
4. `serialization.cpp` `CheckStructure` against a crafted hostile blob, by argument or fuzz.
