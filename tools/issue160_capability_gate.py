"""Read-only capability source inventory and change tracking for issue #160.

This inventories a curated set of paths, not all requirements or functions.
Presence is not runtime acceptance, scientific validation, or release approval.
Use a trusted local Git repository and independently retained specification pin.
No candidate code is imported or executed, no Git refs/worktree are changed.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter

if __package__:
    from . import issue160_integration_gate as gate
else:
    import issue160_integration_gate as gate

SPEC = "issue160-capability-spec/2"
SNAPSHOT = "issue160-capability-source-snapshot/2"
DELTA = "issue160-capability-source-delta/2"
MAX_ROWS = 128
MAX_ARTIFACTS = 4096
MAX_PER_ROW = 128
STAGES = tuple("ABCDEFGH")
KINDS = ("implementation", "test", "tool", "documentation", "configuration")
GATES = ("runtime_acceptance", "independent_security_review", "clinical_study",
         "external_governance", "integration_review", "research_method_review")
STATES = ("present_selected_sources_only", "selected_source_missing", "selected_source_wrong_type")
CHANGES = ("unchanged", "added", "removed", "changed", "missing_both")
IDENT = re.compile(r"[a-z][a-z0-9-]{0,63}\Z")
AUTHORITY = {"full_integration_tests_verified": False, "clinical_validation": False,
             "scientific_maturity_established": False, "release_authorized": False,
             "deployment_authorized": False, "requirement_completeness_established": False}


def _string(value, maximum=2000):
    gate.require(isinstance(value, str) and 0 < len(value) <= maximum and
                 value == value.strip() and all(ord(c) >= 32 and ord(c) != 127 for c in value),
                 "bounded single-line text required")
    return value


def _identifier(value):
    gate.require(isinstance(value, str) and IDENT.fullmatch(value), "invalid capability identifier")
    return value


def _array(value, maximum, minimum=1):
    gate.require(isinstance(value, list) and minimum <= len(value) <= maximum,
                 "invalid bounded capability roster")
    return value


def _kind(path):
    if path.startswith("caeval/") and path.endswith(".py"):
        return "implementation"
    if path.startswith("tests_unit/") and path.endswith(".py"):
        return "test"
    if path.startswith("tools/") and path.endswith(".py"):
        return "tool"
    if path.startswith("docs/") and path.endswith((".md", ".json")):
        return "documentation"
    if path == "pyproject.toml" or path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml")):
        return "configuration"
    raise gate.GateError("unsupported capability artifact path category")


def normalize_spec(spec):
    """Strict schema, bounded curated mapping and stable canonical ordering."""
    gate.fields(spec, ("schema", "issue", "scope_note", "requirements"))
    gate.require(spec["schema"] == SPEC and type(spec["issue"]) is int and spec["issue"] == 160,
                 "unsupported issue-160 capability specification")
    scope = _string(spec["scope_note"])
    rows = []
    identifiers = set()
    count = 0
    for row in _array(spec["requirements"], MAX_ROWS):
        gate.fields(row, ("id", "stage", "requirement", "capability", "owner_role_proposed",
                          "remaining_gate", "gate_categories", "artifacts"))
        ident = _identifier(row["id"])
        gate.require(ident not in identifiers and row["stage"] in STAGES, "duplicate capability or invalid stage")
        identifiers.add(ident)
        categories = _array(row["gate_categories"], len(GATES))
        gate.require(all(isinstance(x, str) and x in GATES for x in categories) and
                     len(set(categories)) == len(categories), "invalid remaining gate categories")
        artifacts = []
        seen = set()
        for item in _array(row["artifacts"], MAX_PER_ROW):
            gate.fields(item, ("path", "kind"))
            path = gate._path(item["path"])
            kind = _kind(path)
            gate.require(path not in seen and item["kind"] == kind, "duplicate artifact or wrong path category")
            seen.add(path)
            artifacts.append({"path": path, "kind": kind})
        gate.require(any(x["kind"] in ("implementation", "tool") for x in artifacts),
                     "capability requires an implementation or tool anchor")
        gate.require(any(x["kind"] == "test" for x in artifacts), "capability requires a test anchor")
        count += len(artifacts)
        gate.require(count <= MAX_ARTIFACTS, "capability artifact reference limit exceeded")
        rows.append({"id": ident, "stage": row["stage"], "requirement": _string(row["requirement"], 256),
                     "capability": _string(row["capability"], 256),
                     "owner_role_proposed": _string(row["owner_role_proposed"], 128),
                     "remaining_gate": _string(row["remaining_gate"]),
                     "gate_categories": sorted(categories), "artifacts": sorted(artifacts, key=lambda x: x["path"])})
    return {"schema": SPEC, "issue": 160, "scope_note": scope,
            "requirements": sorted(rows, key=lambda x: (x["stage"], x["id"]))}


def pin_spec(spec):
    return gate.digest(normalize_spec(spec))


def _pinned_spec(spec, expected):
    normalized = normalize_spec(spec)
    gate.require(gate.digest(normalized) == gate._digest(expected), "capability specification pin mismatch")
    return normalized


def _artifact_status(entry):
    if entry is None:
        return "missing"
    if entry["type"] != "blob" or entry["mode"] not in ("100644", "100755"):
        return "wrong_type"
    return "present"


def _counts(rows, key, categories):
    counts = Counter(row[key] for row in rows)
    return {k: counts[k] for k in categories}


def _capture_payload(git, commit, spec, spec_pin):
    """All actual entry values derive from the complete pinned local tree."""
    tree = git.tree(commit)
    selected = {}
    rows = []
    for row in spec["requirements"]:
        artifacts = []
        for item in row["artifacts"]:
            path = item["path"]
            entry = tree.get(path)
            status = _artifact_status(entry)
            record = {**item, "entry": entry, "state": status}
            selected[path] = record
            artifacts.append(record)
        states = {a["state"] for a in artifacts}
        state = ("selected_source_wrong_type" if "wrong_type" in states else
                 "selected_source_missing" if "missing" in states else "present_selected_sources_only")
        rows.append({**row, "artifacts": artifacts, "state": state,
                     "artifact_counts": _counts(artifacts, "state", ("present", "missing", "wrong_type")),
                     "runtime_acceptance": "not_assessed_by_inventory",
                     "scientific_maturity": "not_established_by_source_inventory"})
    return {"issue": 160, "candidate_commit": commit, "object_format": git.object_format,
            "complete_tree_sha256": gate._tree_digest(tree), "complete_tree_path_count": len(tree),
            "spec_sha256": spec_pin, "scope_note": spec["scope_note"],
            "capability_row_count": len(rows),
            "capability_row_states": _counts(rows, "state", STATES),
            "unique_selected_artifact_count": len(selected),
            "unique_selected_artifact_states": _counts(selected.values(), "state", ("present", "missing", "wrong_type")),
            "selected_artifact_reference_count": sum(len(r["artifacts"]) for r in rows),
            "requirements": rows, **AUTHORITY}


def capture(repository, candidate, spec, expected_spec):
    normalized = _pinned_spec(spec, expected_spec)
    git = gate.Git(repository)
    commit = git.commit(candidate)
    return gate.seal(SNAPSHOT, _capture_payload(git, commit, normalized, expected_spec))


def verify(repository, snapshot, expected_snapshot, spec, expected_spec):
    """Rebuild the entire snapshot, not only the caller's supplied rows."""
    payload = gate.open_envelope(snapshot, SNAPSHOT, expected_snapshot)
    gate.require(isinstance(payload, dict) and "candidate_commit" in payload, "candidate commit missing")
    reproduced = capture(repository, payload["candidate_commit"], spec, expected_spec)
    gate.require(gate.canonical(reproduced) == gate.canonical(snapshot), "exact capability snapshot differs")
    return reproduced


