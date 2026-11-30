"""Restricted offline SQLite journal CLI for shadow research."""
import argparse
import sqlite3
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_shadow_store as store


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
    for name in ("initialize", "append-batch", "export", "verify-export", "restore-new"):
        command = sub.add_parser(name)
        _envelope(command, "snapshot")
        _envelope(command, "protocol")
        if name != "verify-export":
            command.add_argument("--journal", type=Path, required=True)
        if name != "initialize":
            command.add_argument("--expected-head", required=True)
        if name == "append-batch":
            command.add_argument("--batch", type=Path, required=True)
        if name in ("verify-export", "restore-new"):
            _envelope(command, "package")
        if name != "verify-export":
            io._output(command)
    return p


def run(args):
    context = _get(args, "snapshot", "protocol")
    if args.command == "initialize":
        return store.initialize(args.journal, *context)
    inputs = (*context, args.expected_head)
    if args.command == "append-batch":
        return store.append_batch(args.journal, *inputs, io._read(args.batch))
    if args.command == "export":
        return store.export(args.journal, *inputs)
    package = _get(args, "package")
    if args.command == "verify-export":
        return {"verified": store.verify_export(*inputs, *package)}
    return store.restore_new(args.journal, *inputs, *package)


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        # A journal mutation can commit before the output receipt is
        # written. Refuse an already-existing output first; an unexpected
        # post-commit I/O error still requires manual checkpoint recovery.
        if args.command != "verify-export":
            if args.output.exists() or args.output.is_symlink():
                raise FileExistsError("receipt output exists")
        result = run(args)
        if args.command == "verify-export":
            print("verified restricted journal export")
        else:
            io._write(args.output, result)
            print(result["sha256"])
    except (OSError, sqlite3.Error, ValueError, TypeError, RecursionError, KeyError):
        print("Shadow journal operation failed; verify journal and independent checkpoint "
              "before retrying a write.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
