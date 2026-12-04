"""Private offline independent third-reader batch review commands."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_third_reader_batches as batch


def required(parser, names):
    for name in names:
        parser.add_argument("--"+name, required=True)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    for name in ("freeze", "packet", "submit", "assemble", "verify", "replicate"):
        cmd = commands.add_parser(name)
        required(cmd, ("plan", "plan-pin", "design", "design-pin", "out"))
        if name == "freeze":
            cmd.add_argument("--role", choices=("coverage","source"), required=True)
            cmd.add_argument("--max-tasks", type=int, default=64)
            cmd.add_argument("--max-bytes", type=int, default=8*1024*1024)
        elif name == "replicate":
            required(cmd, ("primary", "reference", "reference-pin", "assemblies"))
        else:
            required(cmd, ("manifest", "manifest-pin"))
            if name in ("packet", "submit"):
                cmd.add_argument("--index", type=int, required=True)
            if name == "submit":
                required(cmd, ("batch-pin", "rows"))
            if name in ("assemble", "verify"):
                required(cmd, ("batch-submissions",))
            if name == "verify":
                required(cmd, ("receipt", "receipt-pin"))
                cmd.add_argument("--submission")
                cmd.add_argument("--submission-pin")
    return p


def execute(a):
    args = (io.read(a.plan), a.plan_pin, io.read(a.design), a.design_pin)
    if a.action == "freeze":
        return batch.freeze(*args, a.role, a.max_tasks, a.max_bytes)
    if a.action == "replicate":
        return batch.replication(*args, io.read(a.primary), io.read(a.reference),
                                 a.reference_pin, io.read(a.assemblies))
    args = (*args, io.read(a.manifest), a.manifest_pin)
    if a.action == "packet":
        return batch.packet(*args, a.index)
    if a.action == "submit":
        return batch.submit(*args, a.index, a.batch_pin, io.read(a.rows))
    args = (*args, io.read(a.batch_submissions))
    if a.action == "assemble":
        return batch.assemble(*args)
    if a.action == "verify":
        qual.require((a.submission is None) == (a.submission_pin is None),
                     "submission and pin must be supplied together")
        return batch.verify(*args, io.read(a.receipt), a.receipt_pin,
                            None if a.submission is None else io.read(a.submission),
                            a.submission_pin)
    raise qual.QualificationError("unknown third-reader batch command")


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        result = execute(a)
        io.write(a.out, result)
        if a.action == "replicate":
            meta = {"replication_sha256": result["report"]["sha256"]}
        elif a.action in ("assemble", "verify"):
            meta = {"receipt_sha256": result["receipt"]["sha256"],
                    "submission_sha256": None if result["submission"] is None
                    else result["submission"]["sha256"]}
        else:
            meta = {"schema": result["schema"], "sha256": result["sha256"]}
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Third-reader batch operation refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps(dict(meta, research_only=True), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
