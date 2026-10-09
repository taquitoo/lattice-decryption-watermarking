"""Broadcaster state on disk (DECISIONS.md D6).

    STORE/config.json                      engine parameters
    STORE/public.key, STORE/master.key     Setup output (master key mode 0600)
    STORE/signing.key                      Ed25519 payload signing key (0600, D8)
    STORE/users/<id>.key                   every user's credential (D9): the user
                                           secret key + the signature check key
    STORE/documents/<doc_id>/signal.rec    SignalRecord (e1 per block)
    STORE/documents/<doc_id>/original.bin  original Signal (dithered, C9), f64 LE
    STORE/documents/<doc_id>/manifest.json Signal manifest (count, offsets)
    STORE/documents/<doc_id>/meta.json     name, count, dither, creation time,
                                           structural fingerprint (D5)

Blobs are not encrypted at rest; protecting the directory is the operator's job.
"""

from __future__ import annotations

import json
import os
import re
import struct
import uuid
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ldw_engine import Engine, MasterKey, PublicKey, SignalRecord, UserKey

from . import signal
from .credential import Credential

_USER_ID = re.compile(r"^[A-Za-z0-9_.-]+$")


def _write_private(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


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
        (root / "users").mkdir()
        (root / "documents").mkdir()
        (root / "config.json").write_text(json.dumps(engine.config, indent=2) + "\n")
        (root / "public.key").write_bytes(pk.to_bytes())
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
        if not _USER_ID.match(user_id):
            raise ValueError(f"invalid user id {user_id!r} (use letters, digits, _.-)")
        path = self.path / "users" / f"{user_id}.key"
        if path.exists():
            raise ValueError(f"user {user_id!r} already exists")
        usk = self.engine.user_keygen(self.public_key, self.master_key)
        credential = Credential(self.broadcaster_key, usk.to_bytes()).to_bytes()
        _write_private(path, credential)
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
        if not _USER_ID.match(user_id) or not path.is_file():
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
        dither: float = 0.0,
    ) -> None:
        """Record a document for tracing; `fingerprint` is signal.fingerprint()
        of its Syntax PDF (D5)."""
        d = self._doc_dir(doc_id)
        d.mkdir()
        _write_private(d / "signal.rec", record.to_bytes())
        _write_private(d / "original.bin", struct.pack(f"<{len(original)}d", *original))
        (d / "manifest.json").write_text(json.dumps(manifest))
        meta = {
            "name": name,
            "count": len(original),
            "dither": dither,
            "fingerprint": {"format": signal.FINGERPRINT_FORMAT, "shape": fingerprint},
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        (d / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")

    def documents(self) -> dict[str, dict]:
        """Metadata of every stored document by id."""
        return {
            d.name: json.loads((d / "meta.json").read_text())
            for d in sorted((self.path / "documents").iterdir())
            if (d / "meta.json").is_file()
        }

    def fingerprints(self) -> dict[str, str]:
        """Every stored document's structural fingerprint by id (D5). A
        document stored without one, or with another FINGERPRINT_FORMAT,
        is an error: re-encrypt it."""
        out = {}
        for doc_id, meta in self.documents().items():
            fp = meta.get("fingerprint")
            if (
                not isinstance(fp, dict)
                or fp.get("format") != signal.FINGERPRINT_FORMAT
            ):
                raise ValueError(
                    f"stored document {doc_id} has no structural fingerprint of "
                    f"format {signal.FINGERPRINT_FORMAT}; re-encrypt it"
                )
            out[doc_id] = fp["shape"]
        return out

    def document(self, doc_id: str) -> tuple[SignalRecord, list[float], dict]:
        """(signal record, original Signal, manifest) of a stored document."""
        d = self._doc_dir(doc_id)
        if not (d / "meta.json").is_file():
            raise ValueError(f"unknown document {doc_id}")
        raw = (d / "original.bin").read_bytes()
        original = list(struct.unpack(f"<{len(raw) // 8}d", raw))
        manifest = json.loads((d / "manifest.json").read_text())
        record = self.engine.load_signal_record((d / "signal.rec").read_bytes())
        return record, original, manifest
