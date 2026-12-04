"""Reconstruct Git tree-object hashes from a bounded recursive REST export.

This is an offline tree-byte proof, not a local repository, a commit
signature verifier or an ancestry proof. The independently supplied
root Git tree ID is required; the provider's claimed IDs alone are not
a trust anchor. No blobs, gitlinks, candidate code or remote requests
are executed. Native Git capture and review remain separate.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import sys

from . import issue160_integration_gate as gate

SCHEMA = "issue160-provider-tree-proof/1"
MAX_ENTRIES = gate.MAX_PATHS * 2
MAX_BYTES = gate.MAX_TREE_BYTES
MAX_DEPTH = 64
MODES = {"040000": "tree", **gate.MODES}
FLAGS = (
    "commit_to_tree_association_authenticated", "git_commit_ancestry_verified",
    "blob_contents_independently_read", "gitlink_contents_independently_read",
    "provider_authenticity_established", "native_git_source_audit_replayed",
    "semantic_source_preservation_established", "candidate_code_executed",
    "clinical_qualification_established", "merge_authorized", "deployment_authorized",
)
LIMITATIONS = (
    "The independently retained SHA-1 root identifies the exact recursive Git tree metadata.",
    "Every directory object is reconstructed using canonical Git tree serialization and rehashed.",
    "A valid tree proves the names, modes, object types and object IDs, not the contents of referenced blobs or gitlinks.",
    "The supplied root's association with a commit and the commit's ancestry must be independently established.",
    "A retained provider response does not authenticate its historical origin.",
    "No review, requirement, merge, deployment or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _path(value):
    path = gate._path(value)
    gate.require(len(path.split("/")) <= MAX_DEPTH, "provider tree path depth exceeds limit")
    return path


def _entry(raw):
    gate.require(isinstance(raw, dict), "provider tree entry object required")
    # GitHub supplies optional URL and size fields. They are retained by
    # the caller, but are deliberately excluded from Git object hashing.
    gate.require({"path", "mode", "type", "sha"} <= set(raw) <=
                 {"path", "mode", "type", "sha", "url", "size"}, "unexpected provider tree entry fields")
    path = _path(raw["path"])
    mode, kind = raw["mode"], raw["type"]
    gate.require(isinstance(mode, str) and mode in MODES and MODES[mode] == kind,
                 "invalid provider tree entry mode/type")
    oid = gate._oid(raw["sha"], "sha1")
    if "size" in raw:
        gate.require(type(raw["size"]) is int and 0 <= raw["size"] < 2**63,
                     "invalid advisory provider tree entry size")
    if "url" in raw:
        gate.require(isinstance(raw["url"], str) and len(raw["url"]) <= 2048,
                     "invalid advisory provider tree entry URL")
    return path, {"mode": mode, "type": kind, "oid": oid}


def _tree_sort(name, kind):
    # Git sorts directory entries as if the basename had a trailing slash.
    # Compare UTF-8 bytes, not Python/JSON collation of full paths.
    return name.encode("utf-8") + (b"/" if kind == "tree" else b"")


def _raw_tree(children):
    ordered = sorted(children, key=lambda row: _tree_sort(row[0], row[1]["type"]))
    raw = bytearray()
    for basename, entry in ordered:
        mode = entry["mode"].lstrip("0")
        raw.extend(mode.encode("ascii") + b" " + basename.encode("utf-8") +
                   b"\0" + bytes.fromhex(entry["oid"]))
        gate.require(len(raw) <= MAX_BYTES, "reconstructed Git tree exceeds limit")
    return bytes(raw)


def _git_oid(raw):
    return hashlib.sha1(b"tree " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def reconstruct(value, root_oid, *, input_pin):
    """Return exact native flat tree entries and a distinct tree proof receipt."""
    root_oid = gate._oid(root_oid, "sha1")
    same(gate.digest(value), gate._digest(input_pin), "provider tree export pin differs")
    gate.require(len(gate.canonical(value)) <= MAX_BYTES, "provider tree export exceeds byte limit")
    gate.require(isinstance(value, dict) and {"sha", "tree", "truncated"} <= set(value) <=
                 {"sha", "tree", "truncated", "url"}, "unexpected recursive tree response fields")
    same(value["sha"], root_oid, "provider root tree differs from independent pin")
    gate.require(value["truncated"] is False, "complete untruncated recursive tree required")
    if "url" in value:
        gate.require(isinstance(value["url"], str) and len(value["url"]) <= 2048,
                     "invalid advisory root tree URL")
    rows = value["tree"]
    gate.require(isinstance(rows, list) and len(rows) <= MAX_ENTRIES,
                 "bounded recursive tree entry roster required")
    entries, dirs, leaves = {}, {"": root_oid}, {}
    for raw in rows:
        path, entry = _entry(raw)
        gate.require(path not in entries, "duplicate provider tree path")
        entries[path] = entry
        if entry["type"] == "tree":
            dirs[path] = entry["oid"]
        else:
            leaves[path] = gate._entry(entry, "sha1")
    leaves = gate._tree(leaves, "sha1")
    children = defaultdict(list)
    for path, entry in entries.items():
        parent, _, name = path.rpartition("/")
        gate.require(parent in dirs, "provider tree entry lacks explicit parent directory")
        children[parent].append((name, entry))
    # Every explicit directory, even an empty one, is part of the proof.
    # A descendant omitted, extra, or moved under a different directory
    # changes at least one reconstructed tree object and must be refused.
    directory_rows, total = [], 0
    for path, oid in sorted(dirs.items()):
        raw = _raw_tree(children[path])
        total += len(raw)
        gate.require(total <= MAX_BYTES, "aggregate reconstructed tree bytes exceed limit")
        same(_git_oid(raw), oid, "reconstructed Git directory object differs from pinned tree")
        directory_rows.append({"path": path, "tree_oid": oid, "direct_entry_count": len(children[path]),
                               "serialized_tree_size_bytes": len(raw)})
    same(sum(row["direct_entry_count"] for row in directory_rows), len(entries),
         "reconstructed tree entry denominator differs")
    result = gate.seal(SCHEMA, {
        "provider_tree_export_sha256": input_pin, "root_tree_oid": root_oid,
        "recursive_entry_count": len(entries), "directory_object_reference_count": len(dirs),
        "distinct_directory_object_count": len(set(dirs.values())),
        "leaf_path_count": len(leaves), "blob_path_count": sum(row["type"] == "blob" for row in leaves.values()),
        "gitlink_path_count": sum(row["type"] == "commit" for row in leaves.values()),
        "serialized_tree_reference_bytes": total,
        "directories": directory_rows, "complete_flat_tree_sha256": gate._tree_digest(leaves),
        "all_declared_directory_object_hashes_reproduced": True,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "tree proof exceeds portable document limit")
    return result, leaves


def capture(value, root_oid, input_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private provider tree authorization required")
    return reconstruct(value, root_oid, input_pin=input_pin)[0]


def verify(report, pin, value, root_oid, input_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private provider tree authorization required")
    gate.open_envelope(report, SCHEMA, pin)
    result = capture(value, root_oid, input_pin, authorized=True)
    same(report, result, "provider tree proof does not reproduce")
    return result


def main(argv=None):
    from . import issue160_private_combined_replay as bundle
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "verify"))
    parser.add_argument("--tree-export", required=True)
    parser.add_argument("--tree-export-sha256", required=True)
    parser.add_argument("--root-tree-oid", required=True)
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private provider tree authorization required")
        target = bundle._target(args.output, *[x for x in (args.tree_export, args.report) if x is not None])
        inputs = (gate.read_json(args.tree_export), args.root_tree_oid, args.tree_export_sha256)
        if args.action == "capture":
            gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
            result = capture(*inputs, authorized=True)
        else:
            gate.require(args.report and args.report_sha256, "retained tree proof pin required")
            result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError, UnicodeError):
        print("private provider tree proof refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
