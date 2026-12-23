"""Offline protected multi-evaluator panel research workbench."""
import argparse
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_panel_protocol as protocol
from . import oversight_panel_analysis as analysis
from . import oversight_panel_contrasts as contrasts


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
    for name in ("freeze", "analyze", "verify", "contrasts", "verify-contrasts"):
        cmd = sub.add_parser(name)
        _envelope(cmd, "plan")
        cmd.add_argument("--evaluators", type=Path, required=True)
        if name == "freeze":
            cmd.add_argument("--spec", type=Path, required=True)
        else:
            _envelope(cmd, "draw")
            _envelope(cmd, "panel")
            cmd.add_argument("--reviews", type=Path, required=True)
        if name.startswith("verify"):
            _envelope(cmd, "report")
        else:
            io._output(cmd)
    return p


def run(args):
    command = args.command
    base = _get(args, "plan")
    evaluators = io._read(args.evaluators)
    if command == "freeze":
        return protocol.freeze(*base, evaluators, io._read(args.spec))
    inputs = (*base, *_get(args, "draw"), evaluators, *_get(args, "panel"),
              io._read(args.reviews))
    if command == "analyze":
        return analysis.analyze(*inputs)
    if command == "contrasts":
        return contrasts.analyze(*inputs)
    verifier = analysis.verify_report if command == "verify" else contrasts.verify_report
    return {"verified": verifier(*inputs, *_get(args, "report"))}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        if args.command.startswith("verify"):
            print("verified protected panel report")
        else:
            io._write(args.output, result)
            print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError, KeyError):
        print("Protected panel research operation rejected or failed.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