def _path_records(snapshot):
    out = {}
    for row in snapshot["payload"]["requirements"]:
        for item in row["artifacts"]:
            out[item["path"]] = item
    return out


def _change(before, after):
    a, b = before["entry"], after["entry"]
    if a is None and b is None:
        return "missing_both"
    if a is None:
        return "added"
    if b is None:
        return "removed"
    return "unchanged" if a == b else "changed"


def compare(repository, previous, previous_pin, current, current_pin, spec, spec_pin):
    """Compare independently pinned snapshots under the same curated spec.

    Source changes are not inferred to invalidate or satisfy a clinical claim.
    Instead, every affected capability requires renewed software review.
    """
    previous = verify(repository, previous, previous_pin, spec, spec_pin)
    current = verify(repository, current, current_pin, spec, spec_pin)
    before, after = _path_records(previous), _path_records(current)
    gate.require(set(before) == set(after), "capability roster changed")
    changes = {path: {"path": path, "kind": before[path]["kind"],
                      "before": before[path]["entry"], "after": after[path]["entry"],
                      "before_state": before[path]["state"], "after_state": after[path]["state"],
                      "change": _change(before[path], after[path])} for path in sorted(before)}
    by_id = {r["id"]: r for r in previous["payload"]["requirements"]}
    affected = []
    for row in current["payload"]["requirements"]:
        paths = [a["path"] for a in row["artifacts"]]
        dirty = [path for path in paths if changes[path]["change"] in ("added", "removed", "changed")]
        missing = [path for path in paths if changes[path]["after_state"] != "present"]
        affected.append({"id": row["id"], "stage": row["stage"], "changed_paths": dirty,
                         "unavailable_paths": missing, "previous_state": by_id[row["id"]]["state"],
                         "current_state": row["state"], "renewed_selected_source_review_required": bool(dirty or missing)})
    git = gate.Git(repository)
    old_commit, new_commit = (x["payload"]["candidate_commit"] for x in (previous, current))
    return gate.seal(DELTA, {"issue": 160, "spec_sha256": spec_pin,
        "previous_snapshot_sha256": previous_pin, "current_snapshot_sha256": current_pin,
        "previous_commit": old_commit, "current_commit": new_commit,
        "previous_is_ancestor": git.ancestor(old_commit, new_commit),
        "complete_tree_changed": previous["payload"]["complete_tree_sha256"] != current["payload"]["complete_tree_sha256"],
        "selected_artifact_change_counts": _counts(changes.values(), "change", CHANGES),
        "selected_artifacts": list(changes.values()), "requirements": affected,
        "all_code_reviewed": False, "clinical_claims_reassessed": False, **AUTHORITY})


