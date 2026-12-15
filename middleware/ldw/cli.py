"""The `ldw` command line: broadcaster, client and tracer operations."""

from __future__ import annotations

import argparse
import json
import os
import sys
import warnings
from pathlib import Path

from ldw_engine import Engine
from . import shaping
from .broadcast import (
    ShapingWithDitherWarning,
    UntraceableDocumentWarning,
    encrypt_document,
)
from .client import decrypt_document
from .payload import Payload
from .store import Store, _write_private
from .trace import NoAccusation, trace_document


# Below this ring size encryption is under 128 bits at the 58-bit modulus
# (DECISIONS.md A22: 239 bits at 4,096, 93 at 2,048)
MIN_SECURE_N = 4096


def _init(args) -> None:
    config = {"N": args.n}
    if args.n < MIN_SECURE_N:
        print(
            f"ldw: warning: N = {args.n} is below {MIN_SECURE_N}: encryption is "
            "under 128 bits (about 93 bits at N = 2048; DECISIONS.md A22). Use "
            "it for tests only.",
            file=sys.stderr,
        )
    if args.n != Engine().config["N"] or args.calibrate:
        print(f"Calibrating the scale for N = {args.n}...", file=sys.stderr)
        config["scale"] = Engine.calibrate_scale(N=args.n)
    store = Store.create(args.store, config)
    print(f"Created store {store.path} with {store.config}")


def _add_user(args) -> None:
    store = Store(args.store)
    output = Path(args.output) if args.output else None
    # Checked before the key is generated, so a taken path adds no user
    if output is not None and os.path.lexists(output):
        raise ValueError(f"{output} exists; a credential is never overwritten")
    credential = store.add_user(args.user_id)
    if output is None:
        print(f"User {args.user_id} added")
        return
    try:
        # 0600, exclusive, never through a symlink: it is the user's secret key
        _write_private(output, credential)
    except OSError as e:
        raise ValueError(
            f"user {args.user_id} was added, but its credential could not be "
            f"written to {output} ({e}); the store keeps a copy in "
            f"users/{args.user_id}.key"
        ) from e
    print(f"User {args.user_id}: credential written to {output} (mode 0600)")
    print(
        "It is the user's secret key: deliver it over a confidential, "
        "authenticated channel, then delete this copy."
    )


_OURS = (UntraceableDocumentWarning, ShapingWithDitherWarning)


def _shape_option(args) -> str | dict | None:
    """--shape: the default map; --shape-map FILE: a JSON map {class: pt RMS}."""
    if args.shape_map is None:
        return shaping.DEFAULT_MAP if args.shape else None
    try:
        custom = json.loads(Path(args.shape_map).read_text())
    except json.JSONDecodeError as e:
        raise ValueError(f"{args.shape_map}: not a JSON shaping map ({e})") from e
    if not isinstance(custom, dict):
        raise ValueError(f"{args.shape_map}: a shaping map is a JSON object")
    return custom


def _encrypt(args) -> None:
    source = Path(args.pdf)
    shape = _shape_option(args)
    with warnings.catch_warnings(record=True) as caught:
        for category in _OURS:
            warnings.simplefilter("always", category)
        payload = encrypt_document(
            Store(args.store),
            source.read_bytes(),
            source.name,
            dither=args.dither,
            shape=shape,
        )
    for w in caught:
        if issubclass(w.category, _OURS):
            print(f"ldw: warning: {w.message}", file=sys.stderr)
        else:  # not ours: show it as Python would have
            warnings.warn_explicit(w.message, w.category, w.filename, w.lineno)
    Path(args.output).write_bytes(payload.to_bytes())
    print(f"Document {payload.doc_id.hex}: payload written to {args.output}")
    if shape is not None:
        name = shape if isinstance(shape, str) else "custom"
        print(
            f"Shaped with the {name} map: copies show a larger watermark where the "
            "layout hides it, and resist rounding better; an uneven map also "
            "lowers the coalition size that can be traced (DECISIONS.md C13)"
        )


def _decrypt(args) -> None:
    payload = Payload.from_bytes(Path(args.payload).read_bytes())
    pdf = decrypt_document(payload, Path(args.key).read_bytes())
    Path(args.output).write_bytes(pdf)
    print(f"Decrypted PDF written to {args.output}")


_UNTRACEABLE = (
    "This leak cannot accuse anyone: every threshold is at least 1, the score "
    "of a single leaker (too few values, or too much noise added to the copy)."
)


_STAGE = {
    "doc-id": "Named with --doc-id",
    "structure": "Identified by its structure (the exact match of its content "
    "streams)",
    "values": "Identified by its values (its structure changed)",
    "aligned": "Identified by aligning its values (D18)",
}
_METHOD = {
    "layout": "Identified by its layout (page sizes and text positions)",
    "render": "Identified by its rendered pages",
}


