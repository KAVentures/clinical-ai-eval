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
from . import citation_private_directory as private_dir
from . import citation_retained_study_bundle as bundle
from . import citation_retained_study_bundle_cli as files
from . import citation_retained_bundle_investigation as adapter
from . import citation_retained_investigation_worklist as work
from . import citation_retained_investigation as investigation
from . import citation_retained_investigation_inspection as inspection
from . import citation_retained_investigation_preflight as preflight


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
    header = files._snapshot_header(a, prefix, scope)
    return files._snapshot_inputs(a, prefix, scope, header)


def _base_header(a):
    manifest, p = files._manifest_header(a.manifest, a.manifest_pin)
    scope = p["scope"]
    bundle._schemas(scope)
    prepared = files._stage_header(a.prepared, a.prepared_pin, scope, a.manifest_pin, manifest)
    return scope, (manifest, a.manifest_pin, prepared, a.prepared_pin)


def _base_inputs(a, scope, header):
    return (files._pre_inputs(a.input_dir, scope, header[0]), *header)


def _base_args(a):
    scope, header = _base_header(a)
    return scope, _base_inputs(a, scope, header)


def _links(payload, expected):
    for field, value in expected.items():
        qual.require(field in payload and payload[field] == value,
                     "pinned investigation or lifecycle association differs")


def _authority(payload):
    files._authority(payload)


def _bound(a, path, schema, pin, links):
    value, payload = files._pinned(path, schema, pin)
    _authority(payload)
    _links(payload, links)
    return value


def _study_links(a, scope):
    return {"scope": scope, "input_manifest_sha256": a.manifest_pin,
            "prepared_sha256": a.prepared_pin}


def _snapshot_links(a, scope, header):
    return {**_study_links(a, scope), "study_result_sha256": header["result_sha256"],
            "reference_attachment_sha256": header["attachment_sha256"]}


def _inventory_header(a, scope, snapshot, path, pin, prepared=None):
    value = _bound(a, path, adapter.INVENTORY, pin, _snapshot_links(a, scope, snapshot))
    native = value["payload"]["native_inventory"]
    schema = investigation.REPORT if scope == "matched" else investigation.PROTECTED_REPORT
    p = qual.open_envelope(native, schema, native["sha256"])
    _authority(p)
    original = snapshot["result"]["payload"]["original_report"]
    _links(p, {"base_report_sha256": original["sha256"]})
    if prepared is not None:
        preflight.check_inventory(scope, a.manifest_pin, a.prepared_pin, snapshot, prepared, value)
    return value


def _worklist_header(a, scope, snapshot, inventory, inventory_pin, path, pin):
    value = _bound(a, path, adapter.WORKLIST, pin,
                   {**_snapshot_links(a, scope, snapshot), "bundle_inventory_sha256": inventory_pin})
    native = value["payload"]["native_worklist"]
    p = qual.open_envelope(native, work.WORKLIST, native["sha256"])
    _authority(p)
    _links(p, {"inventory_sha256": inventory["payload"]["native_inventory"]["sha256"]})
    preflight.check_worklist(scope, a.manifest_pin, a.prepared_pin, snapshot, inventory, inventory_pin, value)
    return value


def _inspection_header(a, inventory, worklist):
    value = _bound(a, a.design, inspection.DESIGN, a.design_pin, {
        "inventory_sha256": inventory["payload"]["native_inventory"]["sha256"],
        "worklist_sha256": worklist["payload"]["native_worklist"]["sha256"],
    })
    inspection._open(inventory["payload"]["native_inventory"], worklist["payload"]["native_worklist"], value, a.design_pin)
    return value


def _comparison_inputs(a, scope, header):
    snapshots = [files._snapshot_header(a, prefix, scope, header[2], header[0])
                 for prefix in ("previous_", "current_")]
    files._comparison_header(scope, *snapshots)
    inv = [_inventory_header(a, scope, snap, getattr(a, prefix+"inventory"), getattr(a, prefix+"inventory_pin"), header[2])
           for prefix, snap in zip(("previous_", "current_"), snapshots)]
    prior = None
    if a.action == "verify-change":
        prior = _bound(a, a.receipt, adapter.CHANGE, a.receipt_pin, {
            **_study_links(a, scope),
            "previous_result_sha256": snapshots[0]["result_sha256"],
            "current_result_sha256": snapshots[1]["result_sha256"],
            "previous_bundle_inventory_sha256": a.previous_inventory_pin,
            "current_bundle_inventory_sha256": a.current_inventory_pin,
        })
    common = _base_inputs(a, scope, header)
    previous, current = [files._snapshot_inputs(a, prefix, scope, snap)
                         for prefix, snap in zip(("previous_", "current_"), snapshots)]
    args = (*common, previous, current, inv[0], a.previous_inventory_pin, inv[1], a.current_inventory_pin)
    if a.action == "compare":
        return adapter.compare(*args)
    return adapter.verify_change(*args, prior, a.receipt_pin)


