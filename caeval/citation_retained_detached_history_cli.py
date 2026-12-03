"""Private offline CLI for an ordered retained citation reference history.

Paths and independent index pins are supplied explicitly by the operator.
Use the existing descriptor-bound detached transport reader. No original
response, reviewer packet or raw evaluation input is opened by this CLI.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_private_directory as private
from . import citation_retained_detached_history as history
from . import citation_retained_detached_pair as pair
from . import citation_retained_study_bundle_cli as native


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("inspect", "verify"):
        command = sub.add_parser(action)
        command.add_argument("--snapshot", action="append", nargs=2, required=True,
                             metavar=("PRIVATE_EXPORT_DIR", "INDEX_SHA256"))
        command.add_argument("--anchor-position", type=int)
        command.add_argument("--anchor-pin")
        command.add_argument("--out", required=True)
        if action == "verify":
            command.add_argument("--receipt", required=True)
            command.add_argument("--receipt-pin", required=True)
    return p


def _anchor(args, count):
    qual.require((args.anchor_position is None) == (args.anchor_pin is None),
                 "detached history anchor requires both position and pin")
    if args.anchor_position is None:
        return None
    return history._anchor({"position": args.anchor_position,
                            "checkpoint_sha256": args.anchor_pin}, count)


def _execute(args):
    rows = qual.array(args.snapshot, history.MAX_SNAPSHOTS, 1)
    pins = history._pins([row[1] for row in rows])
    anchor = _anchor(args, len(rows))
    prior = expected = None
    if args.action == "verify":
        prior = private.read_private_file(args.receipt)
        expected = history._receipt_header(prior, args.receipt_pin, pins, anchor)

    def load(position, pin, validate):
        # The existing reader checks its pinned index and exact role
        # roster before opening members, then performs native inspection.
        return native._read_export(rows[position][0], pin, validate_index=validate)

    result = history._assemble(pins, load, anchor=anchor, expected_checkpoints=expected)
    if prior is not None:
        pair._equal(result, prior, "detached history receipt does not replay")
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        private.check_output_available(args.out)
        result = _execute(args)
        private.write_private_file(args.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Detached research history operation refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
