"""Broadcast payload file format (paper §5.1; DECISIONS.md D1-D4, D8).

Layout (all integers little-endian):

    magic "LDWP" | u16 version
    engine config: u32 N | u32 bit_size | i64 base | f64 sigma | f64 scale
    16-byte document id
    u64 len | c_key      (ldw::Ciphertext blob: K as 32 slots, encode_key)
    u64 len | c_sig      (ldw::SignalCiphertext blob: the layout Signal)
    u64 len | nonce      (12-byte AES-GCM nonce)
    u64 len | C_syn      (AES-256-GCM(K, syntax container), AAD = all bytes above)
    u64 len | signature  (Ed25519 by the broadcaster over all bytes above)

The syntax container is: u32 len | manifest JSON | Syntax PDF.

The signature, not the GCM tag, is what authenticates the payload: every
recipient knows K, so any of them could re-tag a payload around a crafted
c_sig, and decrypting a crafted c_sig and leaking the result reveals the user
key (DECISIONS.md D8). Clients must call `verify` before any decryption.

Version 3 (2026-12-15, D3) stores each key byte b as (b - 128) * s, s the
key spacing of the payload's engine (key_spacing), so that the watermark
noise can never misround it; version 2 stored b itself and is still read.
"""

from __future__ import annotations

import struct
import uuid
from dataclasses import dataclass

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"LDWP"
VERSION = 3
# Version 2: K stored as the bytes themselves (spacing 1, not centered)
SUPPORTED_VERSIONS = (2, 3)
KEY_BYTES = 32
NONCE_BYTES = 12
SIGNATURE_BYTES = 64

_HEADER = struct.Struct("<4sHIIqdd16s")
_LENGTH = struct.Struct("<Q")
_CONTAINER_LENGTH = struct.Struct("<I")


@dataclass
class Payload:
    config: dict  # engine parameters: N, bit_size, base, sigma, scale
    doc_id: uuid.UUID
    c_key: bytes
    c_sig: bytes
    nonce: bytes
    c_syn: bytes
    signature: bytes = b""
    version: int = VERSION  # 2 or 3: how K is encoded (decode_key)

    def associated_data(self) -> bytes:
        """Everything before C_syn, bound into the AES-GCM tag."""
        c = self.config
        out = [
            _HEADER.pack(
                MAGIC,
                self.version,
                c["N"],
                c["bit_size"],
                c["base"],
                c["sigma"],
                c["scale"],
                self.doc_id.bytes,
            )
        ]
        for section in (self.c_key, self.c_sig, self.nonce):
            out += [_LENGTH.pack(len(section)), section]
        return b"".join(out)

    def signed_bytes(self) -> bytes:
        """Everything before the signature."""
        return self.associated_data() + _LENGTH.pack(len(self.c_syn)) + self.c_syn

    def sign(self, signing_key: bytes) -> None:
        """Sign with the broadcaster's raw 32-byte Ed25519 private key."""
        key = Ed25519PrivateKey.from_private_bytes(signing_key)
        self.signature = key.sign(self.signed_bytes())

    def verify(self, broadcaster_key: bytes) -> None:
        """Check the signature against the broadcaster's raw 32-byte Ed25519
        public key; raises ValueError if the payload was not signed by it."""
        try:
            Ed25519PublicKey.from_public_bytes(broadcaster_key).verify(
                self.signature, self.signed_bytes()
            )
        except (InvalidSignature, ValueError) as e:
            raise ValueError(
                "payload signature check failed: not from this broadcaster, "
                "or tampered"
            ) from e

    def to_bytes(self) -> bytes:
        return self.signed_bytes() + _LENGTH.pack(len(self.signature)) + self.signature

    @classmethod
    def from_bytes(cls, data: bytes) -> Payload:
        if len(data) < _HEADER.size or data[:4] != MAGIC:
            raise ValueError("not an LDW payload")
        magic, version, n, bit_size, base, sigma, scale, doc_id = _HEADER.unpack_from(
            data
        )
        if version not in SUPPORTED_VERSIONS:
            raise ValueError(f"unsupported payload version {version}")
        pos = _HEADER.size
        sections = []
        for name in ("c_key", "c_sig", "nonce", "C_syn", "signature"):
            if pos + _LENGTH.size > len(data):
                raise ValueError(f"truncated payload (at {name})")
            (length,) = _LENGTH.unpack_from(data, pos)
            pos += _LENGTH.size
            if length > len(data) - pos:
                raise ValueError(f"truncated payload (at {name})")
            sections.append(data[pos : pos + length])
            pos += length
        if pos != len(data):
            raise ValueError("trailing bytes after payload")
        # Fixed-size sections: a wrong size would fail later anyway (in
        # AES-GCM or the signature check), but with a less precise error
        if len(sections[2]) != NONCE_BYTES:
            raise ValueError(
                f"malformed payload: nonce of {len(sections[2])} bytes, "
                f"expected {NONCE_BYTES}"
            )
        if len(sections[4]) != SIGNATURE_BYTES:
            raise ValueError(
                f"malformed payload: signature of {len(sections[4])} bytes, "
                f"expected {SIGNATURE_BYTES}"
            )
        config = {
            "N": n,
            "bit_size": bit_size,
            "base": base,
            "sigma": sigma,
            "scale": scale,
        }
        return cls(config, uuid.UUID(bytes=doc_id), *sections, version=version)