def _document(store: Store, doc_id: str) -> str:
    name = store.documents().get(doc_id, {}).get("name")
    return f"{doc_id} ({name})" if name else doc_id


def _identified(store: Store, ident, traced: str | None) -> None:
    """The identification lines: how the accusing trace's document was
    identified, or, without an accusation, the document the opt-in method
    names and whether the copy's structure was rewritten (not traceable
    yet)."""
    if ident is None:
        return
    doc = ident.document
    how = "layout" if ident.method == "layout" else "rendered pages"
    if ident.small_match and ident.stage is None:
        print(
            f"Its structure matches {', '.join(ident.small_match)}, but with "
            f"fewer than {ident.min_values:.0f} layout values (the tracing "
            "floor) a structure match does not identify a document."
        )

    def score(d: str) -> str:
        return f"score {ident.scores[d]:.2f}"

    if ident.stage is not None:
        named = f" as {_document(store, doc)}" if traced is None else ""
        print(f"{_STAGE[ident.stage]}{named}.")
    elif doc is not None and doc in ident.restructured:
        print(
            f"{_METHOD[ident.method]} as {_document(store, doc)} "
            f"({score(doc)}), but the copy's structure differs from the stored "
            "one (re-distilled: its content streams rewritten, e.g. by printing "
            "to PDF; it was not traced against that document): its layout values no longer "
            "line up with the stored ones, and tracing such copies is not "
            "implemented yet."
        )
    elif doc is not None and doc in ident.traced:
        # A plausible document is traced too (D16), on the values that line
        # up with it; below the tracing floor that could never accuse
        k = ident.agreements.get(doc, 0)
        low = (
            " Fewer than the tracing floor line up: the copy was probably "
            "re-distilled (its content streams rewritten, e.g. by printing to "
            "PDF), and tracing such copies is not implemented yet."
            if ident.min_values is not None and k < ident.min_values
            else ""
        )
        print(
            f"{_METHOD[ident.method]} as {_document(store, doc)} ({score(doc)}); "
            f"traced on the {k} of its values that line up with the copy.{low}"
        )
    elif doc is not None:
        print(f"Its {how} is closest to {_document(store, doc)} ({score(doc)}).")
    rest = [d for d in ident.plausible if d != doc][:5]
    if rest and doc is not None and doc in ident.restructured:
        listed = ", ".join(f"{d} ({ident.scores[d]:.2f})" for d in rest)
        print(f"Other documents with a similar {how}: {listed}.")


