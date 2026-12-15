"""Signal/Syntax split of a PDF (paper §5, §8.2; DECISIONS.md C1-C8).

The Signal is the translation part of the layout: e, f of ``cm`` and ``Tm``,
tx, ty of ``Td`` and tx of ``TD``, in page content streams and the Form
XObjects they draw. Everything else is the Syntax.

The Signal is defined by a deterministic traversal (pages in order,
instructions in order, each Form XObject at its first ``Do``), so the same walk
over the broadcaster's original, the client's Syntax PDF and a leaked copy
visits the same values in the same order. In the Syntax every Signal operand is
replaced by 0.

Units (C2): a value v is normalized to page points, p = v * k, where k is the
length of the row of the linear map from the operand's space to default user
space that the operand is multiplied by. k depends only on the linear parts of
matrices, which stay exact in the Syntax, so every party recomputes the same k.

Text lines (C8): ``Td`` / ``TD`` move relative to the previous line, so noise
on each operand would accumulate down a text block. Instead each one is encoded
as the line's position relative to the chain's anchor (the last ``BT``, ``Tm``
or change of CTM): the running sum of k * v along the chain. Decryption adds
independent noise to every position, and the client writes back differences.

Baseline zeros (C14): a ``Td`` whose ty the original writes as exactly 0 (a
glyph placed on its line's baseline, as pdfium, Canva, Skia, Qt and PDFlib
write every glyph) keeps that 0 and is not a Signal value, so the glyphs of a
line share one baseline shift. The walk still visits these operands (the
fingerprint and every walk-level list are unchanged); the manifest (format 4)
lists them, and the Signal is the walk without them. A kept value whose chain
predecessor is such a zero chains to its nearest ancestor that is not one (the
zero adds nothing to the position). The set comes from the original's
manifest only, never from the values of a copy or a leak.

Range (C3): values with |p| > OFFSET_STEP get a coarse offset o, a multiple of
OFFSET_STEP, kept in the manifest; the Signal carries p - o.

Written precision (C7): split records in the manifest how many decimals the
original writes in each operator class (Td/TD, Tm, cm), and a copy writes each
value with that many decimals of its own unit, clamped so that the step k 10^-d
lies between the C7 step (WRITE_STEP, the finest, a security invariant) and
MAX_WRITE_STEP (the coarsest). Text-line chains are written with error
feedback: each difference is taken from the previous position as it will be
read back, so every position carries a single rounding error. Manifests of
the previous format (LEGACY_MANIFEST_FORMAT) keep the earlier rule: the C7
step for every value, no feedback.

Fingerprint (D5): a hash of the traversal's shape (which operand of which
operator in which stream, with its unit k and its chain link). It is the same
for the original, the Syntax PDF and every user's copy, and it covers exactly
what extraction depends on, so the tracer can recognize a leaked document
without any marker in the file.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import warnings
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

import pikepdf
import pikepdf.settings

# Signal manifest: {"format", "count", "offsets" (C3), "decimals" (C7),
# "baseline_zeros" (C14), "shaping" (C13)}. "count" is M, the number of Signal
# values (the encrypted vector), and offsets are keyed by Signal index.
# Format 2 (2026-10-27) added "decimals", the original's decimals per operator
# class; format 1 manifests (documents encrypted before) have none and are
# written with the C7 step and no error feedback, as they were then.
# Format 3 (2026-11-15) is format 2 plus "shaping" (perceptual shaping, shaping.py: the
# map and a scale kappa per value, which the client applies), so a client from before
# shaping refuses it instead of writing every value divided by its kappa.
# Format 4 (2026-12-07, C14) is format 2 plus "baseline_zeros", the walk indices
# (ascending) of the Td ty operands the original writes as exactly 0, which leave the
# Signal. split writes it for every document (an empty list when there are none); a
# shaped document adds "shaping" to it (format 3's role), and a client from before C14
# refuses format 4 either way. Formats 1-3 are read exactly as before (every walk value
# is a Signal value).
MANIFEST_FORMAT = 4
LEGACY_MANIFEST_FORMAT = 1
# What split wrote before C14, and still writes with baseline_zeros=False
PRE_C14_MANIFEST_FORMAT = 2
SHAPED_MANIFEST_FORMAT = 3
MANIFEST_FORMATS = (
    LEGACY_MANIFEST_FORMAT,
    PRE_C14_MANIFEST_FORMAT,
    SHAPED_MANIFEST_FORMAT,
    MANIFEST_FORMAT,
)
# Version of the fingerprint's definition; stored next to each fingerprint
FINGERPRINT_FORMAT = 1
OFFSET_STEP = 1024.0
# Rounding step of each written watermarked value, in page points (DECISIONS.md
# C7). A security invariant, not only a size choice: a published copy is an
# approximate decryption of the public c_sig, and its coordinates are linear
# equations in the user key whose only noise is this rounding. Steps below
# ~1e-9 pt make the key recoverable from enough leaks (TODO.md, "Key leakage").
# decimals_for(k) gives the most decimals whose step k * 10^-d is still
# >= WRITE_STEP, so that step lies in [WRITE_STEP, 10 * WRITE_STEP): the
# finest a copy is ever written with (legacy manifests: every value).
WRITE_STEP = 1e-6
# Lower bound the step must never go below (tested)
MIN_SAFE_STEP = 1e-9
# The coarsest step a copy is written with, in page points: matching an
# original that writes fewer decimals (whole numbers) adds decimals until
# k * 10^-d <= MAX_WRITE_STEP (C7; 0.6% of sigma_w added, EVALUATION.md X10)
MAX_WRITE_STEP = 1e-3
# Operator classes whose precision is matched separately (C7)
OPERATOR_CLASSES = ("Td", "Tm", "cm")

_IDENTITY = (1.0, 0.0, 0.0, 1.0)


def _mul(m: tuple, n: tuple) -> tuple:
    """Linear part of m x n in PDF's row-vector convention, as (a, b, c, d)."""
    a, b, c, d = m
    e, f, g, h = n
    return (a * e + b * g, a * f + b * h, c * e + d * g, c * f + d * h)


