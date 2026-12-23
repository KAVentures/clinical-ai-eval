"""Offline paired evaluator comparison CLI."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_paired_evaluator as paired


def _predictions(parser):
    io._plan_options(parser)
    for name in ("baseline", "candidate"):
        parser.add_argument("--" + name, type=Path, required=True)
        parser.add_argument("--" + name + "-sha256", required=True)


def _comparison(parser):
    _predictions(parser)
    parser.add_argument("--draw", type=Path, required=True)
    parser.add_argument("--draw-sha256", required=True)
    parser.add_argument("--comparison", type=Path, required=True)
    parser.add_argument("--comparison-sha256", required=True)
    parser.add_argument("--reviews", type=Path, required=True)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    freeze = sub.add_parser("freeze")
    _predictions(freeze)
    freeze.add_argument("--settings", type=Path, required=True)
    io._output(freeze)
    analyze = sub.add_parser("analyze")
    _comparison(analyze)
    io._output(analyze)
    verify = sub.add_parser("verify")
    _comparison(verify)
    verify.add_argument("--report", type=Path, required=True)
    verify.add_argument("--report-sha256", required=True)
    return parser


def run(args):
    plan = (io._read(args.plan), args.plan_sha256)
    predictions = (io._read(args.baseline), args.baseline_sha256,
                   io._read(args.candidate), args.candidate_sha256)
    if args.command == "freeze":
        return paired.freeze(*plan, *predictions, io._read(args.settings))
    inputs = (*plan, io._read(args.draw), args.draw_sha256,
              *predictions, io._read(args.comparison), args.comparison_sha256,
              io._read(args.reviews))
    if args.command == "analyze":
        return paired.analyze(*inputs)
    return {"verified": paired.verify_report(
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
        print("Paired evaluator operation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
