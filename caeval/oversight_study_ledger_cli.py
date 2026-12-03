"""Trusted offline operator CLI for replayable protected audit studies."""
import argparse
import sqlite3
import sys
from pathlib import Path

from . import oversight_audit_cli as io
from . import oversight_study_ledger as ledger


def _db(parser, *, checkpoint=True, actor=False):
    parser.add_argument("--db", type=Path, required=True)
    if checkpoint:
        parser.add_argument("--head-sha256", required=True)
    if actor:
        parser.add_argument("--actor", required=True)


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("initialize")
    _db(init, checkpoint=False, actor=True)
    io._plan_options(init)
    screening = sub.add_parser("freeze-screening")
    _db(screening, actor=True)
    screening.add_argument("--evaluator-sha256", required=True)
    screening.add_argument("--rows", type=Path, required=True)
    draw = sub.add_parser("draw")
    _db(draw, actor=True)
    draw.add_argument("--seed", type=Path, required=True)
    status = sub.add_parser("status")
    _db(status)
    packet = sub.add_parser("packet")
    _db(packet, actor=True)
    io._output(packet)
    submit = sub.add_parser("submit")
    _db(submit, actor=True)
    submit.add_argument("--packet-sha256", required=True)
    submit.add_argument("--rows", type=Path, required=True)
    final = sub.add_parser("finalize")
    _db(final, actor=True)
    final.add_argument("--review-sha256", required=True)
    final.add_argument("--confirm-fixed-end", action="store_true")
    dossier = sub.add_parser("export-restricted-dossier")
    _db(dossier)
    io._output(dossier)
    verify = sub.add_parser("verify-restricted-dossier")
    verify.add_argument("--dossier", type=Path, required=True)
    verify.add_argument("--dossier-sha256", required=True)
    verify.add_argument("--head-sha256", required=True)
    return parser


def run(args):
    command = args.command
    if command == "initialize":
        return ledger.initialize(args.db, io._read(args.plan),
                                 args.plan_sha256, args.actor)
    if command == "freeze-screening":
        return ledger.add_screening(args.db, args.head_sha256, args.actor,
                                    args.evaluator_sha256, io._read(args.rows))
    if command == "draw":
        return ledger.open_draw(args.db, args.head_sha256, args.actor,
                                io._seed_file(args.seed))
    if command == "status":
        return ledger.inspect(args.db, args.head_sha256)
    if command == "packet":
        return ledger.packet(args.db, args.head_sha256, args.actor)
    if command == "submit":
        return ledger.submit_reviews(args.db, args.head_sha256, args.actor,
                                     args.packet_sha256, io._read(args.rows))
    if command == "finalize":
        return ledger.finalize(args.db, args.head_sha256, args.actor,
                               args.review_sha256,
                               confirm_fixed_end=args.confirm_fixed_end)
    if command == "export-restricted-dossier":
        return ledger.restricted_dossier(args.db, args.head_sha256)
    if command == "verify-restricted-dossier":
        return {"verified": ledger.verify_dossier(
            io._read(args.dossier), args.dossier_sha256, args.head_sha256)}
    raise ledger.LedgerError("unsupported operation")


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        result = run(args)
        if args.command in ("packet", "export-restricted-dossier"):
            io._write(args.output, result)
            print(result["sha256"])
        else:
            # Mutating commands return a checkpoint on stdout, not a second
            # output file which could fail after the database commits. The
            # trusted operator must retain this output independently.
            import json
            print(json.dumps(result, sort_keys=True, allow_nan=False))
    except (OSError, sqlite3.Error, ValueError, TypeError,
            RecursionError, ArithmeticError):
        print("Protected audit ledger operation rejected or failed.",
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
