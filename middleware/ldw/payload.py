"""Broadcast payload file format (paper §5.1; DECISIONS.md D1-D4).

Layout (all integers little-endian):

    magic "LDWP" | u16 version
    engine config: u32 N | u32 bit_size | i64 base | f64 sigma | f64 scale
    16-byte document id
    u64 len | c_key      (ldw::Ciphertext blob: K as 32 byte-valued slots)
    u64 len | c_sig      (ldw::SignalCiphertext blob: the layout Signal)
    u64 len | nonce      (12-byte AES-GCM nonce)
    u64 len | C_syn      (AES-256-GCM(K, syntax container), AAD = all bytes above)

The syntax container is: u32 len | manifest JSON | Syntax PDF.
"""

from __future__ import annotations

import struct
import uuid
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"LDWP"
VERSION = 1
KEY_BYTES = 32
NONCE_BYTES = 12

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

    def associated_data(self) -> bytes:
        """Everything before C_syn, bound into the AES-GCM tag."""
        c = self.config
        out = [
            _HEADER.pack(
                MAGIC,
                VERSION,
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

    def to_bytes(self) -> bytes:
        return self.associated_data() + _LENGTH.pack(len(self.c_syn)) + self.c_syn

    @classmethod
    def from_bytes(cls, data: bytes) -> Payload:
        if len(data) < _HEADER.size or data[:4] != MAGIC:
            raise ValueError("not an LDW payload")
        magic, version, n, bit_size, base, sigma, scale, doc_id = _HEADER.unpack_from(
            data
        )
        if version != VERSION:
            raise ValueError(f"unsupported payload version {version}")
        pos = _HEADER.size
        sections = []
        for name in ("c_key", "c_sig", "nonce", "C_syn"):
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
        config = {
            "N": n,
            "bit_size": bit_size,
            "base": base,
            "sigma": sigma,
            "scale": scale,
        }
        return cls(config, uuid.UUID(bytes=doc_id), *sections)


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
