"""Private command line for bundle-bound lifecycle research diagnostics."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability_cli as io
from . import citation_private_directory as private_dir
from . import citation_retained_study_bundle as bundle
from . import citation_retained_bundle_investigation_cli as inputs
from . import citation_retained_bundle_lifecycle as lifecycle

ROSTER = "citation-retained-bundle-monitor-roster/1"


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for name in ("roster", "freeze", "report", "verify", "history", "verify-history",
                 "dependencies", "verify-dependencies"):
        cmd = sub.add_parser(name)
        inputs._base(cmd)
        inputs._required(cmd, "out")
        if name in ("roster", "freeze"):
            cmd.add_argument("--partition", choices=("qualification", "external"))
        if name == "roster":
            continue
        if name in ("dependencies", "verify-dependencies"):
            inputs._snapshot_flags(cmd, "previous-")
            inputs._snapshot_flags(cmd, "current-")
        else:
            inputs._snapshot_flags(cmd)
            if name == "freeze":
                inputs._required(cmd, "spec")
            else:
                inputs._required(cmd, "design", "design-pin")
        if name in ("report", "verify"):
            inputs._required(cmd, "observations", "as-of")
        if name in ("history", "verify-history"):
            inputs._required(cmd, "checkpoints")
            cmd.add_argument("--expected-prior")
        if name.startswith("verify"):
            inputs._required(cmd, "receipt", "receipt-pin")
    return p


def _execute(a):
    scope, common = inputs._base_args(a)
    action = a.action
    if action == "roster":
        rows = lifecycle.roster(*common, partition=a.partition)
        from . import citation_applicability as qual
        return qual.seal(ROSTER, {
            "scope": scope, "partition": a.partition,
            "input_manifest_sha256": a.manifest_pin, "prepared_sha256": a.prepared_pin,
            "entries": rows, "reference_labels_consumed": False,
            "actual_provider_identity_verified": False, "clinical_validation": False,
            "decision_grade": False, "deployment_authorized": False,
        })
    if action in ("dependencies", "verify-dependencies"):
        args = (*common, inputs._snapshot(a, scope, "previous_"),
                inputs._snapshot(a, scope, "current_"))
        if action == "dependencies":
            return lifecycle.compare_dependencies(*args)
        return lifecycle.verify_dependencies(*args, private_dir.read_private_file(a.receipt), a.receipt_pin)
    args = (*common, inputs._snapshot(a, scope))
    if action == "freeze":
        return lifecycle.freeze(*args, private_dir.read_private_file(a.spec), partition=a.partition)
    args = (*args, private_dir.read_private_file(a.design), a.design_pin)
    if action in ("report", "verify"):
        args = (*args, private_dir.read_private_file(a.observations), a.as_of)
        if action == "report":
            return lifecycle.report(*args)
        return lifecycle.verify(*args, private_dir.read_private_file(a.receipt), a.receipt_pin)
    args = (*args, private_dir.read_private_file(a.checkpoints))
    if action == "history":
        return lifecycle.history_report(*args, expected_prior=a.expected_prior)
    return lifecycle.verify_history(*args, private_dir.read_private_file(a.receipt), a.receipt_pin,
                                    expected_prior=a.expected_prior)


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        result = _execute(a)
        io.write(a.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Bundle lifecycle operation refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