def verify_delta(repository, delta, expected_delta, previous, previous_pin, current, current_pin, spec, spec_pin):
    gate.open_envelope(delta, DELTA, expected_delta)
    reproduced = compare(repository, previous, previous_pin, current, current_pin, spec, spec_pin)
    gate.require(gate.canonical(reproduced) == gate.canonical(delta), "exact capability delta differs")
    return reproduced


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", default=".")
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("pin-spec", "capture", "verify", "compare", "verify-delta"):
        p = commands.add_parser(name)
        p.add_argument("--spec", required=True)
        if name == "pin-spec":
            continue
        p.add_argument("--spec-sha256", required=True)
        p.add_argument("--output", required=True)
        if name == "capture":
            p.add_argument("--candidate", required=True)
        elif name == "verify":
            p.add_argument("--snapshot", required=True)
            p.add_argument("--snapshot-sha256", required=True)
        else:
            for field in ("previous", "current"):
                p.add_argument("--"+field, required=True)
                p.add_argument("--"+field+"-sha256", required=True)
            if name == "verify-delta":
                p.add_argument("--delta", required=True)
                p.add_argument("--delta-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        spec = gate.read_json(a.spec)
        if a.action == "pin-spec":
            print(pin_spec(spec))
            return 0
        if a.action == "capture":
            result = capture(a.repository, a.candidate, spec, a.spec_sha256)
        elif a.action == "verify":
            result = verify(a.repository, gate.read_json(a.snapshot), a.snapshot_sha256, spec, a.spec_sha256)
        else:
            args = (gate.read_json(a.previous), a.previous_sha256,
                    gate.read_json(a.current), a.current_sha256, spec, a.spec_sha256)
            if a.action == "compare":
                result = compare(a.repository, *args)
            else:
                result = verify_delta(a.repository, gate.read_json(a.delta), a.delta_sha256, *args)
        gate.write_json(a.output, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        print("Capability inventory failed: invalid or unavailable pinned source evidence.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
