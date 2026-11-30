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


def read_directory(path, roles):
    """Read fixed private roles on a stable directory descriptor when supported."""
    return private_dir.read_directory(path, roles, MAX_DIRECTORY_BYTES)


def _pre_inputs(path, scope):
    return read_directory(path, (*bundle._schemas(scope), *bundle.PRE_ARRAYS))


def _reference_inputs(path, scope):
    roles = ("evidence",) if scope == "matched" else (
        "evidence", *bundle.AUDIT_ARRAYS, "as_of", "separation_receipt")
    return read_directory(path, roles)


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


def _index_roles(index, pin):
    p = qual.open_envelope(index, detached.INDEX, pin)
    allowed = set(detached.BASE_ROLES) | set(detached.SUPPLEMENT_ROLES.values())
    roles = set()
    for row in qual.array(p["entries"], len(allowed), len(detached.BASE_ROLES)):
        qual.fields(row, ("role", "schema", "native_sha256", "canonical_bytes", "role_bound_sha256"))
        role = row["role"]
        qual.require(isinstance(role, str) and role in allowed and role not in roles,
                     "unknown or duplicate detached role")
        roles.add(role)
    qual.require(set(detached.BASE_ROLES) <= roles, "detached receipt roster incomplete")
    return sorted(roles)


def _read_export(path, pin):
    values = private_dir.read_indexed_directory(path, lambda index: _index_roles(index, pin),
                                                 MAX_DIRECTORY_BYTES)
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


def _stage_header(path, pin, scope, manifest_pin):
    value, p = _pinned(path, bundle.PREPARED, pin)
    qual.require(p["scope"] == scope and p["input_manifest_sha256"] == manifest_pin,
                 "prepared study manifest association differs")
    return value


def _attachment_header(path, pin, scope, prepared_pin):
    value, p = _pinned(path, bundle.ATTACHMENT, pin)
    qual.require(p["scope"] == scope and p["prepared_sha256"] == prepared_pin,
                 "reference attachment prepared association differs")
    return value


def _result_header(path, pin, scope, manifest_pin, prepared_pin, attachment_pin):
    value, p = _pinned(path, bundle.RESULT, pin)
    qual.require(p["scope"] == scope and p["input_manifest_sha256"] == manifest_pin and
                 p["prepared_sha256"] == prepared_pin and p["reference_attachment_sha256"] == attachment_pin,
                 "study result snapshot association differs")
    return value


def _snapshot_header(args, prefix, scope):
    def value(name):
        return getattr(args, prefix + name)
    attachment = _attachment_header(value("attachment"), value("attachment_pin"), scope,
                                    args.prepared_pin)
    result = _result_header(value("result"), value("result_pin"), scope, args.manifest_pin,
                            args.prepared_pin, value("attachment_pin"))
    return {"attachment": attachment, "attachment_sha256": value("attachment_pin"),
            "result": result, "result_sha256": value("result_pin")}


def _snapshot_inputs(args, prefix, scope, header):
    return {**header, "reference_inputs": _reference_inputs(getattr(args, prefix+"reference_dir"), scope)}


def _snapshot(args, prefix, scope):
    prefix += "_"
    return _snapshot_inputs(args, prefix, scope, _snapshot_header(args, prefix, scope))


def _execute(a):
    action = a.action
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
        if scope == "protected":
            qual.digest(a.separation_pin)
        else:
            qual.require(a.separation_pin is None, "matched study cannot contain separation pin")
        return bundle.freeze_attachment(prepared, a.prepared_pin,
                                        _reference_inputs(a.reference_dir, scope), a.separation_pin)
    manifest, p = _pinned(a.manifest, bundle.MANIFEST, a.manifest_pin)
    scope = p["scope"]
    bundle._schemas(scope)
    if action == "prepare":
        return bundle.prepare(_pre_inputs(a.input_dir, scope), manifest, a.manifest_pin)
    prepared = _stage_header(a.prepared, a.prepared_pin, scope, a.manifest_pin)
    # Before opening the raw study inputs, reject independently pinned
    # artifacts from a different study or snapshot. Full native replay
    # remains mandatory after this early metadata check.
    if action in ("compare-references", "verify-change"):
        previous = _snapshot_header(a, "previous_", scope)
        current = _snapshot_header(a, "current_", scope)
        prior = None
        if action == "verify-change":
            prior, _ = _pinned(a.receipt, bundle.CHANGE, a.receipt_pin)
        common = (_pre_inputs(a.input_dir, scope), manifest, a.manifest_pin, prepared, a.prepared_pin)
        args = (*common, _snapshot_inputs(a, "previous_", scope, previous),
                _snapshot_inputs(a, "current_", scope, current))
        if action == "compare-references":
            return bundle.compare_references(*args)
        return bundle.verify_change(*args, prior, a.receipt_pin)
    if action == "verify-prepared":
        return bundle.verify_prepared(_pre_inputs(a.input_dir, scope), manifest, a.manifest_pin,
                                      prepared, a.prepared_pin)
    attachment = _attachment_header(a.attachment, a.attachment_pin, scope, a.prepared_pin)
    result = prior = None
    if action in ("export", "verify-export"):
        result = _result_header(a.result, a.result_pin, scope, a.manifest_pin, a.prepared_pin, a.attachment_pin)
    if action == "verify":
        prior = _result_header(a.receipt, a.receipt_pin, scope, a.manifest_pin, a.prepared_pin, a.attachment_pin)
    export = _read_export(a.export_dir, a.index_pin) if action == "verify-export" else None
    common = (_pre_inputs(a.input_dir, scope), manifest, a.manifest_pin, prepared, a.prepared_pin)
    args = (*common, _reference_inputs(a.reference_dir, scope), attachment, a.attachment_pin)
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
        result = _execute(a)
        if a.action != "export":
            io.write(a.out, result)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        print("Retained study bundle operation refused; inspect private inputs.", file=sys.stderr)
        return 2
    print(json.dumps({"schema": result["schema"], "sha256": result["sha256"],
                      "research_only": True}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
