"""Lattice Decryption Watermarking: PDF middleware (paper §5, §8).

The cryptography comes from the `ldw-engine` package (module `ldw_engine`).
"""

from .broadcast import UntraceableDocumentWarning, encrypt_document
from .client import decrypt_document
from .credential import Credential
from .payload import Payload
from .store import Store
from .trace import NoAccusation, TraceResult, trace_document

__all__ = [
    "Credential",
    "NoAccusation",
    "Payload",
    "Store",
    "TraceResult",
    "UntraceableDocumentWarning",
    "decrypt_document",
    "encrypt_document",
    "trace_document",
]
