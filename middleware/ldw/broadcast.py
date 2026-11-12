"""Broadcaster: encrypt a PDF into the O(1) broadcast payload (paper §5.1, §8.2-8.3).

The payload is signed with the store's Ed25519 key (DECISIONS.md D8).

Optional grid dither (DECISIONS.md C9): many generators write round
coordinates (`72 740 Td`), and rounding a copy back to that grid restores the
clean originals and erases the watermark. With `dither=A` the broadcaster adds
a secret offset d ~ U(-A/2, A/2) pt to every Signal value before encryption,
so every user receives m + d + w_i and the published layout no longer lies on
any grid the attacker knows. The store keeps m + d as the original, so
tracing is unchanged. The cost is a shift of up to A/2 pt on every coordinate,
the same for all users. The watermark then survives the rounding, and the
per-trace threshold (A15) narrows with the rounding noise, so the leaker is
accused (EVALUATION.md X5). The shift is visible, so the dither is off by
default.
"""

from __future__ import annotations

import os
import random
import uuid
import warnings

from . import signal
from .payload import KEY_BYTES, NONCE_BYTES, Payload, seal_syntax
from .store import Store


# Largest accepted dither amplitude (pt): far beyond any sensible setting,
# and well inside the no-wrap margin above the coarse offsets (C3)
MAX_DITHER = 10.0
# The false-accusation bound the encrypt-time warning assumes (trace's default)
DEFAULT_EPSILON = 1e-6


class UntraceableDocumentWarning(UserWarning):
    """The document has too few layout values for a leaked copy ever to
    accuse anyone (DECISIONS.md D14)."""


def encrypt_document(
    store: Store, pdf_bytes: bytes, name: str = "", dither: float = 0.0
) -> Payload:
    """Split the PDF, encrypt Syntax, K and Signal, and record the document.

    Warns (UntraceableDocumentWarning, D14) when the document has too few
    layout values for a leak ever to accuse anyone; it is encrypted all the
    same.

    The SignalRecord, the original Signal (dithered, if `dither` > 0) and the
    manifest are kept in the store for tracing. `dither` is the width A in
    points of the secret uniform offset added to every Signal value (C9);
    0 disables it.
    """
    if not 0.0 <= dither <= MAX_DITHER:
        raise ValueError(f"dither must be between 0 and {MAX_DITHER} pt")
    engine = store.engine
    pk = store.public_key
    doc_id = uuid.uuid4()

    syntax_pdf, manifest, values = signal.split(pdf_bytes)
    if not values:
        raise ValueError(
            "the document has no layout coordinates to watermark: the watermark "
            "lives in the positions of text and drawings (Td, Tm and cm "
            "translations), and this PDF has none in its content streams. A "
            "scanned page (an image only), an empty document, or text drawn "
            "without positioning operators cannot carry a watermark, so its "
            "copies could never be traced"
        )
    # A-priori estimate for a single leaker among the store's users (A15):
    # at 1 or more, not even a clean leak could accuse them (D14). An
    # estimate for planning, so a warning, never a refusal: the document is
    # still confidential, and the tracer reports such leaks as untraceable
    n = max(store.user_count(), 1)
    estimate = engine.accusation_threshold(len(values), n, DEFAULT_EPSILON, 1)
    if estimate >= 1:
        warnings.warn(
            UntraceableDocumentWarning(
                f"this document has only {len(values)} layout values: with {n} "
                f"user(s) the estimated accusation threshold is {estimate:.2f}, "
                "at or above the score of a single leaker (1), so a leaked copy "
                "could never accuse anyone"
            ),
            stacklevel=2,
        )
    if dither > 0:
        # Secret: from the system CSPRNG, never stored apart from m + d (which
        # original.bin keeps, so the dither is only as secret as the store)
        rng = random.SystemRandom()
        values = [v + rng.uniform(-dither / 2, dither / 2) for v in values]

    key = os.urandom(KEY_BYTES)
    c_key = engine.encrypt(pk, [float(b) for b in key])
    c_sig, record = engine.encrypt_signal(pk, values)

    payload = Payload(
        engine.config,
        doc_id,
        c_key.to_bytes(),
        c_sig.to_bytes(),
        os.urandom(NONCE_BYTES),
        b"",
    )
    payload.c_syn = seal_syntax(
        key,
        payload.nonce,
        signal.dump_manifest(manifest),
        syntax_pdf,
        payload.associated_data(),
    )
    payload.sign(store.signing_key)
    fingerprint = signal.fingerprint(syntax_pdf)  # = the original's (D5)
    store.add_document(doc_id.hex, record, values, manifest, name, fingerprint, dither)
    return payload
