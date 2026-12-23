"""Private metadata-only sensitivity structure and integer diagnostics CLI.

All receipt paths and independent pins are explicit operator inputs.
No detached export directory or original clinical input is opened.
Results are exclusive private files using the canonical IO helpers.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_private_directory as private
from . import citation_retained_detached_joint_diagnostic as joint
from . import citation_retained_detached_sensitivity_structure as structure
from . import citation_retained_detached_transport_constraints as transport


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    spec = sub.add_parser("freeze-spec")
    spec.add_argument("--enumeration-nodes-per-view", type=int,
                      default=transport.DEFAULT_ENUMERATION_NODES)
    spec.add_argument("--total-enumeration-nodes", type=int,
                      default=joint.DEFAULT_TOTAL_ENUMERATION_NODES)
    spec.add_argument("--out", required=True)
    for action in ("inspect-structure", "verify-structure", "diagnose", "verify-diagnostic"):
        cmd = sub.add_parser(action)
        cmd.add_argument("--sensitivity", required=True)
        cmd.add_argument("--sensitivity-pin", required=True)
        cmd.add_argument("--previous-index-pin")
        cmd.add_argument("--current-index-pin")
        cmd.add_argument("--out", required=True)
        if action in ("diagnose", "verify-diagnostic"):
            cmd.add_argument("--spec", required=True)
            cmd.add_argument("--spec-pin", required=True)
        if action.startswith("verify-"):
            cmd.add_argument("--receipt", required=True)
            cmd.add_argument("--receipt-pin", required=True)
    return p


def _indexes(args):
    a, b = args.previous_index_pin, args.current_index_pin
    qual.require((a is None) == (b is None), "independent index commitments must be supplied together")
    if a is None:
        return None
    return {"previous_index_sha256": qual.digest(a), "current_index_sha256": qual.digest(b)}


def _execute(args):
    if args.action == "freeze-spec":
        return joint.freeze_spec(args.enumeration_nodes_per_view, args.total_enumeration_nodes)
    pin = qual.digest(args.sensitivity_pin)
    indexes = _indexes(args)
    # Check all independent pin syntax before opening any receipt.
    if args.action.startswith("verify-"):
        qual.digest(args.receipt_pin)
    if args.action in ("diagnose", "verify-diagnostic"):
        qual.digest(args.spec_pin)
        spec = private.read_private_file(args.spec)
        joint._spec(spec, args.spec_pin)
    value = private.read_private_file(args.sensitivity)
    structure._header(value, pin, indexes)
    if args.action == "inspect-structure":
        return structure.inspect(value, pin, expected_indexes=indexes)
    if args.action == "verify-structure":
        prior = private.read_private_file(args.receipt)
        return structure.verify(value, pin, prior, args.receipt_pin, expected_indexes=indexes)
    if args.action == "diagnose":
        return joint.report(value, pin, spec, args.spec_pin, expected_indexes=indexes)
    prior = private.read_private_file(args.receipt)
    return joint.verify(value, pin, spec, args.spec_pin, prior, args.receipt_pin,
                        expected_indexes=indexes)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        private.check_output_available(args.out)
        result = _execute(args)
        private.write_private_file(args.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Detached sensitivity metadata operation refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
