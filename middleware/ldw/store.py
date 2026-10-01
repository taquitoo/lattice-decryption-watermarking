"""Broadcaster state on disk (DECISIONS.md D6).

    STORE/config.json                      engine parameters
    STORE/public.key, STORE/master.key     Setup output (master key mode 0600)
    STORE/users/<id>.key                   every user's secret key
    STORE/documents/<doc_id>/signal.rec    SignalRecord (e1 per block)
    STORE/documents/<doc_id>/original.bin  original Signal, little-endian f64
    STORE/documents/<doc_id>/manifest.json Signal manifest (count, offsets)
    STORE/documents/<doc_id>/meta.json     name, creation time

Blobs are not encrypted at rest; protecting the directory is the operator's job.
"""

from __future__ import annotations

import json
import os
import re
import struct
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import _native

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
        self.config = json.loads((self.path / "config.json").read_text())
        self._engine = None

    @classmethod
    def create(cls, path: str | os.PathLike, config: dict) -> Store:
        """Run Setup for `config` (engine parameters) in a new directory."""
        root = Path(path)
        if root.exists() and any(root.iterdir()):
            raise ValueError(f"{root} exists and is not empty")
        engine = _native.Engine(**config)
        pk, msk = engine.setup()
        root.mkdir(parents=True, exist_ok=True)
        (root / "users").mkdir()
        (root / "documents").mkdir()
        (root / "config.json").write_text(json.dumps(engine.config, indent=2) + "\n")
        (root / "public.key").write_bytes(pk)
        _write_private(root / "master.key", msk)
        store = cls(root)
        store._engine = engine
        return store

    @property
    def engine(self) -> _native.Engine:
        if self._engine is None:
            self._engine = _native.Engine(**self.config)
        return self._engine

    @property
    def public_key(self) -> bytes:
        return (self.path / "public.key").read_bytes()

    @property
    def master_key(self) -> bytes:
        return (self.path / "master.key").read_bytes()

    # Users

    def add_user(self, user_id: str) -> bytes:
        if not _USER_ID.match(user_id):
            raise ValueError(f"invalid user id {user_id!r} (use letters, digits, _.-)")
        path = self.path / "users" / f"{user_id}.key"
        if path.exists():
            raise ValueError(f"user {user_id!r} already exists")
        usk = self.engine.user_keygen(self.public_key, self.master_key)
        _write_private(path, usk)
        return usk

    def users(self) -> dict[str, bytes]:
        """All user keys by id, sorted by id."""
        return {
            p.stem: p.read_bytes() for p in sorted((self.path / "users").glob("*.key"))
        }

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
        record: bytes,
        original: list[float],
        manifest: dict,
        name: str,
    ) -> None:
        d = self._doc_dir(doc_id)
        d.mkdir()
        _write_private(d / "signal.rec", record)
        _write_private(d / "original.bin", struct.pack(f"<{len(original)}d", *original))
        (d / "manifest.json").write_text(json.dumps(manifest))
        meta = {
            "name": name,
            "count": len(original),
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

    def document(self, doc_id: str) -> tuple[bytes, list[float], dict]:
        """(signal record, original Signal, manifest) of a stored document."""
        d = self._doc_dir(doc_id)
        if not (d / "meta.json").is_file():
            raise ValueError(f"unknown document {doc_id}")
        raw = (d / "original.bin").read_bytes()
        original = list(struct.unpack(f"<{len(raw) // 8}d", raw))
        manifest = json.loads((d / "manifest.json").read_text())
        return (d / "signal.rec").read_bytes(), original, manifest