def _row_norms(m: tuple) -> tuple[float, float]:
    """Page-space length of a unit x and a unit y displacement through m."""
    return math.hypot(m[0], m[1]), math.hypot(m[2], m[3])


def _is_number(x) -> bool:
    return isinstance(x, (int, float, Decimal)) and not isinstance(x, bool)


def _linear(operands) -> tuple | None:
    if len(operands) != 6 or not all(_is_number(x) for x in operands):
        return None
    return tuple(float(x) for x in operands[:4])


@dataclass
class _Stream:
    """A parsed content stream and where to write it back."""

    owner: pikepdf.Object  # page dictionary or Form XObject stream
    is_page: bool
    # [operands (list), operator] or inline image objects; None in a
    # read-only walk, which keeps only its slots (_walk, keep=False)
    instructions: list | None
    page: int  # the page (0-based) whose walk reaches it (a Form at its first Do)


@dataclass(frozen=True)
class _Slot:
    stream: int  # index into the stream list
    instruction: int
    operand: int
    k: float  # operand unit -> page points
    prev: int | None  # previous slot of the same text-line chain (C8)
    operator: str  # the instruction's operator (for the fingerprint, D5)
    value: float  # the operand as read by the walk, in its own units


def _inherited(page: pikepdf.Object, key: str):
    node = page
    while node is not None:
        if key in node:
            return node[key]
        node = node.get("/Parent")
    return None


class SkippedElementWarning(UserWarning):
    """split skipped a malformed element (_walk): what it draws, if anything,
    carries no watermark."""


# The operators the walk reads (q Q BT ET cm Tm Td TD Do); a read-only walk
# keeps only these
_WALK_OPERATORS = frozenset(("q", "Q", "BT", "ET", "cm", "Tm", "Td", "TD", "Do"))


def _walk(
    pdf: pikepdf.Pdf, keep: bool = True, skipped: list[str] | None = None
) -> tuple[list[_Stream], list[_Slot]]:
    """Parse every page and Form XObject stream and locate the Signal.

    keep=False is a read-only walk: each stream's parsed instructions are
    walked in place and released once the stream is done, and only the
    slots (with their operator and value) are kept, so memory is bounded by
    the largest single content stream instead of the whole document (a
    re-distilled leak with text turned into outlines can hold millions of
    path operators). Each stream is reduced to the walk's own operators
    before any nested Form is visited, so nesting does not keep every
    ancestor's parsed stream alive (traversal audit, 2026-12-15: 40 nested
    Forms of 40,000 path operators took 771 MB). Its streams carry
    instructions = None; the slots, their order and values are the same as
    with keep=True.

    A malformed element (resources or an /XObject entry that is not a
    dictionary, a Do operand that is not a name, a Form /Matrix that is not
    six numbers) is skipped, as viewers skip what they cannot draw, and
    described in `skipped` when a list is given (traversal audit,
    2026-12-15: before, it crashed the trace)."""
    streams: list[_Stream] = []
    slots: list[_Slot] = []
    visited: set = set()
    pages_of: list[int] = []  # the page of each stream, for the notes

    def add(stream, instruction, operands, operand, op, k, prev=None):
        # k = 0 (a degenerate matrix), or a space so small that no decimal
        # step would reach WRITE_STEP (C7), leaves the value in the Syntax
        if k < WRITE_STEP:
            return None
        value = float(operands[operand])
        if not (math.isfinite(k) and math.isfinite(value * k)):
            # An operand or scale that overflows a double (a 400-digit real
            # is valid syntax; traversal audit finding 7): left in the Syntax,
            # on every side alike, and named in `skipped`
            note(
                pages_of[stream],
                f"a {op} operand or scale too large to represent (not watermarked)",
            )
            return None
        slots.append(_Slot(stream, instruction, operand, k, prev, op, value))
        return len(slots) - 1

    def note(page, what):
        if skipped is not None:
            message = f"page {page + 1}: {what}"
            if message not in skipped:
                skipped.append(message)

    def visit(owner, is_page, source, ctm, resources, page):
        # source (a page or a Form XObject) is parsed here, not by the caller,
        # so that no caller frame holds the parsed stream during the recursion
        index = len(streams)
        pages_of.append(page)
        parsed = pikepdf.parse_content_stream(source)
        if keep:
            instructions = []
            for item in parsed:
                if isinstance(item, pikepdf.ContentStreamInlineImage):
                    instructions.append(item)
                else:
                    instructions.append([list(item.operands), item.operator])
            streams.append(_Stream(owner, is_page, instructions, page))
            items = [
                (i, item[0], str(item[1]))
                for i, item in enumerate(instructions)
                if isinstance(item, list)
            ]
        else:
            streams.append(_Stream(owner, is_page, None, page))
            # only the walk's operators, with their instruction index
            items = [
                (i, item.operands, str(item.operator))
                for i, item in enumerate(parsed)
                if not isinstance(item, pikepdf.ContentStreamInlineImage)
                and str(item.operator) in _WALK_OPERATORS
            ]
        del parsed  # released before any nested Form is visited

        stack = []
        tlm = _IDENTITY  # linear part of the text line matrix
        chain = [None, None]  # last slot of the current x / y line chain
        for i, operands, op in items:
            if op in ("q", "Q", "BT", "ET", "cm", "Tm"):
                chain = [None, None]
            if op == "q":
                stack.append(ctm)
            elif op == "Q":
                if stack:
                    ctm = stack.pop()
            elif op in ("cm", "Tm"):
                lin = _linear(operands)
                if lin is None:
                    continue
                kx, ky = _row_norms(ctm)
                add(index, i, operands, 4, op, kx)
                add(index, i, operands, 5, op, ky)
                if op == "cm":
                    ctm = _mul(lin, ctm)
                else:
                    tlm = lin
            elif op == "BT":
                tlm = _IDENTITY
            elif op in ("Td", "TD"):
                if len(operands) != 2 or not all(_is_number(x) for x in operands):
                    continue
                kx, ky = _row_norms(_mul(tlm, ctm))
                last = add(index, i, operands, 0, op, kx, chain[0])
                chain[0] = last if last is not None else chain[0]
                # TD's ty also sets the leading TL reused by every later T*,
                # so it stays in the Syntax (noise there would repeat)
                if op == "Td":
                    last = add(index, i, operands, 1, op, ky, chain[1])
                    chain[1] = last if last is not None else chain[1]
            elif op == "Do" and operands and resources is not None:
                if not isinstance(resources, pikepdf.Dictionary):
                    note(page, "resources that are not a dictionary (graphics skipped)")
                    continue
                xobjects = resources.get("/XObject")
                if xobjects is not None and not isinstance(
                    xobjects, pikepdf.Dictionary
                ):
                    note(page, "an /XObject entry that is not a dictionary (skipped)")
                    continue
                if not isinstance(operands[0], pikepdf.Name):
                    note(page, f"a Do whose operand is not a name ({operands[0]!r})")
                    continue
                xobj = xobjects.get(operands[0]) if xobjects is not None else None
                if (
                    xobj is None
                    or not isinstance(xobj, pikepdf.Stream)
                    or xobj.get("/Subtype") != pikepdf.Name.Form
                ):
                    continue
                key = xobj.objgen if xobj.is_indirect else id(xobj)
                if key in visited:
                    continue
                visited.add(key)
                raw_matrix = xobj.get("/Matrix", pikepdf.Array())
                if not isinstance(raw_matrix, pikepdf.Array):
                    note(
                        page,
                        f"graphic {operands[0]} has a /Matrix that is not an array (skipped)",
                    )
                    continue
                matrix = _linear(list(raw_matrix))
                inner = _mul(matrix, ctm) if matrix is not None else ctm
                visit(
                    xobj,
                    False,
                    xobj,
                    inner,
                    xobj.get("/Resources", resources),
                    page,
                )

    for number, page in enumerate(pdf.pages):
        unit = float(page.obj.get("/UserUnit", 1))
        visit(
            page.obj,
            True,
            page,
            (unit, 0.0, 0.0, unit),
            _inherited(page.obj, "/Resources"),
            number,
        )
    return streams, slots


