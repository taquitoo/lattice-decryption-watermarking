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
| 8 | §5.2, Eq 5 | Error | "retained at full precision" must become "rounded to a fixed step" |
| 9 | §6.1, Eq 7 | Error | missing minus sign |
| 10 | §6.1, after Eq 8 | Error | a single block does not give M = 16,384; M is the number of coordinates |
| 11 | §6.1 / §6.3 / A.1 / A.3 | Error | innocent spread is √((1 + 1/ℓ)c/M), not √(c/M); independence across coordinates is not given |
| 12 | §6.3, Eqs 23–27 | Gap | C_B: a concrete threshold gives C_B = √2 (a calibration, not a proof); c_max must be fixed in advance; a per-trace bound is the proposed fix |
| 13 | §6.3 | Error | ℓ does enter the collusion bound (weakly) |
| 14 | §6.2, Eq 9; A.2 | Error | against a fixed threshold δ\* = σ_w√(12(√M/z − 1)), which grows as M^(1/4): 20–45× below σ_w√(12M) |
| 15 | §6.2 (new) | Gap | rounding back to the grid of round originals erases the watermark; dither (effective only with item 12's proposed bound or long documents) |
| 16 | §6.1 (new) | Gap | trace in the operand domain as well (relative `Td` operands) |
| 17 | §7.1, Eq 11 | Error | missing minus sign; slot-domain variance |
| 18 | §7.2, "54 points" | Error | the corrected scale is ≈ 1.2 pt (≈ 8 pt with a per-trace threshold) |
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

---

## 1. Abstract [Error]

**Paper:** "We rigorously prove that this physical trace survives utility-preserving quantization and exhibits collusion resistance scaling linearly with document dimensionality, independent of the trapdoor width. Finally, by optimizing the gadget matrix base (b = 2^10), we compress the mask component by 88% while restricting the modulus to q ≈ 2^58."

**Replace with:**

```latex
We give a concrete accusation threshold for averaging coalitions of a declared
size and show, analytically and experimentally, that the admissible coalition
size grows linearly with the number of watermarked coordinates, while the
trace survives quantization to a step that grows with the fourth root of that
number. Finally, by optimizing the gadget base ($b = 2^{10}$), we shrink a
ciphertext block from 61 to 9 polynomials (an 85\% reduction) while keeping
the modulus at $q \approx 2^{58}$.
```

**Why:**
- (a) The quantization claim does not hold as stated. Against a threshold fixed before the leak, tracing survives quantization only up to about 1 pt for realistic documents (items 14, 18). It also fails for grids aligned with the original coordinates (item 15).
- (b) The collusion bound depends on ℓ through the factor 1 + 1/ℓ (item 13).
- (c) 88% compares ℓ ≈ 50 to ℓ = 6 polynomials. The real block sizes are 61 (binary gadget, k = 58, plus the 2 MP12 columns and c₁) and 9 (item 21).
- (d) "Rigorously prove" relied on Bernstein with an unspecified constant and on independence assumptions that do not hold (items 11, 12). The concrete threshold of item 12 is a calibration, not a proof.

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

\emph{Passive leakage.} The client writes every coordinate rounded to a fixed
step of $10^{-6}$\,pt. The rounding is then the only noise in these equations:
about $2^{18}$ per coefficient, which turns key recovery into an LWE instance
of dimension $\ell N = 2^{18}$ with $q = 2^{58}$, far beyond known attacks
(Section~7.1). Below a step of about $4\cdot 10^{-12}$\,pt (or with the raw
decrypted values) the error drops below one unit, and about 58 leaked
documents the size of this paper suffice to solve for $\mathbf{s}_i$ by
linear algebra.
Clients must never publish unrounded decryptions.

\emph{Chosen ciphertexts.} If an attacker can make user $i$ decrypt a crafted
$c_{\mathrm{sig}}$ (e.g.\ $\mathbf{c}_0 = t\,\mathbf{e}_k$) and obtains the
resulting document, the same equations reveal $\mathbf{s}_i$ exactly, after
which the attacker reads all of user $i$'s documents and can frame user $i$.
Every payload is therefore signed by the broadcaster (Ed25519 over the whole
payload), and clients verify the signature before any lattice decryption
(Section~5.1).
```

**Why:** Without these, the scheme leaks user keys: a recipient can forge payloads (item 7), and unrounded coordinates are near-exact linear equations in s_i.

**Evidence:** DECISIONS.md C7, D8, D9; tests `test_recipient_cannot_forge_a_payload`, `test_written_precision_is_a_fixed_step_in_points`; EVALUATION.md "Security estimate" (rows "key from published copies").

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

**Replace with:** "Unlike the key, these coordinates are not rounded to integers: the client keeps the decryption noise, which is the watermark, and writes each coordinate rounded to a fixed step of $10^{-6}$\,pt (Section~\ref{sec:publishing}); the rounding is negligible next to $\sigma_w = 0.05$\,pt."

**Why:** Full precision is exactly what makes published copies leak the key (item 6).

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

**Replace with:** "Here $M$ is the number of watermarked coordinates, not the number of slots: a document with fewer than $N/2$ coordinates uses one block whose remaining slots are padding, which carries no signal. For example, the 29-page PDF of this paper has $M = 4{,}532$. The innocent fluctuation scale is $\sqrt{(1 + 1/\ell)/M}$ (Section~6.3), about $0.016$ here, and a single leaker is caught as soon as $M \gtrsim 2\ln(2n/\epsilon)$, i.e.\ $M \approx 47$ for $n = 10^4$, $\epsilon = 10^{-6}$."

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

## 12. §6.3, Eqs 23–27: the constant C_B and the threshold [Gap]

**Paper:** Eq 25, "τ̄ = C_B σ_w² √(ln(2n/ε)/(Mc))", with "universal constants κ, C_B > 0" from Bernstein's inequality.

**Replace** Eq 25's unspecified constant with the threshold used in practice, and state its status:

```latex
In practice we accuse user $j$ when its normalized score
$S_j = \langle \mathbf{w}_{\mathrm{leak}}, \mathbf{w}_{\mathrm{exp},j}\rangle /
\|\mathbf{w}_{\mathrm{leak}}\|^2$ exceeds
\begin{equation}
  \tau = \sqrt{2\ln(2n/\epsilon)}\;\sqrt{c_{\max}/M},
\end{equation}
the Gaussian tail of an innocent score of variance $c_{\max}/M$ with a union
bound over $n$ users; in the notation of Eq~25 this is $C_B = \sqrt{2}$. The
coalition size $c_{\max}$ must be fixed before tracing: against a larger
coalition the threshold is too low and innocent users are accused. The
threshold is a calibration rather than a proof: the innocent variance is
$(1 + 1/\ell)\,c/M$ (Section~6.1), and the Gaussian tail is observed, not
derived.
```

Then, in place of Eqs 26–27:
- Members score ≈ 1, so half of a coalition is caught up to $c^{*} = M/(2\ln(2n/\epsilon))$.
- Eq 27, which asks for a margin of $2\bar\tau$, guarantees every member up to $c_{\max} = M/(4C_B^2\ln(2n/\epsilon)) = c^{*}/4$.

Update the example of §6.3 ("on the order of 10³ malicious users"): with M = 10⁵, n = 10⁴, ε = 10⁻⁶, **c\* ≈ 2,100**. Eq 27 gives **c_max ≈ 530** with C_B = √2, and ≈ 470 with the measured spread (C_B = √(2(1 + 1/ℓ)) ≈ 1.5).

**Proposed fix, not implemented (TODO.md, "Rigorous accusation threshold"): a per-trace bound.**
- Given the record $\mathbf{e}_1$ and the leaked residual, an innocent score is linear in that user's offset: $S_j = \langle L^{\top}\mathbf{w}_{\mathrm{leak}}, \mathbf{g}_j\rangle / \|\mathbf{w}_{\mathrm{leak}}\|^2$, with $L : \mathbf{g} \mapsto -\mathrm{Re}\,\sigma(\langle \mathbf{e}_1, \mathbf{g}\rangle)/\Delta$.
- The MP12 sampler's zero-syndrome offsets are $0$-subgaussian with parameter $s$ (Micciancio–Peikert, Lemma 2.8). Hence $\Pr[S_j \ge t] \le \exp(-t^2/(2\tau_1^2))$ with $\tau_1 = s\,\|L^{\top}\mathbf{w}_{\mathrm{leak}}\| / \|\mathbf{w}_{\mathrm{leak}}\|^2$, for any coalition strategy.
- That threshold would be rigorous and would need no $c_{\max}$. It also follows the attacker's noise, so quantization would have to reach $\delta \approx \sigma_w\sqrt{12M}/z$ instead of item 14's $M^{1/4}$ scaling, and the dither of item 15 would work.
- It was implemented and evaluated on a branch, but not adopted. If it is adopted, Eq 25 becomes this explicit bound, with no unspecified $C_B$.

**Why:** C_B was never specified, so Eq 25 could not be evaluated. The threshold above makes it concrete, and the need to declare c_max is a property of any such a-priori threshold, which the paper should state. Keep the margin of Eq 26: a member's score spreads around 1 with standard deviation √((1 + 1/ℓ)(c − 1)/M), about the innocent spread, so the threshold reaching 1 at c\* catches only about half the members (DECISIONS.md A14, "Guilty users").

**Evidence:**
- DECISIONS.md A15.
- EVALUATION.md X3: c\* ≈ 100 measured at M = 4,096 (predicted 101–111). No false accusation with c_max = c and coalitions of up to 256. With c_max = 1, 2–33% of innocent users were accused, as predicted.
- EVALUATION.md, "False accusations against ε".

## 13. §6.3, the role of ℓ [Error]

**Paper:** "We explicitly note that the trapdoor width ℓ does not factor into this spatial collusion bound."

**Replace with:** "The trapdoor width $\ell$ enters the collusion bound only through the factor $1 + 1/\ell$ (Section~6.3), which tends to $1$ as $\ell$ grows: the decryption inner product collapses the $\ell$-dimensional vectors into one polynomial, but the per-slot energy of $\mathbf{e}_1$ still fluctuates with $2\ell$ degrees of freedom."

## 14. §6.2, Eq 9 and A.2: the quantization threshold [Error]

**Paper:** "Equating the standard deviation of the quantization perturbation with the guilty signal level σ_w² yields the heuristic threshold δ ≳ σ_w √(12M). (9)"

**Replace with:**

```latex
With quantization noise of variance $\delta^2/12$ independent of the watermark,
the leaker's normalized score is $\sigma_w^2/(\sigma_w^2 + \delta^2/12)$, while
the accusation threshold of Section~6.3 is fixed before the leak at
$\tau = z/\sqrt{M}$, $z = \sqrt{2\ln(2n/\epsilon)}$ (a single leaker). Tracing
therefore survives as long as
\begin{equation}
  \delta < \delta^{*} = \sigma_w \sqrt{12\left(\frac{\sqrt{M}}{z} - 1\right)} ,
\end{equation}
which grows only as $M^{1/4}$. (The noise also narrows the innocent spread, to
$\sigma_w\sqrt{(\sigma_w^2(1 + 1/\ell) + \delta^2/12)/M}\,/\,(\sigma_w^2 + \delta^2/12)$,
which a fixed threshold cannot exploit.)
```

**Why:**
- Eq 9 sets z = 1 (one standard deviation), which is not a detection criterion.
- It also lets the threshold scale with the noise, which a threshold fixed in advance does not do.
- The corrected formula matches the measurements:
  - On this paper's PDF (M = 4,532, n = 51), δ\* = 0.55 pt (Eq 9: 11.7 pt); the leaker is caught at δ = 0.5 pt in every run and missed at 0.6 pt.
  - On a full block, δ\* = 0.78 pt (Eq 9: 22.2 pt); caught at 0.7 pt, missed at 0.8 pt.
- With the per-trace bound proposed in item 12, δ\* would be about σ_w√(12M)/z, z ≈ 6 times below Eq 9.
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
within a line. Since a 1\,pt step exceeds $\delta^{*}$ (Eq~9) unless $M$ is
large, the dither preserves a detectable trace but does not by itself get the
leaker accused under the threshold of Section~6.3.
```

**Why / evidence:**
- EVALUATION.md X5: an integer-coordinate PDF at production parameters, M = 4,960.
  - Without the dither, both rounding attacks remove the watermark.
  - From A = 0.75–1 pt, the watermark survives, but the leaker reaches only 0.35–0.55× the threshold.
  - With the per-trace bound of item 12 it was caught, with margins of 1.9–2.9×.
- The dither is off by default in the implementation because its shift is visible (DECISIONS.md C9). The paper should therefore also state the limitation.
  - Rounding is one instance of an attacker *predicting* the original layout (grids, alignment, constant leading) and snapping the copy onto the prediction.
  - An invisible offset, such as a rigid shift per text block, is undone the same way. EVALUATION.md X6: a trace at 0.35× the threshold after naive rounding, none after snapping blocks back to the grid.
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
the two domains. The threshold of Section~6.3 applies with $M$ replaced by
$M_{\mathrm{op}} = \mathrm{tr}(D^\top D)^2/\mathrm{tr}((D^\top D)^2) \approx 2M/3$,
the number of independent values that gives an innocent operand-domain score
the same spread.
```

**Evidence:**
- EVALUATION.md X4, this paper's PDF with every operand rounded to one decimal: absolute-domain score 0.118 against a threshold of 0.090, operand-domain score 0.862 against 0.110.
- At whole units, the operand score is 0.078, 10× the largest innocent one but below its threshold.
- DECISIONS.md C8, E3.

## 17. §7.1, Eq 11 and the variance statement [Error]

**Paper:** "w_i = ⟨e₁, g_i⟩ / Δ (11) … Before scaling by Δ, the numerator represents the raw cryptographic expansion, whose variance scales proportionally to N · ℓ · σ_err² · σ_g²."

**Replace with:** "$\mathbf{w}_i = -\mathrm{Re}\,\sigma(\langle \mathbf{e}_1, \mathbf{g}_i\rangle)/\Delta$. Each coefficient of $\langle \mathbf{e}_1, \mathbf{g}_i\rangle$ has variance $\ell N \sigma_{\mathrm{err}}^2 \sigma_g^2$, and each slot (a coordinate) has variance $N/2$ times that, $\tfrac{\ell N^2}{2}\sigma_{\mathrm{err}}^2\sigma_g^2$."

**Why:** The sign as in item 9; the coordinates are slots, whose variance is N/2 times the coefficients' (item 19).

## 18. §7.2, the "54 points" example [Error]

**Paper:** "For a standard document yielding M ≈ 10⁵ coordinates, an adversary attempting blind quantization must apply a step size on the order of δ ≳ σ_w √(12M) ≈ 54 points … Thus, the watermark survives any utility-preserving quantization floor by a wide margin."

**Replace with:** "For a document with $M \approx 10^5$ coordinates, $n = 10^4$ users and $\epsilon = 10^{-6}$, Eq~9 gives $\delta^{*} \approx 1.2$\,pt: quantizing to an unrelated grid of about 1.2\,pt, which moves lines and words by up to 0.6\,pt, escapes the threshold of Section~6.3. A threshold that adapts to the leak (Section~6.3) would raise this to about 8\,pt. Grids aligned with round original coordinates require the dither of Section~6.2."

**Why:** The claim "survives any utility-preserving quantization by a wide margin" does not hold with a threshold fixed before the leak. A 1–2 pt quantization is noticeable on close inspection, but far from illegible.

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

**Evidence:** `Width()`; payload sizes in CLAUDE.md (5.2 MB for this paper's PDF: c_key and c_sig, one block each).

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
from published documents down to dimension 1024. Colluders can also average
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
- **§8.4, steps 1 and 3:** the client verifies the signature first, using the verification key bundled with its user key; it writes coordinates rounded to a fixed 10⁻⁶ pt step (item 8).
- **§8.4, tracing:** the tracer recognizes the document by a fingerprint of the leaked file's layout structure, with no marker in the PDF (tracing against each stored document that shares it), scores both domains (item 16) and accuses with the threshold of item 12 for a coalition size the operator declares (`--c-max`).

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
and no tracer can identify its source. Such a leak moves the coordinates by
far more than $\sigma_w$, which only narrows the innocent scores' spread below
what the threshold of Section~6.3 assumes, so no innocent user is accused; the
tracer reports that the leak is not derived from a watermarked copy. (A leak
that changes only a few coordinates concentrates the residual and widens the
innocent spread, which an a-priori threshold does not cover; the per-trace
bound proposed in Section~6.3 would.) Perturbations that keep
the document's appearance but move every coordinate by more than
$\delta^{*}$ (Eq.~9) visibly damage the layout, except where the original
coordinates are predictable (Section~6.2), which is the scheme's main
limitation. Resisting re-typesetting would require identifying information in
the content itself (e.g.\ user-specific textual variants), which reintroduces
discrete fingerprinting codes and their collusion bounds.
```

**Why:** States what the guarantee covers (no false accusation for leaks derived from copies, as in the model of Section 6.3, and for independently re-set layouts) and what it cannot cover (leaks not derived from a copy), so readers do not take "nobody accused" for "nobody leaked". Partial re-typesetting degrades gracefully: the kept coordinates still carry the watermark.

**Evidence:** DECISIONS.md A15; EVALUATION.md X2 (independent noise beyond δ\*; the innocent spread narrows as noise grows), X5–X6 (predictable originals); TODO.md, "Report leaks that are not derived from a watermarked copy".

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
