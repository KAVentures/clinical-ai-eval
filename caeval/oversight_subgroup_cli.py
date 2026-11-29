"""Offline prespecified subgroup qualification diagnostics."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_subgroup_qualification as groups


def _base(parser):
    io._plan_options(parser)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--predictions-sha256", required=True)


def _analysis(parser):
    _base(parser)
    parser.add_argument("--draw", type=Path, required=True)
    parser.add_argument("--draw-sha256", required=True)
    parser.add_argument("--subgroups", type=Path, required=True)
    parser.add_argument("--subgroups-sha256", required=True)
    parser.add_argument("--reviews", type=Path, required=True)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    freeze = sub.add_parser("freeze")
    _base(freeze)
    freeze.add_argument("--settings", type=Path, required=True)
    io._output(freeze)
    analyze = sub.add_parser("analyze")
    _analysis(analyze)
    io._output(analyze)
    verify = sub.add_parser("verify")
    _analysis(verify)
    verify.add_argument("--report", type=Path, required=True)
    verify.add_argument("--report-sha256", required=True)
    return parser


def run(args):
    plan = (io._read(args.plan), args.plan_sha256)
    predictions = (io._read(args.predictions), args.predictions_sha256)
    if args.command == "freeze":
        return groups.freeze(*plan, *predictions, io._read(args.settings))
    inputs = (*plan, io._read(args.draw), args.draw_sha256, *predictions,
              io._read(args.subgroups), args.subgroups_sha256, io._read(args.reviews))
    if args.command == "analyze":
        return groups.analyze(*inputs)
    return {"verified": groups.verify_report(
        *inputs, io._read(args.report), args.report_sha256)}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        if args.command == "verify":
            print("verified")
        else:
            io._write(args.output, result)
            print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError):
        print("Subgroup diagnostic operation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