def _operands(streams: list[_Stream], slot: _Slot) -> list:
    return streams[slot.stream].instructions[slot.instruction][0]


def _positions(streams: list[_Stream], slots: list[_Slot]) -> list[float]:
    """Each slot's value in page points; text-line chains accumulate (C8)."""
    out: list[float] = []
    for slot in slots:
        p = float(_operands(streams, slot)[slot.operand]) * slot.k
        out.append(p + (out[slot.prev] if slot.prev is not None else 0.0))
    return out


def _exact(x):
    # pikepdf writes a Decimal through a double: rounded to 6 decimals when its
    # str() has an exponent (1E-7 -> "0", -9E-7 -> "-0.000001"), and to 15
    # significant digits. Its fixed-point text, as a raw token, is written as is.
    return pikepdf.Operator(format(x, "f")) if isinstance(x, Decimal) else x


def _write_back(pdf: pikepdf.Pdf, streams: list[_Stream]) -> None:
    for s in streams:
        instructions = [
            ([_exact(x) for x in item[0]], item[1]) if isinstance(item, list) else item
            for item in s.instructions
        ]
        data = pikepdf.unparse_content_stream(instructions)
        if s.is_page:
            s.owner.Contents = pdf.make_stream(data)
        else:
            s.owner.write(data)


# How a copy keeps the original's file-level properties (DECISIONS.md C11).
# qpdf always writes "%PDF-<version>\n%\xbf\xf7\xa2\xfe\n"
_QPDF_COMMENT = b"\n%\xbf\xf7\xa2\xfe\n"
# The original's header line and its comment line, if any. The header line
# may carry a short text after the version, but no PDF delimiter (nothing that
# could be the start of an object); both lines are bounded
_HEADER = re.compile(
    rb"%PDF-(\d\.\d)[^\r\n%<>\[\]()/{}]{0,64}(?:\r\n|\r|\n)"
    rb"(?:%[^\r\n]{0,128}(?:\r\n|\r|\n))?"
)
# The zlib level tried first (zlib's default, the most common), and the level
# written for each FLEVEL of a stream that no level reproduces exactly
_LEVELS = (6, 1, 9, 2, 3, 4, 5, 7, 8)
_FLEVEL_LEVEL = (1, 5, 6, 9)
# Streams decoded to more than this are not recompressed to find their level
_LEVEL_PROBE_MAX = 1 << 20


@dataclass(frozen=True)
class _FileProfile:
    """The input file's properties that a rewrite keeps (C11)."""

    version: str
    extension_level: int
    header: bytes | None  # header and comment lines, when a rewrite can keep them
    id2: bytes | None  # second /ID string, when 16 bytes (as qpdf writes it)
    linearized: bool
    zlib_level: int  # -1: zlib's default


def _flate_level(raw: bytes, data: bytes) -> int | None:
    if len(raw) < 2:
        return None
    if len(data) <= _LEVEL_PROBE_MAX:
        for level in _LEVELS:
            if zlib.compress(data, level) == raw:
                return level
    return _FLEVEL_LEVEL[raw[1] >> 6]


