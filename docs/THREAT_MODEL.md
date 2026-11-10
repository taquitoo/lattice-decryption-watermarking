# Threat model

Who the system protects against, what it trusts, and what it does not try to do. Section and equation numbers refer to the paper (`docs/PIC.pdf`); A1, D8, … to `docs/DECISIONS.md`. Keep this file current: any change to the actors, the store, the payload or tracing that moves a line here updates it in the same change.

## Actors

- **Broadcaster (also the tracer).** Runs Setup, issues credentials, encrypts documents and traces leaks. Holds the store (D6).
- **Recipients.** Each holds one credential: their user key `s_i = s + g_i` and the broadcaster's verification key (D9). Every recipient receives the same signed payload. Recipients are not trusted: any of them may leak.
- **Leakers and coalitions.** One recipient, or any number of them working together, who publish a document derived from their decrypted copies.
- **Outsiders.** Anyone else. They see payloads and leaked copies, never credentials or the store.

## What the system guarantees

1. **Confidentiality.** Only recipients can read a document (the key part `c_key` and the Syntax under AES-GCM, §5).
2. **Traceability.** A leak derived from one recipient's copy identifies that recipient; a leak averaged from c copies identifies its members while c is small enough for the document: all of them up to about c*/4 = M/(8(1 + 1/ℓ) ln(n/ε)), about half at c*, at least one below c* (A14). A leak too small or too noisy to accuse even a single leaker is reported as such (A15, `untraceable`). Traceability assumes the leaked layout keeps the watermark's statistics. A leaker who knows the scheme can, from their own copy alone, snap it back to the layout's regularity (aligned line starts, constant line steps, round numbers, exact zeros) and so remove the watermark from every value whose original the layout predicts. Measured (EVALUATION.md X11): this removes tracing from documents of a few hundred Signal values at a displacement of 0.03–0.10 pt RMS (one to two watermark standard deviations), mostly leaving a layout more regular than the copy, and from documents whose coordinates are whole numbers; a smooth, coherent drift of at most 0.1–0.2 pt added after removing the predictable part drowns the watermark of every document up to about 2,000 values in the same way; long documents with fine-grained positions (TeX output) needed 0.13 pt (M ≈ 1,900, not every record escaping) to 0.8 pt (M ≈ 4,500). Traceability is therefore guaranteed against leakers who do not attack the layout's structure, and holds against informed leakers only on long documents whose producer writes unpredictable positions. Guarantee 3 holds in every case. Traceability also rests on the Syntax PDF holding no clean coordinate: only the original's latest, reachable objects are written, so an earlier revision (incremental update) or an orphan object holding the original content streams never reaches a recipient (C11, a security invariant, tested).
3. **No false accusation.** Any innocent recipient is accused with probability at most ε per trace, whatever the leakers did (any coalition size, noise, rounding, any number of values): the threshold is a bound computed for each leak (A15, revised 2026-10-22). It assumes the key sampler meets its specification (see the trust assumptions).
4. **Key secrecy.** A recipient's key stays secret even when their decrypted copies are published, because copies are written at a bounded precision, never finer than a step of 10⁻⁶ pt (C7: the original's own decimals, clamped to that step at the fine end) and the client decrypts only payloads signed by the broadcaster (D8).

## What a leaker can do (in scope)

- Perturb their copy: round coordinates (to any number of decimals or a grid), add noise, re-save the PDF.
- Average copies with other recipients (any number; large coalitions escape, A14, but cannot get an innocent user accused).
- Craft or alter payloads and offer them to other recipients: rejected by the signature check, which runs before any lattice decryption (D8).

## Trust assumptions

- **The broadcaster is honest.** Tracing evidence rests on secrets only the broadcaster holds, so it could frame any user (the scheme is symmetric; TODO.md "Non-frameability and verifiable accusations").
- **The store is confidential and intact.** It holds, unencrypted:

  | File | Mode | Who holds it | What its theft or alteration breaks |
  |---|---|---|---|
  | `master.key` (s and the trapdoor) | 0600 | broadcaster | all four guarantees: decrypts every document without a watermark, mints keys tracing never scores |
  | `signing.key` | 0600 | broadcaster | 4: forged payloads reopen the key-extraction attack against every user (D8) |
  | `users/<id>.key` | 0600 | broadcaster; each user holds their own | 1 for that user's documents; leaks in their name frame them; swapping files redirects accusations |
  | `documents/<id>/signal.rec`, `original.bin` | 0600 | broadcaster | 1 for the document's layout (with the payload, the record yields the clean Signal); altered, they redirect or disable tracing |
  | `public.key`, `config.json`, `manifest.json`, `meta.json` | 0600 | broadcaster (the public key is not secret) | altered: new documents go to the wrong key, tracing picks the wrong document or none |

  The store's directories are 0700, and a store writable by group or others is refused (D6). **Backups and copies of the store are as sensitive as the store.** Only `public.key` and `signing.key` are needed to encrypt; the master key and the user keys are needed only to add users and to trace, yet today all of them live in the same online directory. The study of 2026-10-19 lists what this exposes and the planned fixes (TODO.md, "Store security").
