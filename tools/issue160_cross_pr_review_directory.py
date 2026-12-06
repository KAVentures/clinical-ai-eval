"""Private native review directory for a distinct-candidate source handoff.

Compose the exact worklist and the existing spreadsheet-safe CSV and
exclusive publication helpers. The CSVs are navigation views of the
canonical JSON; no original clinical content or source bytes are copied.
A manifest is published last, and independent native replay is required.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import sys

from . import issue160_cross_pr_review_worklist as worklist
from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as bundle
from . import issue160_private_review_directory as directory

SCHEMA = "issue160-cross-pr-private-review-directory/1"
CUSTODY = "issue160-cross-pr-private-review-custody/1"
MANIFEST = "review-manifest.json"
WORKLIST = "worklist.json"
BRANCHES = "branches.csv"
PROPOSALS = "proposals.csv"
DELTAS = "candidate-changes.csv"
LINKS = "candidate-proposal-links.csv"
LIMITS = {
    MANIFEST: 64 * 1024,
    WORKLIST: gate.MAX_DOC_BYTES,
    BRANCHES: directory.MAX_CSV_BYTES,
    PROPOSALS: directory.MAX_CSV_BYTES,
    DELTAS: directory.MAX_CSV_BYTES,
    LINKS: directory.MAX_CSV_BYTES,
}
MAX_BYTES = 128 * 1024 * 1024
FLAGS = tuple(sorted(set(worklist.FLAGS) | {
    "review_directory_authorizes_closure", "csv_is_canonical_source_evidence",
    "reviewer_identity_authenticated", "clinical_content_reviewed",
}))
LIMITATIONS = (
    "This directory is a private navigation export of the exact native worklist.",
    "The canonical JSON preserves exact source observations; CSV values are spreadsheet-safe projections.",
    "The file manifest binds exact bytes but cannot authenticate authorship or establish clinical validity.",
    "Custody inspection alone is not native Git replay.",
    "All branch, proposal and candidate-only observations remain open for independent review.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(value):
    return gate.canonical(value) + b"\n"


def _get(row, key):
    return None if row is None else row[key]


def _entry(entry):
    if entry is None:
        return (None, None)
    return entry["mode"], entry["oid"]


def _branch_rows(p):
    for row in p["branches"]:
        a, b = row["previous"], row["current"]
        yield (
            row["row_id"], row["dependency_pr"], row["roster_state"],
            row["previous_path_count"], row["current_path_count"], row["union_path_count"],
            _get(a, "branch_task_id"), _get(b, "branch_task_id"),
            _get(a, "head_commit"), _get(b, "head_commit"),
            _get(a, "fork_commit"), _get(b, "fork_commit"),
            _get(a, "specific_path_task_count"), _get(b, "specific_path_task_count"),
            _get(a, "empty_proposal"), _get(b, "empty_proposal"),
            row["independent_branch_review_required"], row["dependency_closed"],
        )


def _proposal_rows(p):
    for branch in p["branches"]:
        for row in branch["paths"]:
            a, b = row["previous_proposal"], row["current_proposal"]
            x, y = row["previous_link"], row["current_link"]
            yield (
                row["row_id"], row["dependency_pr"], row["path"], row["proposal_state"],
                row["task_link_state"], _get(a, "change_kind"), _get(b, "change_kind"),
                _get(a, "candidate_state"), _get(b, "candidate_state"),
                *_entry(_get(a, "proposed_entry")), *_entry(_get(b, "proposed_entry")),
                x["state"], y["state"], x["branch_task_id"], y["branch_task_id"],
                x["path_task_id"], y["path_task_id"], x["path_task_context_sha256"],
                y["path_task_context_sha256"], "; ".join(x["reasons"]), "; ".join(y["reasons"]),
                row["candidate_delta_row_id"], row["independent_review_required"],
                row["historical_resolution_transferred"],
            )


def _delta_rows(p):
    for row in p["candidate_changes"]:
        yield (
            row["row_id"], row["path"], row["change_kind"], *_entry(row["previous_entry"]),
            *_entry(row["current_entry"]), row["proposal_reference_count"],
            row["outside_all_declared_proposals"], row["independent_review_required"],
            row["review_completed"],
        )


def _link_rows(p):
    for row in p["candidate_changes"]:
        for link in row["proposal_links"]:
            yield (row["row_id"], row["path"], link["dependency_pr"], link["proposal_row_id"],
                   link["previous_proposal_present"], link["current_proposal_present"])


HEADERS = {
    BRANCHES: (
        "branch_row_id", "dependency_pr", "roster_state", "previous_path_count",
        "current_path_count", "union_path_count", "previous_branch_task_id",
        "current_branch_task_id", "previous_head_commit", "current_head_commit",
        "previous_fork_commit", "current_fork_commit", "previous_specific_path_tasks",
        "current_specific_path_tasks", "previous_empty_proposal", "current_empty_proposal",
        "independent_review_required", "dependency_closed",
    ),
    PROPOSALS: (
        "proposal_row_id", "dependency_pr", "path", "proposal_state", "task_link_state",
        "previous_change_kind", "current_change_kind", "previous_candidate_state",
        "current_candidate_state", "previous_proposed_mode", "previous_proposed_oid",
        "current_proposed_mode", "current_proposed_oid", "previous_link_state", "current_link_state",
        "previous_branch_task_id", "current_branch_task_id", "previous_path_task_id",
        "current_path_task_id", "previous_path_task_context_sha256", "current_path_task_context_sha256",
        "previous_review_reasons", "current_review_reasons", "candidate_delta_row_id",
        "independent_review_required", "historical_resolution_transferred",
    ),
    DELTAS: (
        "candidate_delta_row_id", "path", "change_kind", "previous_mode", "previous_oid",
        "current_mode", "current_oid", "proposal_reference_count", "outside_all_declared_proposals",
        "independent_review_required", "review_completed",
    ),
    LINKS: (
        "candidate_delta_row_id", "path", "dependency_pr", "proposal_row_id",
        "previous_proposal_present", "current_proposal_present",
    ),
}
GENERATORS = {BRANCHES: _branch_rows, PROPOSALS: _proposal_rows, DELTAS: _delta_rows, LINKS: _link_rows}


def _row_counts(p):
    return {
        BRANCHES: p["branch_count"],
        PROPOSALS: p["proposal_union_path_reference_count"],
        DELTAS: p["candidate_delta_count"],
        LINKS: sum(row["proposal_reference_count"] for row in p["candidate_changes"]),
    }


def _render(value):
    p = value["payload"]
    files = {WORKLIST: _json(value)}
    counts = _row_counts(p)
    for name in sorted(HEADERS):
        rows = list(GENERATORS[name](p))
        same(len(rows), counts[name], "CSV navigation denominator differs")
        files[name] = directory._csv(HEADERS[name], rows)
    return files, counts


def _members(files):
    gate.require(set(files) == set(LIMITS) - {MANIFEST}, "review member roster differs")
    rows = []
    total = 0
    for name, raw in sorted(files.items()):
        gate.require(isinstance(raw, bytes) and 0 < len(raw) <= LIMITS[name],
                     "review member byte limit exceeded")
        total += len(raw)
        gate.require(total <= MAX_BYTES, "review aggregate byte limit exceeded")
        rows.append({"name": name, "size_bytes": len(raw), "sha256": _sha(raw)})
    return rows


def build(value, pin, repository, previous, previous_pin, current, current_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private review directory authorization required")
    result = worklist.capture(value, pin, repository, previous, previous_pin, current,
                              current_pin, authorized=True)
    files, counts = _render(result)
    p = result["payload"]
    manifest = gate.seal(SCHEMA, {
        "handoff_sha256": pin, "worklist_sha256": result["sha256"],
        "previous": p["previous"], "current": p["current"],
        "csv_row_counts": counts, "members": _members(files),
        "private_custody_required": True, "independent_review_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })
    files[MANIFEST] = _json(manifest)
    gate.require(len(files[MANIFEST]) <= LIMITS[MANIFEST]
                 and sum(len(raw) for raw in files.values()) <= MAX_BYTES,
                 "review directory exceeds aggregate byte limit")
    return manifest, files


def _manifest(value, pin):
    p = gate.open_envelope(value, SCHEMA, pin)
    gate.fields(p, ("handoff_sha256", "worklist_sha256", "previous", "current", "csv_row_counts",
                    "members", "private_custody_required", "independent_review_required",
                    *FLAGS, "limitations"))
    for name in ("handoff_sha256", "worklist_sha256"):
        gate._digest(p[name])
    for name in ("previous", "current"):
        row = p[name]
        gate.fields(row, ("pr", "roster_sha256", "audit_sha256", "main_commit",
                          "candidate_commit", "candidate_tree_sha256"))
        for key in ("roster_sha256", "audit_sha256", "candidate_tree_sha256"):
            gate._digest(row[key])
        # Native replay validates the precise repository object format.
        fmt = "sha1" if isinstance(row["candidate_commit"], str) and len(row["candidate_commit"]) == 40 else "sha256"
        gate._oid(row["candidate_commit"], fmt)
        gate._oid(row["main_commit"], fmt)
        audit._number(row["pr"])
    gate.require(p["previous"]["pr"] != p["current"]["pr"], "distinct PR scope required")
    gate.fields(p["csv_row_counts"], HEADERS)
    gate.require(all(type(v) is int and 0 <= v <= worklist.MAX_ROWS for v in p["csv_row_counts"].values()),
                 "invalid retained CSV denominator")
    gate.require(p["private_custody_required"] is True and p["independent_review_required"] is True
                 and all(p[key] is False for key in FLAGS), "manifest claims unestablished authority")
    same(p["limitations"], list(LIMITATIONS), "manifest limitations differ")
    rows = p["members"]
    gate.require(isinstance(rows, list) and len(rows) == len(LIMITS)-1, "invalid member roster")
    names = []
    total = 0
    for row in rows:
        gate.fields(row, ("name", "size_bytes", "sha256"))
        name = row["name"]
        gate.require(isinstance(name, str) and name in LIMITS and name != MANIFEST,
                     "unknown member name")
        names.append(name)
        gate.require(type(row["size_bytes"]) is int and 0 < row["size_bytes"] <= LIMITS[name],
                     "invalid member byte size")
        gate._digest(row["sha256"])
        total += row["size_bytes"]
    same(names, sorted(set(LIMITS) - {MANIFEST}), "manifest member roster differs")
    gate.require(total + len(_json(value)) <= MAX_BYTES, "manifest byte budget exceeded")
    return p


def _read(root, pin):
    names = sorted(LIMITS)
    entries, before = bundle._capture_directory(root, names, label="cross-PR review")
    gate._preflight_directory_bytes(before, LIMITS, MAX_BYTES)
    raw = bundle._read_regular(entries[MANIFEST], LIMITS[MANIFEST])
    value = bundle._json(raw)
    p = _manifest(value, pin)
    gate.require(raw == _json(value), "manifest bytes are not canonical")
    sizes = {row["name"]: row["size_bytes"] for row in p["members"]}
    sizes[MANIFEST] = len(raw)
    gate._preflight_directory_bytes(before, LIMITS, MAX_BYTES, exact_sizes=sizes)
    files = {MANIFEST: raw}
    total = len(raw)
    for row in p["members"]:
        name = row["name"]
        member = bundle._read_regular(entries[name], min(row["size_bytes"], MAX_BYTES - total))
        total += len(member)
        gate.require(total <= MAX_BYTES, "private directory byte budget exceeded")
        gate.require(len(member) == row["size_bytes"] and _sha(member) == row["sha256"],
                     "private directory member bytes differ")
        files[name] = member
    retained = bundle._json(files[WORKLIST])
    rp = gate.open_envelope(retained, worklist.SCHEMA, p["worklist_sha256"])
    gate.require(isinstance(rp, dict) and all(key in rp for key in
                 ("handoff_sha256", "previous", "current", "private_custody_required",
                  "independent_review_required", "closed_dependency_count",
                  "closed_requirement_count", *worklist.FLAGS)), "invalid retained worklist header")
    gate.require(rp["private_custody_required"] is True and rp["independent_review_required"] is True
                 and type(rp["closed_dependency_count"]) is int and rp["closed_dependency_count"] == 0
                 and type(rp["closed_requirement_count"]) is int and rp["closed_requirement_count"] == 0
                 and all(rp[key] is False for key in worklist.FLAGS),
                 "worklist claims unestablished authority")
    gate.require(files[WORKLIST] == _json(retained), "worklist bytes are not canonical")
    same(rp["handoff_sha256"], p["handoff_sha256"], "worklist handoff differs")
    same(rp["previous"], p["previous"], "previous worklist scope differs")
    same(rp["current"], p["current"], "current worklist scope differs")
    bundle._confirm_directory(root, names, before, label="cross-PR review")
    return value, files


def prepare(root, value, pin, repository, previous, previous_pin, current, current_pin,
            *, protected=(), authorized=False):
    gate.require(authorized is True, "explicit private review directory authorization required")
    target = directory._location(root, repository, *protected)
    manifest, files = build(value, pin, repository, previous, previous_pin, current,
                            current_pin, authorized=True)
    target.mkdir(mode=0o700)
    for name in sorted(set(files) - {MANIFEST}):
        bundle._write_private(target / name, files[name])
    names = sorted(set(files) - {MANIFEST})
    entries, before = bundle._capture_directory(target, names, label="cross-PR review publication")
    for name in names:
        gate.require(bundle._read_regular(entries[name], len(files[name])) == files[name],
                     "published private member differs")
    bundle._confirm_directory(target, names, before, label="cross-PR review publication")
    bundle._write_private(target / MANIFEST, files[MANIFEST])
    retained, checked = _read(target, manifest["sha256"])
    same(retained, manifest, "published manifest differs")
    gate.require(checked == files, "published directory differs")
    return manifest


def verify(root, manifest_pin, value, pin, repository, previous, previous_pin, current, current_pin,
           *, protected=(), authorized=False):
    gate.require(authorized is True, "explicit private review directory authorization required")
    target = directory._location(root, repository, *protected, existing=True)
    manifest, retained = _read(target, manifest_pin)
    same(manifest["payload"]["handoff_sha256"], gate._digest(pin), "handoff pin differs")
    expected, files = build(value, pin, repository, previous, previous_pin, current,
                            current_pin, authorized=True)
    same(manifest, expected, "native review directory manifest does not reproduce")
    gate.require(retained == files, "native review directory bytes do not reproduce")
    return expected


def inspect_custody(root, pin, *, authorized=False):
    gate.require(authorized is True, "explicit private review directory authorization required")
    manifest, files = _read(Path(root), pin)
    return gate.seal(CUSTODY, {
        "manifest_sha256": manifest["sha256"], "member_count": len(files)-1,
        "retained_bytes_match": True, "native_git_replayed": False,
        "private_custody_required": True, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "verify"))
    parser.add_argument("--repository", required=True)
    parser.add_argument("--previous-roster", required=True)
    parser.add_argument("--previous-roster-sha256", required=True)
    parser.add_argument("--current-roster", required=True)
    parser.add_argument("--current-roster-sha256", required=True)
    parser.add_argument("--handoff", required=True)
    parser.add_argument("--handoff-sha256", required=True)
    parser.add_argument("--directory", required=True)
    parser.add_argument("--manifest-sha256")
    parser.add_argument("--confirm-private-custody", action="store_true")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private review directory authorization required")
        inputs = (gate.read_json(args.handoff), args.handoff_sha256, args.repository,
                  gate.read_json(args.previous_roster), args.previous_roster_sha256,
                  gate.read_json(args.current_roster), args.current_roster_sha256)
        protected = (args.handoff, args.previous_roster, args.current_roster)
        if args.action == "prepare":
            gate.require(args.manifest_sha256 is None, "prepare does not accept a manifest pin")
            result = prepare(args.directory, *inputs, protected=protected, authorized=True)
        else:
            gate.require(args.manifest_sha256 is not None, "verify requires independent manifest pin")
            result = verify(args.directory, args.manifest_sha256, *inputs, protected=protected, authorized=True)
        print(result["sha256"])
        return 0
    except (OSError, gate.GateError):
        print("cross-PR private review directory refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
