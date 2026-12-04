"""Run or replay the entirely synthetic advanced oversight software rehearsal."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_advanced_rehearsal as rehearsal


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--config", required=True, type=Path)
    io._output(run)
    for name in ("verify", "summary"):
        command = sub.add_parser(name)
        command.add_argument("--rehearsal", required=True, type=Path)
        command.add_argument("--rehearsal-sha256", required=True)
        if name == "summary":
            io._output(command)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "run":
            out = rehearsal.run(io._read(args.config))
        elif args.command == "verify":
            rehearsal.verify(io._read(args.rehearsal), args.rehearsal_sha256)
            print("verified synthetic rehearsal")
            return 0
        else:
            out = rehearsal.summary(io._read(args.rehearsal),
                                    args.rehearsal_sha256)
        io._write(args.output, out)
        print(out["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError):
        print("Synthetic oversight rehearsal rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
