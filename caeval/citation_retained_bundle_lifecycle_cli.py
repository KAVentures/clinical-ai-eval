"""Private command line for bundle-bound lifecycle research diagnostics."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_private_directory as private_dir
from . import citation_retained_study_bundle as bundle
from . import citation_retained_bundle_investigation_cli as inputs
from . import citation_retained_bundle_lifecycle as lifecycle
from . import citation_retained_cohort_monitor as impact
from . import citation_retained_monitor_history as history
from . import citation_retained_monitor_preflight as preflight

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


def _monitor_design(a, scope, snap):
    handoff = snap["result"]["payload"]["handoff"]
    design = inputs._bound(a, a.design, impact.DESIGN, a.design_pin,
                           {"scope": scope, "handoff_sha256": handoff["sha256"]})
    partition = design["payload"]["partition"]
    qual.require(partition in ("qualification", "external") if scope == "protected" else partition is None,
                 "monitor partition differs from pinned study scope")
    return design


def _checkpoints(a, scope, snap, design):
    rows = private_dir.read_private_file(a.checkpoints)
    expected = {**inputs._snapshot_links(a, scope, snap), "monitor_design_sha256": a.design_pin,
                "partition": design["payload"]["partition"]}
    for row in qual.array(rows, history.MAX_CHECKPOINTS, 1):
        qual.fields(row, ("observations", "as_of", "receipt", "receipt_sha256"))
        qual._day(row["as_of"])
        p = qual.open_envelope(row["receipt"], lifecycle.MONITOR, row["receipt_sha256"])
        inputs._authority(p)
        inputs._links(p, {**expected, "as_of": row["as_of"]})
        native = p["native_monitor_report"]
        n = qual.open_envelope(native, impact.REPORT, native["sha256"])
        inputs._authority(n)
        inputs._links(n, {"scope": scope, "partition": design["payload"]["partition"],
                          "monitor_design_sha256": a.design_pin, "handoff_sha256": design["payload"]["handoff_sha256"],
                          "as_of": row["as_of"]})
    if a.expected_prior is not None:
        qual.digest(a.expected_prior)
        qual.require(len(rows) >= 2, "prior checkpoint requires at least two snapshots")
    return rows


def _execute(a):
    scope, header = inputs._base_header(a)
    action = a.action
    if action in ("roster", "freeze"):
        qual.require((a.partition is not None) == (scope == "protected"),
                     "monitor partition must match study scope")
    if action == "roster":
        rows = lifecycle.roster(*inputs._base_inputs(a, scope, header), partition=a.partition)
        return qual.seal(ROSTER, {
            "scope": scope, "partition": a.partition,
            "input_manifest_sha256": a.manifest_pin, "prepared_sha256": a.prepared_pin,
            "entries": rows, "reference_labels_consumed": False,
            "actual_provider_identity_verified": False, "clinical_validation": False,
            "decision_grade": False, "deployment_authorized": False,
        })
    if action in ("dependencies", "verify-dependencies"):
        prior = None
        snaps = [inputs.files._snapshot_header(a, prefix, scope, header[2], header[0])
                 for prefix in ("previous_", "current_")]
        inputs.files._comparison_header(scope, *snaps)
        if action == "verify-dependencies":
            prior = inputs._bound(a, a.receipt, lifecycle.DEPENDENCY, a.receipt_pin, {
                **inputs._study_links(a, scope), "previous_result_sha256": snaps[0]["result_sha256"],
                "current_result_sha256": snaps[1]["result_sha256"],
            })
        args = (*inputs._base_inputs(a, scope, header),
                *(inputs.files._snapshot_inputs(a, prefix, scope, snap)
                  for prefix, snap in zip(("previous_", "current_"), snaps)))
        if action == "dependencies":
            return lifecycle.compare_dependencies(*args)
        return lifecycle.verify_dependencies(*args, prior, a.receipt_pin)
    snap = inputs.files._snapshot_header(a, "", scope, header[2], header[0])
    if action == "freeze":
        settings = private_dir.read_private_file(a.spec)
        args = (*inputs._base_inputs(a, scope, header), inputs.files._snapshot_inputs(a, "", scope, snap))
        return lifecycle.freeze(*args, settings, partition=a.partition)
    design = _monitor_design(a, scope, snap)
    context = preflight.context(snap, design, a.design_pin)
    prior = None
    if action in ("verify", "verify-history"):
        schema = lifecycle.MONITOR if action == "verify" else lifecycle.HISTORY
        expected = {**inputs._snapshot_links(a, scope, snap), "monitor_design_sha256": a.design_pin,
                    "partition": design["payload"]["partition"]}
        if action == "verify":
            expected["as_of"] = a.as_of
        prior = inputs._bound(a, a.receipt, schema, a.receipt_pin, expected)
    if action in ("report", "verify"):
        qual._day(a.as_of)
        rows = private_dir.read_private_file(a.observations)
        preflight.check_report(context, a.manifest_pin, a.prepared_pin, snap, a.design_pin,
                               rows, a.as_of, prior)
    else:
        rows = _checkpoints(a, scope, snap, design)
        preflight.check_history(context, a.manifest_pin, a.prepared_pin, snap, a.design_pin, rows,
                                expected_prior=a.expected_prior, prior=prior)
    args = (*inputs._base_inputs(a, scope, header), inputs.files._snapshot_inputs(a, "", scope, snap),
            design, a.design_pin, rows)
    if action == "report":
        return lifecycle.report(*args, a.as_of)
    if action == "verify":
        return lifecycle.verify(*args, a.as_of, prior, a.receipt_pin)
    if action == "history":
        return lifecycle.history_report(*args, expected_prior=a.expected_prior)
    return lifecycle.verify_history(*args, prior, a.receipt_pin, expected_prior=a.expected_prior)


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        private_dir.check_output_available(a.out)
        result = _execute(a)
        private_dir.write_private_file(a.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Bundle lifecycle operation refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
