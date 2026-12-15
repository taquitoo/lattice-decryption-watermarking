# Corrections to the paper

Corrections to *Natively Embedding Spread-Spectrum Watermarks via Approximate Lattice Decryption* (`docs/PIC.pdf`, 29 pages), found while implementing and evaluating the scheme. `PIC.pdf` itself is not edited; this file lists what to change.

Each item gives **where** (section, equation), **what the paper says** (quoted from the PDF; math as extracted), **replacement text** (LaTeX, ready to paste and adapt), **why**, and the **evidence** in this repository. Items are tagged:

- **[Error]** a statement or equation that is wrong;
- **[Gap]** something the paper must add for the scheme to be secure or the claim to hold;
- **[Update]** the paper describes an earlier plan that the implementation changed;
- **[Clarify]** correct in substance, but ambiguous or misleading as written.

Notation used below: k = ⌈log_b q⌉ is the number of gadget digits (the paper's ℓ), and **ℓ = k + 2** is the actual width of a, s, s_i, c₀ and e₁ in the MP12 ring instantiation of OpenFHE. With the paper's parameters (q ≈ 2^58, b = 2^10), k = 6 and ℓ = 8. The normalized score S_j = ⟨w_leak, w_exp,j⟩ / ⟨w_leak, w_leak⟩ (≈ 1 for a leaker, DECISIONS.md A14) is used where noted; it is S_j / ‖w_leak‖² in the paper's Eq 8 notation.

## Summary

| # | Where | Tag | In one line |
|---:|---|---|---|
| 1 | Abstract | Error | 88% → 85%; "independent of the trapdoor width" and "rigorously prove … survives utility-preserving quantization" overstate |
| 2 | §1, contribution 3 | Clarify | ℓ = 6 is the digit count; a, c₀ have 8 polynomials |
| 3 | §4.1 | Error | a is not uniform: OpenFHE's MP12 a = [1, â, g − (âr + e)] |
| 4 | §4.2, Eq 1 | Error | Δ is applied twice |
| 5 | §4.2, Eq 3 | Clarify | e_sys must be divided by Δ too |
| 6 | §4–§5 (new) | Gap | Published decryptions leak the key (IND-CPA^D): rounding invariant + broadcaster signatures |
| 7 | §5.1 | Gap | AES-GCM under K does not authenticate the payload against recipients |
| 8 | §5.2, Eq 5 | Error | "retained at full precision" must become "rounded to the original's precision, between 10⁻⁶ and 10⁻³ pt" |
| 9 | §6.1, Eq 7 | Error | missing minus sign |
| 10 | §6.1, after Eq 8 | Error | a single block does not give M = 16,384; M is the number of coordinates |
| 11 | §6.1 / §6.3 / A.1 / A.3 | Error | innocent spread is √((1 + 1/ℓ)c/M) (times √f over several ciphertexts, item 12), not √(c/M); independence across coordinates is not given |
| 12 | §6.3, Eqs 23–27 | Gap | replace Eq 25 by the implemented per-trace sub-Gaussian bound (no C_B, no c_max), stating its assumption that the sampler meets its specification; the a-priori estimate has C_B = √(2(1 + 1/ℓ) f), with the cross-block factor f of multi-block documents, and the collusion bound levels off with M |
| 13 | §6.3 | Error | ℓ does enter the collusion bound (weakly) |
| 14 | §6.2, Eq 9; A.2 | Error | with the per-trace threshold δ\* = σ_w√(12(M/z² − (1 + 1/ℓ))) ≈ σ_w√(12M)/z: z ≈ 6 below Eq 9 (a fixed threshold would give only M^(1/4)) |
| 15 | §6.2 (new) | Gap | rounding back to the grid of round originals erases the watermark; a secret dither gets the leaker accused with item 12's per-trace bound, at a visible cost |
| 16 | §6.1 (new) | Gap | trace in the operand domain as well (relative `Td` operands) |
| 17 | §7.1, Eq 11 | Error | missing minus sign; slot-domain variance |
| 18 | §7.2, "54 points" | Error | the corrected scale is ≈ 8 pt with the per-trace threshold (1.2 pt with a fixed one) |
| 19 | §7.2, Eq 13 | Error | missing √(N/2) slot factor and the true width: Δ = N√(ℓ/2)σ_err σ_g/σ_w |
| 20 | §7.2, Eq 14 and "q ≈ 2^50" | Error | the baseline modulus is ≈ 2^52 with a binary gadget; b = 2^10 adds ≈ 5.7 bits |
| 21 | §7.3 | Error | ℓ = 6 → 8 polynomials in a/c₀; 88% → 85%; "8-bit increase" → ≈ 5.7 bits |
| 22 | §7.1 (new) | Gap | concrete security estimate |
| 23 | §8 intro | Error | ℓ + 1 polynomials → k + 3 = 9 |
| 24 | §8.1 | Error | 50-bit → 58-bit; "uniform vector a" |
| 25 | §8.2–§8.4 | Update | pikepdf, units, offsets, chains, precision, signatures, credential, two-domain tracing |
| 26 | §2.4 | Clarify | the CKKS background uses the opposite sign convention to §4 |
| 27 | §6 (new) | Gap | the threat model: tracing assumes the leaked layout is derived from the leaker's copy; re-typesetting defeats it |
| 28 | §2.5 | Error | describes MP12's statistical (uniform Ā, LHL) instantiation; OpenFHE uses the Ring-LWE one, Ā = [1, â], R = [e; r] |
| 29 | §7.2, Eq 12 | Clarify | the 0.15 pt envelope bounds glyph spacing; the Signal moves whole lines, whose tolerance (alignment) is a separate budget |
| 30 | §7.1, the three reasons for N = 2^15 | Error | security needs only N ≥ 4,096; a larger N does not smooth the slot watermark; N buys packing and the collusion ceiling |
| 31 | §6.3 (new) | Gap | a coalition of ℓ + 1 recipients recovers e₁ from their keys and the ciphertext, hence the clean plaintext: averaging is not the strongest coalition |
| 32 | §6.3, Eq 10 | Gap | the collusion bound holds for plain averaging only; averaging plus noise no larger than the watermark caps coalitions at about √M/(zρ) |
| 33 | §7.2, Eq 12 | Clarify | σ_w is the noise of each written coordinate; a reader sees neighbouring lines move ≈ √2 σ_w relative to each other, with extremes near 6σ_w, and absolute shifts that stack nested translations |

---

## 1. Abstract [Error]

**Paper:** "We rigorously prove that this physical trace survives utility-preserving quantization and exhibits collusion resistance scaling linearly with document dimensionality, independent of the trapdoor width. Finally, by optimizing the gadget matrix base (b = 2^10), we compress the mask component by 88% while restricting the modulus to q ≈ 2^58."

**Replace with:**

```latex
We give an accusation threshold computed for each leak, which bounds the
probability of accusing any innocent user by $\epsilon$ whatever the leakers
did (given that the trapdoor sampler meets its specification, which we verify
empirically), and show, analytically and experimentally, that the traceable
coalition size grows linearly with the number of watermarked coordinates and
that the trace survives quantization to a step that grows with its square
root. Finally, by optimizing the gadget base ($b = 2^{10}$), we shrink a
ciphertext block from 61 to 9 polynomials (an 85\% reduction) while keeping
the modulus at $q \approx 2^{58}$.
```

**Why:**
- (a) The quantization claim holds only in a weaker form. With the per-trace threshold, tracing survives quantization up to δ\* ≈ σ_w√(12M)/z, about 1–4 pt for realistic documents and 8 pt for the paper's example, not 54 pt (items 14, 18); against a threshold fixed before the leak it would be only about 1 pt. It also fails for grids aligned with the original coordinates without a dither (item 15).
- (b) The collusion bound depends on ℓ through the factor 1 + 1/ℓ (item 13).
- (c) 88% compares ℓ ≈ 50 to ℓ = 6 polynomials. The real block sizes are 61 (binary gadget, k = 58, plus the 2 MP12 columns and c₁) and 9 (item 21).
- (d) "Rigorously prove" relied on Bernstein with an unspecified constant and on independence assumptions that do not hold (items 11, 12). Item 12's per-trace bound is rigorous given the sampler's specification, an assumption the abstract must state.

**Evidence:** EVALUATION.md (X2, X3, X5); DECISIONS.md A15, C9.

## 2. §1, contribution 3 [Clarify]

**Paper:** "We optimize the gadget matrix base to b = 2^10, shrinking the trapdoor width to ℓ = 6 while maintaining a modulus of q ≈ 2^58."

**Replace with:** "… shrinking the gadget to $k = 6$ digits (a public key and mask vector of $\ell = k + 2 = 8$ polynomials) while maintaining a modulus of $q \approx 2^{58}$."

**Why:** OpenFHE's MP12 ring trapdoor has 2 columns besides the k gadget columns (item 3); every vector of length ℓ in the scheme has 8 polynomials.

## 3. §4.1, Setup [Error]

**Paper:** "The broadcaster generates a public uniform vector of polynomials a ∈ R_q^ℓ alongside an MP12 short trapdoor matrix T."

**Replace with:**

```latex
The broadcaster generates a public vector $\mathbf{a} \in R_q^{\ell}$ together
with an MP12 trapdoor~\cite{MP12}. In the ring instantiation,
$\mathbf{a} = [\,1 \mid \hat a \mid \mathbf{g}^\top - (\hat a\,\mathbf{r}^\top + \mathbf{e}^\top)\,]$
with $\hat a$ uniform, $\mathbf{g} = (1, b, \dots, b^{k-1})$ the gadget,
$k = \lceil \log_b q \rceil$, and short $\mathbf{r}, \mathbf{e} \in R^k$ (the
trapdoor), so $\ell = k + 2$. Under Ring-LWE, $\mathbf{a}$ is
pseudorandom apart from its constant first entry.
```

**Why:** The first entry is the constant polynomial 1 (checked on keys generated by the engine: coefficient 0 equals 1, all others 0), and the gadget part is pseudorandom, not uniform. This matters for the security argument: b = ⟨a, s⟩ + e₀ = s₀ + ⟨a′, s′⟩ + e₀, so s₀ acts as error and the public key is Module-LWE of rank ℓ − 1 = 7 (item 22).

**Evidence:** DECISIONS.md A5, A22; `evaluation/security_estimate.py`.

## 4. §4.2, Encrypt and Eq 1 [Error]

**Paper:** "A plaintext vector m ∈ C^{N/2} is scaled by a factor Δ and encoded into a single plaintext polynomial pt. … c = (c₀, c₁) = (ua + e₁, ub + e₂ + Δ · pt) (1)"

**Replace with:**

```latex
\textsf{Encrypt}$(pk, \mathbf{m})$: a plaintext vector
$\mathbf{m} \in \mathbb{R}^{N/2}$ (one real value per slot) is encoded as
$\mathit{pt} = \lfloor \Delta \cdot \sigma^{-1}(\mathbf{m}) \rceil \in R$, where
$\sigma^{-1}$ is the inverse canonical embedding at the $N/2$ roots
$\zeta^{5^j}$. \dots
\begin{equation}
  \mathbf{c} = (\mathbf{c}_0, c_1) = (u\mathbf{a} + \mathbf{e}_1,\; u b + e_2 + \mathit{pt})
\end{equation}
```

**Why:** As written, Δ multiplies the plaintext twice (once when encoding, once in Eq 1). Also, the layout values are real: only the real parts of the slots carry information, and the decoded imaginary parts are pure noise.

**Evidence:** `engine/src/engine.cpp` (`Encode`, `Encrypt`); DECISIONS.md A8.

## 5. §4.2, Eq 3 [Clarify]

**Paper:** "m′_i = m + e_sys − ⟨e₁, g_i⟩ / Δ (3)"

**Replace with:**

```latex
\begin{equation}
  \mathbf{m}'_i = \mathbf{m} + \frac{e_{\mathrm{sys}} - \langle \mathbf{e}_1, \mathbf{g}_i \rangle}{\Delta}
  \quad\text{(in the slot domain)}
\end{equation}
```

**Why:** Both error terms are scaled down by Δ; the extracted text is ambiguous. Keep the minus sign: it is the source of items 9 and 17.

## 6. §4–§5, new subsection: key leakage from published decryptions (IND-CPA^D) [Gap]

The paper does not consider that a leaked document is itself an *approximate decryption* of a public ciphertext. Add a subsection (after §5.2, or in §4), for example:

```latex
\subsection{Publishing Decryptions Safely}\label{sec:publishing}
A leaked document is an approximate decryption of the public $c_{\mathrm{sig}}$.
Re-encoding its coordinates yields $c_1 - \langle \mathbf{c}_0, \mathbf{s}_i \rangle$
up to the precision at which they were written: linear equations in
$\mathbf{s}_i$ modulo $q$, in which $\mathbf{e}_1$ cancels, so the
watermark itself hides nothing (cf.\ Li--Micciancio, IND-CPA$^D$).
Two safeguards make this harmless.

\emph{Passive leakage.} The client writes every coordinate rounded to a step
of at least $10^{-6}$\,pt (the original's own precision, never finer). The
rounding is then the only noise in these equations: at least about $2^{18}$
per coefficient, which turns key recovery into an LWE instance
of dimension $\ell N = 2^{18}$ with $q = 2^{58}$, far beyond known attacks
(Section~7.1). Below a step of about $4\cdot 10^{-12}$\,pt (or with the raw
decrypted values) the error drops below one unit, and about 58 leaked
documents the size of this paper suffice to solve for $\mathbf{s}_i$ by
linear algebra.
Clients must never publish unrounded decryptions, and our implementation never
writes a step below $10^{-9}$\,pt, a floor with a wide margin above that
breaking point (at that floor the lattice estimate still gives over 100 bits down to dimension 1{,}024).

\emph{Chosen ciphertexts.} If an attacker can make user $i$ decrypt a crafted
$c_{\mathrm{sig}}$ (e.g.\ $\mathbf{c}_0 = t\,\mathbf{e}_k$) and obtains the
resulting document, the same equations reveal $\mathbf{s}_i$ exactly, after
which the attacker reads all of user $i$'s documents and can frame user $i$.
Every payload is therefore signed by the broadcaster (Ed25519 over the whole
payload), and clients verify the signature before any lattice decryption
(Section~5.1).
```

**Why:** Without these, the scheme leaks user keys: a recipient can forge payloads (item 7), and unrounded coordinates are near-exact linear equations in s_i.

**Evidence:** DECISIONS.md C7, D8, D9; tests `test_recipient_cannot_forge_a_payload`, `test_matched_decimals_sweep`, `test_legacy_manifests_keep_the_fixed_c7_step_in_points`; EVALUATION.md "Security estimate" (rows "key from published copies").

## 7. §5.1, the broadcast payload [Gap]

**Paper:** "Bulk Syntax Encapsulation: The heavy syntax is encrypted using a standard symmetric cipher (e.g., AES-GCM) under K, producing C_syn = SymEnc(K, P_syn). 2. Key Encapsulation: The symmetric key K is encoded as an integer vector and encrypted …"

**Add** after the three components:

```latex
\item \textbf{Authentication:} the broadcaster signs the whole payload
$(c_{\mathrm{key}}, c_{\mathrm{sig}}, C_{\mathrm{syn}})$ with a signature key
whose verification key is distributed with every user key, and clients verify
it before decrypting. The AES-GCM tag does not suffice: every recipient knows
$K$ and could re-tag a payload around a crafted $c_{\mathrm{sig}}$
(Section~\ref{sec:publishing}).
```

and make "encoded as an integer vector" concrete: "K is encoded as 32 slots holding its bytes (values 0–255); the client rounds each slot (Eq 4) and rejects any value outside 0–255 as a wrong key or a corrupted payload."

**Evidence:** DECISIONS.md D3, D8, D9; `middleware/ldw/payload.py`, `credential.py`.

## 8. §5.2, Eq 5 [Error]

**Paper:** "Unlike the key, these floating-point coordinates are retained at full precision."

**Replace with:** "Unlike the key, these coordinates are not rounded to integers: the client keeps the decryption noise, which is the watermark, and writes each coordinate with the precision the original document itself uses for that kind of operator (the broadcaster records it at split time), but never with a step coarser than $10^{-3}$\,pt nor finer than about $10^{-6}$\,pt, and with error feedback along chains of relative text moves, so that every position carries a single rounding error (Section~\ref{sec:publishing}). The rounding adds at most $3 \cdot 10^{-4}$\,pt RMS, negligible next to $\sigma_w = 0.05$\,pt, and the copy's numbers look like the original's."

**Why:** Full precision is exactly what makes published copies leak the key (item 6); the lower limit keeps the rounding noise far above that threshold. Matching the original's precision keeps copies from standing out with more decimals than their producer writes (DECISIONS.md C7; EVALUATION.md X10).

## 9. §6.1, Eq 7 [Error]

**Paper:** "w^(d)_exp,j = ⟨e^(d)_1, g_j⟩ / Δ (7)"

**Replace with:**

```latex
\begin{equation}
  \mathbf{w}^{(d)}_{\mathrm{exp},j} = -\,\mathrm{Re}\,\sigma\!\left(\frac{\langle \mathbf{e}^{(d)}_1, \mathbf{g}_j \rangle}{\Delta}\right)
\end{equation}
```

**Why:** Eq 3 adds −⟨e₁, g_i⟩/Δ; with Eq 7 as printed, the traitor's score comes out negative (≈ −1 in normalized form). The expected watermark lives in the slot domain (σ = canonical embedding, real part), like the leaked residual it is correlated with.

**Evidence:** `ExpectedWatermark` in `engine/src/engine.cpp`; DECISIONS.md A7.

## 10. §6.1, after Eq 8 [Error]

**Paper:** "Even for the smallest admissible instance, namely a single-block document (D = 1) with ring dimension N = 2^15, we still obtain M = 16,384, so the fluctuation scale of the normalized score is already on the order of M^{−1/2} = 1/128."

**Replace with:** "Here $M$ is the number of watermarked coordinates, not the number of slots: a document with fewer than $N/2$ coordinates uses one block whose remaining slots are padding, which carries no signal. For example, the 29-page PDF of this paper has $M = 4{,}532$. The innocent fluctuation scale is $\sqrt{(1 + 1/\ell)/M}$ (Section~6.3), about $0.016$ here, and a single leaker is caught as soon as $M \gtrsim 2(1 + 1/\ell)\ln(n/\epsilon)$ (the per-trace threshold of Section~6.3 reaches $1$ there), i.e.\ $M \approx 52$ for $n = 10^4$, $\epsilon = 10^{-6}$."

**Evidence:** EVALUATION.md X1: the leaker is caught from M = 64 with 51 users, and for them the threshold reaches 1 at M ≈ 37.

## 11. §6.1, §6.3, A.1, A.3: the innocent spread and independence [Error]

**Paper:** A.3: "For an innocent user j ∉ C, … E[X^(j)_m] = 0 and Var(X^(j)_m) = σ_w⁴/c." "Under the same Gaussian spread-spectrum model used in the main text, the coordinate contributions are independent across m …"

**Replace with** (A.3; similarly A.1):

```latex
Conditioned on the encryption error $\mathbf{e}_1$, the watermark coordinates
are independent across slots, but not identically distributed: the variance of
slot $m$ is proportional to $v_m = \sum_{c=1}^{\ell} |\sigma(e_{1,c})_m|^2$, a
scaled $\chi^2$ variable with $2\ell$ degrees of freedom
($\mathbb{E}[v_m^2] = (1 + 1/\ell)\,\mathbb{E}[v_m]^2$). Because the leaked
residual is weighted by the same $v_m$, an innocent user's normalized score
has variance $(1 + 1/\ell)\,c/M$ rather than $c/M$.
Unconditionally, the coordinates are not independent (they share
$\mathbf{e}_1$ and $\mathbf{g}_j$), so the concentration argument is made
conditionally on $\mathbf{e}_1$ (Section~6.3).
```

**Why:** Measured at N = 2048 over 3,200 scores, the innocent spread is √(1.12/M). At production parameters it is √(1.125/M) from M = 256 to 65,536.

**Evidence:** TODO.md, "Rigorous accusation threshold"; EVALUATION.md X1 (measured vs predicted innocent σ).

## 12. §6.3, Eqs 23–27: the constant C_B and the threshold [Gap] *(revised 2026-10-22: the per-trace bound is implemented)*

**Paper:** Eq 25, "τ̄ = C_B σ_w² √(ln(2n/ε)/(Mc))", with "universal constants κ, C_B > 0" from Bernstein's inequality.

**Replace** Eq 25 with the per-trace bound the implementation uses, and state its assumption:

```latex
The tracer knows the encryption error $\mathbf{e}_1$ and the leaked residual
$\mathbf{w}_{\mathrm{leak}}$. Given both, an innocent user's normalized score
is linear in that user's offset,
\begin{equation}
  S_j = \frac{\langle L^{\top}\mathbf{w}_{\mathrm{leak}}, \mathbf{g}_j\rangle}
             {\|\mathbf{w}_{\mathrm{leak}}\|^2},
  \qquad L : \mathbf{g} \mapsto -\mathrm{Re}\,\sigma(\langle \mathbf{e}_1,
  \mathbf{g}\rangle)/\Delta ,
\end{equation}
and $\mathbf{w}_{\mathrm{leak}}$ does not depend on $\mathbf{g}_j$, whatever
the leakers did. The offsets are sampled by the trapdoor sampler with a zero
syndrome, i.e.\ from the discrete Gaussian $D_{\Lambda^{\perp}(\mathbf{a}), s}$
centred at $0$, which is $0$-subgaussian with parameter $s$ (Micciancio and
Peikert, Lemma~2.8). Hence
\begin{equation}
  \Pr[S_j \ge t] \le \exp\!\left(-\frac{t^2}{2D^2}\right), \qquad
  D = \frac{s\,\|L^{\top}\mathbf{w}_{\mathrm{leak}}\|}
           {\|\mathbf{w}_{\mathrm{leak}}\|^2},
\end{equation}
where $s$ is the sampler's per-coefficient standard deviation and
$\|L^{\top}\mathbf{w}\|^2 = \tfrac{N}{2\Delta^2} \sum_c \sum_k
\bigl|\sum_b \sigma(\mathbf{e}_{1,c}^{(b)})_k\, w^{(b)}_k\bigr|^2$ (summed over
the ciphertext blocks $b$, which share the offset) is computed exactly from
the record. We
accuse user $j$ when
\begin{equation}
  S_j > \tau = D\,\sqrt{2\ln(n/\epsilon)},
\end{equation}
so that, by a union bound over the $n$ users, any innocent user is accused
with probability at most $\epsilon$. The bound holds for any coalition size,
any post-processing of the copies and any number of coordinates, and needs no
declared $c_{\max}$. It assumes that the sampler meets its specification: that
its output is statistically close to $D_{\Lambda^{\perp}(\mathbf{a}), s}$ with
the configured $s$. We verify this empirically for our implementation (the
measured per-coefficient spread is within $0.1$--$1.4\%$ of $s$, and the
normalized innocent scores $S_j/D$ have unit variance), but it is not proven
for the implementation.
```

Then, in place of Eqs 26–27, keep the a-priori estimate for design:
- For a clean average of c copies, D ≈ √((1 + 1/ℓ) f c/M), so τ ≈ √(2 ln(n/ε))·√((1 + 1/ℓ) f c/M); in the notation of Eq 25, C_B = √(2(1 + 1/ℓ) f) ≈ 1.5 on one block (a prediction of the per-trace threshold, not the accusation rule).
- **The cross-block factor f** (added 2026-10-28): a document of M > N/2 coordinates spans several ciphertexts, all decrypted with the same offset, so the watermark at slot k is correlated across the B_k ciphertexts covering it, and f = 1 + Σ_k B_k(B_k − 1)/(2(ℓ + 1)M) (1 + (B − 1)/(2(ℓ + 1)) for B full ciphertexts; 1 for one). Suggested text: "When the coordinates span $B$ ciphertexts, all decrypted with the same offset, each pair of ciphertexts adds a fraction $1/(2(\ell+1))$ to the innocent variance, so that $M$ is replaced by $M/f$ with $f = 1 + (B-1)/(2(\ell+1))$."
- Members score ≈ 1, so half of a coalition is caught up to c\* = M/(2(1 + 1/ℓ) f ln(n/ε)), at least one member below c\* for an exact average (the members' scores sum to c), and every member up to c\*/4 (Eq 27's margin of 2τ̄).
- **The collusion bound does not grow without limit:** M/f tends to 2(ℓ + 1)·N/2, so c\* levels off at 2(ℓ + 1)(N/2)/(2(1 + 1/ℓ) ln(n/ε)) for long documents (≈ 8,800 for n = 3 and ≈ 6,300 for n = 1,000 at ε = 10⁻⁶, N = 2¹⁵). State it next to Eq 27: the bound is set by the dimension of the users' offsets, and longer documents stop helping beyond about 2(ℓ + 1) ciphertexts.

Update the example of §6.3 ("on the order of 10³ malicious users"): with M = 10⁵, n = 10⁴, ε = 10⁻⁶, **c\* ≈ 1,930** for coordinates in one ciphertext (as the paper's model implicitly assumes), and Eq 27 gives **c ≈ 480**. At N = 2¹⁵, 10⁵ coordinates span 6.1 ciphertexts (f = 1.28), which gives **c\* ≈ 1,500** and **c ≈ 380**.

**State the assumption wherever the bound is claimed** (the abstract, §6.3, the conclusion): "a bound, given that the trapdoor sampler meets its specification (checked empirically)", never "exact" alone. A sampler whose spread exceeds s by a factor 1 + δ raises the real ε by about a factor (n/ε)^(2δ). **State the measured deviation too** (found 2026-10-28, after this replacement text was drafted; the text above still says only "we verify this empirically"): with OpenFHE 1.5.1 the offsets are exact pooled over slots, but in the two components the trapdoor enters, a slot's variance follows the trapdoor's (up to 1.27× in the worst direction of one slot, at most 1.0008× over 4,096 values), so the bound holds to within a fraction of a percent for leaks large enough to accuse, and strictly only with a corrected sampler (DECISIONS.md A15, "Slot by slot"; TODO.md, "OpenFHE sampler").

**Why:** C_B was never specified, so Eq 25 could not be evaluated. The first concrete threshold (√(2 ln(2n/ε))·√(c_max/M), C_B = √2) was a calibration. It was about 6% optimistic in z, it failed for small documents and for residuals concentrated on a few values, and it did not narrow with the attacker's noise. It also needed c_max fixed in advance; a smaller c_max than the real coalition accused 2–33% of innocent users. The per-trace bound has none of these problems. Keep the margin of Eq 26: a member's score spreads around 1 with standard deviation √((1 + 1/ℓ)(c − 1)/M), about the innocent spread (DECISIONS.md A14, "Guilty users").

**Evidence:**
- DECISIONS.md A15 (the derivation, the assumption and the measurements).
- EVALUATION.md X7 (innocent scores normalized by D against the bound) and X3 (coalitions without a declared c_max).
- Engine tests: the offsets' spread and S_j/D with unit variance (`test_tracing`, `test_statistics`).

## 13. §6.3, the role of ℓ [Error]

**Paper:** "We explicitly note that the trapdoor width ℓ does not factor into this spatial collusion bound."

**Replace with:** "The trapdoor width $\ell$ enters the collusion bound only through the factor $1 + 1/\ell$ (Section~6.3), which tends to $1$ as $\ell$ grows: the decryption inner product collapses the $\ell$-dimensional vectors into one polynomial, but the per-slot energy of $\mathbf{e}_1$ still fluctuates with $2\ell$ degrees of freedom."

## 14. §6.2, Eq 9 and A.2: the quantization threshold [Error] *(revised 2026-10-22 for the per-trace threshold)*

**Paper:** "Equating the standard deviation of the quantization perturbation with the guilty signal level σ_w² yields the heuristic threshold δ ≳ σ_w √(12M). (9)"

**Replace with:**

```latex
With quantization noise of variance $v = \delta^2/12$ independent of the
watermark, the leaker's normalized score is $\sigma_w^2/(\sigma_w^2 + v)$. The
noise also narrows the innocent spread, to
$\sigma_w\sqrt{(\sigma_w^2(1 + 1/\ell) + v)/M}\,/\,(\sigma_w^2 + v)$, and the
per-trace threshold of Section~6.3 follows it: it is $z$ times that spread,
$z = \sqrt{2\ln(n/\epsilon)}$. Tracing a single leaker therefore survives as
long as
\begin{equation}
  \delta < \delta^{*} = \sigma_w \sqrt{12\left(\frac{M}{z^2} - \left(1 + \frac{1}{\ell}\right)\right)}
  \approx \frac{\sigma_w\sqrt{12M}}{z} .
\end{equation}
```

On coordinates spanning several ciphertexts, $1 + 1/\ell$ becomes $(1 + 1/\ell) f$ (item 12's cross-block factor); next to $M/z^2$ it changes $\delta^*$ by less than $0.01\%$, so the formula above can be quoted without it.

**Why:**
- Eq 9 sets z = 1 (one standard deviation), which is not a detection criterion. Its √M form is right, its constant is z ≈ 6 too large.
- The formula matches the measurements (EVALUATION.md X2): δ\* = 1.26 pt for the corpus's LaTeX article (M = 1,908; caught at 1 pt, missed at 2 pt; Eq 9: 7.6 pt), and 3.7–3.9 pt for a full block (caught at 2 pt, at the threshold at 4 pt; Eq 9: 22–23 pt). For this paper's PDF (M = 4,532, n = 3), δ\* ≈ 2.1 pt (Eq 9: 11.7 pt).
- A threshold fixed before the leak (the first implementation) cannot exploit the narrower spread: it gives δ\* = σ_w√(12(√M/z − 1)), which grows only as M^(1/4) (0.42–0.78 pt in the same experiments). State that the result depends on the per-trace threshold.
- Likewise in A.2, replace the Chebyshev statement Eq 20 by the expression above.

**Evidence:** EVALUATION.md X2. It covers three attacks: rounding to an unrelated grid, rounding to multiples of δ, and Gaussian noise. Predicted and measured scores and crossover points agree within a few percent.

## 15. §6.2, new paragraph: rounding back to round originals [Gap]

Eq 9 (corrected or not) assumes the attacker's grid is unrelated to the original coordinates (A.2 says so: "the classical dithered-quantization approximation"). Many PDF generators write integer coordinates. Add:

```latex
\paragraph{Grids aligned with the original layout.} The analysis above
assumes that the quantization grid is unrelated to the original coordinates.
When the originals lie on a grid (many generators write integer coordinates),
rounding a copy back to that grid restores the original exactly, since
$|w| < 0.5$\,pt: the watermark is removed, not degraded, at a step of 1\,pt.
The broadcaster prevents this by adding a secret offset
$d \sim \mathcal{U}(-A/2, A/2)$ to every coordinate before encryption (the
same for all users) and keeping $\mathbf{m} + \mathbf{d}$ as the reference for
tracing. With $A$ at least the attacker's grid step, the rounding error is
independent of the watermark (subtractive dither) and the attack reduces to
the unrelated-grid case with $\delta$ equal to the grid step. The price is a
common displacement of every coordinate: $A/\sqrt{12} \approx 0.29$\,pt RMS
for $A = 1$\,pt. It affects line and block positions, not glyph spacing
within a line. With the per-trace threshold of Section~6.3, a 1\,pt step is
below $\delta^{*}$ (Eq~9) for documents of a few thousand coordinates, and
the leaker is accused.
```

**Why / evidence:**
- EVALUATION.md X5: an integer-coordinate PDF at production parameters, M = 4,960.
  - Without the dither, both rounding attacks remove the watermark.
  - From A = 0.75 pt (operand rounding) and A = 1 pt (position rounding), the leaker is accused with margins of 1.8–2.8× over the per-trace threshold (2026-10-22).
  - With the first, fixed threshold the leaker reached only 0.35–0.55× it; the dither alone was not enough.
- The dither is off by default in the implementation because its shift is visible (DECISIONS.md C9). The paper should therefore also state the limitation.
  - Rounding is one instance of an attacker *predicting* the original layout (grids, alignment, constant leading) and snapping the copy onto the prediction.
  - An invisible offset, such as a rigid shift per text block, is undone the same way. EVALUATION.md X6: 1.9× the threshold after naive rounding, no trace after snapping blocks back to the grid.
  - The watermark survives only on coordinates the attacker cannot predict to within its size.
  - Suggested addition after the paragraph above: "Consequently, the scheme's robustness to quantization holds for layouts whose coordinates are not predictable to within $\sigma_w$; for strictly gridded layouts it requires a visible dither."

## 16. §6.1, new paragraph: tracing in two domains [Gap]

```latex
\paragraph{Operand domain.} PDF text positioning is relative: each
\texttt{Td} moves from the previous line. The scheme encrypts absolute
positions (so decryption noise does not accumulate down a text block), but an
attacker edits the operands. Rounding them adds independent noise per
operand, which accumulates as a random walk in absolute positions. The tracer
therefore also correlates the differences along each text-line chain,
$(D\mathbf{w})_i = w_i - w_{\mathrm{prev}(i)}$, splitting $\epsilon$ between
the two domains. The operand-domain score
$\langle D\mathbf{w}_{\mathrm{leak}}, D\mathbf{w}_j\rangle/\|D\mathbf{w}_{\mathrm{leak}}\|^2
= \langle D^\top D\mathbf{w}_{\mathrm{leak}}, \mathbf{w}_j\rangle/\|D\mathbf{w}_{\mathrm{leak}}\|^2$
is again linear in $\mathbf{g}_j$, so the per-trace bound of Section~6.3 applies
with $\mathbf{w}_{\mathrm{leak}}$ replaced by $D^\top D\mathbf{w}_{\mathrm{leak}}$
in $L^{\top}\mathbf{w}$ and the normalization $\|D\mathbf{w}_{\mathrm{leak}}\|^2$.
```

*(Revised 2026-10-22: the first version used the a-priori threshold with M replaced by M_op = tr(DᵀD)²/tr((DᵀD)²) ≈ 2M/3; the per-trace bound accounts for the chains exactly.)*

**Evidence:**
- EVALUATION.md X4, the corpus's LaTeX article with every operand rounded to one decimal: absolute-domain score 0.166 against a per-trace threshold of 0.057, operand-domain score 0.848 against 0.159.
- At whole units, the operand score is 0.034 against 0.046, close but not accused, at 0.65 pt RMS of visible damage.
- DECISIONS.md C8, E3.

## 17. §7.1, Eq 11 and the variance statement [Error]

**Paper:** "w_i = ⟨e₁, g_i⟩ / Δ (11) … Before scaling by Δ, the numerator represents the raw cryptographic expansion, whose variance scales proportionally to N · ℓ · σ_err² · σ_g²."

**Replace with:** "$\mathbf{w}_i = -\mathrm{Re}\,\sigma(\langle \mathbf{e}_1, \mathbf{g}_i\rangle)/\Delta$. Each coefficient of $\langle \mathbf{e}_1, \mathbf{g}_i\rangle$ has variance $\ell N \sigma_{\mathrm{err}}^2 \sigma_g^2$, and each slot (a coordinate) has variance $N/2$ times that, $\tfrac{\ell N^2}{2}\sigma_{\mathrm{err}}^2\sigma_g^2$."

**Why:** The sign as in item 9; the coordinates are slots, whose variance is N/2 times the coefficients' (item 19).

## 18. §7.2, the "54 points" example [Error]

**Paper:** "For a standard document yielding M ≈ 10⁵ coordinates, an adversary attempting blind quantization must apply a step size on the order of δ ≳ σ_w √(12M) ≈ 54 points … Thus, the watermark survives any utility-preserving quantization floor by a wide margin."

**Replace with:** "For a document with $M \approx 10^5$ coordinates, $n = 10^4$ users and $\epsilon = 10^{-6}$, Eq~9 gives $\delta^{*} \approx 8$\,pt: an attacker must quantize to an unrelated grid of about 8\,pt, moving lines and words by up to 4\,pt, to escape the per-trace threshold of Section~6.3. Grids aligned with round original coordinates require the dither of Section~6.2."

**Why:** Eq 9's 54 pt is z ≈ 6.8 times too large (item 14). With the per-trace threshold, δ\* ≈ 8 pt, which is far from utility-preserving, so a weaker form of the claim survives: "survives any quantization that keeps the layout's appearance". With a threshold fixed before the leak it would be only 1.2 pt, so the claim depends on the per-trace threshold.

## 19. §7.2, Eq 13 [Error]

**Paper:** "Δ = √Var(⟨e₁, g_i⟩) / σ_w ≈ √(N · ℓ) · σ_err · σ_g / 0.05 (13)"

**Replace with:**

```latex
\begin{equation}
  \Delta = \frac{\sqrt{\mathrm{Var}\big(\mathrm{Re}\,\sigma(\langle \mathbf{e}_1, \mathbf{g}_i\rangle)_m\big)}}{\sigma_w}
         = \frac{N\sqrt{\ell/2}\;\sigma_{\mathrm{err}}\,\sigma_g}{\sigma_w}
\end{equation}
```

With N = 2^15, ℓ = 8, σ_err = 3.19, σ_g = 2.72·10⁷ (the standard deviation of the MP12 offsets, OpenFHE's spectral bound) and σ_w = 0.05 pt: **Δ ≈ 1.14·10¹⁴ ≈ 2^46.7**.

**Why:** Eq 13 uses the coefficient-domain variance, but coordinates are slots, which carry √(N/2) = 128 times the coefficients' standard deviation; and ℓ must be the true width 8, not the digit count 6. Eq 13 as printed gives Δ ≈ 7.7·10¹¹, i.e. shifts of about 148 σ_w ≈ 7.4 pt. The corrected closed form agrees with the empirically calibrated Δ = 1.136·10¹⁴ (measured slot σ at Δ = 1: 5.67·10¹²) within 0.3%.

**Evidence:** DECISIONS.md A10; `CryptoEngine::CalibrateScale`; σ_g measured (CLAUDE.md, "Measured at N = 2^15").

## 20. §7.2, Eq 14 and the modulus budget [Error]

**Paper:** "… our scheme safely operates with an efficient modulus of q ≈ 2^50." and (§7.3) "Because our baseline requirement for q was established at 2^50, the optimized modulus q ≈ 2^58 remains strictly below the 2^64 hardware threshold."

**Replace with:** "With the corrected $\Delta$ (Eq~13) and coordinates up to about $10^3$\,pt, the no-wrap condition (Eq~14) requires $\log_2 q \gtrsim 1 + \log_2(\Delta\,\|P_{\mathrm{sig}}\|_\infty)$: about $52$ bits with a binary gadget ($k = 58$, $\ell = 60$, $\sigma_g \approx 1.9\cdot 10^5$, $\Delta \approx 2^{41}$), and $57.7$ bits with $b = 2^{10}$ ($\Delta \approx 2^{46.7}$). We therefore use a 58-bit prime, $q < 2^{64}$. Coordinates beyond $\pm 1024$\,pt are reduced by a coarse offset kept in the encrypted Syntax, so the bound holds for any page size; the largest encryptable value is $q/(2\Delta) - 1 \approx 1267$\,pt."

**Why:** The paper's "2^50 + 8 bits" accounting rests on the coefficient-domain Δ (item 19); in the slot domain the binary-gadget baseline is ≈ 2^52 and the base 2^10 costs ≈ 5.7 more bits (σ_g grows ×147, the width shrinks from 60 to 8). The end result, 58 bits, is the same.

**Evidence:** DECISIONS.md A4, A12, C3; `MaxAbsValue()`.

## 21. §7.3, bandwidth [Error]

**Paper:** "This reduces the mask vector length from ℓ ≈ 50 polynomials to a compact ℓ = 6 polynomials, achieving an 88% reduction in ciphertext expansion. Under these parameters, the resulting secret key variance σ_g requires an approximate 8-bit increase in the modulus size."

**Replace with:** "This reduces the gadget from $k = 58$ to $k = 6$ digits; with the two extra columns of the ring trapdoor, the mask vector shrinks from $60$ to $\ell = 8$ polynomials and a ciphertext block from $61$ to $9$, an 85\% reduction (a block is 2.4\,MB at $N = 2^{15}$ and a 58-bit modulus). The larger $\sigma_g$ costs about $5.7$ bits of modulus (Section~7.2)."

**Evidence:** `Width()`; payload sizes in middleware/CLAUDE.md (5.2 MB for this paper's PDF: c_key and c_sig, one block each).

## 22. §7.1, new paragraph: concrete security [Gap]

The paper argues security qualitatively ("large post-quantum security margins via a massive ring dimension"). Add the estimates:

```latex
\paragraph{Concrete security.} We ran the lattice estimator of Albrecht
et al.\ on every assumption at $N = 2^{15}$, $q \approx 2^{58}$,
$\sigma = 3.19$: the public key (Module-LWE of rank $\ell - 1 = 7$, since
$a_0 = 1$), encryption (Ring-LWE in $u$ with $\ell + 1$ samples), the MP12
trapdoor (Ring-LWE in $r_i$), and key recovery from published documents
(LWE in $\mathbf{s}_i$ of dimension $\ell N$, with the written rounding as
error). All are beyond the estimator's range: no attack with a block size
below the lattice dimension exists. Halving the dimension until estimates
become finite, encryption and the trapdoor keep 128 bits down to $N = 4096$
(93 bits at $N = 2048$), the public key down to $N = 256$, and key recovery
from published documents down to dimension 2048 (the attacker's best case,
with at least four times as many equations as unknowns; 130 bits at the
$10^{-9}$ pt floor). Colluders can also average
their keys into $\mathbf{s} + \bar{\mathbf{g}}$, which reproduces the averaged
watermark of Section~6.3 and is covered by it.
```

**Evidence:** EVALUATION.md "Security estimate"; DECISIONS.md A22; `evaluation/security_estimate.py`.

## 23. §8 introduction [Error]

**Paper:** "… the requirement for custom ciphertext dimensions (ℓ + 1 polynomials) …"

**Replace with:** "… custom ciphertext dimensions ($\ell + 1 = k + 3 = 9$ polynomials per block) …"

## 24. §8.1 [Error]

**Paper:** "1. Setup & KeyGen: Generates the public uniform vector a ∈ R_q^ℓ and the MP12 trapdoor matrix T. … the ring is instantiated using the DCRTPoly class configured with a single RNS limb (a 50-bit modulus)."

**Replace with:** "… Generates the public vector $\mathbf{a} \in R_q^{\ell}$ (with $a_0 = 1$, Section~4.1) and the MP12 trapdoor … configured with a single RNS limb (a 58-bit prime modulus)." Also mention that the engine is exposed to Python through pybind11 with opaque key, ciphertext and record objects serialized to tagged, versioned binary blobs, and that every blob is validated (type, ring, modulus, coefficient range) when loaded.

**Evidence:** DECISIONS.md A4, A17, B2, B4.

## 25. §8.2–§8.4: the middleware as implemented [Update]

- **§8.2, "employs the PyMuPDF library to traverse the Abstract Syntax Tree":** the content streams are parsed and rewritten with pikepdf (PyMuPDF has no content-stream operator parser); PyMuPDF is used only to check results. (DECISIONS.md C4.)
- **§8.2, what the Signal is:** the translation components of `cm` and `Tm`, the operands of `Td`, and the x operand of `TD` (its y also sets the leading, so it stays exact), in page content streams and the Form XObjects they draw. (C1, C5.)
- **§8.2, add the three normalizations** that make σ_w hold on the page: values are converted to page points with the scale of the current transformation (a `Td` in a 12-pt text space would otherwise move by 0.6 pt) (C2); values beyond ±1024 pt get a coarse offset stored in the encrypted Syntax (C3); and each `Td` is encrypted as the line's absolute position within its text block, the client writing back differences, so the noise does not accumulate down the block (C8).
- **§8.3, add:** the broadcaster signs the payload (item 7); the payload carries the engine parameters and a document identifier; optionally the dither of Section 6.2.
- **§8.4, steps 1 and 3:** the client verifies the signature first, using the verification key bundled with its user key; it writes coordinates with the original's own precision per operator class, between steps of 10⁻⁶ and 10⁻³ pt, with error feedback along text-line chains (item 8).
- **§8.4, tracing:** the tracer recognizes the document by a fingerprint of the leaked file's layout structure, with no marker in the PDF (tracing against each stored document that shares it), scores both domains (item 16) and accuses with the per-trace threshold of item 12 (no coalition size is declared; a leak too small or too noisy to accuse anyone is reported as such).

**Evidence:** DECISIONS.md C1–C9, D1–D9 (D5: the fingerprint), E3; `middleware/ldw/`.

## 26. §2.4, CKKS background [Clarify]

**Paper:** "The public key is a tuple (a, b), where a is a uniformly sampled polynomial of the ring and b = −a · s + e (mod q) …"

This background follows the original CKKS convention, while §4 uses b = ⟨a, s⟩ + e₀ and decrypts as c₁ − ⟨c₀, s_i⟩. Both are fine, but a sentence such as "Section 4 uses the opposite sign convention, $b = \langle \mathbf{a}, \mathbf{s}\rangle + e_0$" prevents readers (and implementers) from mixing them: mixing them flips the sign of the watermark.

**Evidence:** DECISIONS.md A7.

## 27. §6, new paragraph: the threat model of tracing [Gap]

The project's full threat model (actors, guarantees, trust in the broadcaster's store, out of scope) is `docs/THREAT_MODEL.md`; this item covers the part the paper must state.

The paper's attacks (quantization, averaging) all start from the leaker's copy. It does not say what happens when the leaker does not: a re-typeset document (retyped, OCR-ed, rebuilt in another tool, or with coordinates chosen independently of the copy received) carries no information about the leaker's key, because the Syntax is identical for every user and the layout no longer depends on the decryption. Add, at the start of §6:

```latex
\paragraph{Threat model.} Every user receives the same payload, so the only
user-specific information in a decrypted document is the layout noise
$\mathbf{w}_i$. Tracing therefore assumes that the leaked layout is
\emph{derived} from the leaker's copy: the leaker may perturb it (quantize,
add noise, average several copies), but does not replace it. A document whose
coordinates were set independently of the received copy (re-typeset, retyped
or recognized from an image) is statistically independent of every user's key,
and no tracer can identify its source. The per-trace threshold of
Section~6.3 still bounds false accusations by $\epsilon$ for such a leak (it
holds for any residual, also one that changes only a few coordinates), and
the tracer reports when a leak is too small or too noisy for any user to be
accused. Perturbations that keep the document's appearance but move every coordinate
by more than $\delta^{*}$ (Eq.~9) visibly damage the layout. Predictable
coordinates are the exception and the scheme's main limitation: a leaker who
knows the scheme can, from their own copy alone, snap aligned line starts,
constant line steps, round numbers and zeros back to the regular values they
evidently had, and this both removes the watermark from them and adds
coherent noise that the reader does not see. On documents of a few hundred
coordinates, or whose coordinates are integers, this defeats tracing at a
displacement of one to two watermark standard deviations; long
documents with fine-grained positions resist it.
Resisting re-typesetting would require identifying information in
the content itself (e.g.\ user-specific textual variants), which reintroduces
discrete fingerprinting codes and their collusion bounds.
```

**Why:** States what the guarantee covers (no false accusation for leaks derived from copies, as in the model of Section 6.3, and for independently re-set layouts) and what it cannot cover (leaks not derived from a copy), so readers do not take "nobody accused" for "nobody leaked". Partial re-typesetting degrades gracefully: the kept coordinates still carry the watermark.

**Evidence:** DECISIONS.md A15; EVALUATION.md X2 (independent noise beyond δ\*; the innocent spread narrows as noise grows), X5–X6 (predictable originals), X11 (blind snapping from the leaker's own copy); TODO.md, "Report leaks that are not derived from a watermarked copy".

## 28. §2.5, Trapdoors: the instantiation used [Error]

**Paper:** "The MP12 construction generates a public matrix A by concatenating a uniform random matrix Ā with a second block that hides the gadget G using the trapdoor R: A = [Ā | G − ĀR]. By the Leftover Hash Lemma (LHL) [24], the product ĀR is statistically indistinguishable from a uniform distribution …"

That is MP12's *statistical* instantiation. The scheme uses the *computational* one. §8.1 builds on OpenFHE's `trapdoor-dcrtpoly` utilities, and its `TrapdoorGen` (v1.5.1, `src/core/lib/lattice/trapdoor-dcrtpoly.cpp`) returns a = [1, â | g − (â r + e)] with â uniform and r, e ∈ R^k discrete Gaussian. So Ā = [1, â] has only two columns, and the trapdoor is R = [e; r] (a · [e; r; I] = g). The mask â r_i + e_i is pseudorandom by Ring-LWE, not statistically uniform: the LHL would need a much wider Ā, and therefore a wider a and larger ciphertexts.

**Replace with:**

```latex
The MP12 construction generates a public matrix
$\mathbf{A} = [\,\bar{\mathbf{A}} \mid \mathbf{G} - \bar{\mathbf{A}}\mathbf{R}\,]$
that hides the gadget $\mathbf{G}$ behind a short trapdoor $\mathbf{R}$. MP12
gives two instantiations: a statistical one, with a wide uniform
$\bar{\mathbf{A}}$ and $\bar{\mathbf{A}}\mathbf{R}$ close to uniform by the
Leftover Hash Lemma~\cite{LHL}, and a computational one, which we use. In the
ring setting it takes $\bar{\mathbf{a}} = [\,1 \mid \hat a\,]$ with $\hat a$
uniform and a Gaussian trapdoor $\mathbf{R} = [\,\mathbf{e};\, \mathbf{r}\,]$,
so that
$\mathbf{a} = [\,1 \mid \hat a \mid \mathbf{g}^\top - (\hat a\,\mathbf{r}^\top + \mathbf{e}^\top)\,]$.
Each masked entry $\hat a r_i + e_i$ is a Ring-LWE sample, so $\mathbf{a}$ is
pseudorandom under Ring-LWE, a computational assumption, and the trapdoor
costs only two extra columns.
```

**Why:** The paper's justification (statistical masking) is not what is instantiated, and the trapdoor's secrecy rests on Ring-LWE in (r, e). The 2-column Ā is where the "+2" of ℓ = k + 2 comes from: §4.1 (item 3), §7.3 / Eq 15 (item 21, which counts only G's k columns) and §8 (item 23) describe the same structure from the other side, so this item does not repeat them. The code matches OpenFHE: `Width()` = ⌈log₂q/log₂b⌉ + 2, `Setup` checks it against `TrapdoorGen`, and the stored trapdoor rows r, e are 1 × (ℓ − 2).

**Evidence:** OpenFHE v1.5.1 `RLWETrapdoorUtility<DCRTPoly>::TrapdoorGen`; `engine/src/engine.cpp` (`Width`, `Setup`), `engine/src/serialization.cpp` (master key loader); DECISIONS.md A22 and EVALUATION.md "Security estimate" (the trapdoor instance is Ring-LWE in rᵢ).

## 29. §7.2, Eq 12: what the 0.15 pt envelope bounds [Clarify]

**Paper:** "arbitrary spatial deviations exceeding 0.1 to 0.2 points disrupt sub-pixel font rendering and critical kerning pairs, leading to visual degradation such as overlapping characters [36]. … we bound the physical watermark noise such that 99.7% of the spatial shifts do not exceed a maximum tolerance of 0.15 points."

The justification concerns glyphs that sit next to each other: kerning pairs and overlapping characters. The Signal never moves a glyph against its neighbour within a line. It moves whole lines and blocks (the translations of `Td`, `Tm` and `cm`), and glyph spacing inside a line is untouched. For those values the limit is how visible misaligned line starts and uneven line gaps are, and the paper does not quantify that.

The implementation keeps Eq 12 as the default for every value (σ_w = 0.05 pt). It also allows a separate, configurable budget for line-level values in opt-in, visible modes, 0.2 pt RMS, chosen from rendered copies (DECISIONS.md G9, BUDGET1).

**Add after Eq 12:**

```latex
The envelope of Eq.~(12) protects glyph spacing. The watermarked values,
however, are the translations of whole text lines and blocks, which leave
the spacing within a line unchanged; for them the binding constraint is the
visibility of misaligned line starts and uneven line gaps. We keep
Eq.~(12) as the default for every coordinate; an optional, larger and possibly
visible amplitude for line positions is discussed in Section~6.
```

**Evidence:** DECISIONS.md G9 (the budgets and the render study, `evaluation/render.py`), C9 (the dither's visibility at 0.29 pt RMS); TODO.md, "Resist rounding to round originals without visible cost".

## 30. §7.1, the three reasons for N = 2^15 [Error]

**Paper:** "our spread-spectrum architecture strictly necessitates a massive monolithic ring dimension of N = 2^15 for three critical reasons: 1. Amortization of Ciphertext Expansion … 2. Statistical Smoothness: … A massive N improves the averaging behavior of the polynomial products, suppressing localized coefficient spikes that could exceed typographic constraints and cause visual degradation. 3. Lattice Density and Security: … Retaining a massive N ensures the lattice volume to modulus ratio remains sufficiently dense, preventing standard lattice reduction attacks without artificially inflating the trapdoor width ℓ."

**Replace with:**

```latex
We instantiate the scheme with $N = 2^{15}$. Security does not require it:
at $q \approx 2^{58}$ every assumption keeps 128 bits down to $N = 4096$
(Section~7.1, concrete security). The ring size is a trade-off between the
payload and the number of coordinates a block holds: one block carries
$N/2 = 16{,}384$ coordinates, so the mask vector's cost is amortized over
more of them, and the ceiling on traceable coalitions of long documents,
which grows with $N$, is higher. Its cost is a payload floor of two blocks
(about 4.7~MB) and user keys of about 2~MB each.
```

**Why:**
- (a) Reason 2 is wrong for the coordinates the scheme uses. A coordinate is a slot, and in the slot domain the ring product becomes a product slot by slot: given e₁, slot k's variance over users is proportional to Σ_j |σ_k(e₁,j)|², a sum of ℓ terms whose distribution (χ²_{2ℓ}/2ℓ) does not depend on N. The watermark's tails (kurtosis 3(1 + 1/ℓ)) are therefore the same at every N, and a larger N has more slots, so its largest shift grows slightly. Only in the coefficient domain does the product average over N terms (DECISIONS.md A8).
- (b) Reason 3 overstates: item 22's estimates keep 128 bits down to N = 4,096 at this modulus (239 bits there, 93 at N = 2,048); N = 2^15 is 8× more than security needs.
- (c) Reason 1 is the real one, together with the collusion ceiling (c\* of long documents levels off at about 6,300 colluders for n = 1,000 at N = 2^15, about 1,600 at N = 2^13; Fable review 2, §1.3).

**Evidence:** EVALUATION.md "Security estimate"; DECISIONS.md A8, A22; `docs/dev-logs/fable-reviews-2026-11-15/review-2.md` §1.3.

## 31. §6.3, new paragraph: coalitions of ℓ + 1 recipients remove the watermark [Gap]

**The paper's coalition model** (§6.3) is averaging: colluders combine their copies linearly, and the averaged watermark is still traced up to c\*. A coalition can do much better from its keys alone.

**The attack (found 2026-12-09, verified at N = 2,048 and 2^15):** two recipients know s_i − s_j = g_i − g_j, a short vector with ⟨a, g_i − g_j⟩ ≡ 0 mod q. For the public c₀ = u·a + e₁, ⟨c₀, g_i − g_j⟩ ≡ ⟨e₁, g_i − g_j⟩ mod q, and the right side is far below q/2 (about 10¹⁰ against 10¹⁷), so centering gives it exactly over the integers. With ℓ + 1 = 9 recipients the ℓ differences give ℓ ring equations in the ℓ unknowns e₁,j over ℚ[X]/(Xᴺ + 1); the system is singular mod q (a is in its kernel) but generically regular over ℚ, because ⟨a, g⟩ vanishes only mod q. Solving it (an 8 × 8 complex system per slot) gives e₁ exactly, then u = c₀,₀ − e₁,₀ (a₀ = 1), then c₁ − u·b = Δm + e₂: the clean plaintext to about σ_err/Δ. Measured: every coefficient of e₁ exact (16,384 at N = 2,048; 262,144 at N = 2^15), the clean coordinates within 1.8·10⁻¹⁰ pt (1.4·10⁻¹¹ at 2^15), against 0.17–0.25 pt for a member's copy. No copy is needed, only the payload. Coalitions of 2 to ℓ recipients obtain part of these equations (a smaller lattice problem), which is not analysed.

**Add to §6.3:**

```latex
\paragraph{Algebraic coalitions.} The differences of two user keys are short
vectors in the lattice $\{\mathbf{x} : \langle \mathbf{a}, \mathbf{x}\rangle
\equiv 0 \bmod q\}$. For any ciphertext, $\langle \mathbf{c}_0,
\mathbf{s}_i - \mathbf{s}_j\rangle$ reduced mod $q$ and centered equals
$\langle \mathbf{e}_1, \mathbf{g}_i - \mathbf{g}_j\rangle$ over the integers.
A coalition of $\ell + 1$ recipients obtains $\ell$ independent such
equations, solves them for $\mathbf{e}_1$, and recovers the ephemeral $u$ and
the plaintext without any watermark. The collusion bounds of this section
therefore hold only for coalitions of at most $\ell$ users, or against
coalitions restricted to combining their copies.
```

**Why:** it bounds every collusion claim of §6.3 and the abstract; the scheme's traceability against coalitions holds only below ℓ + 1 users until a countermeasure exists.

**Evidence:** `docs/dev-logs/coalition-recovery-2026-12-09/` (the probe and its output); TODO.md, "Coalitions". Fable review 1 (finding 1) had concluded the opposite, from a simulation that placed the offsets in the real nullspace of a, where the system loses rank; the offsets are in the nullspace only mod q.

## 32. §6.3, Eq 10: the collusion bound assumes plain averaging [Gap]

**The paper's bound** (Eq 10, "on the order of 10³" colluders) models a coalition that averages its copies. A coalition that also adds independent noise of RMS ρσ_w drowns the averaged watermark: a member's score is (1/c)/(1/c + ρ²) against a threshold z√(((1 + 1/ℓ)/c + ρ²)/M)/(1/c + ρ²), so half the members are caught only up to c ≈ √M/(zρ) once ρ²c ≫ 1, not c\* ∝ M. At ρ = 0.5 the leak is less displaced than a single copy.

**Add to §6.3:**

```latex
\paragraph{Noisy coalitions.} The bound above assumes that colluders only
average their copies. Colluders who add independent noise of standard
deviation $\rho\sigma_w$ to the average reduce a member's expected score to
$(1/c)/(1/c + \rho^2)$, and the coalition escapes from about
$c \approx \sqrt{M}/(z\rho)$ members, even for $\rho < 1$, where the leak is
displaced less than a single copy. This is the classical limit of additive
watermarks~\cite{ergun1999note}: $O(\sqrt{M/\ln n})$ colluders suffice
against any of them.
```

**Measured (EVALUATION.md X3b):** half the members caught at c ≈ 19 (ρ = 0.5) and ≈ 10 (ρ = 1) for M = 4,096, ≈ 40 and ≈ 20 for M = 16,384, as predicted, against ≈ 96 and ≈ 366 for plain averaging.

**Evidence:** EVALUATION.md X3b (`docs/evaluation/data/X3b.json.gz`); Ergün, Kilian, Kumar, "A note on the limits of collusion-resistant watermarks", Eurocrypt 1999.

## 33. §7.2, Eq 12: what a reader sees of σ_w [Clarify]

**Paper:** "we bound the physical watermark noise such that 99.7% of the spatial shifts do not exceed a maximum tolerance of 0.15 points" (σ_w = 0.05, Eq 12).

σ_w is the noise added to each *written coordinate* (each `cm`, `Tm` and `Td` translation; text lines as absolute positions, C8). What lands on the page is different in two ways:

- **Absolute positions stack:** a word's position is the sum of its block's `cm`, its `Tm`, its line's position and the placement of any Form it is drawn in, each with its own noise. Measured on the corpus (2026-12-15, word origins of copies with N(0, 0.05²) on every value): 0.045–0.115 pt RMS, up to 0.31 pt.
- **What a reader compares is relative:** a shared outer offset moves a whole block together and leaves its margins straight. The step between consecutive line starts that share a left edge, and the change of a line gap, measure 0.063–0.083 pt RMS: the difference of two independent noises, √2 σ_w ≈ 0.071 (C8 predicted it for gaps). On a re-distilled file whose lines all hang from one offset, the absolute shift is 0.10 pt RMS and the margin step 0.004.
- **Extremes:** a slot's watermark is Gaussian given e₁ with a χ²-mixture variance (item 11), so "99.7% within 3σ" does not hold: 99.5% of single values lie within 0.15 pt, and the largest margin step on a page reaches about 6σ_w (0.29 pt).

**Add after Eq 12:**

```latex
Here $\sigma_w$ is the noise of each written coordinate. A reader does not
see absolute positions but neighbouring elements against each other: two
consecutive line starts, or two line gaps, differ by noise of standard
deviation $\sqrt{2}\,\sigma_w$, and the largest such step on a page is
several times larger because the slot variance is itself random.
Translations shared by a whole block move it as a unit and leave its
alignment intact. Whether these displacements are visible is an empirical
question, measured on rendered pages in Section~8.
```

**Evidence:** `build/audits/signal-traversal/REPORT.md` finding 2 (absolute shifts), the relative measures of 2026-12-15 (corpus, five seeds each), and the visibility study X20 (in progress).
