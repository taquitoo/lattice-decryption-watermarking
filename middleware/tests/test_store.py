"""The broadcaster's store directory (DECISIONS.md D6, D8, D9)."""

import os
import stat

import pytest

from conftest import SMALL_CONFIG, USERS
from ldw import Credential, Store


def mode(path) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


def test_secrets_are_private(store):
    assert mode(store.path / "master.key") == 0o600
    assert mode(store.path / "signing.key") == 0o600
    for key in (store.path / "users").glob("*.key"):
        assert mode(key) == 0o600


def test_users_and_credentials_agree(store):
    credentials = store.credentials()
    assert list(credentials) == store.user_ids() == sorted(credentials)
    for user, blob in credentials.items():
        cred = Credential.from_bytes(blob)
        assert cred.broadcaster_key == store.broadcaster_key
        assert cred.user_key == store.user_key(user).to_bytes()
        assert store.credential(user) == blob


def test_users_are_listed_without_loading_keys(store):
    assert store.user_ids() == sorted(USERS)
    assert store.user_count() == len(USERS)
    batches = list(store.iter_users(batch_size=3))
    assert [len(b) for b in batches] == [3, len(USERS) - 3]
    assert [u for b in batches for u, _ in b] == sorted(USERS)
    assert batches[0][0][1].to_bytes() == store.user_key(sorted(USERS)[0]).to_bytes()
    with pytest.raises(ValueError):
        next(store.iter_users(batch_size=0))
    with pytest.raises(ValueError, match="unknown user"):
        store.user_key("nobody")


def test_store_reopens_with_the_same_keys(store):
    again = Store(store.path)
    assert again.config == store.config
    assert again.broadcaster_key == store.broadcaster_key
    assert again.public_key.to_bytes() == store.public_key.to_bytes()


def test_invalid_and_duplicate_user_ids_are_rejected(store):
    for bad in ("", "a/b", "../x", "with space"):
        with pytest.raises(ValueError):
            store.add_user(bad)
    with pytest.raises(ValueError):
        store.add_user("alice")


def test_stores_without_a_signing_key_are_rejected(tmp_path):
    old = Store.create(tmp_path / "old", SMALL_CONFIG)
    (old.path / "signing.key").unlink()
    with pytest.raises(ValueError, match="signing.key"):
        Store(old.path)


def test_create_refuses_a_non_empty_directory(tmp_path):
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "file").write_text("x")
    with pytest.raises(ValueError):
        Store.create(tmp_path / "busy", SMALL_CONFIG)


def test_unknown_documents_are_rejected(store):
    with pytest.raises(ValueError):
        store.document("0" * 32)
    with pytest.raises(ValueError):
        store.document("not-a-uuid")


def test_a_directory_without_a_store_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="not an ldw store"):
        Store(tmp_path)