def _zlib_level(streams: list[_Stream]) -> int:
    """The zlib level of the first Flate content stream the walk parsed (the
    streams a rewrite replaces): the level that reproduces it exactly, else
    one with the same FLEVEL bits of its zlib header; -1 if there is none."""
    for s in streams:
        contents = s.owner.get("/Contents") if s.is_page else s.owner
        parts = contents if isinstance(contents, pikepdf.Array) else [contents]
        for part in parts:
            if not isinstance(part, pikepdf.Stream):
                continue
            if (
                part.get("/Filter")
                not in (
                    pikepdf.Name.FlateDecode,
                    pikepdf.Array([pikepdf.Name.FlateDecode]),
                )
                or part.get("/DecodeParms") is not None
            ):
                continue
            try:
                level = _flate_level(part.read_raw_bytes(), part.read_bytes())
            except pikepdf.PdfError:
                continue
            if level is not None:
                return level
    return -1


def _profile(
    pdf: pikepdf.Pdf, pdf_bytes: bytes, streams: list[_Stream]
) -> _FileProfile:
    """What _save keeps of the input file; call it before _write_back."""
    version = pdf.pdf_version
    header = None
    m = _HEADER.match(pdf_bytes)
    # The header is overwritten in place in a region of qpdf's of the same
    # length, so it needs at least the length of qpdf's own (a bare
    # "%PDF-1.4\n" keeps qpdf's comment line); the padding goes into the
    # version string, which also lands in /Extensions when there is an
    # extension level. A header line holding "obj" may run into an object.
    if (
        m
        and m.group(1).decode() == version
        and pdf.extension_level == 0
        and b"obj" not in m.group(0)
        and m.end() >= len(b"%PDF-") + len(version) + len(_QPDF_COMMENT)
    ):
        header = m.group(0)
    id2 = None
    ids = pdf.trailer.get("/ID")
    if isinstance(ids, pikepdf.Array) and len(ids) == 2:
        try:
            second = bytes(ids[1])
        except (TypeError, ValueError):
            second = b""
        if len(second) == 16:
            id2 = second
    return _FileProfile(
        version,
        pdf.extension_level,
        header,
        id2,
        pdf.is_linearized,
        _zlib_level(streams),
    )


def _save(pdf: pikepdf.Pdf, profile: _FileProfile) -> bytes:
    """Write the PDF as qpdf does (only the latest, reachable objects: a
    security invariant, C11), keeping the input's version, header comment,
    /ID, linearization and zlib level (profile)."""
    version = profile.version
    if profile.header is not None:
        pad = len(profile.header) - len(b"%PDF-") - len(version) - len(_QPDF_COMMENT)
        version += "X" * pad
    out = io.BytesIO()
    pikepdf.settings.set_flate_compression_level(profile.zlib_level)
    try:
        # deterministic_id: without an original /ID to keep, the /ID is a
        # hash of the content instead of qpdf's default, which mixes in the
        # current time; a time-based /ID would tell anyone holding a copy when
        # it was decrypted (coverage review, 2026-10-23) and makes identical
        # inputs give different files. qpdf keeps the input's first /ID
        # string; the second is restored below. fix_metadata_version off:
        # the version is the original's, so its XMP stays as written.
        # compress_streams stays on: off, qpdf would also leave its object
        # and cross-reference streams uncompressed (and qpdf replaces ASCII
        # filters by Flate either way; TODO.md)
        pdf.save(
            out,
            force_version=(version, profile.extension_level),
            deterministic_id=True,
            linearize=profile.linearized,
            compress_streams=True,
            preserve_pdfa=True,
            fix_metadata_version=False,
        )
    finally:
        pikepdf.settings.set_flate_compression_level(-1)
    data = out.getvalue()
    if profile.header is not None:
        expected = b"%PDF-" + version.encode() + _QPDF_COMMENT
        if data.startswith(expected):  # same length: no offset moves
            data = profile.header + data[len(expected) :]
    if profile.id2 is not None:
        ids = pdf.trailer.get("/ID")
        first = bytes(ids[0]).hex().encode() if ids is not None else None
        m = re.search(
            rb"/ID ?\[ ?<" + (first or rb"[0-9a-f]*") + rb"> ?<([0-9a-f]{32})>", data
        )
        if m:  # every copy of the trailer (linearized files have two)
            data = data.replace(
                b"<" + m.group(1) + b">", b"<" + profile.id2.hex().encode() + b">"
            )
    return data


def _offset(p: float) -> float:
    return OFFSET_STEP * round(p / OFFSET_STEP) if abs(p) > OFFSET_STEP else 0.0


def decimals_for(k: float) -> int:
    """Decimals for an operand with unit k >= WRITE_STEP: the step k * 10^-d is
    the smallest one >= WRITE_STEP (C7)."""
    return math.floor(math.log10(k / WRITE_STEP) + 1e-9)


def format_operand(x: float, decimals: int) -> Decimal:
    """x rounded to `decimals` decimals, as the number written into the PDF:
    no trailing zeros in the fraction, and no "-0". With more decimals than
    decimals_for(k) it writes finer than the C7 step: only for tests and
    attack experiments, never for a copy that will be published."""
    text = f"{x:.{decimals}f}"
    if "." in text:  # drop trailing zeros of the fraction only
        text = text.rstrip("0").rstrip(".")
    return Decimal("0" if text == "-0" else text)


def operator_class(operator: str) -> str:
    """The class whose precision a copy matches (C7): "Td" for Td and TD,
    otherwise the operator itself ("Tm" or "cm")."""
    return "Td" if operator in ("Td", "TD") else operator


def written_decimals(written: Decimal | int) -> int:
    """Decimals of a number as written in the file: the digits after the
    point, trailing zeros included (pikepdf keeps them); 0 for an integer."""
    if not isinstance(written, Decimal):
        return 0
    return max(0, -written.as_tuple().exponent)


