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
        for action in ("reference-revision", "verify-reference-revision"):
            cmd = sub.add_parser(prefix+action)
            _required(cmd, ("cohort-design", "cohort-pin", "inventory", "inventory-pin",
                            "evaluator-design", "evaluator-pin", "design", "design-pin",
                            "plans", "attempt-sets", "lock-receipt", "lock-pin",
                            "previous", "current", "out"))
            if prefix:
                _required(cmd, ("split", "split-pin", "policy-design", "policy-pin",
                                "retained-design", "retained-pin", "access", "attestations",
                                "as-of", "separation-receipt", "separation-pin"))
            if action == "verify-reference-revision":
                _required(cmd, ("receipt", "receipt-pin"))
    for action in ("compare-locks", "verify-change"):
        cmd = sub.add_parser(action)
        _required(cmd, ("cohort-design", "cohort-pin", "inventory", "inventory-pin",
                        "evaluator-design", "evaluator-pin", "design", "design-pin",
                        "previous", "current", "out"))
        if action == "verify-change":
            _required(cmd, ("receipt", "receipt-pin"))
    return p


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
        common = (*original, io.read(a.inventory), a.inventory_pin, *split,
                  *evaluator, *policy, *rd, io.read(a.design), a.design_pin)
        module = protected
    else:
        if action == "freeze":
            return retained.freeze(*original, *evaluator, io.read(a.spec))
        if action == "handoff-freeze":
            return handoff.freeze(*original, *evaluator, io.read(a.design), a.design_pin, io.read(a.spec))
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
