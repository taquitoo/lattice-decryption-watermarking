"""Client: decrypt a payload into a watermarked PDF (paper §5.2, §8.4)."""

from __future__ import annotations

from ldw_engine import Engine

from . import signal
from .payload import KEY_BYTES, Payload, open_syntax


def decrypt_document(payload: Payload, user_key: bytes) -> bytes:
    """Recover K exactly (Eq 4), decrypt the Syntax, and inject the Signal
    decrypted with its watermark kept (Eq 5)."""
    engine = Engine(**payload.config)

    slots = engine.decrypt_key(user_key, payload.c_key)[:KEY_BYTES]
    if any(not 0 <= b <= 255 for b in slots):
        raise ValueError("key decryption failed: wrong user key or corrupted payload")
    key = bytes(slots)

    manifest_json, syntax_pdf = open_syntax(key, payload)
    values = engine.decrypt_signal(user_key, payload.c_sig)
    return signal.inject(syntax_pdf, signal.load_manifest(manifest_json), values)