def _trace(args) -> None:
    store = Store(args.store)
    result = trace_document(
        store,
        Path(args.pdf).read_bytes(),
        doc_id=args.doc_id,
        epsilon=args.epsilon,
        method=args.identify,
    )
    bound = f"P[any innocent user accused] <= {args.epsilon}, whatever the leakers did"
    if isinstance(result, NoAccusation):
        if not result.results:
            _identified(store, result.identification, None)
            print("No user accused.")
            return
        if any(r.aligned is not None for r in result.results.values()):
            print(
                f"Part of the file aligns with {len(result.candidates)} stored "
                f"documents ({', '.join(result.candidates)}); traced against each."
            )
        else:
            print(
                f"The file matches {len(result.candidates)} stored documents by "
                f"its number of layout values ({', '.join(result.candidates)}); "
                "traced against each."
            )
        _identified(store, result.identification, None)
        print(bound)
        print("No user accused.")
        if all(r.untraceable for r in result.results.values()):
            print(_UNTRACEABLE)
        return
    print(
        f"Document {_document(store, result.doc_id)}, {result.coordinates} layout values"
    )
    _identified(store, result.identification, result.doc_id)
    if result.aligned is not None:
        print(
            "Traced on the values aligned with it (part of the document is "
            f"missing, changed or inserted): {result.aligned} of "
            f"{result.coordinates} values"
        )
    if result.shaping is not None:
        print(f"(shaped with the {result.shaping} map; scores weighted by its scales)")
    if len(result.candidates) > 1 and result.aligned is not None:
        print(
            f"(the file aligns with {len(result.candidates)} stored documents; "
            "this is the first, by aligned values, whose records produce an "
            "accusation)"
        )
    elif len(result.candidates) > 1:
        print(
            f"(the file matches {len(result.candidates)} stored documents by its "
            "number of layout values; each is traced at epsilon / "
            f"{len(result.candidates)}, closest values first, and this is the "
            "first whose trace produces an accusation)"
        )
    print(bound)
    if result.operand_scores is None:
        print(f"  {'user':<20} {'score':>8}  (threshold {result.threshold:.4f})")
        for user, score in sorted(result.scores.items(), key=lambda x: -x[1]):
            mark = "  ACCUSED" if user in result.accused else ""
            print(f"  {user:<20} {score:+.4f}{mark}")
    else:
        print(
            f"  {'user':<20} {'absolute':>9} {'operands':>9}"
            f"   (thresholds {result.threshold:.4f}, "
            f"{result.operand_threshold:.4f})"
        )
        for user in sorted(result.scores, key=lambda u: -result.scores[u]):
            mark = "  ACCUSED" if user in result.accused else ""
            print(
                f"  {user:<20} {result.scores[user]:+9.4f} "
                f"{result.operand_scores[user]:+9.4f}{mark}"
            )
    if not result.accused:
        print("No user accused.")
    if result.untraceable:
        print(_UNTRACEABLE)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ldw", description="Traitor tracing for PDFs via lattice decryption"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="create a broadcaster store (Setup)")
    p.add_argument("store")
    p.add_argument("--n", type=int, default=32768, help="ring dimension N")
    p.add_argument(
        "--calibrate",
        action="store_true",
        help="recalibrate the scale (automatic for non-default N)",
    )
    p.set_defaults(func=_init)

    p = sub.add_parser("add-user", help="generate a user key (UserKeyGen)")
    p.add_argument("store")
    p.add_argument("user_id")
    p.add_argument(
        "-o",
        "--output",
        help="also write the user's credential (secret key file) to this new "
        "file, mode 0600 (an existing file is never overwritten)",
    )
    p.set_defaults(func=_add_user)

    p = sub.add_parser("encrypt", help="encrypt a PDF into a broadcast payload")
    p.add_argument("store")
    p.add_argument("pdf")
    p.add_argument("-o", "--output", required=True)
    p.add_argument(
        "--dither",
        type=float,
        default=0.0,
        metavar="PT",
        help="deprecated (DECISIONS.md C9): secret per-coordinate offset width "
        "in points against rounding to the original grid; visible (default "
        "0: off)",
    )
    shape = p.add_mutually_exclusive_group()
    shape.add_argument(
        "--shape",
        action="store_true",
        help=f"perceptual shaping with the default map ({shaping.DEFAULT_MAP}): "
        "a larger watermark (0.15 pt RMS on most coordinates, three times the "
        "plain one) where the layout hides it, so the leaker stays traceable "
        "after a copy is rounded back to round coordinates; more visible on "
        "some documents, and an uneven map lowers the coalition size that can "
        "be traced (DECISIONS.md C13). Off by default",
    )
    shape.add_argument(
        "--shape-map",
        metavar="FILE",
        help="perceptual shaping with a custom map: a JSON object {class: pt "
        f"RMS}} ({shaping.MIN_AMPLITUDE} to {shaping.MAX_AMPLITUDE}); other "
        f"classes keep {shaping.SIGMA_W}. Classes: " + ", ".join(shaping.CLASSES),
    )
    p.set_defaults(func=_encrypt)

    p = sub.add_parser("decrypt", help="decrypt a payload with a user key")
    p.add_argument("payload")
    p.add_argument("--key", required=True, help="user credential (key file)")
    p.add_argument("-o", "--output", required=True)
    p.set_defaults(func=_decrypt)

    p = sub.add_parser(
        "trace",
        help="find the user(s) behind a leaked PDF",
        description="Find the user(s) behind a leaked PDF. The document is "
        "recognized by its structure; a copy with part of it missing or changed "
        "(pages cut off, deleted or inserted, lines removed) is aligned with the "
        "stored documents and traced on the values it still shares with them "
        "(DECISIONS.md D18).",
    )
    p.add_argument("store")
    p.add_argument("pdf")
    p.add_argument(
        "--doc-id",
        metavar="DOC",
        help="the stored document the file is a copy of: its id, a unique id "
        "prefix or its stored name (default: identify it)",
    )
    p.add_argument(
        "--identify",
        choices=("layout", "render"),
        default=None,
        help="when no trace accuses, name the probable document by its page "
        "sizes and text positions (layout) or by perceptual hashes of its "
        "rendered pages (render), e.g. for a re-distilled copy that no stored "
        "document can be traced against. It never changes what is traced: "
        "every stored document with the copy's number of layout values, "
        "closest values first, until one accuses. Default: none",
    )
    p.add_argument(
        "--epsilon",
        type=float,
        default=1e-6,
        help="bound on the probability of accusing an innocent user",
    )
    p.set_defaults(func=_trace)

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except (ValueError, OSError) as e:
        print(f"ldw: error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
