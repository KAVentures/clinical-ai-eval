"""Deterministic review ordering for the independently pinned master traceability map.

This is a read-only release review aid, not a workflow executor, clinical
claim invalidator or authority to close any requirement. The canonical master
traceability tool replays both source inventories before a delta is reported.
"""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path
import sys

if __package__:
    from . import issue160_master_traceability as trace
    from . import issue160_integration_gate as gate
else:
    import issue160_master_traceability as trace
    import issue160_integration_gate as gate

REPORT = "issue160-master-review-order/1"
FLAGS = ("independent_review_completed", "requirements_closed", "clinical_claims_invalidated",
         "clinical_validation", "scientific_maturity_established", "full_integration_tests_verified",
         "merge_authorized", "deployment_authorized")
CHANGES = ("unchanged", "added", "removed", "changed")


def same(a, b, message):
    trace.same(a, b, message)


def require(condition, message):
    gate.require(condition, message)


def _index(rows, key):
    result = {}
    for row in rows:
        ident = row[key]
        require(ident not in result, "duplicate review index entry")
        result[ident] = row
    return result


def _change(before, after):
    if before == after:
        return "unchanged"
    if before is None:
        return "added"
    if after is None:
        return "removed"
    return "changed"


def _waves(requirements):
    pending = {key: set(row["prerequisites"]) for key, row in requirements.items()}
    resolved, waves = set(), []
    require(all(v <= pending.keys() for v in pending.values()), "unknown prerequisite")
    while pending:
        ready = sorted(k for k, deps in pending.items() if deps <= resolved)
        require(bool(ready), "cyclic review prerequisites")
        waves.append(ready)
        for ident in ready:
            del pending[ident]
        resolved.update(ready)
    return waves


def _observations(previous, current):
    """Project only revalidated traceability receipts; internal pure helper."""
    p, c = previous["payload"], current["payload"]
    for key in ("issue", "checklist_sha256", "mapping_sha256", "capability_spec_sha256"):
        same(p[key], c[key], "review inputs have different frozen scope")
    old = _index(p["unique_selected_artifacts"], "path")
    new = _index(c["unique_selected_artifacts"], "path")
    same(sorted(old), sorted(new), "selected source roster differs")
    artifacts = {}
    for path in sorted(old):
        a, b = old[path], new[path]
        same(a["kind"], b["kind"], "selected source kind differs")
        artifacts[path] = {"path": path, "kind": a["kind"],
                           "base_change": _change(a["base_entry"], b["base_entry"]),
                           "candidate_change": _change(a["candidate_entry"], b["candidate_entry"]),
                           "previous_location": a["location"], "current_location": b["location"],
                           "current_candidate_state": b["candidate_state"]}
    before = _index(p["requirements"], "id")
    after = _index(c["requirements"], "id")
    same(sorted(before), sorted(after), "requirement roster differs")
    waves = _waves(after)
    affected = {}
    rows = {}
    for number, wave in enumerate(waves, 1):
        for ident in wave:
            a, b = before[ident], after[ident]
            for key in ("prerequisites", "kind", "capabilities", "selected_paths", "owner_role_proposed", "workflow", "remaining_gap"):
                same(a[key], b[key], "requirement mapping differs")
            selected = [artifacts[path] for path in b["selected_paths"]]
            base_changes = [x["path"] for x in selected if x["base_change"] != "unchanged"]
            candidate_changes = [x["path"] for x in selected if x["candidate_change"] != "unchanged"]
            unavailable = [x["path"] for x in selected if x["current_candidate_state"] != "present"]
            direct = bool(base_changes or candidate_changes or unavailable)
            deps = sorted(d for d in b["prerequisites"] if affected[d])
            affected[ident] = direct or bool(deps)
            rows[ident] = {"id": ident, "wave": number, "kind": b["kind"],
                           "owner_role_proposed": b["owner_role_proposed"], "workflow": b["workflow"],
                           "remaining_gap": b["remaining_gap"], "prerequisites": b["prerequisites"],
                           "changed_base_anchors": base_changes, "changed_candidate_anchors": candidate_changes,
                           "unavailable_candidate_anchors": unavailable, "affected_prerequisites": deps,
                           "direct_selected_source_review_needed": direct,
                           "transitive_prerequisite_review_needed": bool(deps),
                           "selected_source_review_needed": affected[ident],
                           "requirement_review_still_open": True,
                           "qualification_established": False}
    # Complete-tree changes are recorded even when the curated paths did not change.
    # This avoids presenting a partial selected-source delta as a complete review.
    changed_selected = [x for x in artifacts.values()
                        if x["base_change"] != "unchanged" or x["candidate_change"] != "unchanged"]
    def counts(key):
        counts = Counter(x[key] for x in artifacts.values())
        return {state: counts[state] for state in CHANGES}
    return {"review_waves": [{"wave": i, "requirements": wave} for i, wave in enumerate(waves, 1)],
            "requirements": [rows[k] for k in sorted(rows)],
            "selected_artifacts": list(artifacts.values()),
            "changed_selected_artifacts": changed_selected,
            "base_selected_source_change_counts": counts("base_change"),
            "candidate_selected_source_change_counts": counts("candidate_change"),
            "base_complete_tree_changed": p["base_tree_sha256"] != c["base_tree_sha256"],
            "candidate_complete_tree_changed": p["candidate_tree_sha256"] != c["candidate_tree_sha256"],
            "all_source_review_still_required": True,
            "selected_source_review_needed_count": sum(affected.values()),
            "open_requirement_count": len(rows), "closed_requirement_count": 0,
            **{flag: False for flag in FLAGS}}


