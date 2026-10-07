"""Broadcaster: encrypt a PDF into the O(1) broadcast payload (paper §5.1, §8.2-8.3).

The payload is signed with the store's Ed25519 key (DECISIONS.md D8)."""

from __future__ import annotations

import os
import uuid

from . import signal
from .payload import KEY_BYTES, NONCE_BYTES, Payload, seal_syntax
from .store import Store


def encrypt_document(store: Store, pdf_bytes: bytes, name: str = "") -> Payload:
    """Split the PDF, encrypt Syntax, K and Signal, and record the document.

    The SignalRecord, the original Signal and the manifest are kept in the
    store for tracing.
    """
    engine = store.engine
    pk = store.public_key
    doc_id = uuid.uuid4()

    syntax_pdf, manifest, values = signal.split(pdf_bytes, doc_id=doc_id.hex)
    if not values:
        raise ValueError("the document has no layout coordinates to watermark")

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
    store.add_document(doc_id.hex, record, values, manifest, name)
    return payload