def _execute(a):
    scope, header = _base_header(a)
    action = a.action
    if action in ("compare", "verify-change"):
        return _comparison_inputs(a, scope, header)
    snap = files._snapshot_header(a, "", scope, header[2], header[0])
    inventory = worklist = design = prior = None
    settings = rows = None
    if action == "verify-inventory":
        prior = _inventory_header(a, scope, snap, a.receipt, a.receipt_pin, header[2])
    elif action != "inventory":
        inventory = _inventory_header(a, scope, snap, a.inventory, a.inventory_pin, header[2])
        if action == "verify-worklist":
            prior = _worklist_header(a, scope, snap, inventory, a.inventory_pin, a.receipt, a.receipt_pin)
        elif action != "worklist":
            worklist = _worklist_header(a, scope, snap, inventory, a.inventory_pin, a.worklist, a.worklist_pin)
            native = worklist["payload"]["native_worklist"]
            if action in ("page", "verify-page", "packet"):
                qual.integer(a.page_index, 0, work.MAX_WORKLIST_ITEMS)
                qual.require(a.page_index < len(native["payload"]["pages"]), "worklist page does not exist")
            if action == "verify-page":
                prior = _bound(a, a.receipt, work.PAGE, a.receipt_pin, {
                    "inventory_sha256": inventory["payload"]["native_inventory"]["sha256"],
                    "worklist_sha256": native["sha256"], "page_index": a.page_index,
                    "partition": native["payload"]["spec"]["partition"],
                })
            if action in ("packet", "report-inspection", "verify-inspection"):
                design = _inspection_header(a, inventory, worklist)
            if action == "verify-inspection":
                prior = _bound(a, a.receipt, adapter.INSPECTION, a.receipt_pin, {
                    **_snapshot_links(a, scope, snap), "bundle_inventory_sha256": a.inventory_pin,
                    "bundle_worklist_sha256": a.worklist_pin, "inspection_design_sha256": a.design_pin,
                })
    if action in ("worklist", "freeze-inspection"):
        settings = private_dir.read_private_file(a.spec)
    if action in ("report-inspection", "verify-inspection"):
        rows = private_dir.read_private_file(a.records)
    # Reuse the native selection, paging and inspection calculations
    # against the disclosed inventory. The underlying findings remain
    # unverified until the original study and inventory are replayed.
    if action == "worklist":
        work._selection(settings, work._views(inventory["payload"]["native_inventory"]))
    if action in ("page", "verify-page", "packet", "freeze-inspection"):
        original = inventory["payload"]["native_inventory"]
        native_worklist = worklist["payload"]["native_worklist"]
        if action == "freeze-inspection":
            inspection._spec(settings, native_worklist)
        elif action == "packet":
            inspection._packet(original, native_worklist, design, a.design_pin, a.actor_id, a.page_index)
        else:
            page = work._page(original, native_worklist, native_worklist["sha256"], a.page_index)
            if prior is not None:
                bundle._same(page, prior, "investigation disclosed page differs")
    if action in ("report-inspection", "verify-inspection"):
        preflight.check_inspection(scope, a.manifest_pin, a.prepared_pin, snap, inventory, a.inventory_pin,
                                   worklist, a.worklist_pin, design, a.design_pin, rows, prior)
    # These are early metadata checks, not a substitute for native replay.
    # Open the raw directories only after all supplied pinned headers agree.
    common = _base_inputs(a, scope, header)
    args = (*common, files._snapshot_inputs(a, "", scope, snap))
    if action == "inventory":
        return adapter.inventory(*args)
    if action == "verify-inventory":
        return adapter.verify_inventory(*args, prior, a.receipt_pin)
    args = (*args, inventory, a.inventory_pin)
    if action == "worklist":
        return adapter.worklist(*args, settings)
    if action == "verify-worklist":
        return adapter.verify_worklist(*args, prior, a.receipt_pin)
    args = (*args, worklist, a.worklist_pin)
    if action in ("page", "verify-page"):
        result = adapter.page(*args, a.page_index)
        if action == "verify-page":
            bundle._same(result, prior, "bundle investigation page does not replay")
        return result
    if action == "freeze-inspection":
        return adapter.freeze_inspection(*args, settings)
    args = (*args, design, a.design_pin)
    if action == "packet":
        return adapter.packet(*args, a.actor_id, a.page_index)
    args = (*args, rows)
    if action == "report-inspection":
        return adapter.report_inspection(*args)
    if action == "verify-inspection":
        return adapter.verify_inspection(*args, prior, a.receipt_pin)
    raise qual.QualificationError("unknown bundle investigation operation")


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        private_dir.check_output_available(a.out)
        result = _execute(a)
        private_dir.write_private_file(a.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Bundle investigation operation refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
