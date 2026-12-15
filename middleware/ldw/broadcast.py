"""Broadcaster: encrypt a PDF into the O(1) broadcast payload (paper §5.1, §8.2-8.3).

The payload is signed with the store's Ed25519 key (DECISIONS.md D8).

The grid dither of DECISIONS.md C9 (a secret offset per Signal value against
rounding to round originals) was removed on 2026-12-09; perceptual shaping
below resists rounding instead (EVALUATION.md X15).

Optional perceptual shaping (shaping.py, DECISIONS.md C13): with `shape` (a named
map, "map9" by default in the CLI, or a custom one) each value gets a public scale
kappa, the Signal is encrypted as value / kappa and every user's watermark on that
value comes out kappa times larger. Off by default (opt-in, the user, 2026-11-15).
"""

from __future__ import annotations

import io
import math
import os
import uuid
import warnings

import pikepdf

from . import identify, shaping, signal
from .payload import (
    KEY_BYTES,
    NONCE_BYTES,
    Payload,
    encode_key,
    key_spacing,
    seal_syntax,
)
from .store import Store


# The false-accusation bound the encrypt-time warning assumes (trace's default)
DEFAULT_EPSILON = 1e-6


class UntraceableDocumentWarning(UserWarning):
    """The document has too few layout values for a leaked copy ever to
    accuse anyone (DECISIONS.md D14)."""


def encrypt_document(
    store: Store,
    pdf_bytes: bytes,
    name: str = "",
    shape: str | dict | None = None,
) -> Payload:
    """Split the PDF, encrypt Syntax, K and Signal, and record the document.

    Warns (UntraceableDocumentWarning, D14) when the document has too few
    layout values for a leak ever to accuse anyone; it is encrypted all the
    same.

    The SignalRecord, the original Signal, the manifest and the
    fingerprints that identify a leak (D5, D16, D17) are kept in the store
    for tracing.

    `shape` turns on perceptual shaping (C13): a named map (shaping.MAPS,
    e.g. "map9") or a custom mapping class -> amplitude in pt RMS (the
    other classes keep the plain 0.05). None (the default) leaves the
    document unshaped.
    """
    shaped = shaping.amplitudes(shape) if shape is not None else None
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
    kappas = None
    if shaped is not None:
        with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
            pages = len(pdf.pages)
        # classes over the walk, a kappa per Signal value (no baseline zero, C14)
        walk = shaping.kappa(
            shaping.classify(signal.signal_values(pdf_bytes), pages), shaped[1]
        )
        kappas = [walk[i] for i in signal.signal_slots(manifest)]
        # the weighted score spreads as sqrt(1 / M_eff) instead of sqrt(1 / M)
        estimate *= math.sqrt(len(values) / shaping.effective_count(kappas))
    if estimate >= 1:
        warnings.warn(
            UntraceableDocumentWarning(
                f"this document has only {len(values)} layout values"
                + (
                    f" (worth {shaping.effective_count(kappas):.0f} under its shaping map)"
                    if kappas is not None
                    else ""
                )
                + f": with {n} "
                f"user(s) the estimated accusation threshold is {estimate:.2f}, "
                "at or above the score of a single leaker (1), so a leaked copy "
                "could never accuse anyone"
            ),
            stacklevel=2,
        )
    key = os.urandom(KEY_BYTES)
    # spaced so that no user's watermark noise can misround a byte (D3)
    c_key = engine.encrypt(pk, encode_key(key, key_spacing(engine.max_abs_value)))
    # shaped: the client writes kappa * (value / kappa + w), so its watermark is kappa w
    encrypted = values if kappas is None else [v / k for v, k in zip(values, kappas)]
    c_sig, record = engine.encrypt_signal(pk, encrypted)
    if kappas is not None:
        manifest = shaping.shape(manifest, shaped[0], shaped[1], kappas)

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
    # The fingerprints that recognize a re-distilled leak (D16, D17), from
    # the original's positions and pages; one that cannot be computed is
    # left out (the tracer then reaches the document as a candidate only)
    found = {}
    for method in identify.METHODS:
        try:
            found[method] = identify.fingerprint(method, pdf_bytes)
        except ValueError:
            found[method] = None
    store.add_document(
        doc_id.hex,
        record,
        values,
        manifest,
        name,
        fingerprint,
        layout=found["layout"],
        render=found["render"],
        shapes=signal.shapes(syntax_pdf),  # = the original's (D18)
    )
    return payload
