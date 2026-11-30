"""Private offline file interface for the retained study bundle.

Input directories have an exact, fixed filename roster; artifact
content never selects files. Outputs are single exclusive JSON files
using the existing private publication helper. This is not a secure
vault, an authentication boundary or a multi-user hospital service.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import stat
import sys

from . import citation_applicability as qual
from . import citation_applicability_cli as io
from . import citation_retained_study_bundle as bundle
from . import citation_retained_study_export as detached
from . import citation_retained_detached_pair as detached_pair
from . import citation_retained_reference_revision_preflight as revision_preflight
from . import citation_private_directory as private_dir

MAX_DIRECTORY_BYTES = bundle.MAX_INPUT_BYTES


def _private_directory(path):
    root = Path(path)
    info = root.lstat()
    qual.require(stat.S_ISDIR(info.st_mode) and not root.is_symlink(),
                 "existing private input directory required")
    if os.name == "posix":
        qual.require(not (info.st_mode & 0o077), "input directory must be private")
    return root


def _roster(path, roles):
    root = _private_directory(path)
    expected = {role + ".json" for role in roles}
    # Reject unexpected files, including accidental reference files in
    # a pre-reference directory. Never read or inspect their contents.
    with os.scandir(root) as iterator:
        actual = set()
        for row in iterator:
            qual.require(row.name in expected, "unexpected study input file")
            actual.add(row.name)
    qual.require(actual == expected, "study input directory roster incomplete")
    return root


def read_directory(path, roles, *, order=None, validate=None):
    """Read fixed private roles on a stable directory descriptor when supported."""
    return private_dir.read_directory(path, roles, MAX_DIRECTORY_BYTES, order=order, validate=validate)


def _committed_reader(path, roles, entries, order):
    """Check exact role commitments as each member is opened.

    The caller has already checked the independently pinned manifest or
    attachment header. No filename is selected by a supplied entry.
    Final original scientific replay still uses the entire input roster.
    """
    entries = qual.array(entries, len(roles), len(roles))
    expected = {}
    for entry in entries:
        name = entry["role"]
        qual.require(isinstance(name, str) and name in roles and name not in expected,
                     "invalid committed input role")
        expected[name] = entry
    qual.require(set(expected) == set(roles), "committed input roster differs")
    def check(role, value):
        row = expected[role]
        actual = bundle._entry(role, value, row["native_schema"], row["native_sha256"])
        bundle._same(actual, row, "committed study input differs from retained metadata")
    return read_directory(path, roles, order=order, validate=check)


def _pre_inputs(path, scope, manifest=None):
    schemas = bundle._schemas(scope)
    roles = (*schemas, *bundle.PRE_ARRAYS)
    if manifest is None:
        return read_directory(path, roles)
    # Check all original native designs before response plans and raw
    # evaluator attempts. Preserve their original canonical role hashes.
    return _committed_reader(path, roles, manifest["payload"]["entries"], roles)


def _reference_inputs(path, scope, attachment=None):
    roles = ("evidence",) if scope == "matched" else (
        "evidence", *bundle.AUDIT_ARRAYS, "as_of", "separation_receipt")
    if attachment is None:
        return read_directory(path, roles)
    # In protected studies verify the frozen audit before physician
    # reference evidence. Matched studies have just the evidence array.
    order = roles if scope == "matched" else ("separation_receipt", "as_of", *bundle.AUDIT_ARRAYS, "evidence")
    return _committed_reader(path, roles, attachment["payload"]["entries"], order)


def _publish_export(path, result):
    """Create an exclusive private directory and publish the index last.

    A failed publication can leave a partial directory. Without the
    index it is not a completed export; never resume over it or replace
    any existing directory. An approved operator may quarantine it.
    """
    root = Path(path)
    _private_directory(root.parent)
    files = result["files"]
    index = result["index"]
    roles = set(detached.BASE_ROLES) | set(detached.SUPPLEMENT_ROLES.values())
    qual.require(set(detached.BASE_ROLES) <= set(files) <= roles,
                 "invalid detached publication roster")
    detached.inspect(index, index["sha256"], files)
    return private_dir.publish_indexed_directory(root, files, index, MAX_DIRECTORY_BYTES)


def _same_projected_files(actual, expected):
    """Compare role-by-role, preserving the per-artifact canonical budget.

    Detached transport has a larger aggregate byte limit than one JSON
    artifact. Do not serialize the entire roster as one artificial value.
    The original scientific replay still follows the projection check.
    """
    qual.require(isinstance(actual, dict) and set(actual) == set(expected),
                 "detached receipt roster differs from selected study snapshot")
    for role in sorted(expected):
        bundle._same(actual[role], expected[role], "detached receipt differs from selected study snapshot")


def _index_roles(index, pin):
    _, entries = detached._index_header(index, pin)
    return list(entries)


def _read_export(path, pin, *, expected=None, projected_index=None):
    entries = {}
    seen = {}

    def roles(index):
        names = _index_roles(index, pin)
        if expected is not None:
            _links(index["payload"], expected, "detached index belongs to a different study snapshot")
        if projected_index is not None:
            bundle._same(index, projected_index, "detached index differs from selected native receipt projection")
        entries.update((row["role"], row) for row in index["payload"]["entries"])
        return names

    def order(index):
        # Check the manifest and frozen study commitments before
        # opening reference-dependent reports.
        return [role for role in detached.MEMBER_ORDER if role in entries]

    def validate(index, role, value):
        actual = detached._native(role, value)
        bundle._same(actual, entries[role], "detached receipt differs from index")
        detached._member_associations(index, role, value, seen)
        seen[role] = value

    values = private_dir.read_indexed_directory(path, roles, MAX_DIRECTORY_BYTES,
                                                order_for_index=order, validate_member=validate)
    index = values.pop("index")
    detached.inspect(index, pin, values)
    return index, values


def _required(parser, names):
    for name in names:
        parser.add_argument("--" + name, required=True)


def _stage(parser):
    _required(parser, ("input-dir", "manifest", "manifest-pin", "prepared", "prepared-pin"))


def _reference(parser):
    _required(parser, ("reference-dir", "attachment", "attachment-pin"))


def _snapshot_flags(parser, prefix):
    _required(parser, tuple(prefix + "-" + name for name in (
        "reference-dir", "attachment", "attachment-pin", "result", "result-pin")))


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    freeze = sub.add_parser("freeze")
    freeze.add_argument("--scope", choices=("matched", "protected"), required=True)
    _required(freeze, ("input-dir", "pins", "spec", "out"))
    prep = sub.add_parser("prepare")
    _required(prep, ("input-dir", "manifest", "manifest-pin", "out"))
    verify_prep = sub.add_parser("verify-prepared")
    _stage(verify_prep)
    _required(verify_prep, ("out",))
    attach = sub.add_parser("freeze-attachment")
    _required(attach, ("prepared", "prepared-pin", "reference-dir", "out"))
    attach.add_argument("--separation-pin")
    for action in ("report", "verify"):
        cmd = sub.add_parser(action)
        _stage(cmd)
        _reference(cmd)
        if action == "verify":
            _required(cmd, ("receipt", "receipt-pin"))
        _required(cmd, ("out",))
    export = sub.add_parser("export")
    _stage(export)
    _reference(export)
    _required(export, ("result", "result-pin", "out-dir"))
    inspect = sub.add_parser("inspect-export")
    _required(inspect, ("export-dir", "index-pin", "out"))
    for action in ("inspect-export-pair", "verify-export-pair"):
        cmd = sub.add_parser(action)
        for prefix in ("previous", "current"):
            _required(cmd, (prefix + "-export-dir", prefix + "-index-pin"))
        if action == "verify-export-pair":
            _required(cmd, ("receipt", "receipt-pin"))
        _required(cmd, ("out",))
    verify_export = sub.add_parser("verify-export")
    _stage(verify_export)
    _reference(verify_export)
    _required(verify_export, ("result", "result-pin", "export-dir", "index-pin", "out"))
    for action in ("compare-references", "verify-change"):
        cmd = sub.add_parser(action)
        _stage(cmd)
        for prefix in ("previous", "current"):
            _snapshot_flags(cmd, prefix)
        if action == "verify-change":
            _required(cmd, ("receipt", "receipt-pin"))
        _required(cmd, ("out",))
    return p


def _pinned(path, schema, pin):
    value = private_dir.read_private_file(path)
    payload = qual.open_envelope(value, schema, pin)
    return value, payload


def _links(payload, expected, message):
    qual.require(isinstance(payload, dict), message)
    for field, value in expected.items():
        qual.require(field in payload and payload[field] == value, message)


def _authority(payload):
    detached._authority_payload(payload, "pinned artifact claims unestablished authority")


def _manifest_header(path, pin):
    value, p = _pinned(path, bundle.MANIFEST, pin)
    scope = p["scope"]
    bundle._schemas(scope)
    detached._manifest_pins(value, scope)
    qual.integer(p["aggregate_canonical_input_bytes"], 1, bundle.MAX_INPUT_BYTES)
    return value, p


def _native_header(value, schema):
    p = qual.open_envelope(value, schema, value["sha256"])
    _authority(p)
    return p


def _prepared_payload(value, scope, manifest=None):
    p = value["payload"]
    qual.fields(p, ("scope", "input_manifest_sha256", "lock_receipt", "handoff_design", "source_lineage",
                    "reference_labels_consumed", "actual_provider_execution_verified",
                    "prospective_registration_verified", "clinical_validation", "decision_grade",
                    "deployment_authorized"))
    qual.require(p["scope"] == scope and p["reference_labels_consumed"] is False,
                 "prepared study has wrong scope or reference state")
    _authority(p)
    qual.digest(p["input_manifest_sha256"])
    schemas = detached._expected_schemas(scope)
    lock = _native_header(p["lock_receipt"], schemas["pre_reference_lock"])
    detached.schema.check(scope, "pre_reference_lock", p["lock_receipt"])
    design = _native_header(p["handoff_design"], bundle.handoff.DESIGN)
    detached.schema.check(scope, "handoff_design", p["handoff_design"])
    _links(design, {"scope": scope, "cohort_design_sha256": lock["cohort_design_sha256"],
                    "study_design_sha256": lock["protected_retained_design_sha256"] if scope == "protected"
                    else lock["retained_design_sha256"]}, "prepared native design differs from lock")
    qual.require(lock["reference_labels_consumed"] is False, "prepared lock consumes reference labels")
    detached.lock_metadata.check_lock(scope, lock)
    if p["source_lineage"] is not None:
        lineage = _native_header(p["source_lineage"], schemas["source_lineage"])
        detached.schema.check(scope, "source_lineage", p["source_lineage"])
        _links(lineage, {"cohort_design_sha256": lock["cohort_design_sha256"],
                         "cohort_inventory_sha256": lock["cohort_inventory_sha256"],
                         "pre_reference_artifact_lock_sha256": p["lock_receipt"]["sha256"]},
               "prepared source lineage differs from lock")
        qual.require(lineage["reference_labels_consumed"] is False,
                     "prepared source lineage consumes reference labels")
        detached.supplements.check_lineage_lock(scope, lock, lineage)
    if manifest is not None:
        pins = detached._manifest_pins(manifest, scope)
        spec = manifest["payload"]["spec"]
        associations = {"cohort_design_sha256": pins["cohort_design"],
                        "cohort_inventory_sha256": pins["inventory"],
                        "evaluator_design_sha256": pins["evaluator_design"],
                        "retained_design_sha256": pins["design"] if scope == "matched" else pins["retained_design"]}
        if scope == "protected":
            associations.update(split_design_sha256=pins["split"], policy_design_sha256=pins["policy_design"],
                                protected_retained_design_sha256=pins["design"])
        _links(lock, associations, "prepared lock differs from manifest native pins")
        if p["source_lineage"] is not None:
            detached._supplement_links(scope, "source_lineage", lineage, pins, p["lock_receipt"])
        bundle._same(design["spec"], spec["handoff_spec"], "prepared handoff specification differs from manifest")
        qual.require((p["source_lineage"] is not None) == ("source_lineage" in spec["selected_components"]),
                     "prepared source lineage selection differs from manifest")
    return p


def _stage_header(path, pin, scope, manifest_pin, manifest=None):
    value, p = _pinned(path, bundle.PREPARED, pin)
    _links(p, {"scope": scope, "input_manifest_sha256": manifest_pin},
           "prepared study manifest association differs")
    _prepared_payload(value, scope, manifest)
    return value


def _attachment_header(path, pin, scope, prepared_pin):
    value, p = _pinned(path, bundle.ATTACHMENT, pin)
    _links(p, {"scope": scope, "prepared_sha256": prepared_pin},
           "reference attachment prepared association differs")
    detached._attachment_metadata(p, scope)
    return value


def _result_header(path, pin, scope, manifest_pin, prepared_pin, attachment_pin,
                   prepared=None, attachment=None, manifest=None):
    value, p = _pinned(path, bundle.RESULT, pin)
    _links(p, {"scope": scope, "input_manifest_sha256": manifest_pin, "prepared_sha256": prepared_pin,
               "reference_attachment_sha256": attachment_pin}, "study result snapshot association differs")
    _authority(p)
    qual.fields(p, ("scope", "input_manifest_sha256", "prepared_sha256", "reference_attachment_sha256",
                    "original_report", "supplements", "handoff", "all_required_components_replayed",
                    "clinical_validation", "decision_grade", "deployment_authorized",
                    "prospective_registration_verified", "actual_provider_execution_verified",
                    "previous_reference_superseded"))
    qual.require(p["previous_reference_superseded"] is False, "study result supersedes reference")
    schemas = detached._expected_schemas(scope)
    base = _native_header(p["original_report"], schemas["original_report"])
    handoff = _native_header(p["handoff"], bundle.handoff.REPORT)
    _links(handoff, {"scope": scope, "base_report_sha256": p["original_report"]["sha256"],
                     "pre_reference_artifact_lock_sha256": base["pre_reference_artifact_lock_sha256"],
                     "cohort_design_sha256": base["cohort_design_sha256"],
                     "cohort_inventory_sha256": base["cohort_inventory_sha256"]},
           "study result native handoff differs from original report")
    if prepared is not None:
        stage = prepared["payload"]
        _links(base, {"pre_reference_artifact_lock_sha256": stage["lock_receipt"]["sha256"]},
               "study result native report differs from prepared lock")
        _links(handoff, {"handoff_design_sha256": stage["handoff_design"]["sha256"]},
               "study result native handoff differs from prepared design")
    if scope == "protected" and attachment is not None:
        separation = attachment["payload"]["separation_receipt_sha256"]
        _links(base, {"separation_report_sha256": separation}, "study result separation association differs")
        _links(handoff, {"separation_report_sha256": separation}, "study result handoff separation association differs")
    supplements = p["supplements"]
    qual.require(isinstance(supplements, dict) and set(supplements) <= set(bundle.COMPONENTS),
                 "unknown study result component")
    if manifest is not None:
        qual.require(set(supplements) == set(manifest["payload"]["spec"]["selected_components"]),
                     "study result component selection differs from manifest")
    records = {}
    for row in qual.array(handoff["components"], len(bundle.COMPONENTS), len(bundle.COMPONENTS)):
        name = row["component"]
        qual.require(isinstance(name, str) and name in bundle.COMPONENTS and name not in records,
                     "invalid study result component roster")
        records[name] = row
    for name in bundle.COMPONENTS:
        row = records[name]
        if name not in supplements:
            _links(row, {"status": "not_supplied", "receipt_sha256": None},
                   "missing study result component claims replay")
            continue
        supplied = qual.fields(supplements[name], ("receipt", "receipt_sha256"))
        native = supplied["receipt"]
        qual.require(native["sha256"] == qual.digest(supplied["receipt_sha256"]),
                     "study result component native pin differs")
        component = _native_header(native, schemas[name])
        _links(row, {"status": "replayed", "receipt_sha256": native["sha256"]},
               "study result component differs from handoff")
        _links(component, {"cohort_design_sha256": base["cohort_design_sha256"],
                           "cohort_inventory_sha256": base["cohort_inventory_sha256"],
                           "pre_reference_artifact_lock_sha256": base["pre_reference_artifact_lock_sha256"]},
               "study result component differs from original study")
        if name == "source_lineage" and prepared is not None:
            bundle._same(native, prepared["payload"]["source_lineage"], "study result lineage differs from preparation")
        elif name != "source_lineage":
            field = "retained_report_sha256" if scope == "matched" else "protected_report_sha256"
            _links(component, {field: p["original_report"]["sha256"]}, "study result component differs from original report")
    if prepared is not None and attachment is not None and manifest is not None:
        detached.check_wrapped_projection(manifest, manifest_pin, prepared, prepared_pin,
                                          attachment, attachment_pin, value, pin)
    return value


def _snapshot_header(args, prefix, scope, prepared=None, manifest=None):
    def value(name):
        return getattr(args, prefix + name)
    attachment = _attachment_header(value("attachment"), value("attachment_pin"), scope,
                                    args.prepared_pin)
    result = _result_header(value("result"), value("result_pin"), scope, args.manifest_pin,
                            args.prepared_pin, value("attachment_pin"), prepared, attachment, manifest)
    return {"attachment": attachment, "attachment_sha256": value("attachment_pin"),
            "result": result, "result_sha256": value("result_pin")}


def _comparison_header(scope, previous, current):
    if scope == "protected":
        # The canonical revision and dependency engines hold the entire
        # separation audit fixed. Compare the already pinned commitments
        # first; actual input equality is still checked during replay.
        def audit(snapshot):
            p = snapshot["attachment"]["payload"]
            return p["separation_receipt_sha256"], [r for r in p["entries"] if r["role"] != "evidence"]
        bundle._same(audit(previous), audit(current), "protected snapshot separation commitments differ")


def _change_header(a, scope, previous, current, prepared):
    value, p = _pinned(a.receipt, bundle.CHANGE, a.receipt_pin)
    _authority(p)
    _links(p, {"scope": scope, "input_manifest_sha256": a.manifest_pin,
               "prepared_sha256": a.prepared_pin, "previous_result_sha256": previous["result_sha256"],
               "current_result_sha256": current["result_sha256"]}, "study change belongs to different snapshots")
    qual.require(p["previous_reference_superseded"] is False and p["current_reference_selected_as_truth"] is False,
                 "study change claims reference replacement")
    schema = bundle.revision.PROTECTED_REPORT if scope == "protected" else bundle.revision.REPORT
    native = _native_header(p["revision_report"], schema)
    lock = prepared["payload"]["lock_receipt"]
    left = previous["result"]["payload"]["original_report"]["sha256"]
    right = current["result"]["payload"]["original_report"]["sha256"]
    links = {"cohort_design_sha256": lock["payload"]["cohort_design_sha256"],
             "cohort_inventory_sha256": lock["payload"]["cohort_inventory_sha256"],
             "pre_reference_artifact_lock_sha256": lock["sha256"],
             "previous_report_sha256": left, "current_report_sha256": right,
             "same_report": left == right}
    if scope == "protected":
        links.update(split_design_sha256=lock["payload"]["split_design_sha256"],
                     protected_retained_design_sha256=lock["payload"]["protected_retained_design_sha256"],
                     separation_report_sha256=previous["attachment"]["payload"]["separation_receipt_sha256"])
    else:
        links["retained_design_sha256"] = lock["payload"]["retained_design_sha256"]
    _links(native, links, "native revision belongs to different locked reports")
    qual.require(native["previous_reference_superseded"] is False and
                 native["current_reference_selected_as_truth"] is False,
                 "native revision claims reference replacement")
    qual.fields(p, ("scope", "input_manifest_sha256", "prepared_sha256", "previous_result_sha256",
                    "current_result_sha256", "revision_report", "previous_reference_superseded",
                    "current_reference_selected_as_truth", "clinical_validation", "decision_grade",
                    "deployment_authorized"))
    revision_preflight.check(scope, previous, current, p["revision_report"])
    return value


def _snapshot_inputs(args, prefix, scope, header):
    return {**header, "reference_inputs": _reference_inputs(getattr(args, prefix+"reference_dir"), scope, header["attachment"])}


def _snapshot(args, prefix, scope):
    prefix += "_"
    return _snapshot_inputs(args, prefix, scope, _snapshot_header(args, prefix, scope))


def _inspect_pair(a):
    prior = None
    if a.action == "verify-export-pair":
        prior, p = _pinned(a.receipt, detached_pair.SCHEMA, a.receipt_pin)
        _authority(p)
        _links(p, {"previous_index_sha256": a.previous_index_pin,
                   "current_index_sha256": a.current_index_pin},
               "detached historical inspection belongs to different indexes")
    # Each directory is loaded and inspected by the descriptor-bound
    # native export reader. The second index must bind the same frozen
    # study before its other transport members can be opened.
    left, left_files = _read_export(a.previous_export_dir, a.previous_index_pin)
    p = left["payload"]
    right, right_files = _read_export(a.current_export_dir, a.current_index_pin, expected={
        "scope": p["scope"], "input_manifest_sha256": p["input_manifest_sha256"],
        "prepared_sha256": p["prepared_sha256"],
    })
    result = detached_pair._inspect_verified(left, left_files, right, right_files)
    if prior is not None:
        bundle._same(result, prior, "detached historical inspection does not replay")
    return result


def _execute(a):
    action = a.action
    if action in ("inspect-export-pair", "verify-export-pair"):
        return _inspect_pair(a)
    if action == "inspect-export":
        index, files = _read_export(a.export_dir, a.index_pin)
        return qual.seal("citation-retained-study-detached-inspection/1",
                         detached.inspect(index, a.index_pin, files))
    if action == "freeze":
        settings, pins = private_dir.read_private_file(a.spec), private_dir.read_private_file(a.pins)
        bundle._selection(settings)
        schemas = bundle._schemas(a.scope)
        qual.fields(pins, tuple(schemas))
        for pin in pins.values():
            qual.digest(pin)
        return bundle.freeze(a.scope, settings, _pre_inputs(a.input_dir, a.scope), pins)
    if action == "freeze-attachment":
        prepared, p = _pinned(a.prepared, bundle.PREPARED, a.prepared_pin)
        scope = p["scope"]
        bundle._schemas(scope)
        _prepared_payload(prepared, scope)
        if scope == "protected":
            qual.digest(a.separation_pin)
        else:
            qual.require(a.separation_pin is None, "matched study cannot contain separation pin")
        return bundle.freeze_attachment(prepared, a.prepared_pin,
                                        _reference_inputs(a.reference_dir, scope), a.separation_pin)
    manifest, p = _manifest_header(a.manifest, a.manifest_pin)
    scope = p["scope"]
    bundle._schemas(scope)
    if action == "prepare":
        return bundle.prepare(_pre_inputs(a.input_dir, scope, manifest), manifest, a.manifest_pin)
    prepared = _stage_header(a.prepared, a.prepared_pin, scope, a.manifest_pin, manifest)
    # Before opening the raw study inputs, reject independently pinned
    # artifacts from a different study or snapshot. Full native replay
    # remains mandatory after this early metadata check.
    if action in ("compare-references", "verify-change"):
        previous = _snapshot_header(a, "previous_", scope, prepared, manifest)
        current = _snapshot_header(a, "current_", scope, prepared, manifest)
        _comparison_header(scope, previous, current)
        revision_preflight.check_pair(scope, manifest, prepared, previous, current)
        prior = None
        if action == "verify-change":
            prior = _change_header(a, scope, previous, current, prepared)
        common = (_pre_inputs(a.input_dir, scope, manifest), manifest, a.manifest_pin, prepared, a.prepared_pin)
        args = (*common, _snapshot_inputs(a, "previous_", scope, previous),
                _snapshot_inputs(a, "current_", scope, current))
        if action == "compare-references":
            return bundle.compare_references(*args)
        return bundle.verify_change(*args, prior, a.receipt_pin)
    if action == "verify-prepared":
        return bundle.verify_prepared(_pre_inputs(a.input_dir, scope, manifest), manifest, a.manifest_pin,
                                      prepared, a.prepared_pin)
    attachment = _attachment_header(a.attachment, a.attachment_pin, scope, a.prepared_pin)
    result = prior = None
    if action in ("export", "verify-export"):
        result = _result_header(a.result, a.result_pin, scope, a.manifest_pin, a.prepared_pin, a.attachment_pin, prepared, attachment, manifest)
    if action == "verify":
        prior = _result_header(a.receipt, a.receipt_pin, scope, a.manifest_pin, a.prepared_pin, a.attachment_pin, prepared, attachment, manifest)
    export = None
    if action == "verify-export":
        projected = detached._project(manifest, prepared, attachment, result)
        # Derive only the expected metadata projection from the already
        # pinned result. This is not scientific replay, which follows.
        expected_index = detached._index(manifest, prepared, attachment, result, projected)
        export = _read_export(a.export_dir, a.index_pin, expected={
            "scope": scope, "input_manifest_sha256": a.manifest_pin, "prepared_sha256": a.prepared_pin,
            "reference_attachment_sha256": a.attachment_pin, "study_result_sha256": a.result_pin,
            "handoff_sha256": result["payload"]["handoff"]["sha256"],
        }, projected_index=expected_index)
        _same_projected_files(export[1], projected)
    common = (_pre_inputs(a.input_dir, scope, manifest), manifest, a.manifest_pin, prepared, a.prepared_pin)
    args = (*common, _reference_inputs(a.reference_dir, scope, attachment), attachment, a.attachment_pin)
    if action == "export":
        return _publish_export(a.out_dir, detached.export(*args, result, a.result_pin))
    if action == "verify-export":
        index, files = export
        return detached.verify(*args, result, a.result_pin, index, a.index_pin, files)
    if action == "report":
        return bundle.report(*args)
    if action == "verify":
        return bundle.verify(*args, prior, a.receipt_pin)
    raise qual.QualificationError("unknown study bundle operation")


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        private_dir.check_output_available(a.out_dir if a.action == "export" else a.out)
        result = _execute(a)
        if a.action != "export":
            private_dir.write_private_file(a.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Retained study bundle operation refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
