"""Offline blinded workload reference delivery and successor preparation."""
import argparse
import json
import os
import stat
import sys
from pathlib import Path

from . import oversight_audit as audit
from . import oversight_audit_cli as io
from . import oversight_workload_reference as reference


def _envelope(parser, name):
    parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--" + name + "-sha256", required=True)


def _get(args, *names):
    result = []
    for name in names:
        result.extend((io._read(getattr(args, name)), getattr(args, name + "_sha256")))
    return tuple(result)


def _key(path):
    """Reject symlinks, multiple links and nonprivate POSIX key files."""
    p = Path(path)
    audit._require(not p.is_symlink(), "reference key symlink rejected")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(p, flags), "rb") as f:
        info = os.fstat(f.fileno())
        audit._require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                       "reference key must be a regular single-link file")
        if os.name == "posix":
            audit._require(info.st_uid == os.getuid() and not info.st_mode & 0o077,
                           "reference key file must be private")
        raw = f.read(4097)
    audit._require(len(raw) <= 4096, "oversized reference key file")
    data = json.loads(raw, object_pairs_hook=io._unique, parse_constant=io._constant)
    audit._fields(data, ("key_hex",), "invalid private reference key file")
    return audit._digest(data["key_hex"])


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    key = sub.add_parser("commit-key")
    key.add_argument("--key", type=Path, required=True)
    io._output(key)
    for name in ("packet", "resolve-packet", "submit"):
        command = sub.add_parser(name)
        for envelope in ("base", "plan", "allocation", "observations"):
            _envelope(command, envelope)
        command.add_argument("--key", type=Path, required=True)
        command.add_argument("--reviewer", required=True)
        if name == "packet":
            command.add_argument("--limit", type=int, required=True)
        else:
            _envelope(command, "packet")
        if name == "submit":
            command.add_argument("--rows", type=Path, required=True)
        io._output(command)
    return p


def run(args):
    key = _key(args.key)
    if args.command == "commit-key":
        return {"sha256": reference.key_commitment(key)}
    context = _get(args, "base", "plan", "allocation", "observations")
    if args.command == "packet":
        return reference.packet(context, key, args.reviewer, args.limit)
    packet = _get(args, "packet")
    if args.command == "resolve-packet":
        return reference.resolve_packet(context, key, args.reviewer, *packet)
    return reference.submit(context, key, args.reviewer, *packet, io._read(args.rows))


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        io._write(args.output, result)
        print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError, KeyError):
        print("Workload blinded reference operation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
