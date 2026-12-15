"""Payload file format and authentication (DECISIONS.md D1-D2, D8)."""

import json
import os
import struct
import uuid

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ldw import (
    Payload,
    decrypt_document,
    encrypt_document,
)
from ldw.payload import (
    KEY_BYTES,
    decode_key,
    encode_key,
    key_spacing,
    open_syntax,
    seal_syntax,
)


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
    # decrypt_document verifies the signature first (D8), so every tampered
    # region must be caught there, not later by AES-GCM or the parser.
    with pytest.raises(ValueError, match="signature check failed"):
        decrypt_document(Payload.from_bytes(bytes(blob)), store.credentials()["alice"])


def test_recipient_cannot_forge_a_payload(store, payload):
    """A recipient knows K and can re-tag C_syn around a crafted c_sig, which
    passes AES-GCM; only the broadcaster's signature stops it (D8)."""
    engine = store.engine
    alice = store.user_key("alice")
    c_key = engine.load_ciphertext(payload.c_key)
    key = decode_key(engine.decrypt_key(alice, c_key), 3, engine.max_abs_value)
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


@pytest.mark.parametrize("length", [0, 11, 13])
def test_a_nonce_of_the_wrong_size_is_named(payload, length):
    """The nonce is exactly 12 bytes: the parser says so itself rather than
    leaving it to AES-GCM (fixed in c031353)."""
    bad = Payload.from_bytes(payload.to_bytes())
    bad.nonce = bytes(length)
    with pytest.raises(
        ValueError, match=f"malformed payload: nonce of {length} bytes, expected 12$"
    ):
        Payload.from_bytes(bad.to_bytes())


@pytest.mark.parametrize("length", [0, 63, 65])
def test_a_signature_of_the_wrong_size_is_named(payload, length):
    """The Ed25519 signature is exactly 64 bytes, checked by the parser
    before any verification (fixed in c031353)."""
    bad = Payload.from_bytes(payload.to_bytes())
    bad.signature = bytes(length)
    with pytest.raises(
        ValueError,
        match=f"malformed payload: signature of {length} bytes, expected 64$",
    ):
        Payload.from_bytes(bad.to_bytes())


def test_a_wrong_syntax_key_fails_authentication(payload):
    with pytest.raises(ValueError, match="Syntax authentication failed"):
        open_syntax(os.urandom(KEY_BYTES), payload)


def _sections(blob: bytes) -> dict[str, tuple[int, int]]:
    """(start, end) of each length-prefixed section's body."""
    pos, out = 54, {}
    for name in ("c_key", "c_sig", "nonce", "c_syn", "signature"):
        (length,) = struct.unpack_from("<Q", blob, pos)
        out[name] = (pos + 8, pos + 8 + length)
        pos += 8 + length
    assert pos == len(blob)
    return out


def _key(store, payload) -> bytes:
    engine = store.engine
    slots = engine.decrypt_key(
        store.user_key("alice"), engine.load_ciphertext(payload.c_key)
    )
    return decode_key(slots, payload.version, engine.max_abs_value)


def test_payload_layout(store, payload):
    """D1, D3, D8: magic, u16 version 3, the engine config, the 16-byte doc id,
    then five length-prefixed sections, little-endian; the GCM associated
    data is everything before C_syn and the signature covers everything
    before itself."""
    blob = payload.to_bytes()
    magic, version, n, bit_size, base, sigma, scale, doc_id = struct.unpack_from(
        "<4sHIIqdd16s", blob
    )
    assert (magic, version) == (b"LDWP", 3)
    assert (
        {"N": n, "bit_size": bit_size, "base": base, "sigma": sigma, "scale": scale}
        == (store.engine.config)
        == payload.config
    )
    assert doc_id == payload.doc_id.bytes
    sections = _sections(blob)
    assert blob[slice(*sections["c_key"])] == payload.c_key
    assert blob[slice(*sections["c_sig"])] == payload.c_sig
    assert sections["nonce"][1] - sections["nonce"][0] == 12
    assert sections["signature"][1] - sections["signature"][0] == 64
    assert payload.associated_data() == blob[: sections["c_syn"][0] - 8]
    assert payload.signed_bytes() == blob[: sections["signature"][0] - 8]
    # c_key is a Ciphertext blob and c_sig a SignalCiphertext blob
    store.engine.load_ciphertext(payload.c_key)
    assert store.engine.load_signal_ciphertext(payload.c_sig).length == 1224


