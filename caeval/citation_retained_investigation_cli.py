"""Private offline investigation inventory, historical comparison and worklist replay."""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability_cli as io
from . import citation_retained_investigation as investigation
from . import citation_retained_investigation_worklist as worklists
from . import citation_retained_investigation_inspection as inspection


def _required(parser, names):
    for name in names:
        parser.add_argument("--"+name, required=True)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for prefix in ("", "protected-"):
        for action in ("report", "verify", "compare", "verify-change", "worklist",
                       "verify-worklist", "page", "verify-page", "inspection-freeze", "inspection-packet",
                       "inspection-report", "verify-inspection"):
            cmd = sub.add_parser(prefix+action)
            _required(cmd, ("cohort-design", "cohort-pin", "inventory", "inventory-pin",
                            "evaluator-design", "evaluator-pin", "design", "design-pin",
                            "plans", "attempt-sets", "lock-receipt", "lock-pin", "out"))
            if prefix:
                _required(cmd, ("split", "split-pin", "policy-design", "policy-pin",
                                "retained-design", "retained-pin", "access", "attestations",
                                "as-of", "separation-receipt", "separation-pin"))
            if action in ("report", "verify"):
                _required(cmd, ("evidence", "base-report", "base-report-pin"))
            elif action in ("compare", "verify-change"):
                _required(cmd, ("previous", "current"))
            else:
                _required(cmd, ("snapshot",))
            if action in ("worklist", "inspection-freeze"):
                _required(cmd, ("spec",))
            if action.startswith("inspection-") or action == "verify-inspection":
                _required(cmd, ("worklist", "worklist-pin"))
                if action != "inspection-freeze":
                    _required(cmd, ("inspection-design", "inspection-pin"))
                if action == "inspection-packet":
                    _required(cmd, ("actor",))
                    cmd.add_argument("--page-index", type=int, required=True)
                if action in ("inspection-report", "verify-inspection"):
                    _required(cmd, ("records",))
            if action in ("page", "verify-page"):
                _required(cmd, ("worklist", "worklist-pin"))
                cmd.add_argument("--page-index", type=int, required=True)
            if action.startswith("verify"):
                _required(cmd, ("receipt", "receipt-pin"))
    return p


def _execute(a):
    scoped = a.action.startswith("protected-")
    action = a.action[len("protected-"):] if scoped else a.action
    original = (io.read(a.cohort_design), a.cohort_pin, io.read(a.inventory), a.inventory_pin)
    evaluator = (io.read(a.evaluator_design), a.evaluator_pin)
    study = (io.read(a.design), a.design_pin)
    lock = (io.read(a.plans), io.read(a.attempt_sets), io.read(a.lock_receipt), a.lock_pin)
    if scoped:
        common = (*original, io.read(a.split), a.split_pin, *evaluator,
                  io.read(a.policy_design), a.policy_pin, io.read(a.retained_design),
                  a.retained_pin, *study, *lock)
        audit = (io.read(a.access), io.read(a.attestations), a.as_of,
                 io.read(a.separation_receipt), a.separation_pin)
    else:
        common = (*original, *evaluator, *study, *lock)
        audit = ()
    if action in ("report", "verify"):
        args = (*common, io.read(a.evidence), *audit, io.read(a.base_report), a.base_report_pin)
        if action == "report":
            return (investigation.protected_report if scoped else investigation.report)(*args)
        return (investigation.verify_protected if scoped else investigation.verify)(
            *args, receipt=io.read(a.receipt), receipt_pin=a.receipt_pin)
    root = (common, audit) if scoped else (common,)
    if action in ("compare", "verify-change"):
        args = (*root, io.read(a.previous), io.read(a.current))
        if action == "compare":
            return (worklists.compare_protected if scoped else worklists.compare)(*args)
        return (worklists.verify_protected_change if scoped else worklists.verify_change)(
            *args, io.read(a.receipt), a.receipt_pin)
    if action.startswith("inspection-") or action == "verify-inspection":
        args = (common, io.read(a.snapshot), io.read(a.worklist), a.worklist_pin)
        opts = {"scoped": scoped, "audit": audit}
        if action == "inspection-freeze":
            return inspection.freeze(*args, io.read(a.spec), **opts)
        args = (*args, io.read(a.inspection_design), a.inspection_pin)
        if action == "inspection-packet":
            return inspection.packet(*args, a.actor, a.page_index, **opts)
        args = (*args, io.read(a.records))
        if action == "inspection-report":
            return inspection.report(*args, **opts)
        return inspection.verify(*args, io.read(a.receipt), a.receipt_pin, **opts)
    args = (*root, io.read(a.snapshot))
    if action == "worklist":
        return (worklists.protected_worklist if scoped else worklists.worklist)(*args, io.read(a.spec))
    if action == "verify-worklist":
        return (worklists.verify_protected_worklist if scoped else worklists.verify_worklist)(
            *args, io.read(a.receipt), a.receipt_pin)
    args = (*args, io.read(a.worklist), a.worklist_pin, a.page_index)
    if action == "page":
        return (worklists.protected_page if scoped else worklists.page)(*args)
    return (worklists.verify_protected_page if scoped else worklists.verify_page)(
        *args, io.read(a.receipt), a.receipt_pin)


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        result = _execute(a)
        io.write(a.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Investigation operation refused; inspect private evidence inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
