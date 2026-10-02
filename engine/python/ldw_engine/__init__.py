"""Python interface of the LDW cryptographic engine (C++/OpenFHE).

Keys, ciphertexts and records are `bytes` produced by the engine's serializer;
lists of floats carry the values (DECISIONS.md B2). Errors raise ValueError.
The engine is not thread-safe: use it from one thread at a time.
"""

from ._native import Engine

__all__ = ["Engine"]
