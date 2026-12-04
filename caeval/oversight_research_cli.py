"""Offline research CLI: fixed-grid allocation and matched policy benchmarks."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_allocation as allocation
from . import oversight_policy_benchmark as benchmark


def _reference_options(parser):
    io._plan_options(parser)
    parser.add_argument("--reference", type=Path, required=True)


def _benchmark_options(parser):
    _reference_options(parser)
    parser.add_argument("--benchmark", type=Path, required=True)
    parser.add_argument("--benchmark-sha256", required=True)
    parser.add_argument("--seed-reveals", type=Path, required=True)


def build_parser():
    parser = argparse.ArgumentParser(
        description="Research-only protected audit allocation and benchmarking")
    sub = parser.add_subparsers(dest="command", required=True)
    grid = sub.add_parser("allocation")
    io._plan_options(grid)
    grid.add_argument("--grid", type=Path, required=True)
    io._output(grid)
    check_grid = sub.add_parser("verify-allocation")
    io._plan_options(check_grid)
    check_grid.add_argument("--grid", type=Path, required=True)
    check_grid.add_argument("--report", type=Path, required=True)
    check_grid.add_argument("--report-sha256", required=True)
    reference = sub.add_parser("seal-reference")
    io._plan_options(reference)
    reference.add_argument("--rows", type=Path, required=True)
    io._output(reference)
    freeze = sub.add_parser("freeze-benchmark")
    io._plan_options(freeze)
    freeze.add_argument("--spec", type=Path, required=True)
    io._output(freeze)
    run = sub.add_parser("benchmark")
    _benchmark_options(run)
    io._output(run)
    verify = sub.add_parser("verify-benchmark")
    _benchmark_options(verify)
    verify.add_argument("--report", type=Path, required=True)
    verify.add_argument("--report-sha256", required=True)
    return parser


def run(args):
    base = io._read(args.plan)
    base_sha = args.plan_sha256
    if args.command == "allocation":
        return allocation.plan(base, base_sha, io._read(args.grid))
    if args.command == "verify-allocation":
        return {"verified": allocation.verify(
            base, base_sha, io._read(args.grid), io._read(args.report),
            args.report_sha256)}
    if args.command == "seal-reference":
        return benchmark.seal_reference(base, base_sha, io._read(args.rows))
    if args.command == "freeze-benchmark":
        return benchmark.freeze(base, base_sha, io._read(args.spec))
    inputs = (base, base_sha, io._read(args.benchmark), args.benchmark_sha256,
              io._read(args.reference), io._read(args.seed_reveals))
    if args.command == "benchmark":
        return benchmark.analyze(*inputs)
    return {"verified": benchmark.verify_report(
        *inputs, io._read(args.report), args.report_sha256)}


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
        print("Protected audit research operation rejected or failed.",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
