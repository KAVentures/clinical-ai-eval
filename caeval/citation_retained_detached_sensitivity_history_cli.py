"""Private metadata-only sensitivity history inspection.

The history and every ordered adjacent sensitivity receipt require
independently retained pins. No original clinical or transport
directories are opened by this module.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_private_directory as private
from . import citation_retained_detached_history as history
from . import citation_retained_detached_history_structure as history_structure
from . import citation_retained_detached_sensitivity_history as sensitivity_history
from . import citation_retained_detached_sensitivity_structure as structure


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("inspect", "verify"):
        cmd = sub.add_parser(action)
        cmd.add_argument("--history", required=True)
        cmd.add_argument("--history-pin", required=True)
        cmd.add_argument("--sensitivity", nargs=2, action="append", required=True,
                         metavar=("PRIVATE_RECEIPT", "SENSITIVITY_SHA256"))
        cmd.add_argument("--checkpoint-position", type=int)
        cmd.add_argument("--checkpoint-pin")
        cmd.add_argument("--out", required=True)
        if action == "verify":
            cmd.add_argument("--receipt", required=True)
            cmd.add_argument("--receipt-pin", required=True)
    return p


def _anchor(args, count):
    qual.require((args.checkpoint_position is None) == (args.checkpoint_pin is None),
                 "independent checkpoint requires position and pin")
    if args.checkpoint_position is None:
        return None
    return history._anchor({"position": args.checkpoint_position,
                            "checkpoint_sha256": args.checkpoint_pin}, count)


def _execute(args):
    pins = qual.array(args.sensitivity, history.MAX_SNAPSHOTS - 1, 1)
    for path, pin in pins:
        qual.digest(pin)
    qual.digest(args.history_pin)
    if args.action == "verify":
        qual.digest(args.receipt_pin)
    receipt = private.read_private_file(args.history)
    p, _, _, _, _ = history_structure._read_header(receipt, args.history_pin)
    count = p["snapshot_count"]
    qual.require(len(pins) == count - 1, "adjacent sensitivity receipt roster differs from history")
    anchor = _anchor(args, count)
    history_structure.inspect(receipt, args.history_pin, expected_checkpoint=anchor)
    checkpoints = [row["payload"] for row in p["checkpoints"]]
    prior = None
    if args.action == "verify":
        prior = private.read_private_file(args.receipt)
        prior_payload = qual.open_envelope(prior, sensitivity_history.SCHEMA, args.receipt_pin)
        qual.require(prior_payload["history_sha256"] == args.history_pin and
                     prior_payload["sensitivity_sha256s"] == [pin for _, pin in pins],
                     "sensitivity history verification receipt belongs to different inputs")
        for flag in history.FALSE_FLAGS + ("native_transports_independently_inspected",
                                           "joint_task_trajectory_established",
                                           "statistical_confidence_intervals_computed"):
            qual.require(prior_payload[flag] is False,
                         "sensitivity history verification claims unestablished authority")

    items = []
    total = 0
    for i, (path, pin) in enumerate(pins):
        value = private.read_private_file(path)
        header = structure._header(value, pin, None)
        sensitivity_history._link(header, p, checkpoints[i + 1], checkpoints[i])
        total += len(qual.canonical(value))
        qual.require(total <= sensitivity_history.MAX_SENSITIVITY_BYTES,
                     "aggregate sensitivity history receipt budget exceeded")
        items.append((value, pin))
    if prior is None:
        return sensitivity_history.inspect(receipt, args.history_pin, items, expected_checkpoint=anchor)
    return sensitivity_history.verify(receipt, args.history_pin, items, prior,
                                      args.receipt_pin, expected_checkpoint=anchor)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        private.check_output_available(args.out)
        result = _execute(args)
        private.write_private_file(args.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Detached sensitivity history operation refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
