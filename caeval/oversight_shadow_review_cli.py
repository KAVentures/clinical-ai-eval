"""Restricted offline blinded outcome review workflow."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit as audit
from . import oversight_audit_cli as io
from . import oversight_shadow_review as review


def _envelope(parser, name):
    parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--" + name + "-sha256", required=True)


def _get(args, *names):
    result = []
    for name in names:
        result.extend((io._read(getattr(args, name)), getattr(args, name + "_sha256")))
    return tuple(result)


def _private_key(path):
    value = io._read(path)
    audit._fields(value, ("key_hex",), "invalid private review key file")
    return value["key_hex"]


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    key = sub.add_parser("commit-key")
    key.add_argument("--key", required=True, type=Path)
    io._output(key)
    for name in ("freeze", "packet", "resolve-packet", "prepare-submission"):
        cmd = sub.add_parser(name)
        _envelope(cmd, "snapshot")
        _envelope(cmd, "protocol")
        if name == "freeze":
            cmd.add_argument("--spec", required=True, type=Path)
        else:
            _envelope(cmd, "review")
            cmd.add_argument("--events", required=True, type=Path)
            cmd.add_argument("--expected-head", required=True)
            cmd.add_argument("--key", required=True, type=Path)
            cmd.add_argument("--site", required=True)
            cmd.add_argument("--reviewer", required=True)
        if name in ("resolve-packet", "prepare-submission"):
            _envelope(cmd, "packet")
        if name == "prepare-submission":
            cmd.add_argument("--recorded-at", required=True)
            cmd.add_argument("--submissions", required=True, type=Path)
        io._output(cmd)
    return p


def run(args):
    command = args.command
    if command == "commit-key":
        return {"sha256": review.key_commitment(_private_key(args.key))}
    context = _get(args, "snapshot", "protocol")
    if command == "freeze":
        return review.freeze(*context, io._read(args.spec))
    context = (*context, *_get(args, "review"), io._read(args.events),
               args.expected_head, _private_key(args.key))
    if command == "packet":
        return review.packet(*context, args.site, args.reviewer)
    packet = _get(args, "packet")
    if command == "resolve-packet":
        return review.resolve_packet(context, args.site, args.reviewer, *packet)
    return review.prepare_submission(context, args.site, args.reviewer, *packet,
                                     args.recorded_at, io._read(args.submissions))


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        io._write(args.output, result)
        print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError, KeyError):
        print("Shadow reference workflow operation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
