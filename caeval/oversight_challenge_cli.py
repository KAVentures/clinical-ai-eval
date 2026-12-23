"""Offline research-only challenge qualification and paired response analysis."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_challenge_protocol as protocol
from . import oversight_challenge_construct as construct
from . import oversight_challenge_response as response
from . import oversight_challenge_analysis as analysis


def _envelope(parser, name):
    parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--" + name + "-sha256", required=True)


def _get(args, *names):
    result = []
    for name in names:
        result.extend((io._read(getattr(args, name)), getattr(args, name + "_sha256")))
    return tuple(result)


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("freeze", "freeze-construct", "freeze-outputs", "freeze-references",
                 "analyze", "verify"):
        command = sub.add_parser(name)
        if name != "freeze":
            _envelope(command, "plan")
        if name in ("freeze-outputs", "freeze-references", "analyze", "verify"):
            _envelope(command, "construct")
        if name in ("freeze-references", "analyze", "verify"):
            _envelope(command, "outputs")
        if name in ("analyze", "verify"):
            _envelope(command, "references")
        if name in ("freeze", "freeze-outputs"):
            command.add_argument("--spec", type=Path, required=True)
        if name in ("freeze-construct", "freeze-references"):
            command.add_argument("--reviews", type=Path, required=True)
        if name == "verify":
            _envelope(command, "report")
        else:
            io._output(command)
    return p


def run(args):
    command = args.command
    if command == "freeze":
        return protocol.freeze(io._read(args.spec))
    inputs = _get(args, "plan")
    if command == "freeze-construct":
        return construct.freeze(*inputs, io._read(args.reviews))
    inputs = (*inputs, *_get(args, "construct"))
    if command == "freeze-outputs":
        return response.freeze_outputs(*inputs, io._read(args.spec))
    inputs = (*inputs, *_get(args, "outputs"))
    if command == "freeze-references":
        return response.freeze_reviews(*inputs, io._read(args.reviews))
    inputs = (*inputs, *_get(args, "references"))
    if command == "analyze":
        return analysis.analyze(*inputs)
    return {"verified": analysis.verify_report(*inputs, *_get(args, "report"))}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        if args.command == "verify":
            print("verified challenge report")
        else:
            io._write(args.output, result)
            print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError, KeyError):
        print("Challenge research operation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