def class_decimals(values) -> dict[str, int]:
    """The most decimals the given SignalValues write, per operator class
    (only the classes present): what split records in the manifest (C7)."""
    out: dict[str, int] = {}
    for v in values:
        c = operator_class(v.operator)
        out[c] = max(out.get(c, 0), written_decimals(v.written))
    return out


def matched_decimals(k: float, decimals: int) -> int:
    """Decimals a copy writes for a value with unit k >= WRITE_STEP in a class
    whose original writes `decimals` (C7): that many, but at least enough for
    a step k 10^-d <= MAX_WRITE_STEP and at most decimals_for(k), so the step
    is never finer than the C7 step."""
    coarsest = math.ceil(math.log10(k / MAX_WRITE_STEP) - 1e-9)
    return min(max(decimals, coarsest), decimals_for(k))


def _manifest_decimals(manifest: dict) -> dict[str, int] | None:
    """The manifest's decimals per class, or None for a legacy manifest."""
    if manifest.get("format") == LEGACY_MANIFEST_FORMAT:
        return None
    entries = manifest.get("decimals")
    if not isinstance(entries, dict):
        raise ValueError("malformed Signal manifest: decimals must be a mapping")
    for c, d in entries.items():
        if c not in OPERATOR_CLASSES:
            raise ValueError(f"malformed Signal manifest: unknown class {c!r}")
        if isinstance(d, bool) or not isinstance(d, int) or d < 0:
            raise ValueError(
                f"malformed Signal manifest decimals {c!r}: {d!r} is not a "
                "non-negative integer"
            )
    return entries


def _slot_decimals(
    manifest: dict, streams: list[_Stream], slots: list[_Slot]
) -> list[int] | None:
    """Each slot's written decimals under the manifest's rule (C7), or None
    for a legacy manifest (decimals_for(k), without error feedback)."""
    decimals = _manifest_decimals(manifest)
    if decimals is None:
        return None
    out = []
    for slot in slots:
        c = operator_class(str(streams[slot.stream].instructions[slot.instruction][1]))
        if c not in decimals:
            raise ValueError(f"malformed Signal manifest: no decimals for {c} values")
        out.append(matched_decimals(slot.k, decimals[c]))
    return out


def _baseline_zeros(manifest: dict) -> list[int]:
    """The manifest's baseline zeros (C14): walk indices, ascending; [] for the
    formats before 4, whose Signal is every walk value."""
    if manifest.get("format") != MANIFEST_FORMAT:
        if "baseline_zeros" in manifest:
            raise ValueError(
                "malformed Signal manifest: baseline_zeros in a format before 4"
            )
        return []
    zeros = manifest.get("baseline_zeros")
    if not isinstance(zeros, list) or any(
        isinstance(i, bool) or not isinstance(i, int) for i in zeros
    ):
        raise ValueError(
            "malformed Signal manifest: baseline_zeros must be a list of integers"
        )
    if (zeros and zeros[0] < 0) or any(b <= a for a, b in zip(zeros, zeros[1:])):
        raise ValueError(
            "malformed Signal manifest: baseline_zeros must be ascending walk indices"
        )
    return zeros


def _signal_map(manifest: dict, walk_count: int) -> tuple[list[int], list[float]]:
    """(the walk index of each Signal value, its coarse offset o (C3)) for a
    walk of walk_count values. Checks the format and the structure."""
    fmt = manifest.get("format")
    if isinstance(fmt, bool) or fmt not in MANIFEST_FORMATS:
        raise ValueError("unsupported Signal manifest format")
    zeros = _baseline_zeros(manifest)
    count = walk_count - len(zeros)
    if manifest.get("count") != count or (zeros and zeros[-1] >= walk_count):
        raise ValueError(
            f"document structure does not match: {count} layout values found, "
            f"{manifest.get('count')} expected"
        )
    excluded = set(zeros)
    kept = [i for i in range(walk_count) if i not in excluded]
    return kept, _offsets(manifest, count)


def _check_zeros(streams: list[_Stream], slots: list[_Slot], kept: list[int]) -> None:
    """Every baseline zero of the manifest is a Td ty operand of this walk (C14)."""
    in_signal = set(kept)
    for i, slot in enumerate(slots):
        if i in in_signal:
            continue
        operator = str(streams[slot.stream].instructions[slot.instruction][1])
        if operator != "Td" or slot.operand != 1:
            raise ValueError(
                f"malformed Signal manifest: baseline zero {i} is not a Td ty operand"
            )


def _signal_chains(prev: list[int | None], kept: list[int]) -> list[int | None]:
    """The chains (C8) of the Signal values: each one's predecessor is its
    nearest chain ancestor that is a Signal value (a baseline zero adds
    nothing to the position, C14), as a Signal index, or None."""
    index = {w: j for j, w in enumerate(kept)}
    nearest: list[int | None] = []  # the nearest Signal value at or before each
    for w, q in enumerate(prev):
        if w in index:
            nearest.append(w)
        else:
            nearest.append(nearest[q] if q is not None else None)
    out: list[int | None] = []
    for w in kept:
        q = prev[w]
        a = nearest[q] if q is not None else None
        out.append(index[a] if a is not None else None)
    return out


def signal_slots(manifest: dict) -> list[int]:
    """For each Signal value of a document, its index in the walk (the index
    of signal_values): every walk index, except the baseline zeros of a
    format-4 manifest (C14)."""
    count = manifest.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise ValueError("malformed Signal manifest: count must be an integer")
    return _signal_map(manifest, count + len(_baseline_zeros(manifest)))[0]


