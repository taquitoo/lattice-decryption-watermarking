"""The broadcaster's store directory (DECISIONS.md D6, D8, D9)."""

import os
import stat

import pytest

from conftest import SMALL_CONFIG, USERS, text_document
from ldw import Credential, Store, encrypt_document
from ldw_engine import MasterKey, PublicKey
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


def test_users_are_listed_without_loading_keys(store, monkeypatch):
    def no_loading(*args, **kwargs):
        raise AssertionError("a key or credential was read")

    with monkeypatch.context() as m:
        m.setattr(type(store.engine), "load_user_key", no_loading)
        m.setattr(Store, "user_key", no_loading)
        m.setattr(Store, "credential", no_loading)
        m.setattr(Credential, "from_bytes", no_loading)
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
    for bad in ("", "a/b", "../x", "with space", "dave\n", ".", "..", "-x", "_x", ".a"):
        with pytest.raises(ValueError, match="invalid user id"):
            store.add_user(bad)
        with pytest.raises(ValueError, match="unknown user"):
            store.credential(bad)
    with pytest.raises(ValueError, match="already exists"):
        store.add_user("alice")
    assert sorted(os.listdir(store.path / "users")) == before


def test_user_ids_with_dots_dashes_and_underscores_pass(tmp_path):
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    good = ["a", "7", "A1", "Bob_2", "carol.smith", "d-e.f_g", "x_y.z-1"]
    for user in good:
        s.add_user(user)
    assert s.user_ids() == sorted(good)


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


@pytest.mark.parametrize(
    "umask",
    [0o000, 0o022, 0o077, 0o277],
    ids=["umask000", "umask022", "umask077", "umask277"],
)
def test_modes_do_not_follow_the_umask(tmp_path, umask):
    """0000-0077 never remove an owner bit, so `open(..., 0o600)` alone would
    pass them; 0277 removes the owner's write bit, which only the explicit
    fchmod / chmod in _write_private and _mkdir_private restore (D6)."""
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
        "layout.json",
        "render.json",
        "shape.json",
    }
    assert {str(d): mode(d) for d in dirs} == {str(d): 0o700 for d in dirs}
    assert {p.name: mode(p) for p in files} == {p.name: 0o600 for p in files}


@pytest.mark.parametrize("subdir", ["", "users", "documents"])
def test_stores_writable_by_others_are_refused(tmp_path, subdir):
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    d = s.path / subdir
    os.chmod(d, 0o755)  # stores created before 0700 directories: still open
    Store(s.path)
    assert mode(d) == 0o755  # and left as they are
    for writable in (0o775, 0o757):
        os.chmod(d, writable)
        with pytest.raises(ValueError, match="writable by group or others") as e:
            Store(s.path)
        assert "chmod go-w" in str(e.value) and str(d) in str(e.value)
        assert f"mode {writable:04o}" in str(e.value)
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


def test_store_original_matches_document(store, payload):
    """Store.original reads the original Signal and the manifest without the
    signal record (the key-free ranking of D16 needs no more)."""
    doc_id = payload.doc_id.hex
    _, original, manifest = store.document(doc_id)
    assert store.original(doc_id) == (original, manifest)
    with pytest.raises(ValueError):
        store.original("0" * 32)


def test_a_directory_without_a_store_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="not an ldw store"):
        Store(tmp_path)


def test_reopening_keeps_the_master_key_and_caches_loaded_keys(store):
    again = Store(store.path)
    assert again.master_key.to_bytes() == store.master_key.to_bytes()
    assert isinstance(again.public_key, PublicKey)
    assert isinstance(again.master_key, MasterKey)
    assert again.public_key is again.public_key and again.master_key is again.master_key


def test_users_are_listed_without_reading_any_key(tmp_path):
    """user_ids and user_count never open a key file (D6): they work with
    a corrupt key and an unreadable one."""
    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    for user in ("ann", "ben"):
        s.add_user(user)
    (s.path / "users" / "ann.key").chmod(0o600)
    with open(s.path / "users" / "ann.key", "wb") as f:
        f.write(b"corrupt")
    (s.path / "users" / "ben.key").chmod(0o000)
    try:
        assert s.user_ids() == ["ann", "ben"] and s.user_count() == 2
    finally:
        (s.path / "users" / "ben.key").chmod(0o600)


def test_a_failed_link_leaves_no_file(tmp_path, monkeypatch):
    """A write that fails before its link (as a crash would) leaves neither
    the file nor its temporary file (D6)."""
    target = tmp_path / "secret.key"

    def crash(*args):
        raise OSError("simulated crash before the link")

    monkeypatch.setattr(os, "link", crash)
    with pytest.raises(OSError, match="simulated"):
        _write_private(target, b"secret")
    assert os.listdir(tmp_path) == []