def seal_syntax(
    key: bytes, nonce: bytes, manifest: bytes, syntax_pdf: bytes, aad: bytes
) -> bytes:
    container = _CONTAINER_LENGTH.pack(len(manifest)) + manifest + syntax_pdf
    return AESGCM(key).encrypt(nonce, container, aad)


def open_syntax(key: bytes, payload: Payload) -> tuple[bytes, bytes]:
    """Decrypt C_syn; returns (manifest JSON, Syntax PDF)."""
    try:
        container = AESGCM(key).decrypt(
            payload.nonce, payload.c_syn, payload.associated_data()
        )
    except InvalidTag as e:
        raise ValueError(
            "Syntax authentication failed: wrong key or tampered payload"
        ) from e
    (length,) = _CONTAINER_LENGTH.unpack_from(container)
    start = _CONTAINER_LENGTH.size
    return container[start : start + length], container[start + length :]


def key_spacing(max_abs_value: float) -> int:
    """The spacing s of K's stored values (D3): the largest power of two
    with 128 s <= the engine's no-wrap bound, so the centered values
    (b - 128) s, in [-128 s, 127 s], always fit. A slot then misrounds only if
    its noise exceeds s / 2. The bound is proportional to sigma_w (Delta goes
    as 1 / sigma_w), so the margin stays between 50 and 100 sigma_w whatever
    watermark size the engine is calibrated to (s = 8 at production: 80 sigma_w)."""
    if not max_abs_value >= 128:
        raise ValueError(
            f"the engine's no-wrap bound {max_abs_value} cannot hold a key byte"
        )
    s = 1
    while 128 * s * 2 <= max_abs_value:
        s *= 2
    return s


def encode_key(key: bytes, spacing: int) -> list[float]:
    """K's slot values for a version-3 payload: (b - 128) * spacing."""
    return [float((b - 128) * spacing) for b in key]


def decode_key(slots, version: int, max_abs_value: float) -> bytes:
    """K from the rounded slots of its ciphertext (decrypt_key), for a payload
    of the given version; raises ValueError when a slot is no key byte (a
    wrong user key or a corrupted payload)."""
    slots = list(slots[:KEY_BYTES])
    if version == 2:
        values = slots
    else:
        s = key_spacing(max_abs_value)
        values = [round(x / s) + 128 for x in slots]
    if len(values) != KEY_BYTES or any(not 0 <= b <= 255 for b in values):
        raise ValueError("key decryption failed: wrong user key or corrupted payload")
    return bytes(values)
