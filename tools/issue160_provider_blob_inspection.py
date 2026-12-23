"""Private exact-blob review of selected provider-tree proposal references.

The source-tree review must independently reproduce before reading any
selected original blob bytes. Reuse the native bounded text comparison
engine; never synthesize source, follow links, run code or confer review
authority. The Git object ID is verified against the actual supplied
bytes, not a provider assertion about a blob or text encoding.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import stat
from pathlib import Path
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_source_preview as preview
from . import issue160_provider_source_tree_review as source

PLAN = "issue160-provider-blob-inspection-plan/1"
REPORT = "issue160-provider-blob-inspection/1"
MAX_SELECTED = preview.MAX_SELECTED_TASKS
MAX_BLOB_BYTES = preview.MAX_BLOB_BYTES
MAX_TOTAL_BLOB_BYTES = preview.MAX_TOTAL_BLOB_BYTES
MAX_REPORT_BYTES = preview.MAX_REPORT_BYTES
FLAGS = tuple(sorted(set(source.FLAGS) | set(preview.FLAGS) | {
    "commit_association_independently_authenticated", "selected_semantics_verified",
    "all_review_obligations_resolved", "independent_reviewer_authenticated",
    "unselected_blob_contents_read", "source_inspection_completes_review",
}))
LIMITATIONS = (
    "Explicit selection binds each exact dependency PR/path reference and all four entry commitments.",
    "The original source-tree review is reproduced before inspection; it is not native Git ancestry evidence.",
    "Supplied ordinary blob bytes must rehash to each exact SHA-1 Git object ID.",
    "Every selected ordinary blob is required; incomplete byte custody is refused, not silently omitted.",
    "The native bounded text engine does not render unsupported text, binary, symlink or gitlink content.",
    "Text previews are private review aids, not semantic equivalence, authenticated review or executable patches.",
    "No review, requirement, merge, deployment, rerun or supersession is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _header(value, pin):
    p = gate.open_envelope(value, source.REPORT, pin)
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and p["closed_requirement_count"] == 0 and p["closed_dependency_count"] == 0
                 and all(p[key] is False for key in source.FLAGS),
                 "source tree review claims unestablished authority")
    return p


def _index(p):
    rows = {}
    seen = set()
    for branch in p["branches"]:
        n = audit._number(branch["number"])
        gate.require(n not in seen, "duplicate provider source branch")
        seen.add(n)
        same(branch["changed_path_count"], len(branch["paths"]), "provider proposal denominator differs")
        for path in branch["paths"]:
            key = n, gate._path(path["path"])
            gate.require(key not in rows, "duplicate provider source proposal reference")
            rows[key] = (branch, path)
    same(len(seen), p["branch_count"], "provider branch denominator differs")
    same(len(rows), p["proposal_reference_count"], "provider reference denominator differs")
    return rows


def _selection(value):
    gate.require(isinstance(value, list) and 1 <= len(value) <= MAX_SELECTED,
                 "bounded explicit proposal reference selection required")
    result, seen = [], set()
    for row in value:
        gate.fields(row, ("dependency_pr", "path"))
        key = audit._number(row["dependency_pr"]), gate._path(row["path"])
        gate.require(key not in seen, "duplicate selected proposal reference")
        seen.add(key)
        result.append(key)
    return result


def _subject(pin, branch, path):
    return {"selection_id": gate.digest({"source_review_sha256": pin, "dependency_pr": branch["number"],
                                          "path": path["path"], "path_observation_sha256": gate.digest(path),
                                          "head_commit": branch["head_commit"],
                                          "declared_fork_commit": branch["declared_fork_commit"]}),
            "dependency_pr": branch["number"], "path": path["path"],
            "declared_fork_commit": branch["declared_fork_commit"], "head_commit": branch["head_commit"],
            "path_observation_sha256": gate.digest(path), "candidate_state": path["candidate_state"]}


def _regular_oids(rows):
    result = set()
    for path in rows:
        for side in preview.SIDES:
            entry = gate._entry(path[side + "_entry"], "sha1")
            if entry is not None and entry["mode"] in ("100644", "100755"):
                result.add(entry["oid"])
    return sorted(result)


def freeze(value, pin, selected, *, authorized=False):
    gate.require(authorized is True, "explicit private source blob authorization required")
    p = _header(value, pin)
    index = _index(p)
    keys = _selection(selected)
    gate.require(all(key in index for key in keys), "selected path is not a frozen provider proposal reference")
    subjects = [_subject(pin, *index[key]) for key in keys]
    oids = _regular_oids(index[key][1] for key in keys)
    return gate.seal(PLAN, {"source_review_sha256": pin, "source_plan_sha256": p["plan_sha256"],
                            "source_roster_sha256": p["source_roster_sha256"],
                            "candidate_pr": p["candidate_pr"], "candidate_commit": p["candidate_commit"],
                            "candidate_tree_sha256": p["candidate_tree_sha256"],
                            "selected_references": subjects, "required_regular_blob_oids": oids,
                            "private_source_text_requested": True,
                            "private_custody_required": True, **dict.fromkeys(FLAGS, False),
                            "limitations": list(LIMITATIONS)})


def _plan(plan, pin, value, value_pin):
    p = gate.open_envelope(plan, PLAN, pin)
    selected = [{"dependency_pr": row["dependency_pr"], "path": row["path"]}
                for row in p["selected_references"]]
    same(plan, freeze(value, value_pin, selected, authorized=True), "provider blob inspection plan differs")
    return p


def _check_source(plan, plan_pin, value, value_pin, native_inputs):
    p = _plan(plan, plan_pin, value, value_pin)
    gate.require(isinstance(native_inputs, (list, tuple)) and len(native_inputs) == 4,
                 "exact original provider source tree inputs required")
    # Refuse unrelated source plans before replay of potentially large trees.
    same(native_inputs[1], p["source_plan_sha256"], "provider source tree plan pin differs")
    checked = source.verify(value, value_pin, *native_inputs, authorized=True)
    return p, checked["payload"]


class RetainedBlobReader:
    """Only supplied selected ordinary blobs are read; reuse native previews."""
    def __init__(self, blobs, oids):
        gate.require(isinstance(blobs, dict), "original blob byte mapping required")
        same(sorted(blobs), oids, "exact selected regular blob roster required")
        self.cache = {}
        self.read_bytes = 0
        for oid in oids:
            raw = blobs[oid]
            gate.require(isinstance(raw, bytes) and len(raw) <= MAX_BLOB_BYTES,
                         "selected blob exceeds per-object byte budget")
            self.read_bytes += len(raw)
            gate.require(self.read_bytes <= MAX_TOTAL_BLOB_BYTES, "selected blobs exceed aggregate byte budget")
            same(preview._blob_oid(raw, "sha1"), oid, "selected blob bytes differ from Git object ID")
            lines, why = preview._supported_text(raw)
            meta = {"oid": oid, "size_bytes": len(raw), "content_sha256": hashlib.sha256(raw).hexdigest(),
                    "line_count": None if lines is None else len(lines),
                    "preview_state": "text_available" if why is None else why}
            self.cache[oid] = meta, lines

    def side(self, value):
        if value is None:
            return {"entry": None, "preview_state": "path_absent", "size_bytes": None,
                    "content_sha256": None, "line_count": None}, []
        entry = gate._entry(value, "sha1")
        if entry["mode"] not in ("100644", "100755"):
            state = "symlink_not_read" if entry["mode"] == "120000" else "gitlink_not_read"
            return {"entry": entry, "preview_state": state, "size_bytes": None,
                    "content_sha256": None, "line_count": None}, None
        gate.require(entry["oid"] in self.cache, "selected ordinary blob unavailable")
        meta, lines = self.cache[entry["oid"]]
        return dict(meta, entry=entry), lines


def _capture_checked(plan_pin, value_pin, p, q, blobs):
    index = _index(q)
    reader = RetainedBlobReader(blobs, p["required_regular_blob_oids"])
    rows, total = [], 0
    for subject in p["selected_references"]:
        branch, path = index[(subject["dependency_pr"], subject["path"])]
        row = preview._preview({"task_id": subject["selection_id"], "dependency_pr": branch["number"],
                                "path": path["path"], "review_reasons": [],
                                "candidate_state": path["candidate_state"],
                                **{side + "_entry": path[side + "_entry"] for side in preview.SIDES}}, reader)
        row["selection_id"] = row.pop("task_id")
        row["path_observation_sha256"] = subject["path_observation_sha256"]
        row["native_review_task_created"] = False
        total += len(gate.canonical(row))
        gate.require(total <= MAX_REPORT_BYTES, "provider blob inspection output budget exceeded")
        rows.append(row)
    result = gate.seal(REPORT, {
        "inspection_plan_sha256": plan_pin, "source_review_sha256": value_pin,
        "source_plan_sha256": p["source_plan_sha256"], "source_roster_sha256": p["source_roster_sha256"],
        "candidate_pr": p["candidate_pr"], "candidate_commit": p["candidate_commit"],
        "candidate_tree_sha256": p["candidate_tree_sha256"],
        "selected_reference_count": len(rows), "total_reference_count": q["proposal_reference_count"],
        "unselected_reference_count": q["proposal_reference_count"] - len(rows),
        "selected_unique_path_count": len({row["path"] for row in rows}),
        "selected_nonmatching_reference_count": sum(row["candidate_state"] != "matches_proposal" for row in rows),
        "required_regular_blob_count": len(reader.cache), "verified_regular_blob_count": len(reader.cache),
        "unique_blob_bytes_read": reader.read_bytes,
        "blob_inventory": [reader.cache[oid][0] for oid in sorted(reader.cache)],
        "previews": rows, "all_selected_regular_blob_hashes_reproduced": True,
        "original_provider_source_tree_review_reproduced": True,
        "native_commit_ancestry_and_fork_replay_required": True,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, "closed_dependency_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= min(MAX_REPORT_BYTES, gate.MAX_DOC_BYTES),
                 "provider blob inspection output budget exceeded")
    return result


def capture(plan, plan_pin, value, value_pin, native_inputs, blobs, *, authorized=False):
    gate.require(authorized is True, "explicit private source blob authorization required")
    p, q = _check_source(plan, plan_pin, value, value_pin, native_inputs)
    return _capture_checked(plan_pin, value_pin, p, q, blobs)


def verify(report, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit private source blob authorization required")
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(report, result, "provider blob inspection does not reproduce")
    return result


def _read_blobs(directory, oids):
    root = Path(directory)
    gate.require(root.is_dir() and not root.is_symlink(), "private blob directory required")
    names = [oid + ".blob" for oid in oids]
    entries = []
    for path in root.iterdir():
        gate.require(len(entries) < len(names), "selected blob directory has extra members")
        entries.append(path.name)
    same(sorted(entries), names, "selected blob directory roster differs")
    result, total = {}, 0
    for oid in oids:
        path = root / (oid + ".blob")
        limit = min(MAX_BLOB_BYTES, MAX_TOTAL_BLOB_BYTES - total)
        # Match the native bounded regular-file reader, but allow a
        # legitimate zero-byte Git blob. Never block on a FIFO.
        gate.require(path.is_file() and not path.is_symlink(), "selected regular blob file required")
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                     getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            gate.require(stat.S_ISREG(info.st_mode) and 0 <= info.st_size <= limit,
                         "selected blob size or type refused")
            raw = handle.read(limit + 1)
        gate.require(len(raw) == info.st_size and len(raw) <= limit,
                     "selected blob changed or exceeds byte limit")
        total += len(raw)
        result[oid] = raw
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--source-review", required=True)
    parser.add_argument("--source-review-sha256", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("selection", "inspection-plan", "inspection-plan-sha256", "source-plan", "source-plan-sha256",
                 "roster", "exports", "blobs", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private source blob authorization required")
        locations = (args.source_review, args.selection, args.inspection_plan, args.source_plan,
                     args.roster, args.exports, args.blobs, args.report)
        target = bundle._target(args.output, *[x for x in locations if x is not None])
        value = gate.read_json(args.source_review)
        vp = args.source_review_sha256
        if args.action == "freeze":
            gate.require(args.selection and all(x is None for x in (*locations[2:], args.inspection_plan_sha256,
                         args.source_plan_sha256, args.report_sha256)), "freeze requires only explicit selected scope")
            result = freeze(value, vp, gate.read_json(args.selection), authorized=True)
        else:
            gate.require(args.selection is None and all(locations[2:7]) and
                         args.inspection_plan_sha256 and args.source_plan_sha256,
                         "inspection requires exact source tree plan, original exports and selected blob bytes")
            plan, pp = gate.read_json(args.inspection_plan), args.inspection_plan_sha256
            source_plan, sp = gate.read_json(args.source_plan), args.source_plan_sha256
            roster = gate.read_json(args.roster)
            _plan(plan, pp, value, vp)
            original = (source_plan, sp, roster, source._read_exports(args.exports, source.check_plan(source_plan, sp, roster)))
            if args.action == "verify":
                gate.require(args.report and args.report_sha256, "retained inspection pin required")
                retained = gate.read_json(args.report)
                gate.open_envelope(retained, REPORT, args.report_sha256)
            else:
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
            p, q = _check_source(plan, pp, value, vp, original)
            result = _capture_checked(pp, vp, p, q, _read_blobs(args.blobs, p["required_regular_blob_oids"]))
            if args.action == "verify":
                same(retained, result, "provider blob inspection does not reproduce")
        gate.write_json(target, result)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError, KeyError, TypeError, RecursionError, UnicodeError):
        print("private provider blob inspection refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
