"""Offline bundle investigation command line.

Use the same private input directories and independent pins as the
retained study bundle. This is a research-only adapter. It does not
dispatch provider calls or perform clinical remediation.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_retained_study_bundle as bundle
from . import citation_retained_study_bundle_cli as files
from . import citation_retained_bundle_investigation as adapter
from . import citation_retained_investigation_worklist as work


def _required(parser, *names):
    for name in names:
        parser.add_argument("--" + name, required=True)


def _base(parser):
    _required(parser, "input-dir", "manifest", "manifest-pin", "prepared", "prepared-pin")


def _snapshot_flags(parser, prefix=""):
    _required(parser, *(prefix + name for name in (
        "reference-dir", "attachment", "attachment-pin", "result", "result-pin")))


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for name in ("inventory", "verify-inventory", "worklist", "verify-worklist",
                 "page", "verify-page", "freeze-inspection", "packet",
                 "report-inspection", "verify-inspection", "compare", "verify-change"):
        cmd = sub.add_parser(name)
        _base(cmd)
        _required(cmd, "out")
        if name in ("compare", "verify-change"):
            for prefix in ("previous-", "current-"):
                _snapshot_flags(cmd, prefix)
                _required(cmd, prefix + "inventory", prefix + "inventory-pin")
        else:
            _snapshot_flags(cmd)
            if name not in ("inventory", "verify-inventory"):
                _required(cmd, "inventory", "inventory-pin")
            if name in ("page", "verify-page", "freeze-inspection", "packet",
                        "report-inspection", "verify-inspection"):
                _required(cmd, "worklist", "worklist-pin")
        if name in ("worklist", "freeze-inspection"):
            _required(cmd, "spec")
        if name in ("page", "verify-page", "packet"):
            cmd.add_argument("--page-index", type=int, required=True)
        if name in ("packet", "report-inspection", "verify-inspection"):
            _required(cmd, "design", "design-pin")
        if name == "packet":
            _required(cmd, "actor-id")
        if name in ("report-inspection", "verify-inspection"):
            _required(cmd, "records")
        if name.startswith("verify-"):
            _required(cmd, "receipt", "receipt-pin")
    return p


def _snapshot(a, scope, prefix=""):
    def get(name):
        return getattr(a, prefix + name)
    attachment = io.read(get("attachment"))
    qual.open_envelope(attachment, bundle.ATTACHMENT, get("attachment_pin"))
    result = io.read(get("result"))
    qual.open_envelope(result, bundle.RESULT, get("result_pin"))
    return {
        "reference_inputs": files._reference_inputs(get("reference_dir"), scope),
        "attachment": attachment, "attachment_sha256": get("attachment_pin"),
        "result": result, "result_sha256": get("result_pin"),
    }


def _base_args(a):
    manifest = io.read(a.manifest)
    scope = qual.open_envelope(manifest, bundle.MANIFEST, a.manifest_pin)["scope"]
    prepared = io.read(a.prepared)
    p = qual.open_envelope(prepared, bundle.PREPARED, a.prepared_pin)
    qual.require(p["scope"] == scope and p["input_manifest_sha256"] == a.manifest_pin,
                 "prepared study manifest association differs")
    inputs = files._pre_inputs(a.input_dir, scope)
    return scope, (inputs, manifest, a.manifest_pin, prepared, a.prepared_pin)


def _execute(a):
    scope, common = _base_args(a)
    action = a.action
    if action in ("compare", "verify-change"):
        args = (*common, _snapshot(a, scope, "previous_"), _snapshot(a, scope, "current_"),
                io.read(a.previous_inventory), a.previous_inventory_pin,
                io.read(a.current_inventory), a.current_inventory_pin)
        if action == "compare":
            return adapter.compare(*args)
        return adapter.verify_change(*args, io.read(a.receipt), a.receipt_pin)
    args = (*common, _snapshot(a, scope))
    if action == "inventory":
        return adapter.inventory(*args)
    if action == "verify-inventory":
        return adapter.verify_inventory(*args, io.read(a.receipt), a.receipt_pin)
    args = (*args, io.read(a.inventory), a.inventory_pin)
    if action == "worklist":
        return adapter.worklist(*args, io.read(a.spec))
    if action == "verify-worklist":
        return adapter.verify_worklist(*args, io.read(a.receipt), a.receipt_pin)
    args = (*args, io.read(a.worklist), a.worklist_pin)
    if action in ("page", "verify-page"):
        result = adapter.page(*args, a.page_index)
        if action == "verify-page":
            receipt = io.read(a.receipt)
            qual.open_envelope(receipt, work.PAGE, a.receipt_pin)
            bundle._same(result, receipt, "bundle investigation page does not replay")
        return result
    if action == "freeze-inspection":
        return adapter.freeze_inspection(*args, io.read(a.spec))
    args = (*args, io.read(a.design), a.design_pin)
    if action == "packet":
        return adapter.packet(*args, a.actor_id, a.page_index)
    args = (*args, io.read(a.records))
    if action == "report-inspection":
        return adapter.report_inspection(*args)
    if action == "verify-inspection":
        return adapter.verify_inspection(*args, io.read(a.receipt), a.receipt_pin)
    raise qual.QualificationError("unknown bundle investigation operation")


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        result = _execute(a)
        io.write(a.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Bundle investigation operation refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
