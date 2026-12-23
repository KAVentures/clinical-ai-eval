"""Local restricted prospective shadow-study research CLI.

Does not ingest live clinical data, send alerts, authorize a deployment,
or control a clinical system. Inputs are opaque, independently governed
research commitments. Outputs are restricted custodian artifacts.
"""
import argparse
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_shadow_protocol as protocol
from . import oversight_shadow_ledger as ledger
from . import oversight_shadow_report as report
from . import oversight_shadow_signal as signal


def _envelope(parser, name):
    parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--" + name + "-sha256", required=True)


def _context(parser):
    _envelope(parser, "snapshot")
    _envelope(parser, "protocol")


def _events(parser):
    _context(parser)
    parser.add_argument("--events", type=Path, required=True)
    parser.add_argument("--expected-head", required=True)


def _get(args, *names):
    result = []
    for name in names:
        result.extend((io._read(getattr(args, name)), getattr(args, name + "_sha256")))
    return tuple(result)


def build_parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    freeze = sub.add_parser("freeze")
    _envelope(freeze, "snapshot")
    freeze.add_argument("--spec", type=Path, required=True)
    io._output(freeze)
    roster = sub.add_parser("roster-commitment")
    roster.add_argument("--protocol-sha256", required=True)
    roster.add_argument("--site", required=True)
    roster.add_argument("--window", type=int, required=True)
    roster.add_argument("--episode-keys", type=Path, required=True)
    io._output(roster)
    for name in ("append", "checkpoint", "report", "verify-report",
                 "signal-report", "verify-signal"):
        command = sub.add_parser(name)
        _events(command)
        if name == "append":
            command.add_argument("--event", type=Path, required=True)
        if name in ("report", "verify-report", "signal-report", "verify-signal"):
            command.add_argument("--as-of", required=True)
        if name in ("signal-report", "verify-signal"):
            _envelope(command, "signal")
            command.add_argument("--checkpoints", type=Path, required=True)
        if name.startswith("verify-"):
            _envelope(command, "report")
        else:
            io._output(command)
    freeze_signal = sub.add_parser("freeze-signal")
    _context(freeze_signal)
    freeze_signal.add_argument("--spec", type=Path, required=True)
    io._output(freeze_signal)
    return p


def run(args):
    command = args.command
    if command == "roster-commitment":
        return {"sha256": report.roster_commitment(
            args.protocol_sha256, args.site, args.window, io._read(args.episode_keys))}
    if command == "freeze":
        return protocol.freeze(*_get(args, "snapshot"), io._read(args.spec))
    context = _get(args, "snapshot", "protocol")
    if command == "freeze-signal":
        return signal.freeze(*context, io._read(args.spec))
    events = io._read(args.events)
    inputs = (*context, events, args.expected_head)
    if command == "append":
        return ledger.append(*inputs, io._read(args.event))
    if command == "checkpoint":
        return ledger.checkpoint(*inputs)
    if command == "report":
        return report.analyze(*inputs, args.as_of)
    if command == "verify-report":
        return {"verified": report.verify_report(
            *inputs, args.as_of, *_get(args, "report"))}
    inputs = (*context, *_get(args, "signal"), events, args.expected_head,
              args.as_of, io._read(args.checkpoints))
    if command == "signal-report":
        return signal.analyze(*inputs)
    return {"verified": signal.verify_report(*inputs, *_get(args, "report"))}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        if args.command.startswith("verify-"):
            print("verified")
        else:
            io._write(args.output, result)
            print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError, KeyError):
        print("Shadow research operation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
