"""User credential files: user key + broadcaster key (DECISIONS.md D9)."""

import pytest

from ldw import (
    Credential,
)


def test_credential_round_trip(store):
    blob = store.credentials()["alice"]
    cred = Credential.from_bytes(blob)
    assert cred.broadcaster_key == store.broadcaster_key
    assert cred.user_key == store.user_key("alice").to_bytes()
    assert cred.to_bytes() == blob
    for bad in (blob[:-1], blob + b"x", b"LDWP" + blob[4:], cred.user_key):
        with pytest.raises(ValueError):
            Credential.from_bytes(bad)


def test_each_credential_failure_is_named(store):
    """The file is magic and version (6 bytes), then two sections, each a
    u64 length and its bytes: the broadcaster's key (32) and the user key."""
    blob = store.credentials()["alice"]
    newer = bytearray(blob)
    newer[4] += 1
    short_key = blob[:6] + (31).to_bytes(8, "little") + bytes(31)
    cases = {
        bytes(newer): "unsupported credential version",
        blob[:10]: "truncated credential \\(at broadcaster key\\)",
        blob[: 6 + 8 + 32 + 2]: "truncated credential \\(at user key\\)",
        blob + b"x": "trailing bytes after credential",
        short_key + (0).to_bytes(8, "little"): "malformed broadcaster key",
    }
    for data, message in cases.items():
        with pytest.raises(ValueError, match=message):
            Credential.from_bytes(data)


def test_credential_layout(store):
    """D9: magic LDWK, u16 version 1, then the 32-byte broadcaster key and
    the user key blob, each after a u64 length, little-endian."""
    import struct

    blob = store.credentials()["bob"]
    assert blob[:4] == b"LDWK" and struct.unpack_from("<H", blob, 4)[0] == 1
    assert struct.unpack_from("<Q", blob, 6)[0] == 32
    assert blob[14:46] == store.broadcaster_key
    (length,) = struct.unpack_from("<Q", blob, 46)
    assert blob[54:] == store.user_key("bob").to_bytes() and len(blob) == 54 + length
