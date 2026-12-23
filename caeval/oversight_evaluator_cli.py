"""Trusted offline evaluator qualification and native holdout bridge CLI."""
import argparse
import os
import stat
import sys
from pathlib import Path

from . import oversight_audit as audit
from . import oversight_audit_cli as io
from . import oversight_evaluator_qualification as qualification
from . import oversight_holdout_bridge as bridge


def _private_keys(path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    if path.is_symlink():
        raise audit.AuditError("unsafe key file")
    with os.fdopen(os.open(path, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        audit._require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                       "invalid key file")
        if os.name == "posix":
            audit._require(info.st_uid == os.getuid() and
                           not info.st_mode & 0o077, "unsafe key permissions")
        raw = stream.read(1025)
    audit._require(len(raw) <= 1024, "key file exceeds limit")
    import json
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=io._unique,
                       parse_constant=io._constant)
    audit._fields(value, ("native_key_hex", "opaque_key_hex"),
                  "invalid key document")
    return (bytes.fromhex(audit._digest(value["native_key_hex"])),
            bytes.fromhex(audit._digest(value["opaque_key_hex"])))


def _bridge_options(parser):
    for name in ("manifest", "native-receipt", "keys", "metadata", "settings"):
        parser.add_argument("--" + name, type=Path, required=True)


def _bridge_inputs(args):
    return (io._read(args.manifest), io._read(args.native_receipt),
            *_private_keys(args.keys), io._read(args.metadata),
            io._read(args.settings))


def _qualification_options(parser):
    io._draw_options(parser)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--predictions-sha256", required=True)
    parser.add_argument("--reviews", type=Path, required=True)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    holdout = sub.add_parser("freeze-holdout")
    _bridge_options(holdout)
    io._output(holdout)
    verify = sub.add_parser("verify-holdout")
    _bridge_options(verify)
    verify.add_argument("--binding", type=Path, required=True)
    verify.add_argument("--binding-sha256", required=True)
    resolve = sub.add_parser("resolve-private-packet")
    _bridge_options(resolve)
    resolve.add_argument("--binding", type=Path, required=True)
    resolve.add_argument("--binding-sha256", required=True)
    resolve.add_argument("--draw", type=Path, required=True)
    resolve.add_argument("--draw-sha256", required=True)
    resolve.add_argument("--packet", type=Path, required=True)
    resolve.add_argument("--packet-sha256", required=True)
    resolve.add_argument("--reviewer", required=True)
    resolve.add_argument("--reviews", type=Path)
    io._output(resolve)
    extract = sub.add_parser("extract-audit-plan")
    extract.add_argument("--binding", type=Path, required=True)
    extract.add_argument("--binding-sha256", required=True)
    io._output(extract)
    predictions = sub.add_parser("freeze-predictions")
    io._plan_options(predictions)
    predictions.add_argument("--evaluator-sha256", required=True)
    predictions.add_argument("--rows", type=Path, required=True)
    io._output(predictions)
    analyze = sub.add_parser("measure-evaluator")
    _qualification_options(analyze)
    io._output(analyze)
    verify_q = sub.add_parser("verify-evaluator")
    _qualification_options(verify_q)
    verify_q.add_argument("--report", type=Path, required=True)
    verify_q.add_argument("--report-sha256", required=True)
    return parser


def run(args):
    cmd = args.command
    if cmd == "freeze-holdout":
        return bridge.freeze(*_bridge_inputs(args))
    if cmd == "verify-holdout":
        return {"verified": bridge.verify(
            *_bridge_inputs(args), io._read(args.binding), args.binding_sha256)}
    if cmd == "resolve-private-packet":
        return bridge.resolve_packet(
            *_bridge_inputs(args), io._read(args.binding), args.binding_sha256,
            io._read(args.draw), args.draw_sha256, io._read(args.packet),
            args.packet_sha256, args.reviewer,
            io._read(args.reviews) if args.reviews else None)
    if cmd == "extract-audit-plan":
        binding = audit._open(io._read(args.binding), bridge.SCHEMA,
                              args.binding_sha256)
        audit._require(isinstance(binding, dict) and
                       isinstance(binding.get("audit_plan"), dict),
                       "invalid native binding")
        plan = binding["audit_plan"]
        audit._require("sha256" in plan, "invalid audit plan")
        audit.verify_plan(plan, plan["sha256"])
        # This operation verifies envelope integrity only. Native verification
        # requires verify-holdout with the manifest, original settings and keys.
        return plan
    if cmd == "freeze-predictions":
        return qualification.freeze_predictions(
            io._read(args.plan), args.plan_sha256, args.evaluator_sha256,
            io._read(args.rows))
    inputs = (*io._inputs(args), io._read(args.predictions),
              args.predictions_sha256, io._read(args.reviews))
    if cmd == "measure-evaluator":
        return qualification.analyze(*inputs)
    return {"verified": qualification.verify_report(
        *inputs, io._read(args.report), args.report_sha256)}


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        if args.command.startswith("verify-"):
            print("verified")
        else:
            io._write(args.output, result)
            if "sha256" in result:
                print(result["sha256"])
    except (OSError, ValueError, TypeError, RecursionError, ArithmeticError):
        print("Protected audit evaluator operation rejected or failed.",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
