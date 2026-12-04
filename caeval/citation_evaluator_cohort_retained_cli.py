"""Private offline pre-reference evaluator artifact locking and cohort replay."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_evaluator_cohort_retained as retained
from . import citation_protected_retained_cohort as protected
from . import citation_retained_group_routing as grouped
from . import citation_retained_group_integrity as integrity
from . import citation_retained_source_lineage as lineage
from . import citation_retained_cohort_handoff as handoff
from . import citation_retained_reference_revision as revision
from . import citation_retained_cohort_monitor as impact
from . import citation_retained_monitor_history as history
from . import citation_retained_handoff_dependency as dependency


def _required(parser, names):
    for name in names:
        parser.add_argument("--"+name, required=True)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for prefix in ("", "protected-"):
        for action in ("freeze", "child-design", "lock", "verify-lock", "report", "verify",
                       "group-report", "group-verify", "integrity-report", "integrity-verify",
                       "lineage-report", "lineage-verify", "handoff-freeze", "handoff-report", "handoff-verify"):
            cmd = sub.add_parser(prefix+action)
            _required(cmd, ("cohort-design", "cohort-pin", "evaluator-design", "evaluator-pin", "out"))
            if prefix:
                _required(cmd, ("split", "split-pin", "policy-design", "policy-pin",
                                "retained-design", "retained-pin"))
            if action == "handoff-freeze":
                _required(cmd, ("design", "design-pin", "spec"))
                continue
            if action == "freeze":
                if not prefix:
                    _required(cmd, ("spec",))
                continue
            _required(cmd, ("inventory", "inventory-pin", "design", "design-pin"))
            if action == "child-design":
                _required(cmd, ("unit", "arm", "plan"))
                continue
            _required(cmd, ("plans", "attempt-sets"))
            if action in ("verify-lock", "report", "verify", "group-report", "group-verify",
                          "integrity-report", "integrity-verify", "lineage-report", "lineage-verify",
                          "handoff-report", "handoff-verify"):
                _required(cmd, ("lock-receipt", "lock-pin"))
            if action in ("report", "verify", "group-report", "group-verify",
                          "integrity-report", "integrity-verify", "handoff-report", "handoff-verify"):
                _required(cmd, ("evidence",))
                if prefix:
                    _required(cmd, ("access", "attestations", "as-of",
                                    "separation-receipt", "separation-pin"))
            if action in ("group-report", "group-verify", "integrity-report", "integrity-verify",
                          "handoff-report", "handoff-verify"):
                _required(cmd, ("base-report", "base-report-pin"))
            if action in ("handoff-report", "handoff-verify"):
                _required(cmd, ("handoff-design", "handoff-pin", "supplements"))
            if action in ("verify", "group-verify", "integrity-verify", "lineage-verify", "handoff-verify"):
                _required(cmd, ("receipt", "receipt-pin"))
    for prefix in ("", "protected-"):
        for action in ("reference-revision", "verify-reference-revision",
                       "handoff-dependency", "verify-handoff-dependency"):
            cmd = sub.add_parser(prefix+action)
            _required(cmd, ("cohort-design", "cohort-pin", "inventory", "inventory-pin",
                            "evaluator-design", "evaluator-pin", "design", "design-pin",
                            "plans", "attempt-sets", "lock-receipt", "lock-pin",
                            "previous", "current", "out"))
            if prefix:
                _required(cmd, ("split", "split-pin", "policy-design", "policy-pin",
                                "retained-design", "retained-pin", "access", "attestations",
                                "as-of", "separation-receipt", "separation-pin"))
            if "handoff-dependency" in action:
                _required(cmd, ("handoff-design", "handoff-pin"))
            if action.startswith("verify-"):
                _required(cmd, ("receipt", "receipt-pin"))
    for prefix in ("", "protected-"):
        for action in ("monitor-roster", "monitor-freeze", "monitor-baseline", "monitor-report",
                       "monitor-verify", "monitor-history", "monitor-history-verify"):
            cmd = sub.add_parser(prefix+action)
            _required(cmd, ("cohort-design", "cohort-pin", "evaluator-design", "evaluator-pin",
                            "design", "design-pin", "out"))
            if prefix:
                _required(cmd, ("split", "split-pin", "policy-design", "policy-pin",
                                "retained-design", "retained-pin", "partition"))
            if action == "monitor-roster":
                continue
            _required(cmd, ("inventory", "inventory-pin", "plans", "attempt-sets",
                            "lock-receipt", "lock-pin", "evidence", "base-report", "base-report-pin",
                            "handoff-design", "handoff-pin", "supplements", "handoff-receipt",
                            "handoff-receipt-pin"))
            if prefix:
                _required(cmd, ("access", "attestations", "as-of", "separation-receipt", "separation-pin"))
            if action == "monitor-freeze":
                _required(cmd, ("spec",))
                continue
            _required(cmd, ("monitor-design", "monitor-pin"))
            if action == "monitor-baseline":
                continue
            if action.startswith("monitor-history"):
                _required(cmd, ("snapshots",))
                cmd.add_argument("--expected-prior")
            else:
                _required(cmd, ("observations", "monitor-as-of"))
            if action.endswith("verify"):
                _required(cmd, ("receipt", "receipt-pin"))
    for action in ("compare-locks", "verify-change"):
        cmd = sub.add_parser(action)
        _required(cmd, ("cohort-design", "cohort-pin", "inventory", "inventory-pin",
                        "evaluator-design", "evaluator-pin", "design", "design-pin",
                        "previous", "current", "out"))
        if action == "verify-change":
            _required(cmd, ("receipt", "receipt-pin"))
    return p


def _monitor_roster(a, rows, partition):
    return qual.seal("citation-retained-monitor-roster/1", {
        "cohort_design_sha256": a.cohort_pin, "study_design_sha256": a.design_pin,
        "partition": partition, "entries": rows, "bound_fields": list(impact.BOUND_FIELDS),
        "operator_declared_fields": list(impact.DECLARED_FIELDS), "research_only": True,
    })


def _execute(a):
    scoped = a.action.startswith("protected-")
    action = a.action[len("protected-"):] if scoped else a.action
    original = (io.read(a.cohort_design), a.cohort_pin)
    evaluator = (io.read(a.evaluator_design), a.evaluator_pin)
    if scoped:
        split = (io.read(a.split), a.split_pin)
        policy = (io.read(a.policy_design), a.policy_pin)
        rd = (io.read(a.retained_design), a.retained_pin)
        if action == "freeze":
            return protected.freeze(*original, *split, *evaluator, *policy, *rd)
        if action == "handoff-freeze":
            return handoff.freeze_protected(*original, *split, *evaluator, *policy, *rd,
                                            io.read(a.design), a.design_pin, io.read(a.spec))
        if action == "monitor-roster":
            rows = impact.protected_roster(*original, *split, *evaluator, *policy, *rd,
                                           io.read(a.design), a.design_pin, a.partition)
            return _monitor_roster(a, rows, a.partition)
        common = (*original, io.read(a.inventory), a.inventory_pin, *split,
                  *evaluator, *policy, *rd, io.read(a.design), a.design_pin)
        module = protected
    else:
        if action == "freeze":
            return retained.freeze(*original, *evaluator, io.read(a.spec))
        if action == "handoff-freeze":
            return handoff.freeze(*original, *evaluator, io.read(a.design), a.design_pin, io.read(a.spec))
        if action == "monitor-roster":
            rows = impact.roster(*original, *evaluator, io.read(a.design), a.design_pin)
            return _monitor_roster(a, rows, None)
        common = (*original, io.read(a.inventory), a.inventory_pin, *evaluator,
                  io.read(a.design), a.design_pin)
        module = retained
    if action in ("compare-locks", "verify-change"):
        args = (*common, io.read(a.previous), io.read(a.current))
        if action == "compare-locks":
            return retained.compare_locks(*args)
        return retained.verify_change(*args, io.read(a.receipt), a.receipt_pin)
    if action == "child-design":
        return module.child_design(*common, a.unit, a.arm, io.read(a.plan))
    args = (*common, io.read(a.plans), io.read(a.attempt_sets))
    if action == "lock":
        return module.lock(*args)
    args = (*args, io.read(a.lock_receipt), a.lock_pin)
    if action == "verify-lock":
        return module.verify_lock(*args)
    if action in ("handoff-dependency", "verify-handoff-dependency"):
        audit = (io.read(a.access), io.read(a.attestations), a.as_of,
                 io.read(a.separation_receipt), a.separation_pin) if scoped else None
        values = (args, audit) if scoped else (args,)
        values = (*values, io.read(a.handoff_design), a.handoff_pin,
                  io.read(a.previous), io.read(a.current))
        if action == "handoff-dependency":
            return (dependency.protected_report if scoped else dependency.report)(*values)
        return (dependency.verify_protected if scoped else dependency.verify)(
            *values, io.read(a.receipt), a.receipt_pin)
    if action in ("reference-revision", "verify-reference-revision"):
        if scoped:
            args = (*args, io.read(a.access), io.read(a.attestations), a.as_of,
                    io.read(a.separation_receipt), a.separation_pin)
        args = (*args, io.read(a.previous), io.read(a.current))
        if action == "reference-revision":
            return (revision.protected_report if scoped else revision.report)(*args)
        return (revision.verify_protected if scoped else revision.verify)(
            *args, receipt=io.read(a.receipt), receipt_pin=a.receipt_pin)
    if action == "lineage-report":
        return (lineage.protected_report if scoped else lineage.report)(*args)
    if action == "lineage-verify":
        return (lineage.verify_protected if scoped else lineage.verify)(
            *args, io.read(a.receipt), a.receipt_pin)
    args = (*args, io.read(a.evidence))
    if scoped:
        args = (*args, io.read(a.access), io.read(a.attestations), a.as_of,
                io.read(a.separation_receipt), a.separation_pin)
    if action.startswith("monitor-"):
        args = (*args, io.read(a.base_report), a.base_report_pin, io.read(a.handoff_design),
                a.handoff_pin, io.read(a.supplements))
        receipt, pin = io.read(a.handoff_receipt), a.handoff_receipt_pin
        partition = a.partition if scoped else None
        if action == "monitor-freeze":
            return impact.freeze(args, receipt, pin, io.read(a.spec), partition=partition)
        design, design_pin = io.read(a.monitor_design), a.monitor_pin
        value = qual.open_envelope(design, impact.DESIGN, design_pin)
        qual.require(value["partition"] == partition, "monitor partition differs from command")
        common_monitor = (args, receipt, pin, design, design_pin)
        if action == "monitor-baseline":
            context = impact._open(*common_monitor)
            return context[0]["original_monitor_baseline"]
        if action.startswith("monitor-history"):
            snapshots = io.read(a.snapshots)
            if action == "monitor-history":
                return history.report(*common_monitor, snapshots, expected_prior=a.expected_prior)
            return history.verify(*common_monitor, snapshots, io.read(a.receipt), a.receipt_pin,
                                  expected_prior=a.expected_prior)
        observations = io.read(a.observations)
        if action == "monitor-report":
            return impact.report(*common_monitor, observations, a.monitor_as_of)
        return impact.verify(*common_monitor, observations, a.monitor_as_of,
                             io.read(a.receipt), a.receipt_pin)
    if action in ("handoff-report", "handoff-verify"):
        args = (*args, io.read(a.base_report), a.base_report_pin, io.read(a.handoff_design),
                a.handoff_pin, io.read(a.supplements))
        if action == "handoff-report":
            return (handoff.protected_report if scoped else handoff.report)(*args)
        return (handoff.verify_protected if scoped else handoff.verify)(
            *args, receipt=io.read(a.receipt), receipt_pin=a.receipt_pin)
    if action in ("group-report", "group-verify", "integrity-report", "integrity-verify"):
        args = (*args, io.read(a.base_report), a.base_report_pin)
        diagnostic = integrity if action.startswith("integrity-") else grouped
        if action.endswith("-report"):
            return (diagnostic.protected_report if scoped else diagnostic.report)(*args)
        return (diagnostic.verify_protected if scoped else diagnostic.verify)(
            *args, io.read(a.receipt), a.receipt_pin)
    if action == "report":
        return module.report(*args)
    if action == "verify":
        return module.verify(*args, io.read(a.receipt), a.receipt_pin)
    raise qual.QualificationError("unknown retained cohort command")


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        result = _execute(a)
        if a.action.endswith("child-design"):
            metadata = {name+"_sha256": result[name]["sha256"]
                        for name in ("comparison", "policy", "presentation")}
        else:
            metadata = {"schema": result["schema"], "sha256": result["sha256"]}
        io.write(a.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Retained evaluator cohort operation refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps(dict(metadata, research_only=True), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