- **Credentials reach users over a confidential, authenticated channel.** A credential is a bearer secret: whoever holds it reads that user's documents and leaks in their name.
- **OpenFHE's key sampler meets its specification.** Guarantee 3 rests on every user offset g_i being a discrete Gaussian on the lattice {g : ⟨a, g⟩ = 0} with the spread `OffsetSigma()` (OpenFHE's `SPECTRAL_BOUND`), up to a small statistical distance (MP12). This is checked by measurement, not proven for OpenFHE's code: offset spread within 0.1–1.4% of the assumption, innocent scores matching the bound (A15). `test_tracing` checks the spread on every CI run. A sampler whose spread exceeds `OffsetSigma` by 1 + δ raises the real ε by about (n/ε)^(2δ). Key-generation changes must preserve it. **Measured deviation (2026-10-28, production, 400 users):** the offsets are not exactly spherical slot by slot. In the first two components (the ones the trapdoor R = [e; r] enters), a slot's covariance follows R's: OpenFHE's perturbation compensates R z's variance only on average over slots and its cross-covariance with the conjugate sign. Per slot the variance of a leak in the worst direction is up to 1.27× the assumed one (D up to 1.125×, white-box worst case, a single slot); for leaks the tracer can actually accuse it averages out (≤ 1.05× on a single random slot, ≤ 1.0008× on 4,096 values), and a leaker cannot target it without R and e1. It also means a coalition's offset differences carry some information about R's per-slot energies. Details and the fix options: TODO.md, "OpenFHE sampler: per-slot covariance of the first two offset components".
- **Clients follow the protocol.** They verify the signature before decrypting (D8) and publish coordinates only as `inject` writes them (C7); the raw decrypted doubles must never be published.

## Out of scope

- **Leaks not derived from a copy:** re-typesetting, retyping, OCR, print-and-scan. The leak carries no watermark; tracing accuses nobody (TODO.md "Report leaks that are not derived from a watermarked copy", "Print-and-scan leaks").
- **An informed leaker who repairs the layout's regularity**, or replaces the watermark by a coherent drift that keeps it regular, from their own copy (EVALUATION.md X11): defeats tracing on small and regular documents while keeping the layout regular (snapping makes it more regular than the copy). A structure-preserving watermark was checked and rejected (DECISIONS.md C12); the research continues with perceptual shaping and with countering the drift attack, a smooth coherent displacement of whole runs of lines (TODO.md, "Resist rounding to round originals without visible cost").
- **Non-frameability:** the broadcaster can frame any user.
- **Revocation and forward secrecy:** no user can be revoked and no key rotated; a compromised key stays compromised for every past and future document (TODO.md "Store security").
- **A compromised broadcaster host**, and side channels and memory disclosure on any host (keys are not zeroized).
- **Resource exhaustion by a large or hostile PDF:** the Signal walk holds every content stream parsed at once, about 57 bytes of memory per decoded content byte on the file measured, so a PDF of a few MB can need gigabytes in `encrypt` or `trace` (found by the wild corpus; TODO.md "Hostile inputs (residual)"). Run them on trusted input or under a memory limit.
- **Hiding that a document is protected:** not provided. Measured on 1,966 web PDFs and the corpus (EVALUATION.md X12): a single copy is recognizable without any key or original. Its file structure (qpdf's re-serialization: header comment, object order, /ID, tokenization) flagged 100% of copies at under 2% false alarms; since 2026-11-03 copies keep the original's header lines, version, /ID, linearization and zlib level (DECISIONS.md C11; not re-measured), while object order, filters and tokenization still differ; its Signal values alone, with every cosmetic tell fixed, still flag 92% at 1% false alarms, from about 30 values on, because the watermark turns the producer's repeats, grids and exact zeros into noise. The remaining structure and syntax tells are fixable at no cost to tracing; the value tells are the watermark itself (TODO.md "The protection is still detectable from the content streams"). *Decided (the user, 2026-10-28): undetectability is not a goal; copies should look like the original where that is cheap (C11), and the system relies on tracing.*
