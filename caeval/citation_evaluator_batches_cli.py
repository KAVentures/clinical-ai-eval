"""Private offline evaluator batch packet and retained attempt replay commands."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_evaluator_batches as batch


def _required(parser, names):
    for name in names:
        parser.add_argument("--"+name, required=True)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    for name in ("freeze", "packet", "replay", "verify"):
        command = commands.add_parser(name)
        _required(command, ("plan", "plan-pin", "design", "design-pin", "out"))
        if name == "freeze":
            _required(command, ("evaluator",))
            command.add_argument("--max-tasks", type=int, default=64)
            command.add_argument("--max-bytes", type=int, default=8*1024*1024)
        else:
            _required(command, ("manifest", "manifest-pin"))
        if name == "packet":
            command.add_argument("--index", type=int, required=True)
        if name in ("replay", "verify"):
            _required(command, ("batch-attempts",))
        if name == "verify":
            _required(command, ("receipt", "receipt-pin", "output", "output-pin"))
    return p


def _execute(a):
    args = (io.read(a.plan), a.plan_pin, io.read(a.design), a.design_pin)
    if a.action == "freeze":
        return batch.freeze(*args, a.evaluator, a.max_tasks, a.max_bytes)
    args = (*args, io.read(a.manifest), a.manifest_pin)
    if a.action == "packet":
        return batch.packet(*args, a.index)
    args = (*args, io.read(a.batch_attempts))
    if a.action == "replay":
        return batch.replay(*args)
    if a.action == "verify":
        return batch.verify(*args, io.read(a.output), a.output_pin,
                            io.read(a.receipt), a.receipt_pin)
    raise qual.QualificationError("unknown evaluator batch command")


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        result = _execute(a)
        io.write(a.out, result)
        if a.action in ("replay", "verify"):
            meta = {"receipt_sha256": result["receipt"]["sha256"],
                    "output_sha256": result["output"]["sha256"]}
        else:
            meta = {"schema": result["schema"], "sha256": result["sha256"]}
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Evaluator batch operation refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps(dict(meta, research_only=True), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
