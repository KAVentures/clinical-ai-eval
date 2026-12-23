"""Private offline inspection of detached history structure and revision bounds.

Structure commands read metadata receipts only. Sensitivity commands
read exactly two native detached transport directories, not raw clinical
inputs. All outputs are restricted research metadata.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_private_directory as private
from . import citation_retained_detached_history_structure as structure
from . import citation_retained_detached_pair as pair
from . import citation_retained_detached_revision_sensitivity as sensitivity
from . import citation_retained_study_bundle_cli as native


def _pair_args(command, directories):
    for role in ("previous", "current"):
        command.add_argument("--" + role + ("-export-dir" if directories else "-history"), required=True)
        command.add_argument("--" + role + ("-index-pin" if directories else "-history-pin"), required=True)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("inspect-structure", "verify-structure", "compare-prefix",
                   "revision-bounds", "verify-revision-bounds"):
        cmd = sub.add_parser(action)
        cmd.add_argument("--out", required=True)
        if action in ("inspect-structure", "verify-structure"):
            cmd.add_argument("--history", required=True)
            cmd.add_argument("--history-pin", required=True)
            cmd.add_argument("--checkpoint-position", type=int)
            cmd.add_argument("--checkpoint-pin")
        elif action == "compare-prefix":
            _pair_args(cmd, False)
        else:
            _pair_args(cmd, True)
        if action.startswith("verify-"):
            cmd.add_argument("--receipt", required=True)
            cmd.add_argument("--receipt-pin", required=True)
    return p


def _anchor(args):
    qual.require((args.checkpoint_position is None) == (args.checkpoint_pin is None),
                 "independent checkpoint requires position and pin")
    if args.checkpoint_position is None:
        return None
    return {"position": args.checkpoint_position, "checkpoint_sha256": args.checkpoint_pin}


def _structure(args):
    value = private.read_private_file(args.history)
    anchor = _anchor(args)
    if args.action == "inspect-structure":
        return structure.inspect(value, args.history_pin, expected_checkpoint=anchor)
    receipt = private.read_private_file(args.receipt)
    return structure.verify(value, args.history_pin, receipt, args.receipt_pin,
                            expected_checkpoint=anchor)


def _prefix(args):
    first = private.read_private_file(args.previous_history)
    # Check the earlier history before opening the current one.
    structure.inspect(first, args.previous_history_pin)
    second = private.read_private_file(args.current_history)
    return structure.prefix_compare(first, args.previous_history_pin,
                                    second, args.current_history_pin)


def _revision(args):
    old_pin, new_pin = qual.digest(args.previous_index_pin), qual.digest(args.current_index_pin)
    prior = None
    if args.action == "verify-revision-bounds":
        prior = private.read_private_file(args.receipt)
        p = qual.open_envelope(prior, sensitivity.SCHEMA, args.receipt_pin)
        qual.require(p["previous_index_sha256"] == old_pin and p["current_index_sha256"] == new_pin,
                     "detached sensitivity receipt belongs to different indexes")
        for flag in (
            "individual_reference_transitions_reconstructed",
            "joint_transition_assignment_established",
            "statistical_confidence_intervals_computed",
            "qualification_and_external_pooled",
            "previous_reference_superseded",
            "current_reference_selected_as_truth",
            "original_bundles_independently_replayed",
            "actual_provider_execution_verified",
            "clinical_validation", "decision_grade", "deployment_authorized",
        ):
            qual.require(p[flag] is False, "detached sensitivity receipt claims unestablished authority")
    first, a = native._read_export(args.previous_export_dir, old_pin)
    second, b = native._read_export(
        args.current_export_dir, new_pin,
        validate_index=lambda index: pair.preflight_indexes(first, old_pin, index, new_pin))
    comparison = pair._inspect_verified(first, a, second, b)
    result = sensitivity._from_verified(first, a, second, b, comparison)
    if prior is not None:
        pair._equal(result, prior, "detached revision sensitivity does not replay")
    return result


def _execute(args):
    if args.action in ("inspect-structure", "verify-structure"):
        return _structure(args)
    if args.action == "compare-prefix":
        return _prefix(args)
    return _revision(args)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        private.check_output_available(args.out)
        result = _execute(args)
        private.write_private_file(args.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Detached research diagnostic refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
