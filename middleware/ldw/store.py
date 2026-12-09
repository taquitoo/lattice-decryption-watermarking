"""Broadcaster state on disk (DECISIONS.md D6).

    STORE/config.json                      engine parameters
    STORE/public.key, STORE/master.key     Setup output
    STORE/signing.key                      Ed25519 payload signing key (D8)
    STORE/users/<id>.key                   every user's credential (D9): the user
                                           secret key + the signature check key
    STORE/documents/<doc_id>/signal.rec    SignalRecord (e1 per block)
    STORE/documents/<doc_id>/original.bin  original Signal, f64 LE
    STORE/documents/<doc_id>/manifest.json Signal manifest (count, offsets, decimals)
    STORE/documents/<doc_id>/meta.json     name, count, creation time,
                                           structural fingerprint (D5); older
                                           stores also have "dither" (C9,
                                           removed 2026-12-09), never read
    STORE/documents/<doc_id>/layout.json   layout fingerprint (D16), if any
    STORE/documents/<doc_id>/render.json   rendered-page hashes (D17), if any
    STORE/documents/<doc_id>/shape.json    slot shapes (D18), for partial leaks;
                                           absent for documents encrypted before

Every directory is 0700 and every file 0600, whatever the umask, and each file
is created once, atomically, never through a symlink (_write_private). A store
whose root, users/ or documents/ is writable by group or others is refused.

Blobs are not encrypted at rest; protecting the directory is the operator's job.
Its known weaknesses are listed in TODO.md, "Store security".
"""

from __future__ import annotations

import json
import os
import re
import secrets
import stat
import struct
import uuid
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ldw_engine import Engine, MasterKey, PublicKey, SignalRecord, UserKey

from . import identify, signal
from .credential import Credential

# Used with fullmatch: "$" would also accept a trailing newline. The leading
# letter or digit excludes ".", ".." and option-like ids ("-x")
_USER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
_USER_ID_RULE = "a letter or digit, then letters, digits, _ . -"
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


def _valid_user_id(user_id: str) -> bool:
    return _USER_ID.fullmatch(user_id) is not None


def _fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_private(path: Path, data: bytes) -> None:
    """Create `path` holding `data`, mode 0600 whatever the umask.

    The data goes to a fresh temporary file in the same directory (O_EXCL |
    O_NOFOLLOW), is fsynced, and is then hard-linked to `path`. link() never
    follows or replaces anything at its destination, so the creation is
    exclusive: FileExistsError if `path` exists, also as a symlink (dangling or
    not), and of two concurrent writers exactly one succeeds. A crash leaves
    either no file or the complete one, never a truncated key. Nothing in the
    store is overwritten in place, so there is no replacing variant."""
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | os.O_CLOEXEC
    fd = os.open(tmp, flags, 0o600)
    try:
        try:
            os.fchmod(fd, 0o600)  # a umask such as 0o200 would have removed bits
            with os.fdopen(fd, "wb", closefd=False) as f:
                f.write(data)
                f.flush()
                os.fsync(fd)
        finally:
            os.close(fd)
        os.link(tmp, path)
    finally:
        tmp.unlink()
    _fsync_dir(path.parent)


def _mkdir_private(path: Path) -> None:
    """Create the directory `path`, mode 0700 whatever the umask (FileExistsError
    if anything is there)."""
    os.mkdir(path, 0o700)
    os.chmod(path, 0o700)  # mkdir's mode is masked by the umask; 0700 never widens


def _check_not_writable_by_others(path: Path) -> None:
    """Refuse a store directory that group or others can write to (like ssh's
    StrictModes): they could replace keys and tracing data."""
    mode = stat.S_IMODE(os.stat(path).st_mode)
    if mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise ValueError(
            f"{path} is writable by group or others (mode {mode:04o}): anyone who "
            f"can write there can replace keys or tracing data; fix it with "
            f"`chmod go-w {path}` (or `chmod 700`) and check its contents"
        )


