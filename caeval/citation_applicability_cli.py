"""Private offline file interface for citation applicability research.

Files contain sensitive research material. This is not a hospital service,
authentication mechanism, secure vault, or substitute for approved custody.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import stat
import sys

from . import citation_applicability as qual


def _unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise qual.QualificationError("duplicate JSON field")
        out[key] = value
    return out


def _constant(value):
    raise qual.QualificationError("nonfinite JSON value")


def read(path):
    p = Path(path)
    if p.is_symlink():
        raise qual.QualificationError("linked input refused")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(str(p), flags | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > qual.MAX_JSON:
            raise qual.QualificationError("invalid input file")
        raw = stream.read(qual.MAX_JSON+1)
        after = os.fstat(stream.fileno())
        if (len(raw) > qual.MAX_JSON or len(raw) != info.st_size
                or (after.st_size, after.st_mtime_ns) != (info.st_size, info.st_mtime_ns)):
            raise qual.QualificationError("input changed or exceeded size limit")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_constant)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise qual.QualificationError("invalid bounded JSON file") from exc


def write(path, value):
    """Exclusive private publication. Never replace a prior receipt."""
    p = Path(path)
    raw = qual.canonical(value)
    if not p.parent.is_dir() or p.parent.is_symlink():
        raise qual.QualificationError("existing private destination directory required")
    if os.name == "posix" and p.parent.stat().st_mode & 0o077:
        raise qual.QualificationError("output parent must be private")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(p), flags | getattr(os, "O_BINARY", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        p.unlink(missing_ok=True)
        raise


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)

    freeze = sub.add_parser("freeze")
    freeze.add_argument("--spec", required=True)
    freeze.add_argument("--out", required=True)

    for name in ("packet", "submit", "report", "verify"):
        command = sub.add_parser(name)
        command.add_argument("--plan", required=True)
        command.add_argument("--plan-pin", required=True)
        if name in ("packet", "submit"):
            command.add_argument("--reviewer", required=True)
        if name == "submit":
            command.add_argument("--packet-pin", required=True)
            command.add_argument("--rows", required=True)
        if name in ("report", "verify"):
            command.add_argument("--submission", action="append", default=[])
        if name == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-pin", required=True)
        else:
            command.add_argument("--out", required=True)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.action == "freeze":
            result = qual.freeze(read(args.spec))
        else:
            plan = read(args.plan)
            if args.action == "packet":
                result = qual.packet(plan, args.plan_pin, args.reviewer)
            elif args.action == "submit":
                result = qual.submit(plan, args.plan_pin, args.reviewer, args.packet_pin,
                                     read(args.rows))
            else:
                if len(args.submission) > 4:
                    raise qual.QualificationError("too many submissions")
                reviews = [read(path) for path in args.submission]
                if args.action == "report":
                    result = qual.report(plan, args.plan_pin, reviews)
                else:
                    result = qual.verify(plan, args.plan_pin, reviews, read(args.report),
                                         args.report_pin)
        if args.action != "verify":
            write(args.out, result)
        # No raw response, source, paths or reviewer labels printed.
        print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                          "research_only": True}, sort_keys=True))
        return 0
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Citation applicability operation refused; inspect private inputs.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