def walk_count(manifest: dict) -> int:
    """The number of walk values of a document: its M Signal values plus its
    baseline zeros (C14). A leak read with `read` has this many positions when
    its content streams keep the original's structure, so identification
    (D16) compares a leak with each stored document on this count, not on M."""
    count = manifest.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise ValueError("malformed Signal manifest: count must be an integer")
    return count + len(_baseline_zeros(manifest))


def _offsets(manifest: dict, count: int) -> list[float]:
    """The coarse offset (C3) of each of the manifest's `count` Signal values."""
    entries = manifest.get("offsets", {})
    if not isinstance(entries, dict):
        raise ValueError("malformed Signal manifest: offsets must be a mapping")
    offsets = [0.0] * count
    for index, o in entries.items():
        # A JSON number only: not a string (float() would parse "nan"), not a
        # boolean (an int to Python), and finite (json reads 1e400 as inf); a
        # non-finite offset would make inject write an unreadable operand
        if isinstance(o, bool) or not isinstance(o, (int, float)):
            raise ValueError(
                f"malformed Signal manifest offset {index!r}: {o!r} is not a number"
            )
        try:
            i, value = int(index), float(o)
        except (TypeError, ValueError, OverflowError) as e:
            raise ValueError(f"malformed Signal manifest offset {index!r}") from e
        if not math.isfinite(value):
            raise ValueError(
                f"malformed Signal manifest offset {index!r}: {o!r} is not finite"
            )
        if not 0 <= i < count:
            raise ValueError(
                f"malformed Signal manifest: offset index {i} outside 0..{count - 1}"
            )
        offsets[i] = value
    return offsets


def _fingerprint(streams: list[_Stream], slots: list[_Slot]) -> str:
    """SHA-256 (hex) of the walk's shape: for each slot in order, its stream
    index, operator, operand index, unit k and chain link. Nothing else in the
    file enters it: no operand values (the watermark lives there), no
    instruction positions (an inserted no-op must not change it)."""
    h = hashlib.sha256()
    for slot in slots:
        prev = "-" if slot.prev is None else slot.prev
        h.update(
            f"{slot.stream} {slot.operator} {slot.operand} {slot.k:.9g} {prev}\n".encode()
        )
    return h.hexdigest()


def _read_positions(slots: list[_Slot]) -> list[float]:
    """_positions from the slots alone (a read-only walk): the values the
    walk read, so equal to _positions on the unmodified streams."""
    out: list[float] = []
    for slot in slots:
        p = slot.value * slot.k
        out.append(p + (out[slot.prev] if slot.prev is not None else 0.0))
    return out


def fingerprint(pdf_bytes: bytes) -> str:
    """The structural fingerprint of a PDF (format FINGERPRINT_FORMAT)."""
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        return _fingerprint(*_walk(pdf, keep=False))


@dataclass(frozen=True)
class Layout:
    """What the tracer needs from a leaked PDF, from a single walk."""

    fingerprint: str
    positions: list[float]  # each walk value in page points (no coarse offsets)
    chains: list[int | None]  # as chains(), over the walk
    # Malformed elements the walk skipped, one description each (_walk)
    skipped: tuple[str, ...] = ()

    def signal(self, manifest: dict) -> list[float]:
        """The Signal (p - o per value) for a stored document's manifest: the
        walk's positions as rendered, without the baseline zeros (C14)."""
        kept, offsets = _signal_map(manifest, len(self.positions))
        return [self.positions[w] - o for w, o in zip(kept, offsets)]

    def signal_chains(self, manifest: dict) -> list[int | None]:
        """Each Signal value's chain predecessor (C8) as a Signal index, the
        baseline zeros skipped (C14); equal to `chains` before format 4."""
        kept, _ = _signal_map(manifest, len(self.positions))
        return _signal_chains(self.chains, kept)


def read(pdf_bytes: bytes) -> Layout:
    """Fingerprint, positions and chains of a PDF, parsing it once."""
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        skipped: list[str] = []
        streams, slots = _walk(pdf, keep=False, skipped=skipped)
        return Layout(
            _fingerprint(streams, slots),
            _read_positions(slots),
            [slot.prev for slot in slots],
            tuple(skipped),
        )


def _is_baseline_zero(streams: list[_Stream], slot: _Slot) -> bool:
    """A Td ty the original writes as exactly 0 (C14; TD's ty is never a
    Signal value)."""
    operator = str(streams[slot.stream].instructions[slot.instruction][1])
    return operator == "Td" and slot.operand == 1 and _operands(streams, slot)[1] == 0


def split(pdf_bytes: bytes, *, baseline_zeros: bool = True):
    """Split a PDF into (syntax_pdf, manifest, signal).

    syntax_pdf has every operand the walk visits replaced by 0; signal is the
    list of normalized values p - o, and manifest records their count, the
    coarse offsets o (C3), the decimals the original writes per operator class
    (C7), which every copy is written with, and the baseline zeros (C14): the
    Td ty operands written as exactly 0, which keep their 0 in every copy and
    are not in the Signal (format 4).

    baseline_zeros=False gives the manifest of format 2 and the Signal of
    every walk value, as split did before C14: for the tests of payloads
    from that time only (the broadcaster and every study use the default).
    """
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        skipped: list[str] = []
        streams, slots = _walk(pdf, skipped=skipped)
        for what in skipped:
            warnings.warn(
                SkippedElementWarning(f"unreadable element, not watermarked: {what}"),
                stacklevel=2,
            )
        profile = _profile(pdf, pdf_bytes, streams)
        zeros = (
            [i for i, slot in enumerate(slots) if _is_baseline_zero(streams, slot)]
            if baseline_zeros
            else []
        )
        excluded = set(zeros)
        signal: list[float] = []
        offsets: dict[str, float] = {}
        for i, p in enumerate(_positions(streams, slots)):
            if i in excluded:
                continue
            o = _offset(p)
            if o:
                offsets[str(len(signal))] = o
            signal.append(p - o)
        decimals = class_decimals(_signal_values(streams, slots))
        for slot in slots:
            _operands(streams, slot)[slot.operand] = 0
        _write_back(pdf, streams)
        manifest = {
            "format": MANIFEST_FORMAT if baseline_zeros else PRE_C14_MANIFEST_FORMAT,
            "count": len(signal),
            "offsets": offsets,
            "decimals": decimals,
        }
        if baseline_zeros:
            manifest["baseline_zeros"] = zeros
        return _save(pdf, profile), manifest, signal


