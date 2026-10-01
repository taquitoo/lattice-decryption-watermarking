"""Lattice Decryption Watermarking: PDF middleware (paper §5, §8).

Build the native engine first (`cmake --build build`), which writes
`ldw/_native*.so` next to this file.
"""

from .broadcast import encrypt_document
from .client import decrypt_document
from .payload import Payload
from .store import Store
from .trace import TraceResult, trace_document

__all__ = [
    "Payload",
    "Store",
    "TraceResult",
    "decrypt_document",
    "encrypt_document",
    "trace_document",
]
