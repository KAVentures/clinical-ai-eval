"""Offline protected external replication of a locked panel policy."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_panel_replication as replication


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("freeze", "analyze", "verify"):
        command = sub.add_parser(name)
        command.add_argument("--members", type=Path, required=True)
        if name == "freeze":
            command.add_argument("--spec", type=Path, required=True)
        else:
            command.add_argument("--plan", type=Path, required=True)
            command.add_argument("--plan-sha256", required=True)
            command.add_argument("--inputs", type=Path, required=True)
        if name == "verify":
            command.add_argument("--report", type=Path, required=True)
            command.add_argument("--report-sha256", required=True)
        else:
            io._output(command)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        members = io._read(args.members)
        if args.command == "freeze":
            result = replication.freeze(members, io._read(args.spec))
        else:
            context = (members, io._read(args.plan), args.plan_sha256, io._read(args.inputs))
            if args.command == "verify":
                replication.verify_report(*context, io._read(args.report), args.report_sha256)
                print("verified external replication report")
                return 0
            result = replication.analyze(*context)
        io._write(args.output, result)
        print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError, KeyError):
        print("External panel replication operation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
