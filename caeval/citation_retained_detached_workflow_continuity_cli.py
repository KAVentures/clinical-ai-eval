"""Private dossier continuity comparison with explicit analysis selection policy."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import citation_applicability as qual
from . import citation_private_directory as private
from . import citation_retained_detached_workflow_cli as dossier
from . import citation_retained_detached_workflow_continuity as continuity


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for action in ("compare", "verify"):
        command = sub.add_parser(action)
        for side in ("previous", "current"):
            for name in ("plan", "plan-pin", "dossier-dir", "index-pin"):
                command.add_argument("--" + side + "-" + name, required=True)
        command.add_argument("--selection-mode", choices=continuity.SELECTION_MODES, default="preserve")
        command.add_argument("--out", required=True)
        if action == "verify":
            command.add_argument("--receipt", required=True)
            command.add_argument("--receipt-pin", required=True)
    return p


def _prior(args):
    if args.action == "compare":
        return None
    qual.digest(args.receipt_pin)
    value = private.read_private_file(args.receipt)
    p = qual.open_envelope(value, continuity.SCHEMA, args.receipt_pin)
    for field, expected in (
        ("previous_workflow_index_sha256", args.previous_index_pin),
        ("current_workflow_index_sha256", args.current_index_pin),
        ("previous_plan_sha256", args.previous_plan_pin),
        ("current_plan_sha256", args.current_plan_pin),
        ("selection_mode", args.selection_mode),
    ):
        qual.require(p[field] == expected, "dossier continuity receipt belongs to different inputs")
    for flag in continuity.FLAGS:
        qual.require(p[flag] is False, "dossier continuity receipt claims unestablished authority")
    return value


def _execute(args):
    for pin in (args.previous_plan_pin, args.current_plan_pin, args.previous_index_pin, args.current_index_pin):
        qual.digest(pin)
    prior = _prior(args)
    previous_plan = private.read_private_file(args.previous_plan)
    current_plan = private.read_private_file(args.current_plan)
    continuity.preflight_plans(previous_plan, args.previous_plan_pin, current_plan,
                               args.current_plan_pin, selection_mode=args.selection_mode)
    # Authenticate both exact index headers before opening dossier
    # members. The original descriptor-bound reader repeats every
    # check with the same independent pin, so the early header read
    # is not trusted as a substitute for complete directory reads.
    previous_index = private.read_private_file(Path(args.previous_dossier_dir) / "index.json")
    current_index = private.read_private_file(Path(args.current_dossier_dir) / "index.json")
    continuity.preflight_indexes(
        previous_index, args.previous_index_pin, previous_plan, args.previous_plan_pin,
        current_index, args.current_index_pin, current_plan, args.current_plan_pin,
        selection_mode=args.selection_mode)
    previous_index, previous_files = dossier._read_dossier(
        args.previous_dossier_dir, args.previous_index_pin, previous_plan, args.previous_plan_pin)
    current_index, current_files = dossier._read_dossier(
        args.current_dossier_dir, args.current_index_pin, current_plan, args.current_plan_pin)
    values = (previous_index, args.previous_index_pin, previous_plan, args.previous_plan_pin, previous_files,
              current_index, args.current_index_pin, current_plan, args.current_plan_pin, current_files)
    if prior is None:
        return continuity.compare(*values, selection_mode=args.selection_mode)
    return continuity.verify(*values, prior, args.receipt_pin, selection_mode=args.selection_mode)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        private.check_output_available(args.out)
        result = _execute(args)
        private.write_private_file(args.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Detached dossier continuity comparison refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