def _encode(
    slots: list[_Slot], targets: list[float | None], decimals: list[int] | None
) -> list[Decimal | int]:
    """The operands that write `targets` (page-point positions, chains
    accumulated as C8 reads them). With per-slot decimals (C7), each chained
    operand is the difference from the previous position as it will be read
    back (error feedback), so every position is within half a step of its
    target at any chain depth. With None (a legacy manifest), each operand is
    the difference of the targets with decimals_for(k), as before 2026-10-27.
    A target None is a baseline zero (C14): written 0, its position is its
    predecessor's as read back, so the feedback passes through it."""
    out: list[Decimal | int] = []
    read_back: list[float] = []
    for n, (slot, p) in enumerate(zip(slots, targets)):
        if p is None:
            out.append(0)
            read_back.append(read_back[slot.prev] if slot.prev is not None else 0.0)
            continue
        if decimals is None:
            base = targets[slot.prev] if slot.prev is not None else 0.0
            d = decimals_for(slot.k)
        else:
            base = read_back[slot.prev] if slot.prev is not None else 0.0
            d = decimals[n]
        operand = (p - base) / slot.k
        # As in rewrite_signal (C10): a non-finite operand would be written
        # as a token that makes the instruction unreadable, and the value
        # would silently drop out of the Signal
        if not math.isfinite(operand):
            raise ValueError(f"Signal value {n}: {p} is not finite")
        x = format_operand(operand, d)
        out.append(x)
        # The reader's own arithmetic (_positions)
        prev = read_back[slot.prev] if slot.prev is not None else 0.0
        read_back.append(float(x) * slot.k + prev)
    return out


def inject(syntax_pdf: bytes, manifest: dict, signal: list[float]) -> bytes:
    """Write decrypted (watermarked) Signal values back into a PDF with the
    same structure (the Syntax PDF, or another copy of the document), with
    the manifest's written precision and error feedback along text-line
    chains (C7; a legacy manifest: the C7 step, no feedback). The manifest's
    baseline zeros (C14) are written as 0."""
    with pikepdf.open(io.BytesIO(syntax_pdf)) as pdf:
        streams, slots = _walk(pdf)
        profile = _profile(pdf, syntax_pdf, streams)
        kept, offsets = _signal_map(manifest, len(slots))
        _check_zeros(streams, slots, kept)
        if len(signal) != len(kept):
            raise ValueError(
                f"{len(signal)} Signal values for {len(kept)} layout slots"
            )
        for n, v in enumerate(signal):
            if not math.isfinite(v):
                raise ValueError(f"Signal value {n}: {v} is not finite")
        positions: list[float | None] = [None] * len(slots)
        for w, p, o in zip(kept, signal, offsets):
            positions[w] = p + o
        operands = _encode(slots, positions, _slot_decimals(manifest, streams, slots))
        for slot, x in zip(slots, operands):
            _operands(streams, slot)[slot.operand] = x
        _write_back(pdf, streams)
        return _save(pdf, profile)


def extract(pdf_bytes: bytes, manifest: dict) -> list[float]:
    """Read the Signal (p - o per value) back out of a decrypted or leaked PDF
    (without the manifest's baseline zeros, C14)."""
    return read(pdf_bytes).signal(manifest)


def chains(pdf_bytes: bytes) -> list[int | None]:
    """For each walk value (as signal_values), the index of the previous
    value of its text-line chain (C8), or None for a chain anchor or a matrix
    value. The PDF's own operands are the differences along these chains.
    The Signal's own chains skip a format-4 manifest's baseline zeros (C14):
    Layout.signal_chains."""
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        return [slot.prev for slot in _walk(pdf, keep=False)[1]]


def count(pdf_bytes: bytes) -> int:
    """Number of values the traversal finds in a PDF: the Signal's M, plus
    the baseline zeros of a format-4 manifest (C14)."""
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        return len(_walk(pdf, keep=False)[1])


@dataclass(frozen=True)
class SignalValue:
    """One value of a PDF as the traversal finds it: a Signal value, or a
    baseline zero that a format-4 manifest leaves out of the Signal (C14;
    signal_slots gives the Signal's walk indices)."""

    index: int  # position in the walk, 0..count-1 (the Signal index before C14)
    operator: str  # "cm", "Tm", "Td" or "TD"
    position: int  # operand of the instruction: 4, 5 (e, f) or 0, 1 (tx, ty)
    k: float  # operand unit -> page points (C2)
    prev: int | None  # previous value of its text-line chain (C8), or None
    written: Decimal  # the number exactly as written in the file
    value: float  # the same number as a float, in its own unit
    point: float  # the value in page points, chains accumulated (C8)
    page: int  # the page (0-based) whose walk reaches it (a Form XObject: its first Do)


def _signal_values(streams: list[_Stream], slots: list[_Slot]) -> list[SignalValue]:
    out = []
    for index, (slot, point) in enumerate(zip(slots, _positions(streams, slots))):
        operand = _operands(streams, slot)[slot.operand]
        # pikepdf parses reals as Decimal and integers as int
        written = operand if isinstance(operand, Decimal) else Decimal(operand)
        operator = str(streams[slot.stream].instructions[slot.instruction][1])
        out.append(
            SignalValue(
                index,
                operator,
                slot.operand,
                slot.k,
                slot.prev,
                written,
                float(written),
                point,
                streams[slot.stream].page,
            )
        )
    return out


