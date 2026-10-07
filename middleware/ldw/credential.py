"""User credential file: a user's secret key bundled with the broadcaster's
signature verification key (DECISIONS.md D9).

Layout (all integers little-endian):

    magic "LDWK" | u16 version
    u64 len | broadcaster key  (raw 32-byte Ed25519 public key)
    u64 len | user key         (ldw::UserSecretKey blob, s_i = s + g_i)

The client only decrypts payloads signed with the bundled broadcaster key
(DECISIONS.md D8), so the two always travel together.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

MAGIC = b"LDWK"
VERSION = 1
BROADCASTER_KEY_BYTES = 32

_HEADER = struct.Struct("<4sH")
_LENGTH = struct.Struct("<Q")


@dataclass(frozen=True)
class Credential:
    broadcaster_key: bytes  # raw Ed25519 public key
    user_key: bytes  # engine UserSecretKey blob

    def to_bytes(self) -> bytes:
        out = [_HEADER.pack(MAGIC, VERSION)]
        for section in (self.broadcaster_key, self.user_key):
            out += [_LENGTH.pack(len(section)), section]
        return b"".join(out)

    @classmethod
    def from_bytes(cls, data: bytes) -> Credential:
        if len(data) < _HEADER.size or data[:4] != MAGIC:
            raise ValueError("not an LDW user credential")
        _, version = _HEADER.unpack_from(data)
        if version != VERSION:
            raise ValueError(f"unsupported credential version {version}")
        pos = _HEADER.size
        sections = []
        for name in ("broadcaster key", "user key"):
            if pos + _LENGTH.size > len(data):
                raise ValueError(f"truncated credential (at {name})")
            (length,) = _LENGTH.unpack_from(data, pos)
            pos += _LENGTH.size
            if length > len(data) - pos:
                raise ValueError(f"truncated credential (at {name})")
            sections.append(data[pos : pos + length])
            pos += length
        if pos != len(data):
            raise ValueError("trailing bytes after credential")
        if len(sections[0]) != BROADCASTER_KEY_BYTES:
            raise ValueError("malformed broadcaster key in credential")
        return cls(*sections)
