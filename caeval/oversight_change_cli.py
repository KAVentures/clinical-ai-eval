"""Read-only local change-impact and retest progress research commands."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_change_identity as identity
from . import oversight_change_impact as impact
from . import oversight_retest_progress as progress


def _envelope(parser, name):
    parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--" + name + "-sha256", required=True)


def _identity(parser):
    _envelope(parser, "baseline")
    _envelope(parser, "candidate")


def _context(parser):
    _identity(parser)
    _envelope(parser, "inventory")
    _envelope(parser, "impact")


def _tracking(parser):
    _context(parser)
    _envelope(parser, "tracking")
    parser.add_argument("--events", type=Path, required=True)
    parser.add_argument("--expected-head", required=True)


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    freeze = sub.add_parser("freeze-identity")
    freeze.add_argument("--spec", type=Path, required=True)
    io._output(freeze)
    compare = sub.add_parser("compare")
    _identity(compare)
    io._output(compare)
    inventory = sub.add_parser("freeze-inventory")
    _envelope(inventory, "baseline")
    inventory.add_argument("--spec", type=Path, required=True)
    io._output(inventory)
    report = sub.add_parser("impact")
    _identity(report)
    _envelope(report, "inventory")
    io._output(report)
    verify = sub.add_parser("verify-impact")
    _context(verify)
    tracking = sub.add_parser("freeze-tracking")
    _context(tracking)
    tracking.add_argument("--spec", type=Path, required=True)
    io._output(tracking)
    append = sub.add_parser("append-progress")
    _tracking(append)
    append.add_argument("--event", type=Path, required=True)
    io._output(append)
    analyze = sub.add_parser("progress")
    _tracking(analyze)
    io._output(analyze)
    verify = sub.add_parser("verify-progress")
    _tracking(verify)
    _envelope(verify, "report")
    return p


def _get(args, *names):
    result = []
    for name in names:
        result.extend((io._read(getattr(args, name)), getattr(args, name + "_sha256")))
    return tuple(result)


def run(args):
    command = args.command
    if command == "freeze-identity":
        return identity.freeze(io._read(args.spec))
    if command == "compare":
        return identity.compare(*_get(args, "baseline", "candidate"))
    if command == "freeze-inventory":
        return impact.freeze_inventory(*_get(args, "baseline"), io._read(args.spec))
    if command == "impact":
        return impact.analyze(*_get(args, "baseline", "candidate", "inventory"))
    context = _get(args, "baseline", "candidate", "inventory", "impact")
    if command == "verify-impact":
        return {"verified": impact.verify_report(*context)}
    if command == "freeze-tracking":
        return progress.freeze(*context, io._read(args.spec))
    inputs = (context, *_get(args, "tracking"), io._read(args.events), args.expected_head)
    if command == "append-progress":
        return progress.append(*inputs, io._read(args.event))
    if command == "progress":
        return progress.analyze(*inputs)
    return {"verified": progress.verify_report(*inputs, *_get(args, "report"))}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        if args.command.startswith("verify-"):
            print("verified")
        else:
            io._write(args.output, result)
            print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError):
        print("Change impact research operation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
