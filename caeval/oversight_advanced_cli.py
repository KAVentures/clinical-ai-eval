"""Offline research CLI for sequential and sensitivity analyses.

All inputs are pinned JSON envelopes or explicitly supplied local records.
No network requests, live clinical actions, clinical scoring authority or
automatic decisions are exposed. These are separate research protocols;
combining their intervals into a single claim requires prespecified joint
multiplicity control outside this module.
"""
import argparse
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_model_assisted as assisted
from . import oversight_reference_sensitivity as reference
from . import oversight_sequential as sequential
from . import oversight_transport_sensitivity as transport

METHODS = {
    "assisted": assisted,
    "reference": reference,
    "transport": transport,
}


def _envelope(parser, name):
    parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--" + name + "-sha256", required=True)


def _report(parser):
    _envelope(parser, "report")


def _sequential(parser, *, schedule=False):
    io._draw_options(parser)
    _envelope(parser, "sequential")
    if schedule:
        _envelope(parser, "schedule")


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in sorted(METHODS):
        freeze = sub.add_parser("freeze-" + name)
        io._plan_options(freeze)
        freeze.add_argument("--spec", required=True, type=Path)
        io._output(freeze)
        analyze = sub.add_parser("analyze-" + name)
        io._draw_options(analyze)
        _envelope(analyze, "protocol")
        analyze.add_argument("--reviews", type=Path, required=True)
        io._output(analyze)
        verify = sub.add_parser("verify-" + name)
        io._draw_options(verify)
        _envelope(verify, "protocol")
        verify.add_argument("--reviews", type=Path, required=True)
        _report(verify)

    tipping = sub.add_parser("reference-tipping")
    io._draw_options(tipping)
    tipping.add_argument("--reviews", type=Path, required=True)
    io._output(tipping)

    freeze_seq = sub.add_parser("freeze-sequential")
    io._plan_options(freeze_seq)
    freeze_seq.add_argument("--looks", type=Path, required=True)
    io._output(freeze_seq)

    schedule = sub.add_parser("schedule")
    _sequential(schedule)
    io._output(schedule)

    packet = sub.add_parser("interim-packet")
    _sequential(packet, schedule=True)
    packet.add_argument("--look", type=int, required=True)
    packet.add_argument("--reviewer", required=True)
    packet.add_argument("--reviews", type=Path, required=True)
    io._output(packet)

    analyze = sub.add_parser("analyze-sequential")
    _sequential(analyze, schedule=True)
    analyze.add_argument("--snapshots", type=Path, required=True)
    io._output(analyze)

    verify = sub.add_parser("verify-sequential")
    _sequential(verify, schedule=True)
    verify.add_argument("--snapshots", type=Path, required=True)
    _report(verify)
    return parser


def _sequential_args(args):
    inputs = (*io._inputs(args), io._read(args.sequential),
              args.sequential_sha256)
    if args.command == "schedule":
        return inputs
    return (*inputs, io._read(args.schedule), args.schedule_sha256)


def run(args):
    command = args.command
    if command == "reference-tipping":
        return reference.tipping_points(*io._inputs(args),
                                        io._read(args.reviews))
    if command == "freeze-sequential":
        return sequential.freeze(io._read(args.plan), args.plan_sha256,
                                 io._read(args.looks))
    if command == "schedule":
        return sequential.schedule(*_sequential_args(args))
    if command == "interim-packet":
        return sequential.packet(*_sequential_args(args), args.look,
                                 args.reviewer, io._read(args.reviews))
    if command == "analyze-sequential":
        return sequential.analyze(*_sequential_args(args),
                                  io._read(args.snapshots))
    if command == "verify-sequential":
        return {"verified": sequential.verify_report(
            *_sequential_args(args), io._read(args.snapshots),
            io._read(args.report), args.report_sha256)}
    operation, method = command.split("-", 1)
    module = METHODS[method]
    if operation == "freeze":
        return module.freeze(io._read(args.plan), args.plan_sha256,
                             io._read(args.spec))
    inputs = (*io._inputs(args), io._read(args.protocol),
              args.protocol_sha256, io._read(args.reviews))
    if operation == "analyze":
        return module.analyze(*inputs)
    return {"verified": module.verify_report(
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
        print("Protected audit advanced research operation rejected or failed.",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
