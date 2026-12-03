"""Offline preregistered multiple-endpoint inference family coordinator."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_inference_family as family


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    freeze = sub.add_parser("freeze")
    freeze.add_argument("--spec", type=Path, required=True)
    freeze.add_argument("--members", type=Path, required=True)
    io._output(freeze)
    for name in ("analyze", "verify"):
        command = sub.add_parser(name)
        command.add_argument("--family", type=Path, required=True)
        command.add_argument("--family-sha256", required=True)
        command.add_argument("--members", type=Path, required=True)
        command.add_argument("--inputs", type=Path, required=True)
        if name == "analyze":
            io._output(command)
        else:
            command.add_argument("--report", type=Path, required=True)
            command.add_argument("--report-sha256", required=True)
    return p


def run(args):
    members = io._read(args.members)
    if args.command == "freeze":
        return family.freeze(io._read(args.spec), members)
    inputs = (io._read(args.family), args.family_sha256, members,
              io._read(args.inputs))
    if args.command == "analyze":
        return family.analyze(*inputs)
    return {"verified": family.verify_report(
        *inputs, io._read(args.report), args.report_sha256)}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        if args.command == "verify":
            print("verified")
        else:
            io._write(args.output, result)
            print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError):
        print("Protected audit family operation rejected or failed.",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
