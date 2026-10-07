"""Python interface of the LDW cryptographic engine (C++/OpenFHE).

Keys, ciphertexts and records are opaque objects (PublicKey, MasterKey,
UserKey, Ciphertext, SignalCiphertext, SignalRecord) that the Engine's methods
take and return. Each has `to_bytes()`, and `Engine.load_*` turns the bytes
back into an object after validating them (DECISIONS.md A17, B2). Objects
remember their ring, and an engine rejects objects from another ring. Values
are lists of floats. Errors raise ValueError.

The engine is not thread-safe: use it from one thread at a time.
"""

from ._native import (
    Ciphertext,
    Engine,
    MasterKey,
    PublicKey,
    SignalCiphertext,
    SignalRecord,
    UserKey,
)

__all__ = [
    "Ciphertext",
    "Engine",
    "MasterKey",
    "PublicKey",
    "SignalCiphertext",
    "SignalRecord",
    "UserKey",
]
