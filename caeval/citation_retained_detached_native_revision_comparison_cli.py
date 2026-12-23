"""Private metadata-only native exact revision comparison CLI.

All four independently pinned receipts are explicitly named. The two
detached index headers are read before any native change matrix. No
transport members, raw physician responses or clinical inputs are read.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_private_directory as private
from . import citation_retained_detached_native_revision_comparison as compare
from . import citation_retained_detached_pair as pair
from . import citation_retained_detached_sensitivity_structure as structure


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("inspect", "verify"):
        command = sub.add_parser(action)
        for role in ("previous-index", "current-index", "sensitivity", "native-change"):
            command.add_argument("--" + role, required=True)
            command.add_argument("--" + role + "-pin", required=True)
        if action == "verify":
            command.add_argument("--receipt", required=True)
            command.add_argument("--receipt-pin", required=True)
        command.add_argument("--out", required=True)
    return p


def _execute(args):
    for pin in (args.previous_index_pin, args.current_index_pin,
                args.sensitivity_pin, args.native_change_pin):
        qual.digest(pin)
    prior = None
    if args.action == "verify":
        qual.digest(args.receipt_pin)
        prior = private.read_private_file(args.receipt)
        p = qual.open_envelope(prior, compare.SCHEMA, args.receipt_pin)
        for name, value in (
            ("previous_index_sha256", args.previous_index_pin),
            ("current_index_sha256", args.current_index_pin),
            ("sensitivity_sha256", args.sensitivity_pin),
            ("native_change_sha256", args.native_change_pin),
        ):
            qual.require(p[name] == value, "native revision comparison receipt belongs to different inputs")
        for flag in structure.FALSE_FLAGS + (
            "native_transports_independently_inspected",
            "original_native_revision_independently_replayed",
            "native_child_and_group_projections_independently_recomputed",
        ):
            qual.require(p[flag] is False, "native revision comparison claims unestablished authority")
    previous = private.read_private_file(args.previous_index)
    current = private.read_private_file(args.current_index)
    pair.preflight_indexes(previous, args.previous_index_pin, current, args.current_index_pin)
    sensitivity = private.read_private_file(args.sensitivity)
    structure._header(sensitivity, args.sensitivity_pin, {
        "previous_index_sha256": args.previous_index_pin,
        "current_index_sha256": args.current_index_pin,
    })
    change = private.read_private_file(args.native_change)
    values = (sensitivity, args.sensitivity_pin, change, args.native_change_pin,
              previous, args.previous_index_pin, current, args.current_index_pin)
    if prior is None:
        return compare.inspect(*values)
    return compare.verify(*values, prior, args.receipt_pin)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        private.check_output_available(args.out)
        result = _execute(args)
        private.write_private_file(args.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Detached native revision comparison refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
