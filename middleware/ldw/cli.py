"""The `ldw` command line: broadcaster, client and tracer operations."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from ldw_engine import Engine
from .broadcast import encrypt_document
from .client import decrypt_document
from .payload import Payload
from .store import Store, _write_private
from .trace import (
    MOVED_THRESHOLD,
    NOT_DERIVED,
    NoAccusation,
    TraceResult,
    trace_document,
)


def _init(args) -> None:
    config = {"N": args.n}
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


def _encrypt(args) -> None:
    source = Path(args.pdf)
    payload = encrypt_document(
        Store(args.store), source.read_bytes(), source.name, dither=args.dither
    )
    Path(args.output).write_bytes(payload.to_bytes())
    print(f"Document {payload.doc_id.hex}: payload written to {args.output}")


def _decrypt(args) -> None:
    payload = Payload.from_bytes(Path(args.payload).read_bytes())
    pdf = decrypt_document(payload, Path(args.key).read_bytes())
    Path(args.output).write_bytes(pdf)
    print(f"Decrypted PDF written to {args.output}")


_UNTRACEABLE = (
    "This leak cannot accuse anyone: every threshold is at least 1, the score "
    "of a single leaker (too few values, or too much noise added to the copy)."
)
_NOT_DERIVED = (
    "The layout was not derived from a watermarked copy: its positions were "
    "set anew (re-typeset, retyped or recognized from an image), so no user "
    'can be identified from it. "No user accused" therefore does not mean '
    "that the leaker is not a recipient."
)
_NOT_DERIVED_ACCUSED = (
    "Most of the layout was not derived from a watermarked copy (re-typeset, "
    "retyped or recognized from an image); the accusation rests on the values "
    "that were."
)
_DERIVED_DOMAIN = (
    "Some values were moved far from the original; the leak was also traced "
    "on the values that still look derived from a copy (column 'derived')."
)


def _derivation_line(result: TraceResult) -> str:
    """The verdict on the leak's derivation and the three fractions (E4)."""
    return (
        f"Layout {result.derivation} from a watermarked copy: "
        f"{100 * result.restored_fraction:.1f}% restored, "
        f"{100 * result.shifted_fraction:.1f}% shifted, "
        f"{100 * result.moved_fraction:.1f}% moved far (more than "
        f"{MOVED_THRESHOLD:g} pt as an operand, or in a chain whose earlier "
        f"line moved)"
    )


def _trace(args) -> None:
    result = trace_document(
        Store(args.store),
        Path(args.pdf).read_bytes(),
        doc_id=args.doc_id,
        epsilon=args.epsilon,
    )
    bound = f"P[any innocent user accused] <= {args.epsilon}, whatever the leakers did"
    if isinstance(result, NoAccusation):
        print(
            f"The file's structure matches {len(result.candidates)} stored "
            f"documents ({', '.join(result.candidates)}); traced against each."
        )
        print(bound)
        for doc_id, r in result.results.items():
            print(f"  {doc_id}: {_derivation_line(r)}")
        print("No user accused.")
        results = result.results.values()
        if all(r.derivation == NOT_DERIVED for r in results):
            print(_NOT_DERIVED)
        if any(r.derived_scores is not None for r in results):
            print(
                "Some values were moved far from the original; the leak was "
                "also traced on the values that still look derived from a copy."
            )
        if all(r.untraceable for r in results):
            print(_UNTRACEABLE)
        return
    print(f"Document {result.doc_id}, {result.coordinates} layout values")
    if len(result.candidates) > 1:
        print(
            f"(the structure matches {len(result.candidates)} stored documents; "
            "this is the one whose records produce an accusation)"
        )
    print(bound)
    print(_derivation_line(result))
    columns = [("absolute", result.scores, result.threshold)]
    if result.operand_scores is not None:
        columns.append(("operands", result.operand_scores, result.operand_threshold))
    if result.derived_scores is not None:
        columns.append(("derived", result.derived_scores, result.derived_threshold))
    if len(columns) == 1:
        print(f"  {'user':<20} {'score':>8}  (threshold {result.threshold:.4f})")
        for user, score in sorted(result.scores.items(), key=lambda x: -x[1]):
            mark = "  ACCUSED" if user in result.accused else ""
            print(f"  {user:<20} {score:+.4f}{mark}")
    else:
        names = " ".join(f"{name:>9}" for name, _, _ in columns)
        thresholds = ", ".join(f"{t:.4f}" for _, _, t in columns)
        print(f"  {'user':<20} {names}   (thresholds {thresholds})")

        # Listed by the largest margin over a threshold, as the accused are
        def margin(u: str) -> float:
            return max(scores[u] / t for _, scores, t in columns)

        for user in sorted(result.scores, key=lambda u: -margin(u)):
            mark = "  ACCUSED" if user in result.accused else ""
            row = " ".join(f"{scores[user]:+9.4f}" for _, scores, _ in columns)
            print(f"  {user:<20} {row}{mark}")
    if not result.accused:
        print("No user accused.")
    if result.derivation == NOT_DERIVED:
        print(_NOT_DERIVED_ACCUSED if result.accused else _NOT_DERIVED)
    if result.derived_scores is not None:
        print(_DERIVED_DOMAIN)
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
        help="secret per-coordinate offset width in points against rounding "
        "to the original grid (default 0: off; see DECISIONS.md C9)",
    )
    p.set_defaults(func=_encrypt)

    p = sub.add_parser("decrypt", help="decrypt a payload with a user key")
    p.add_argument("payload")
    p.add_argument("--key", required=True, help="user credential (key file)")
    p.add_argument("-o", "--output", required=True)
    p.set_defaults(func=_decrypt)

    p = sub.add_parser("trace", help="find the user(s) behind a leaked PDF")
    p.add_argument("store")
    p.add_argument("pdf")
    p.add_argument("--doc-id", help="stored document id (default: detect)")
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
