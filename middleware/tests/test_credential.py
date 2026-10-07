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