class Store:
    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        if not (self.path / "config.json").is_file():
            raise ValueError(f"{self.path} is not an ldw store (no config.json)")
        if not (self.path / "signing.key").is_file():
            raise ValueError(
                f"{self.path} has no signing.key: it predates signed payloads "
                "(DECISIONS.md D8); create a new store"
            )
        for d in (self.path, self.path / "users", self.path / "documents"):
            _check_not_writable_by_others(d)
        self.config = json.loads((self.path / "config.json").read_text())
        self._engine = None
        self._public_key = None
        self._master_key = None

    @classmethod
    def create(cls, path: str | os.PathLike, config: dict) -> Store:
        """Run Setup for `config` (engine parameters) in a new directory."""
        root = Path(path)
        if root.exists() and any(root.iterdir()):
            raise ValueError(f"{root} exists and is not empty")
        engine = Engine(**config)
        pk, msk = engine.setup()
        root.mkdir(parents=True, exist_ok=True)
        os.chmod(root, 0o700)
        _mkdir_private(root / "users")
        _mkdir_private(root / "documents")
        config_json = json.dumps(engine.config, indent=2) + "\n"
        _write_private(root / "config.json", config_json.encode())
        _write_private(root / "public.key", pk.to_bytes())
        _write_private(root / "master.key", msk.to_bytes())
        _write_private(
            root / "signing.key",
            Ed25519PrivateKey.generate().private_bytes(
                serialization.Encoding.Raw,
                serialization.PrivateFormat.Raw,
                serialization.NoEncryption(),
            ),
        )
        store = cls(root)
        store._engine = engine
        return store

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            self._engine = Engine(**self.config)
        return self._engine

    @property
    def public_key(self) -> PublicKey:
        if self._public_key is None:
            data = (self.path / "public.key").read_bytes()
            self._public_key = self.engine.load_public_key(data)
        return self._public_key

    @property
    def master_key(self) -> MasterKey:
        if self._master_key is None:
            data = (self.path / "master.key").read_bytes()
            self._master_key = self.engine.load_master_key(data)
        return self._master_key

    @property
    def signing_key(self) -> bytes:
        """Raw Ed25519 private key that signs every payload (D8)."""
        return (self.path / "signing.key").read_bytes()

    @property
    def broadcaster_key(self) -> bytes:
        """Raw Ed25519 public key that clients check payloads against."""
        key = Ed25519PrivateKey.from_private_bytes(self.signing_key)
        return key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )

    # Users

    def add_user(self, user_id: str) -> bytes:
        """Generate a user key; returns the user's credential file (D9)."""
        if not _valid_user_id(user_id):
            raise ValueError(f"invalid user id {user_id!r} (use {_USER_ID_RULE})")
        path = self.path / "users" / f"{user_id}.key"
        taken = ValueError(f"user {user_id!r} already exists ({path} is taken)")
        if os.path.lexists(path):  # also a symlink, dangling or not
            raise taken
        usk = self.engine.user_keygen(self.public_key, self.master_key)
        credential = Credential(self.broadcaster_key, usk.to_bytes()).to_bytes()
        try:
            _write_private(path, credential)
        except FileExistsError:  # created meanwhile: only one key per id is kept
            raise taken from None
        return credential

    def user_ids(self) -> list[str]:
        """Every user id, sorted, without reading any key."""
        return sorted(p.stem for p in (self.path / "users").glob("*.key"))

    def user_count(self) -> int:
        """Number of users, without reading any key."""
        return len(self.user_ids())

    def credential(self, user_id: str) -> bytes:
        """One user's credential file (D9)."""
        path = self.path / "users" / f"{user_id}.key"
        if not _valid_user_id(user_id) or not path.is_file():
            raise ValueError(f"unknown user {user_id!r}")
        return path.read_bytes()

    def credentials(self) -> dict[str, bytes]:
        """Every user's credential file by id, sorted by id. Each is about
        2 MB at production parameters, so this holds n x 2 MB: use
        credential() or iter_users() for large stores."""
        return {u: self.credential(u) for u in self.user_ids()}

    def user_key(self, user_id: str) -> UserKey:
        """One user's secret key, loaded from their credential."""
        return self.engine.load_user_key(
            Credential.from_bytes(self.credential(user_id)).user_key
        )

    def iter_users(self, batch_size: int = 64) -> Iterator[list[tuple[str, UserKey]]]:
        """Every user's (id, secret key), in id order, in lists of at most
        batch_size. A loaded key is about 2 MB at production parameters, so
        a caller that drops each batch before asking for the next holds at
        most batch_size keys (TODO.md, "Bindings overhead")."""
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        ids = self.user_ids()
        for start in range(0, len(ids), batch_size):
            # Yielded directly: no local keeps a batch alive while the next
            # one loads
            yield [(u, self.user_key(u)) for u in ids[start : start + batch_size]]

    # Documents

    def _doc_dir(self, doc_id: str) -> Path:
        try:
            canonical = uuid.UUID(hex=doc_id).hex
        except ValueError as e:
            raise ValueError(f"invalid document id {doc_id!r}") from e
        return self.path / "documents" / canonical

    def add_document(
        self,
        doc_id: str,
        record: SignalRecord,
        original: list[float],
        manifest: dict,
        name: str,
        fingerprint: str,
        layout: dict | None = None,
        render: dict | None = None,
        shapes: dict | None = None,
    ) -> None:
        """Record a document for tracing; `fingerprint` is signal.fingerprint()
        of its Syntax PDF (D5), `layout` and `render` its identify.fingerprint()
        of each method (D16, D17), None when it could not be computed, `shapes`
        its signal.shapes() (D18)."""
        d = self._doc_dir(doc_id)
        _mkdir_private(d)
        _write_private(d / "signal.rec", record.to_bytes())
        _write_private(d / "original.bin", struct.pack(f"<{len(original)}d", *original))
        _write_private(d / "manifest.json", json.dumps(manifest).encode())
        meta = {
            "name": name,
            "count": len(original),
            "fingerprint": {"format": signal.FINGERPRINT_FORMAT, "shape": fingerprint},
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        _write_private(d / "meta.json", (json.dumps(meta, indent=2) + "\n").encode())
        for method, fp in (("layout", layout), ("render", render)):
            if fp is not None:
                _write_private(d / f"{method}.json", json.dumps(fp).encode())
        if shapes is not None:
            _write_private(d / "shape.json", signal.dump_shapes(shapes))

    def documents(self) -> dict[str, dict]:
        """Metadata of every stored document by id."""
        return {
            d.name: json.loads((d / "meta.json").read_text())
            for d in sorted((self.path / "documents").iterdir())
            if (d / "meta.json").is_file()
        }

    def fingerprints(self) -> dict[str, str]:
        """The structural fingerprint (D5) of every stored document that has
        one of the current FINGERPRINT_FORMAT, by id. A document without one
        is left out: the tracer still reaches it as a candidate (D16)."""
        out = {}
        for doc_id, meta in self.documents().items():
            fp = meta.get("fingerprint")
            if (
                isinstance(fp, dict)
                and fp.get("format") == signal.FINGERPRINT_FORMAT
                and isinstance(fp.get("shape"), str)
            ):
                out[doc_id] = fp["shape"]
        return out

    def identification(self, method: str) -> dict[str, dict]:
        """Every stored document's fingerprint of an identification method
        ("layout" D16, "render" D17) by id. Documents without one (stored
        before it existed, or where it could not be computed), or with an
        unreadable one, are left out, never an error."""
        out = {}
        for d in sorted((self.path / "documents").iterdir()):
            path = d / f"{method}.json"
            if not (d / "meta.json").is_file() or not path.is_file():
                continue
            try:
                fp = json.loads(path.read_text())
            except (ValueError, UnicodeDecodeError):
                continue
            if identify.valid(method, fp):
                out[d.name] = fp
        return out

    def walk_counts(self) -> dict[str, int]:
        """Every stored document's number of walk values (`signal.walk_count`:
        its M Signal values plus its baseline zeros, C14) by id: a leak can be
        traced only against the documents with its own count."""
        out = {}
        for d in sorted((self.path / "documents").iterdir()):
            if not (d / "meta.json").is_file():
                continue
            try:
                manifest = json.loads((d / "manifest.json").read_text())
                out[d.name] = signal.walk_count(manifest)
            except (OSError, ValueError, AttributeError):
                continue
        return out

    def original(self, doc_id: str) -> tuple[list[float], dict]:
        """(original Signal, manifest) of a stored document, without its
        signal record: all that the key-free ranking of candidates (D16) and
        the alignment of a partial leak with every stored document (D18)
        read."""
        d = self._doc_dir(doc_id)
        if not (d / "meta.json").is_file():
            raise ValueError(f"unknown document {doc_id}")
        raw = (d / "original.bin").read_bytes()
        original = list(struct.unpack(f"<{len(raw) // 8}d", raw))
        manifest = json.loads((d / "manifest.json").read_text())
        return original, manifest

    def document(self, doc_id: str) -> tuple[SignalRecord, list[float], dict]:
        """(signal record, original Signal, manifest) of a stored document."""
        original, manifest = self.original(doc_id)
        d = self._doc_dir(doc_id)
        record = self.engine.load_signal_record((d / "signal.rec").read_bytes())
        return record, original, manifest

    def shapes(self, doc_id: str) -> dict | None:
        """A stored document's slot shapes (D18), or None for a document
        encrypted before them (or with another SHAPE_FORMAT): re-encrypt it to
        trace its partial copies."""
        path = self._doc_dir(doc_id) / "shape.json"
        if not path.is_file():
            return None
        shapes = json.loads(path.read_text())
        if shapes.get("format") != signal.SHAPE_FORMAT:
            return None
        return shapes
