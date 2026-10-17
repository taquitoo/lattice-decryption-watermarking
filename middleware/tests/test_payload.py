"""Payload file format and authentication (DECISIONS.md D1-D2, D8)."""

import os

import pytest

from ldw import (
    Payload,
    decrypt_document,
)
from ldw.payload import KEY_BYTES, open_syntax, seal_syntax


def test_payload_round_trip(payload):
    again = Payload.from_bytes(payload.to_bytes())
    assert again == payload
    with pytest.raises(ValueError):
        Payload.from_bytes(payload.to_bytes()[:-1])
    with pytest.raises(ValueError):
        Payload.from_bytes(b"%PDF-1.7")


def test_unsigned_payload_versions_are_rejected(payload):
    blob = bytearray(payload.to_bytes())
    blob[4:6] = (1).to_bytes(2, "little")
    with pytest.raises(ValueError, match="version"):
        Payload.from_bytes(bytes(blob))


@pytest.mark.parametrize("where", ["header", "c_sig", "c_syn", "signature"])
def test_tampering_is_detected(store, payload, where):
    blob = bytearray(payload.to_bytes())
    index = {
        "header": 30,
        "c_sig": len(blob) // 2,
        "c_syn": len(blob) - 100,
        "signature": len(blob) - 5,
    }[where]
    blob[index] ^= 0x01
    with pytest.raises(ValueError):
        decrypt_document(Payload.from_bytes(bytes(blob)), store.credentials()["alice"])


def test_recipient_cannot_forge_a_payload(store, payload):
    """A recipient knows K and can re-tag C_syn around a crafted c_sig, which
    passes AES-GCM; only the broadcaster's signature stops it (D8)."""
    engine = store.engine
    alice = store.user_key("alice")
    c_key = engine.load_ciphertext(payload.c_key)
    key = bytes(engine.decrypt_key(alice, c_key)[:KEY_BYTES])
    crafted, _ = engine.encrypt_signal(store.public_key, [1.0] * 10)
    forged = Payload(
        payload.config,
        payload.doc_id,
        payload.c_key,
        crafted.to_bytes(),
        payload.nonce,
        b"",
        payload.signature,
    )
    manifest, syntax = open_syntax(key, payload)
    forged.c_syn = seal_syntax(
        key, forged.nonce, manifest, syntax, forged.associated_data()
    )
    open_syntax(key, forged)  # the GCM tag alone accepts the forgery
    with pytest.raises(ValueError, match="signature"):
        decrypt_document(forged, store.credentials()["bob"])
    # Signing with any key but the broadcaster's does not help
    forged.sign(os.urandom(32))
    with pytest.raises(ValueError, match="signature"):
        decrypt_document(forged, store.credentials()["bob"])


def test_each_parsing_failure_is_named(payload):
    """Every way the file can be cut short or padded is reported by the
    parser itself, before any cryptography. The header is 54 bytes (magic to
    doc id), then five sections, each a u64 length and its bytes."""
    blob = payload.to_bytes()
    header = 54
    cases = {
        blob[: header + 2]: "truncated payload \\(at c_key\\)",  # in a length
        blob[: header + 8 + 10]: "truncated payload \\(at c_key\\)",  # in a body
        blob[: len(blob) - len(payload.signature)]: "at signature",
        blob + b"\0": "trailing bytes after payload",
        b"LDWP": "not an LDW payload",
    }
    for data, message in cases.items():
        with pytest.raises(ValueError, match=message):
            Payload.from_bytes(data)


def test_a_wrong_syntax_key_fails_authentication(payload):
    with pytest.raises(ValueError, match="Syntax authentication failed"):
        open_syntax(os.urandom(KEY_BYTES), payload)
