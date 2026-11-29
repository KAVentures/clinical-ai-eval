"""Offline synthetic responsibility contract and workflow rehearsal CLI."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_responsibility_contract as contract
from . import oversight_responsibility_rehearsal as rehearsal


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
    freeze = sub.add_parser("freeze-contract")
    _envelope(freeze, "snapshot")
    freeze.add_argument("--spec", type=Path, required=True)
    io._output(freeze)
    for name in ("gaps", "freeze-rehearsal", "analyze", "verify"):
        command = sub.add_parser(name)
        _envelope(command, "snapshot")
        _envelope(command, "contract")
        if name == "gaps":
            command.add_argument("--observations", type=Path, required=True)
        elif name == "freeze-rehearsal":
            command.add_argument("--spec", type=Path, required=True)
        else:
            _envelope(command, "plan")
            command.add_argument("--traces", type=Path, required=True)
        if name == "verify":
            _envelope(command, "report")
        else:
            io._output(command)
    return p


def run(args):
    snapshot = _get(args, "snapshot")
    if args.command == "freeze-contract":
        return contract.freeze(*snapshot, io._read(args.spec))
    inputs = (*snapshot, *_get(args, "contract"))
    if args.command == "gaps":
        return contract.gap_projection(*inputs, io._read(args.observations))
    if args.command == "freeze-rehearsal":
        return rehearsal.freeze(*inputs, io._read(args.spec))
    inputs = (*inputs, *_get(args, "plan"), io._read(args.traces))
    if args.command == "analyze":
        return rehearsal.analyze(*inputs)
    return {"verified": rehearsal.verify_report(*inputs, *_get(args, "report"))}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        if args.command == "verify":
            print("verified synthetic responsibility rehearsal")
        else:
            io._write(args.output, result)
            print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError):
        print("Synthetic responsibility operation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