def signal_values(pdf_bytes: bytes) -> list[SignalValue]:
    """Every value the walk visits in a PDF, in walk order (the baseline
    zeros included, C14). Read-only."""
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        return _signal_values(*_walk(pdf))


def rewrite_signal(
    pdf_bytes: bytes,
    fn: Callable[[SignalValue], float | Decimal | None],
    manifest: dict | None = None,
) -> bytes:
    """A copy of the PDF in which each Signal operand is replaced by fn(value).

    fn is called once per value of signal_values (a format-4 manifest's
    baseline zeros included, C14: an attacker can edit them too), in walk
    order, with the values of the original PDF (all computed before any
    change, so a text-line chain's point does not follow earlier
    replacements). It returns None to keep the
    operand, a float for a new operand value in the operand's own unit (not
    page points), or a Decimal, written exactly as given.

    How a float is written depends on `manifest` (the document's Signal
    manifest; C7, C10): with one of the current format, as inject writes a
    decrypted copy of that document, with the manifest's decimals per
    operator class and error feedback along text-line chains (each float
    operand also absorbs the rounding carried from the earlier values of its
    chain, so every position is within half a step of the one the returned
    operands describe; a kept or Decimal operand passes the carry on).
    Without a manifest, or with a legacy one, with decimals_for(k) (the C7
    step) and no feedback. So an attack built on this edits a PDF exactly as
    the client writes it. A Decimal (or a float formatted finer by the
    caller) can be written finer than the C7 step: this is for tests and
    attack experiments, never for a copy that will be published (the client
    writes through inject). A value that is not finite raises ValueError,
    since the instruction would become unreadable and drop out of the Signal.
    """
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        streams, slots = _walk(pdf)
        profile = _profile(pdf, pdf_bytes, streams)
        decimals = None
        if manifest is not None:
            # format and structure (the baseline zeros are rewritten like
            # any other walk value: fn decides)
            _check_zeros(streams, slots, _signal_map(manifest, len(slots))[0])
            decimals = _slot_decimals(manifest, streams, slots)
        carry: list[float] = []  # intended - read-back position, pt (feedback)
        for slot, v in zip(slots, _signal_values(streams, slots)):
            before = carry[slot.prev] if slot.prev is not None else 0.0
            x = fn(v)
            if x is None:
                carry.append(before)
                continue
            if isinstance(x, Decimal):
                if not x.is_finite():
                    raise ValueError(f"Signal value {v.index}: {x} is not finite")
                carry.append(before)
            else:
                x = float(x)
                if not math.isfinite(x):
                    raise ValueError(f"Signal value {v.index}: {x} is not finite")
                if decimals is None:
                    x = format_operand(x, decimals_for(slot.k))
                    carry.append(0.0)
                else:
                    intended = x
                    x = format_operand(intended + before / slot.k, decimals[v.index])
                    carry.append(before + (intended - float(x)) * slot.k)
            _operands(streams, slot)[slot.operand] = x
        _write_back(pdf, streams)
        return _save(pdf, profile)


def dump_manifest(manifest: dict) -> bytes:
    return json.dumps(manifest, sort_keys=True).encode()


def load_manifest(data: bytes) -> dict:
    try:
        manifest = json.loads(data)
    except (ValueError, UnicodeDecodeError) as e:
        raise ValueError("malformed Signal manifest") from e
    if not isinstance(manifest, dict):
        raise ValueError("malformed Signal manifest")
    return manifest


# Slot shapes (DECISIONS.md D18): what the tracer aligns a partial leak with
# when no stored fingerprint matches it (a truncated copy, a page deleted or
# inserted). Format of shape.json in the store.
SHAPE_FORMAT = 1


def _shapes(slots: list[_Slot], streams: list[_Stream]) -> dict:
    """The walk's slots as streams of tokens: one stream per maximal run of
    consecutive slots from one content stream (a page drawing a Form XObject
    splits around it), in slot order. A token is _fingerprint's line with the
    chain link written as the distance back to the predecessor ("-" for none),
    so deleting earlier content does not change it."""
    out: list[dict] = []
    tokens: list[str] = []
    current = None
    for n, slot in enumerate(slots):
        if slot.stream != current and tokens:
            out.append(tokens)
            tokens = []
        current = slot.stream
        operator = slot.operator  # recorded by both walks
        link = "-" if slot.prev is None else n - slot.prev
        tokens.append(f"{operator} {slot.operand} {slot.k:.9g} {link}")
    if tokens:
        out.append(tokens)
    return {
        "format": SHAPE_FORMAT,
        "streams": [
            {"hash": hashlib.sha256("\n".join(t).encode()).hexdigest(), "tokens": t}
            for t in out
        ],
    }


def shapes(pdf_bytes: bytes) -> dict:
    """The slot shapes of a PDF (format SHAPE_FORMAT): {"format", "streams":
    [{"hash", "tokens"}, ...]}. Concatenated, the tokens are the Signal's
    values in walk order; like the fingerprint, they hold no operand value, so
    the original, its Syntax PDF and every copy have the same shapes."""
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        # The read-only walk, as signal.read: a leak can hold millions of
        # path operators (text turned into outlines), which keep=True keeps
        streams, slots = _walk(pdf, keep=False)
        return _shapes(slots, streams)


def dump_shapes(shapes: dict) -> bytes:
    return json.dumps(shapes, separators=(",", ":")).encode()


def manifest_offsets(manifest: dict) -> list[float]:
    """The coarse offset (C3) of each of the manifest's values, by index."""
    return _offsets(manifest, manifest.get("count"))
