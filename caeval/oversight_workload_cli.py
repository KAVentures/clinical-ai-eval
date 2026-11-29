"""Offline research-only randomized physician workload comparison."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit as audit
from . import oversight_audit_cli as io
from . import oversight_workload_protocol as protocol
from . import oversight_workload_measurement as measurement
from . import oversight_workload_inference as inference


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
    seed = sub.add_parser("commit-seed")
    seed.add_argument("--seed", type=Path, required=True)
    io._output(seed)
    for name in ("freeze", "allocate", "freeze-observations", "analyze", "verify"):
        command = sub.add_parser(name)
        _envelope(command, "base")
        if name != "freeze":
            _envelope(command, "plan")
        if name in ("freeze-observations", "analyze", "verify"):
            _envelope(command, "allocation")
        if name in ("analyze", "verify"):
            _envelope(command, "observations")
        if name in ("freeze", "freeze-observations"):
            command.add_argument("--spec", type=Path, required=True)
        if name == "allocate":
            command.add_argument("--seed", type=Path, required=True)
        if name == "verify":
            _envelope(command, "report")
        else:
            io._output(command)
    return p


def _seed(path):
    data = io._read(path)
    audit._fields(data, ("seed_hex",), "invalid workload seed document")
    return data["seed_hex"]


def run(args):
    command = args.command
    if command == "commit-seed":
        return {"sha256": protocol.seed_commitment(_seed(args.seed))}
    inputs = _get(args, "base")
    if command == "freeze":
        return protocol.freeze(*inputs, io._read(args.spec))
    inputs = (*inputs, *_get(args, "plan"))
    if command == "allocate":
        return protocol.allocate(*inputs, _seed(args.seed))
    inputs = (*inputs, *_get(args, "allocation"))
    if command == "freeze-observations":
        return measurement.freeze(*inputs, io._read(args.spec))
    inputs = (*inputs, *_get(args, "observations"))
    if command == "analyze":
        return inference.analyze(*inputs)
    return {"verified": inference.verify_report(*inputs, *_get(args, "report"))}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        if args.command == "verify":
            print("verified workload trial report")
        else:
            io._write(args.output, result)
            print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError, KeyError):
        print("Workload trial research operation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