def test_documents_are_stored_as_specified(tmp_path):
    """add_document's files (D6, D5, D16, D17): the record, the original as
    f64 LE, the manifest, meta.json and the two identification
    fingerprints; document(), identification() and walk_counts() return
    them; a document id is never overwritten."""
    import json
    import struct
    from datetime import datetime

    from ldw import identify, signal

    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    s.add_user("ann")
    pdf = text_document(pages=1, lines=3)
    payload = encrypt_document(s, pdf, "doc.pdf")
    doc_id = payload.doc_id.hex
    d = s.path / "documents" / doc_id
    _, manifest, values = signal.split(pdf)
    record, original, stored_manifest = s.document(doc_id)
    assert original == values and stored_manifest == manifest
    assert record.length == len(values)
    raw = (d / "original.bin").read_bytes()
    assert raw == struct.pack(f"<{len(values)}d", *values)
    meta = json.loads((d / "meta.json").read_text())
    assert meta["name"] == "doc.pdf" and meta["count"] == len(values)
    assert "dither" not in meta  # removed with C9's grid dither
    assert meta["fingerprint"] == {
        "format": signal.FINGERPRINT_FORMAT,
        "shape": signal.fingerprint(pdf),
    }
    datetime.fromisoformat(meta["created"])
    assert s.documents()[doc_id] == meta
    for method in identify.METHODS:
        fp = json.loads((d / f"{method}.json").read_text())
        assert fp == identify.fingerprint(method, pdf)
        assert s.identification(method) == {doc_id: fp}
    assert s.walk_counts() == {doc_id: len(values)}
    before = {p.name: p.read_bytes() for p in d.iterdir()}
    with pytest.raises(FileExistsError):
        s.add_document(doc_id, record, [0.0] * len(values), manifest, "x", "y")
    assert {p.name: p.read_bytes() for p in d.iterdir()} == before


@pytest.mark.slow
def test_concurrent_add_user_processes(tmp_path):
    """Two processes adding the same id at once: exactly one succeeds, and
    its credential is the stored one (D6). Slow: two interpreters start."""
    import subprocess
    import sys

    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    code = (
        "import sys; from ldw import Store\n"
        "try:\n"
        "    sys.stdout.buffer.write(Store(sys.argv[1]).add_user('zoe'))\n"
        "except ValueError as e:\n"
        "    print(e, file=sys.stderr); sys.exit(3)\n"
    )
    runs = [
        subprocess.Popen(
            [sys.executable, "-c", code, str(s.path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        for _ in range(2)
    ]
    outputs = [p.communicate() for p in runs]  # never block on a full pipe
    results = [(p.returncode, out, err) for p, (out, err) in zip(runs, outputs)]
    codes = sorted(r[0] for r in results)
    assert codes == [0, 3], results
    (winner,) = [out for code, out, _ in results if code == 0]
    (loser,) = [err for code, _, err in results if code == 3]
    assert b"already exists" in loser
    assert s.credential("zoe") == winner
    assert sorted(os.listdir(s.path / "users")) == ["zoe.key"]


def test_documents_without_the_newer_records_are_listed_without_them(tmp_path):
    """A document stored before the identification fingerprints (D16, D17),
    or before the structural one (D5), or with an unreadable one, is left
    out of identification() and fingerprints(), never an error; its count
    stays (it is still a candidate for tracing)."""
    import json

    from ldw import identify

    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    s.add_user("ann")
    old = encrypt_document(s, text_document(pages=1, lines=3), "old.pdf").doc_id.hex
    new = encrypt_document(s, text_document(pages=1, lines=5), "new.pdf").doc_id.hex
    d = s.path / "documents" / old
    (d / "layout.json").unlink()
    (d / "render.json").write_text("{not json")
    meta = json.loads((d / "meta.json").read_text())
    del meta["fingerprint"]
    (d / "meta.json").unlink()
    (d / "meta.json").write_text(json.dumps(meta))
    for method in identify.METHODS:
        assert list(s.identification(method)) == [new]
    assert list(s.fingerprints()) == [new]
    assert sorted(s.walk_counts()) == sorted([old, new])


def test_old_documents_have_no_shapes(tmp_path):
    """encrypt_document stores the slot shapes (D18) in shape.json, 0600;
    a document added without them (encrypted before D18) has none."""
    import uuid

    from ldw import signal

    s = Store.create(tmp_path / "s", SMALL_CONFIG)
    s.add_user("ann")
    pdf = text_document(pages=2, lines=3)
    doc_id = encrypt_document(s, pdf, "doc.pdf").doc_id.hex
    assert s.shapes(doc_id) == signal.shapes(pdf)
    assert mode(s.path / "documents" / doc_id / "shape.json") == 0o600
    record, original, manifest = s.document(doc_id)
    assert s.original(doc_id) == (original, manifest)
    old = uuid.uuid4().hex
    s.add_document(old, record, original, manifest, "old.pdf", "fp")
    assert s.shapes(old) is None
    assert not (s.path / "documents" / old / "shape.json").exists()