def capture(repository, previous, previous_pin, current, current_pin, *documents):
    """Rebuild each pinned traceability receipt from actual local Git objects."""
    results = []
    for report, pin in ((previous, previous_pin), (current, current_pin)):
        payload = gate.open_envelope(report, trace.REPORT, pin)
        verified = trace.verify(report, pin, repository, payload["base_commit"], payload["candidate_commit"], *documents)
        results.append(verified)
    old, new = results
    a, b = old["payload"], new["payload"]
    git = gate.Git(repository)
    result = gate.seal(REPORT, {"issue": 160, "previous_traceability_sha256": previous_pin,
                                "current_traceability_sha256": current_pin,
                                "checklist_sha256": b["checklist_sha256"],
                                "mapping_sha256": b["mapping_sha256"],
                                "capability_spec_sha256": b["capability_spec_sha256"],
                                "previous_base_commit": a["base_commit"], "current_base_commit": b["base_commit"],
                                "previous_candidate_commit": a["candidate_commit"],
                                "current_candidate_commit": b["candidate_commit"],
                                "previous_base_is_ancestor": git.ancestor(a["base_commit"], b["base_commit"]),
                                "previous_candidate_is_ancestor": git.ancestor(a["candidate_commit"], b["candidate_commit"]),
                                **_observations(old, new)})
    require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "review-order report exceeds limit")
    return result


def verify(report, pin, *args):
    gate.open_envelope(report, REPORT, pin)
    result = capture(*args)
    same(result, report, "review-order report differs from independently pinned replay")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("capture", "verify"):
        p = commands.add_parser(action)
        for name in ("repository", "previous", "previous-sha256", "current", "current-sha256",
                     "checklist", "checklist-sha256", "mapping", "mapping-sha256", "spec", "spec-sha256", "output"):
            p.add_argument("--" + name, required=True)
        if action == "verify":
            p.add_argument("--report", required=True)
            p.add_argument("--report-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        root = Path(a.repository).resolve(strict=True)
        output = Path(a.output).resolve()
        require(output != root and root not in output.parents, "write report outside reviewed repository")
        args = (a.repository, gate.read_json(a.previous), a.previous_sha256,
                gate.read_json(a.current), a.current_sha256, gate.read_json(a.checklist), a.checklist_sha256,
                gate.read_json(a.mapping), a.mapping_sha256, gate.read_json(a.spec), a.spec_sha256)
        report = verify(gate.read_json(a.report), a.report_sha256, *args) if a.action == "verify" else capture(*args)
        gate.write_json(a.output, report)
        print(report["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Master review-order evidence unavailable; no qualification conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
