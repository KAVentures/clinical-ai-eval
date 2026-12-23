"""Restricted offline paired target version study CLI."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit as audit
from . import oversight_audit_cli as io
from . import oversight_paired_target as paired


def _envelope(parser, name):
    parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--" + name + "-sha256", required=True)


def _get(args, *names):
    result = []
    for name in names:
        result.extend((io._read(getattr(args, name)), getattr(args, name + "_sha256")))
    return tuple(result)


def _key(path):
    value = io._read(path)
    audit._fields(value, ("key_hex",), "invalid private blinding key document")
    return value["key_hex"]


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    commitment = sub.add_parser("commit-key")
    commitment.add_argument("--key", type=Path, required=True)
    io._output(commitment)
    freeze = sub.add_parser("freeze")
    for name in ("plan", "baseline", "candidate"):
        _envelope(freeze, name)
    freeze.add_argument("--spec", type=Path, required=True)
    io._output(freeze)
    for name in ("packet", "resolve-packet", "analyze", "verify"):
        command = sub.add_parser(name)
        for envelope in ("plan", "draw", "baseline", "candidate", "paired"):
            _envelope(command, envelope)
        command.add_argument("--key", type=Path, required=True)
        command.add_argument("--reviews", type=Path, required=True)
        if name in ("packet", "resolve-packet"):
            command.add_argument("--reviewer", required=True)
        if name == "resolve-packet":
            _envelope(command, "packet")
        if name == "verify":
            _envelope(command, "report")
        else:
            io._output(command)
    return p


def run(args):
    command = args.command
    if command == "commit-key":
        return {"sha256": paired.key_commitment(_key(args.key))}
    if command == "freeze":
        return paired.freeze(*_get(args, "plan", "baseline", "candidate"),
                             io._read(args.spec))
    inputs = (*_get(args, "plan", "draw", "baseline", "candidate", "paired"),
              _key(args.key))
    reviews = io._read(args.reviews)
    if command == "packet":
        return paired.packet(*inputs, args.reviewer, reviews)
    if command == "resolve-packet":
        return paired.resolve_packet(*inputs, args.reviewer, reviews,
                                     *_get(args, "packet"))
    if command == "analyze":
        return paired.analyze(*inputs, reviews)
    return {"verified": paired.verify_report(*inputs, reviews, *_get(args, "report"))}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        if args.command == "verify":
            print("verified paired target report")
        else:
            io._write(args.output, result)
            print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError):
        print("Paired target study operation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
