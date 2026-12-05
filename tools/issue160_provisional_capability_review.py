"""Provisional main/candidate capability inventory replay during Stage A.

This compares exact ordinary source anchors using the existing canonical
capability gate, not a second capability or maturity registry. It checks a
separately retained provider-tree projection against native Git objects.
The candidate is not a merged baseline and no capability is approved.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_capability_gate as capability
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as private

PROJECTION = "issue160-188-capability-provider-tree-projection/1"
REPORT = "issue160-provisional-capability-native-replay/1"
FLAGS = tuple(sorted(set(capability.AUTHORITY) | {
    "provider_authenticity_established", "main_integration_completed",
    "all_code_reviewed", "independent_review_completed",
    "capability_runtime_acceptance_established", "clinical_claims_reassessed",
    "named_owner_assignments_established", "merge_authorized",
}))
LIMITATIONS = (
    "This is a selected provisional source inventory of an unmerged candidate, not the final merged baseline.",
    "All prior curated capability rows are preserved exactly, and additional rows are explicitly distinguished.",
    "Canonical local source snapshots and delta are replayed against complete pinned Git objects.",
    "Matching retained provider metadata does not authenticate the provider or independently verify its completeness.",
    "Present source or test paths and matching blobs do not establish clinical or per-capability runtime acceptance.",
    "The source inventory does not establish that the issue requirements are complete or satisfied.",
    "Owner roles are proposed, not assigned to people; independent reviews and governed studies remain separate.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _specs(old, old_pin, new, new_pin):
    previous = capability._pinned_spec(old, old_pin)
    current = capability._pinned_spec(new, new_pin)
    past = {r["id"]: r for r in previous["requirements"]}
    present = {r["id"]: r for r in current["requirements"]}
    gate.require(set(past) < set(present), "strict expanded capability roster required")
    for ident, old_row in past.items():
        same(present[ident], old_row, "historical capability row changed: " + ident)
    return previous, current, sorted(set(present) - set(past))


def _projection(value, pin):
    same(gate.digest(value), gate._digest(pin), "retained capability projection pin differs")
    gate.fields(value, ("schema", "main_commit", "main_tree", "candidate_checkout",
                        "candidate_tree", "main_leaf_count", "candidate_leaf_count",
                        "old_rows", "additional_rows", "selected_unique_paths",
                        "selected_references", "selected_unique_changes", "rows",
                        "provider_projection_not_native_replay", "clinical_validation",
                        "requirement_completeness_established", "merge_authorized"))
    same(value["schema"], PROJECTION, "unsupported retained capability projection")
    gate.require(value["provider_projection_not_native_replay"] is True
                 and value["clinical_validation"] is False
                 and value["requirement_completeness_established"] is False
                 and value["merge_authorized"] is False,
                 "retained projection claims unestablished authority")
    return value


def _native_tree_oid(git, commit):
    raw = git._run("rev-parse", git.commit(commit) + "^{tree}")
    return gate._oid(raw.decode("ascii").strip(), git.object_format)


def _project(main, candidate, delta, old_count, additional_count, main_tree, candidate_tree):
    a, b, d = (item["payload"] for item in (main, candidate, delta))
    gate.require(d["previous_is_ancestor"] is True, "main is not an ancestor of exact candidate")
    gate.require(all(a[k] is False and b[k] is False and d[k] is False
                     for k in capability.AUTHORITY), "native inventory claims unestablished authority")
    changes = {row["path"]: row for row in d["selected_artifacts"]}
    gate.require(len(changes) == len(d["selected_artifacts"]) == b["unique_selected_artifact_count"],
                 "native selected path denominator differs")
    gate.require(b["unique_selected_artifact_states"]["missing"] == 0
                 and b["unique_selected_artifact_states"]["wrong_type"] == 0,
                 "candidate selected source is missing or not an ordinary file")
    gate.require(a["unique_selected_artifact_states"]["wrong_type"] == 0,
                 "main selected source is not an ordinary file")
    gate.require(all(row["change"] in ("added", "changed", "unchanged") for row in changes.values()),
                 "candidate selected source removed or unavailable")
    rows = []
    for row in b["requirements"]:
        paths = [item["path"] for item in row["artifacts"]]
        counts = Counter(changes[p]["change"] for p in paths)
        rows.append({
            "id": row["id"], "stage": row["stage"],
            "main_present": sum(changes[p]["before_state"] == "present" for p in paths),
            "candidate_present": sum(changes[p]["after_state"] == "present" for p in paths),
            "added": counts["added"], "changed": counts["changed"], "unchanged": counts["unchanged"],
            "anchors": len(paths),
        })
    counts = Counter(row["change"] for row in changes.values())
    return {
        "schema": PROJECTION, "main_commit": a["candidate_commit"], "main_tree": main_tree,
        "candidate_checkout": b["candidate_commit"], "candidate_tree": candidate_tree,
        "main_leaf_count": a["complete_tree_path_count"],
        "candidate_leaf_count": b["complete_tree_path_count"],
        "old_rows": old_count, "additional_rows": additional_count,
        "selected_unique_paths": len(changes),
        "selected_references": b["selected_artifact_reference_count"],
        "selected_unique_changes": {k: counts[k] for k in ("added", "changed", "unchanged")},
        "rows": rows, "provider_projection_not_native_replay": True,
        "clinical_validation": False, "requirement_completeness_established": False,
        "merge_authorized": False,
    }


def capture(repository, old, old_pin, new, new_pin, observation, observation_pin,
            *, authorized=False):
    gate.require(authorized is True, "explicit provisional source review required")
    prior, expanded, additions = _specs(old, old_pin, new, new_pin)
    p = _projection(observation, observation_pin)
    git = gate.Git(repository)
    gate.require(git.object_format == "sha1", "expected SHA-1 repository")
    gate.require(git._run("rev-parse", "--is-shallow-repository") == b"false\n",
                 "complete non-shallow native history required")
    main_commit = git.commit(p["main_commit"])
    candidate_commit = git.commit(p["candidate_checkout"])
    gate.require(main_commit != candidate_commit, "distinct main and candidate required")
    main_tree = _native_tree_oid(git, main_commit)
    candidate_tree = _native_tree_oid(git, candidate_commit)
    same(main_tree, p["main_tree"], "retained main Git tree identity differs")
    same(candidate_tree, p["candidate_tree"], "retained candidate Git tree identity differs")
    a = capability.capture(repository, main_commit, expanded, new_pin)
    b = capability.capture(repository, candidate_commit, expanded, new_pin)
    d = capability.compare(repository, a, a["sha256"], b, b["sha256"], expanded, new_pin)
    replayed = _project(a, b, d, len(prior["requirements"]), len(additions), main_tree, candidate_tree)
    same(replayed, p, "retained provider source projection differs from native replay")
    q = b["payload"]
    result = gate.seal(REPORT, {
        "historical_spec_sha256": old_pin, "expanded_spec_sha256": new_pin,
        "retained_projection_sha256": observation_pin,
        "main_snapshot_sha256": a["sha256"], "candidate_snapshot_sha256": b["sha256"],
        "capability_delta_sha256": d["sha256"],
        "main_commit": main_commit, "candidate_checkout": candidate_commit,
        "main_tree_sha256": a["payload"]["complete_tree_sha256"],
        "candidate_tree_sha256": q["complete_tree_sha256"],
        "historical_capability_count": len(prior["requirements"]),
        "added_capability_ids": additions,
        "capability_count": q["capability_row_count"],
        "selected_unique_path_count": q["unique_selected_artifact_count"],
        "selected_artifact_reference_count": q["selected_artifact_reference_count"],
        "selected_path_change_counts": p["selected_unique_changes"],
        "main_rows_with_all_selected_sources": sum(
            r["state"] == "present_selected_sources_only" for r in a["payload"]["requirements"]),
        "candidate_rows_with_all_selected_sources": sum(
            r["state"] == "present_selected_sources_only" for r in q["requirements"]),
        "rows_requiring_renewed_selected_source_review": sum(
            r["renewed_selected_source_review_required"] for r in d["payload"]["requirements"]),
        "all_prior_rows_preserved": True,
        "native_projection_matches_retained_observation": True,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "provisional replay exceeds byte budget")
    return result


def verify(value, pin, *inputs, authorized=False):
    gate.require(authorized is True, "explicit provisional source review required")
    gate.open_envelope(value, REPORT, pin)
    result = capture(*inputs, authorized=True)
    same(value, result, "provisional native source review does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "verify"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    for name in ("repository", "historical-spec", "historical-spec-sha256",
                 "expanded-spec", "expanded-spec-sha256", "observation",
                 "observation-sha256", "output"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--report")
    parser.add_argument("--report-sha256")
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit provisional source review required")
        locations = (args.repository, args.historical_spec, args.expanded_spec,
                     args.observation, args.report)
        out = private._target(args.output, *[x for x in locations if x is not None])
        inputs = (args.repository, gate.read_json(args.historical_spec), args.historical_spec_sha256,
                  gate.read_json(args.expanded_spec), args.expanded_spec_sha256,
                  gate.read_json(args.observation), args.observation_sha256)
        if args.action == "capture":
            gate.require(args.report is None and args.report_sha256 is None,
                         "capture does not accept a report")
            result = capture(*inputs, authorized=True)
        else:
            gate.require(args.report and args.report_sha256, "retained report and independent pin required")
            result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(out, result)
        print(result["sha256"])
    except (OSError, ValueError, KeyError, TypeError, RecursionError, UnicodeError):
        print("private provisional capability review refused", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
