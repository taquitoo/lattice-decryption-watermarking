"""The broadcaster's store directory (DECISIONS.md D6, D8, D9)."""

import os
import stat

import pytest

from conftest import SMALL_CONFIG, USERS, text_document
from ldw import Credential, Store, encrypt_document
from ldw.store import _write_private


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
    before = sorted(os.listdir(store.path / "users"))
    for bad in ("", "a/b", "../x", "with space", "dave\n", ".", "..", "-x", "_x"):
        with pytest.raises(ValueError, match="invalid user id"):
            store.add_user(bad)
        with pytest.raises(ValueError, match="unknown user"):
            store.credential(bad)
    with pytest.raises(ValueError, match="already exists"):
        store.add_user("alice")
    assert sorted(os.listdir(store.path / "users")) == before


def test_user_ids_with_dots_dashes_and_underscores_pass(tmp_path):
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    for good in ("a", "7", "Bob_2", "carol.smith", "d-e.f_g"):
        s.add_user(good)
    assert s.user_ids() == sorted(["a", "7", "Bob_2", "carol.smith", "d-e.f_g"])


def test_a_planted_symlink_is_never_followed(tmp_path):
    """A dangling symlink at users/<id>.key (finding of TODO.md "Store
    security"): add_user fails and writes nothing at its target."""
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    target = tmp_path / "outside" / "planted.key"
    target.parent.mkdir()
    link = s.path / "users" / "carol.key"
    link.symlink_to(target)
    with pytest.raises(ValueError, match="already exists"):
        s.add_user("carol")
    assert not target.exists() and link.is_symlink()
    assert os.listdir(target.parent) == []
    assert sorted(os.listdir(s.path / "users")) == ["carol.key"]
    # Also when the existence check is passed (a symlink planted meanwhile):
    # the exclusive write fails, and no temporary file is left behind
    with pytest.raises(FileExistsError):
        _write_private(link, b"secret")
    assert not target.exists()
    assert sorted(os.listdir(s.path / "users")) == ["carol.key"]


def test_a_second_add_user_for_one_id_fails(tmp_path, monkeypatch):
    """Two add_user calls for one id: the second fails and the first
    credential stays stored, also when both pass the existence check."""
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    first = s.add_user("ann")
    with pytest.raises(ValueError, match="already exists"):
        s.add_user("ann")
    # A concurrent add_user for "ben" that completes while this one is
    # generating its key, i.e. after its existence check
    winner = []

    def concurrent_writer(*args):
        if not winner:
            winner.append(None)  # the concurrent call itself goes straight through
            winner[0] = Store(s.path).add_user("ben")
        return Credential(*args)

    monkeypatch.setattr("ldw.store.Credential", concurrent_writer)
    with pytest.raises(ValueError, match="already exists"):
        s.add_user("ben")
    assert s.credential("ann") == first and s.credential("ben") == winner[0]
    assert sorted(os.listdir(s.path / "users")) == ["ann.key", "ben.key"]


@pytest.mark.parametrize("umask", [0o000, 0o022], ids=["umask000", "umask022"])
def test_modes_do_not_follow_the_umask(tmp_path, umask):
    old = os.umask(umask)
    try:
        s = Store.create(tmp_path / "s", SMALL_CONFIG)
        s.add_user("ann")
        encrypt_document(s, text_document(pages=1, lines=3), "doc.pdf")
    finally:
        os.umask(old)
    (doc,) = (s.path / "documents").iterdir()
    dirs = [s.path, s.path / "users", s.path / "documents", doc]
    files = [p for d in dirs for p in d.iterdir() if not p.is_dir()]
    assert {p.name for p in files} == {
        "config.json",
        "public.key",
        "master.key",
        "signing.key",
        "ann.key",
        "signal.rec",
        "original.bin",
        "manifest.json",
        "meta.json",
    }
    assert {str(d): mode(d) for d in dirs} == {str(d): 0o700 for d in dirs}
    assert {p.name: mode(p) for p in files} == {p.name: 0o600 for p in files}


@pytest.mark.parametrize("subdir", ["", "users", "documents"])
def test_stores_writable_by_others_are_refused(tmp_path, subdir):
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    d = s.path / subdir
    os.chmod(d, 0o755)  # stores created before 0700 directories: still open
    Store(s.path)
    for writable in (0o775, 0o757):
        os.chmod(d, writable)
        with pytest.raises(ValueError, match="writable by group or others") as e:
            Store(s.path)
        assert "chmod go-w" in str(e.value) and str(d) in str(e.value)
    os.chmod(d, 0o700)
    Store(s.path)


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
