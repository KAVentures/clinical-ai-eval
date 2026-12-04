"""Offline descriptive prospective shadow screening assessment."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_shadow_performance as performance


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
    for name in ("analyze", "verify"):
        command = sub.add_parser(name)
        _envelope(command, "snapshot")
        _envelope(command, "protocol")
        command.add_argument("--events", type=Path, required=True)
        command.add_argument("--expected-head", required=True)
        command.add_argument("--as-of", required=True)
        if name == "verify":
            _envelope(command, "report")
        else:
            io._output(command)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        inputs = (*_get(args, "snapshot", "protocol"), io._read(args.events),
                  args.expected_head, args.as_of)
        if args.command == "verify":
            performance.verify_report(*inputs, *_get(args, "report"))
            print("verified descriptive shadow screening report")
        else:
            result = performance.analyze(*inputs)
            io._write(args.output, result)
            print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError, KeyError):
        print("Shadow screening analysis rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
