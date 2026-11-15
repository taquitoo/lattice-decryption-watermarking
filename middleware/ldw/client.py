"""Client: decrypt a payload into a watermarked PDF (paper §5.2, §8.4)."""

from __future__ import annotations

from ldw_engine import Engine

from . import shaping, signal
from .credential import Credential
from .payload import KEY_BYTES, Payload, open_syntax


def decrypt_document(payload: Payload, credential: bytes) -> bytes:
    """Check the broadcaster's signature, recover K exactly (Eq 4), decrypt
    the Syntax, and inject the Signal decrypted with its watermark kept (Eq 5),
    each value times its public scale kappa when the document is shaped (C13).

    `credential` is the user's credential file (DECISIONS.md D9). The
    signature is checked before any lattice decryption: decrypting a crafted
    c_sig and leaking the result would reveal the user key (D8).
    """
    cred = Credential.from_bytes(credential)
    payload.verify(cred.broadcaster_key)
    engine = Engine(**payload.config)
    try:
        user_key = engine.load_user_key(cred.user_key)
    except ValueError as e:
        raise ValueError(
            "this credential's user key does not fit the payload's engine "
            f"parameters (a key from another store?): {e}"
        ) from e

    c_key = engine.load_ciphertext(payload.c_key)
    slots = engine.decrypt_key(user_key, c_key)[:KEY_BYTES]
    if any(not 0 <= b <= 255 for b in slots):
        raise ValueError("key decryption failed: wrong user key or corrupted payload")
    key = bytes(slots)

    manifest_json, syntax_pdf = open_syntax(key, payload)
    manifest = signal.load_manifest(manifest_json)
    kappas = shaping.kappa_of(manifest)  # perceptual shaping (C13), or None
    values = engine.decrypt_signal(
        user_key, engine.load_signal_ciphertext(payload.c_sig)
    )
    if kappas is not None:
        if len(kappas) != len(values):
            raise ValueError("the shaping map does not match the encrypted Signal")
        # the broadcaster encrypted value / kappa: the copy carries value + kappa w
        values = [k * v for k, v in zip(kappas, values)]
    return signal.inject(syntax_pdf, manifest, values)