def test_other_magics_and_versions_are_rejected(payload):
    blob = payload.to_bytes()
    with pytest.raises(ValueError, match="not an LDW payload"):
        Payload.from_bytes(b"XXXX" + blob[4:])
    newer = bytearray(blob)
    newer[4:6] = (4).to_bytes(2, "little")
    with pytest.raises(ValueError, match="unsupported payload version 4"):
        Payload.from_bytes(bytes(newer))


@pytest.mark.parametrize(
    "section", ["header", "c_key", "c_sig", "nonce", "c_syn", "signature"]
)
def test_the_signature_covers_every_byte(store, payload, section):
    """verify passes for the store's key and fails for one flipped bit in
    any part of the file (D8)."""
    blob = payload.to_bytes()
    payload.verify(store.broadcaster_key)
    start, end = (20, 54) if section == "header" else _sections(blob)[section]
    flipped = bytearray(blob)
    flipped[(start + end) // 2] ^= 0x01
    with pytest.raises(ValueError, match="signature"):
        Payload.from_bytes(bytes(flipped)).verify(store.broadcaster_key)


@pytest.mark.parametrize("field", ["config", "doc_id", "c_key", "c_sig", "nonce"])
def test_gcm_binds_the_header_and_ciphertexts(store, payload, field):
    """Tampering with any field before C_syn fails AES-GCM on its own,
    independently of the signature (D1)."""
    key = _key(store, payload)
    tampered = Payload(**vars(payload))
    if field == "config":
        tampered.config = {**payload.config, "sigma": 3.2}
    elif field == "doc_id":
        tampered.doc_id = uuid.UUID(int=payload.doc_id.int ^ 1)
    else:
        value = bytearray(getattr(payload, field))
        value[len(value) // 2] ^= 0x01
        setattr(tampered, field, bytes(value))
    open_syntax(key, payload)
    with pytest.raises(ValueError, match="Syntax authentication failed"):
        open_syntax(key, tampered)


def test_syntax_container_and_fresh_keys(store, payload, document):
    """C_syn is AES-256-GCM of u32 len | manifest JSON | Syntax PDF under a
    32-byte K (D2); each encryption draws a new K and nonce."""
    key = _key(store, payload)
    container = AESGCM(key).decrypt(
        payload.nonce, payload.c_syn, payload.associated_data()
    )
    (length,) = struct.unpack_from("<I", container)
    manifest, syntax = open_syntax(key, payload)
    assert container[4 : 4 + length] == manifest and container[4 + length :] == syntax
    assert json.loads(manifest)["count"] == 1224 and syntax.startswith(b"%PDF")
    again = encrypt_document(store, document, "again.pdf")
    assert len(payload.nonce) == len(again.nonce) == 12
    assert again.nonce != payload.nonce and _key(store, again) != key
    assert again.doc_id != payload.doc_id
    # The doc id appears in clear only in the header (D5)
    assert again.to_bytes().count(again.doc_id.bytes) == 1


def test_the_payload_carries_nothing_in_clear(store, payload, document):
    """Neither the Syntax PDF, nor its manifest, nor a layout value appears
    in the payload's bytes (THREAT_MODEL guarantee 1, C3)."""
    blob = payload.to_bytes()
    manifest, syntax = open_syntax(_key(store, payload), payload)
    # Every pattern is at least 8 bytes long: the ~445 KB of c_key and c_sig
    # are close to uniform bytes, so a k-byte pattern turns up there by
    # chance with probability ~445e3 * 2^(-8k): 6e-5 for b"%PDF", 2e-14 at
    # k = 8, far over and under the 1e-7 budget of F9.
    assert syntax[:64] not in blob and b'"offsets"' not in blob
    assert syntax[1000:1064] not in blob and manifest not in blob
    for text in (b"Page 0 line", b"Helvetica", b"/BaseFont"):
        assert text not in blob


# Production's no-wrap bound q/2/Delta - 1 at sigma_w = 0.05 (CLAUDE.md, Eq 14)
PRODUCTION_MAX_ABS = 1267.6


@pytest.mark.parametrize("sigma_w", [0.02, 0.03, 0.04, 0.05, 0.1, 0.2])
def test_key_spacing_fits_and_keeps_its_margin(sigma_w):
    """D3: the no-wrap bound scales with sigma_w (Delta goes as 1/sigma_w),
    and the spacing follows it: every stored key value fits the bound, and a
    byte misrounds only beyond s/2, at least about 50 sigma_w (production: s = 8,
    80 sigma_w). A fixed spacing of 8 would wrap below sigma_w = 0.04."""
    bound = PRODUCTION_MAX_ABS * sigma_w / 0.05
    s = key_spacing(bound)
    assert s & (s - 1) == 0  # a power of two: exact in a double
    values = encode_key(bytes(range(256)), s)
    assert max(abs(v) for v in values) <= bound
    assert s / 2 / sigma_w >= 49
    if sigma_w == 0.05:
        assert s == 8


def test_key_spacing_of_the_engines(store):
    """The engines in use get the spacing the format promises: 8 at
    production, and the test ring's (whose bound is larger) fits too."""
    from ldw_engine import Engine

    assert key_spacing(Engine().max_abs_value) == 8
    bound = store.engine.max_abs_value
    s = key_spacing(bound)
    assert 128 * s <= bound < 256 * s


def test_decode_key_rounds_to_the_nearest_spaced_value():
    """Noise below s/2 is rounded away; a slot outside the byte range, or a
    short key, is refused (wrong user key or corrupted payload)."""
    key = os.urandom(KEY_BYTES)
    s = key_spacing(PRODUCTION_MAX_ABS)
    stored = [int(v) for v in encode_key(key, s)]
    for noise in (-3, -1, 0, 1, 3):  # rounded slots: |noise| < s/2 = 4
        assert decode_key([v + noise for v in stored], 3, PRODUCTION_MAX_ABS) == key
    with pytest.raises(ValueError, match="key decryption failed"):
        decode_key([2000] + stored[1:], 3, PRODUCTION_MAX_ABS)
    with pytest.raises(ValueError, match="key decryption failed"):
        decode_key(stored[:-1], 3, PRODUCTION_MAX_ABS)
    # version 2 stored the bytes themselves
    assert decode_key(list(key), 2, PRODUCTION_MAX_ABS) == key
    with pytest.raises(ValueError, match="key decryption failed"):
        decode_key([256] + list(key[1:]), 2, PRODUCTION_MAX_ABS)


def test_version_2_payloads_still_open(store, payload):
    """D3: a version-2 payload (K stored unspaced) decrypts to the same copy
    as the version-3 payload with the same Signal ciphertext."""
    engine = store.engine
    key = _key(store, payload)
    c_key = engine.encrypt(store.public_key, [float(b) for b in key])
    old = Payload(
        payload.config,
        payload.doc_id,
        c_key.to_bytes(),
        payload.c_sig,
        payload.nonce,
        b"",
        version=2,
    )
    manifest, syntax = open_syntax(key, payload)
    old.c_syn = seal_syntax(key, old.nonce, manifest, syntax, old.associated_data())
    old.sign(store.signing_key)
    again = Payload.from_bytes(old.to_bytes())
    assert again.version == 2
    alice = store.credentials()["alice"]
    assert decrypt_document(again, alice) == decrypt_document(payload, alice)
