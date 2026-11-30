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
    """Load exact fixed-role inputs with a pre-read and post-read budget.

    The canonical in-memory budget is enforced again by the bundle.
    This check also bounds unusually whitespace-heavy JSON inputs.
    Directory exclusivity is an operator boundary, not a race-proof
    sandbox against an adversarial filesystem administrator.
    """
    root = _roster(path, roles)
    records = {}
    total = 0
    for role in sorted(roles):
        file = root / (role + ".json")
        info = file.lstat()
        qual.require(stat.S_ISREG(info.st_mode) and not file.is_symlink(),
                     "nonregular study input refused")
        if os.name == "posix":
            qual.require(not (info.st_mode & 0o077), "study input file must be private")
        qual.require(0 <= info.st_size <= qual.MAX_JSON, "study input file exceeds limit")
        total += info.st_size
        qual.require(total <= MAX_DIRECTORY_BYTES, "aggregate study input file budget exceeded")
        records[role] = (file, info)
    values = {}
    for role, (file, before) in records.items():
        values[role] = io.read(file)
        after = file.lstat()
        qual.require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
                     (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
                     "study input file changed while loading")
    _roster(path, roles)
    return values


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
    total = sum(len(qual.canonical(value)) for value in (*files.values(), index))
    qual.require(total <= MAX_DIRECTORY_BYTES, "detached directory publication budget exceeded")
    root.mkdir(mode=0o700, exist_ok=False)
    for role, value in sorted(files.items()):
        io.write(root / (role + ".json"), value)
    io.write(root / "index.json", index)
    return index


def _read_export(path, pin):
    root = _private_directory(path)
    marker = root / "index.json"
    info = marker.lstat()
    qual.require(stat.S_ISREG(info.st_mode) and not marker.is_symlink(),
                 "detached completion index must be regular")
    if os.name == "posix":
        qual.require(not (info.st_mode & 0o077), "detached completion index must be private")
    index = io.read(marker)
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
    values = read_directory(root, (*roles, "index"))
    qual.require(qual.canonical(values.pop("index")) == qual.canonical(index),
                 "detached index changed while loading")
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


def _snapshot(args, prefix, scope):
    def value(name):
        return getattr(args, prefix + "_" + name)
    return {"reference_inputs": _reference_inputs(value("reference_dir"), scope),
            "attachment": io.read(value("attachment")), "attachment_sha256": value("attachment_pin"),
            "result": io.read(value("result")), "result_sha256": value("result_pin")}


def _execute(a):
    action = a.action
    if action == "inspect-export":
        index, files = _read_export(a.export_dir, a.index_pin)
        return qual.seal("citation-retained-study-detached-inspection/1",
                         detached.inspect(index, a.index_pin, files))
    if action == "freeze":
        inputs = _pre_inputs(a.input_dir, a.scope)
        return bundle.freeze(a.scope, io.read(a.spec), inputs, io.read(a.pins))
    if action == "freeze-attachment":
        prepared = io.read(a.prepared)
        scope = qual.open_envelope(prepared, bundle.PREPARED, a.prepared_pin)["scope"]
        bundle._schemas(scope)
        return bundle.freeze_attachment(prepared, a.prepared_pin,
                                        _reference_inputs(a.reference_dir, scope), a.separation_pin)
    manifest = io.read(a.manifest)
    scope = qual.open_envelope(manifest, bundle.MANIFEST, a.manifest_pin)["scope"]
    inputs = _pre_inputs(a.input_dir, scope)
    pre = (inputs, manifest, a.manifest_pin)
    if action == "prepare":
        return bundle.prepare(*pre)
    common = (*pre, io.read(a.prepared), a.prepared_pin)
    if action == "verify-prepared":
        return bundle.verify_prepared(*common)
    if action in ("compare-references", "verify-change"):
        args = (*common, _snapshot(a, "previous", scope), _snapshot(a, "current", scope))
        if action == "compare-references":
            return bundle.compare_references(*args)
        return bundle.verify_change(*args, io.read(a.receipt), a.receipt_pin)
    args = (*common, _reference_inputs(a.reference_dir, scope),
            io.read(a.attachment), a.attachment_pin)
    if action == "export":
        result = detached.export(*args, io.read(a.result), a.result_pin)
        return _publish_export(a.out_dir, result)
    if action == "verify-export":
        index, files = _read_export(a.export_dir, a.index_pin)
        return detached.verify(*args, io.read(a.result), a.result_pin, index, a.index_pin, files)
    if action == "report":
        return bundle.report(*args)
    if action == "verify":
        return bundle.verify(*args, io.read(a.receipt), a.receipt_pin)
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
