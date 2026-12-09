"""Lattice Decryption Watermarking: PDF middleware (paper §5, §8).

The cryptography comes from the `ldw-engine` package (module `ldw_engine`).
"""

from .broadcast import (
    ShapingWithDitherWarning,
    UntraceableDocumentWarning,
    encrypt_document,
)
from .client import decrypt_document
from . import identify
from .credential import Credential
from .payload import Payload
from .store import Store
from .trace import Identification, NoAccusation, TraceResult, trace_document

__all__ = [
    "Credential",
    "Identification",
    "NoAccusation",
    "Payload",
    "ShapingWithDitherWarning",
    "Store",
    "TraceResult",
    "UntraceableDocumentWarning",
    "decrypt_document",
    "identify",
    "encrypt_document",
    "trace_document",
]
