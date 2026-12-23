"""Prepare one main-target successor from the existing frozen integration stack.

Use the canonical native source campaign, dependency audit and stack gate.
A fresh main-target checkout and a separately observed provider roster are
required. Neither source preservation nor listing agreement authorizes a
merge, closes a dependency, transfers historical CI, or qualifies a model.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_additive_supplement_review as boundary
from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_native_source_campaign as campaign
from . import issue160_private_combined_replay as private
from . import issue160_provider_roster as provider
from . import issue160_stack_consolidation as stack

SCOPE = "issue160-main-consolidation-scope/1"
PLAN = "issue160-main-consolidation-plan/1"
REPORT = "issue160-main-consolidation/1"
MAX_REVIEW_REFERENCES = audit.MAX_REFERENCES
FLAGS = tuple(sorted(set(campaign.FLAGS) | set(provider.FLAGS) | {
    "prior_full_ci_transferred", "current_full_ci_verified",
    "provider_scope_independently_approved", "candidate_ready_for_merge",
    "review_contexts_resolved", "independent_security_review_completed",
}))
LIMITATIONS = (
    "Frozen provider metadata is an observed developer-declared scope, not independently authenticated.",
    "The canonical source campaign replays both native audits and every ordered stack boundary.",
    "The original audit must reproduce its previously retained independent commitment.",
    "Two retained provider listings are separate observations; matching lists do not prove atomicity or completeness.",
    "Every differing proposal reference remains open, including later revisions of supplemental files.",
    "Exact tree preservation and native ancestry do not establish semantic or security approval.",
    "Historical CI and clinical or release evidence are not transferred to the new merge checkout.",
    "No review, supersession, merge, requirement closure or deployment is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _dependency(row):
    return {key: row[key] for key in ("number", "title", "draft", "base_ref",
                                      "base_commit", "head_commit")}


def normalize_scope(scope):
    gate.fields(scope, ("schema", "repository", "issue", "repository_id", "prior_candidate",
                        "prior_roster_sha256", "prior_audit_sha256", "new_head_ref",
                        "observed_open_prs", "stack_prs"))
    same(scope["schema"], SCOPE, "unsupported main consolidation scope")
    same(scope["repository"], audit.REPOSITORY, "wrong repository")
    same(scope["issue"], 160, "wrong issue")
    rid = scope["repository_id"]
    gate.require(type(rid) is int and rid > 0, "positive exact repository ID required")
    old = gate.fields(scope["prior_candidate"], ("target", "roster"))
    target = campaign._target(old["target"])
    roster = audit.normalize(old["roster"])
    same(roster["candidate_pr"], target["pr_number"], "prior candidate PR differs")
    same(roster["main_commit"], target["base_sha"], "prior main differs")
    same(roster["candidate_commit"], target["checkout_sha"], "prior checkout differs")
    same(roster["object_format"], "sha1", "SHA-1 source scope required")
    same(audit.pin_roster(roster), gate._digest(scope["prior_roster_sha256"]),
         "prior independently retained roster differs")
    prior_audit = gate._digest(scope["prior_audit_sha256"])
    new_ref = stack._ref(scope["new_head_ref"])
    gate.require(new_ref != "main", "distinct proposed integration branch required")
    rows = scope["observed_open_prs"]
    gate.require(isinstance(rows, list) and 1 <= len(rows) <= audit.MAX_BRANCHES,
                 "bounded complete declared PR roster required")
    normalized, numbers, heads = [], set(), set()
    for row in rows:
        gate.fields(row, ("number", "title", "draft", "base_ref", "base_commit",
                          "head_ref", "head_commit"))
        n = audit._number(row["number"])
        head_ref = stack._ref(row["head_ref"])
        gate.require(n not in numbers and head_ref not in heads
                     and head_ref not in ("main", new_ref), "duplicate or invalid observed PR")
        gate.require(type(row["draft"]) is bool, "exact draft state required")
        numbers.add(n)
        heads.add(head_ref)
        normalized.append({
            "number": n, "title": audit._text(row["title"], 512), "draft": row["draft"],
            "base_ref": stack._ref(row["base_ref"]), "head_ref": head_ref,
            "base_commit": gate._oid(row["base_commit"], "sha1"),
            "head_commit": gate._oid(row["head_commit"], "sha1"),
        })
    normalized.sort(key=lambda x: x["number"])
    index = {row["number"]: row for row in normalized}
    old_index = {row["number"]: row for row in roster["branches"]}
    selected = scope["stack_prs"]
    gate.require(isinstance(selected, list) and 1 <= len(selected) <= stack.MAX_STACK
                 and all(type(n) is int and n in index for n in selected),
                 "bounded stack PR roster required")
    gate.require(selected == sorted(set(selected)) and selected[0] == target["pr_number"],
                 "ordered distinct stack must start at prior main-target candidate")
    gate.require(not set(selected) & set(old_index)
                 and numbers == set(selected) | set(old_index),
                 "declared listing must account for all prior and stack PRs")
    for number, row in old_index.items():
        same(_dependency(index[number]), row, "prior frozen dependency declaration changed")
    first = index[selected[0]]
    for a, b in (("base_ref", "base_ref"), ("head_ref", "head_ref"),
                 ("base_commit", "base_sha"), ("head_commit", "head_sha")):
        same(first[a], target[b], "prior main-target boundary changed")
    for left, right in zip(selected, selected[1:]):
        same(index[right]["base_ref"], index[left]["head_ref"], "stack branch continuity differs")
        same(index[right]["base_commit"], index[left]["head_commit"], "stack commit continuity differs")
    return {
        "schema": SCOPE, "repository": audit.REPOSITORY, "issue": 160,
        "repository_id": rid, "prior_candidate": {"target": target, "roster": roster},
        "prior_roster_sha256": scope["prior_roster_sha256"], "prior_audit_sha256": prior_audit,
        "new_head_ref": new_ref, "observed_open_prs": normalized, "stack_prs": selected,
    }


def target_from_event(event, scope, checkout, tree):
    """Project the exact PR event; native merge parent validation is separate."""
    s = normalize_scope(scope)
    expected = {"id": s["repository_id"], "full_name": s["repository"]}
    same(provider._repo(event["repository"]), expected, "event repository differs")
    row = provider._row(event["pull_request"], expected, open_only=True)
    same(audit._number(event["number"]), row["number"], "event PR number differs")
    same(row["head"]["repository"], expected, "event head repository differs")
    same(row["base"]["ref"], "main", "candidate must target main")
    same(row["head"]["ref"], s["new_head_ref"], "candidate branch differs")
    same(row["base"]["sha"], s["prior_candidate"]["target"]["base_sha"],
         "main moved since the frozen candidate")
    return campaign._target({
        "pr_number": row["number"], "base_ref": "main", "head_ref": s["new_head_ref"],
        "base_sha": row["base"]["sha"], "head_sha": row["head"]["sha"],
        "checkout_sha": checkout, "checkout_tree_sha": tree,
    })


def _campaign_spec(s, target):
    index = {row["number"]: row for row in s["observed_open_prs"]}
    gate.require(target["pr_number"] not in index, "candidate already in dependency roster")
    same(target["base_sha"], s["prior_candidate"]["target"]["base_sha"],
         "main moved since frozen scope")
    same(target["head_ref"], s["new_head_ref"], "candidate head ref differs")
    rows = []
    previous = None
    for n in s["stack_prs"]:
        item = index[n]
        rows.append({"pr_number": n, "base_pr_number": previous,
                     "base_ref": item["base_ref"], "head_ref": item["head_ref"],
                     "base_sha": item["base_commit"], "head_sha": item["head_commit"]})
        previous = n
    new_roster = {
        "schema": audit.ROSTER, "repository": s["repository"], "issue": 160,
        "candidate_pr": target["pr_number"], "object_format": "sha1",
        "main_commit": target["base_sha"], "candidate_commit": target["checkout_sha"],
        "scope_note": "Frozen observed open PR boundaries before main-target consolidation; no independent approval inferred.",
        "branches": [_dependency(row) for row in s["observed_open_prs"]],
    }
    return campaign.normalize({
        "schema": campaign.SPEC, "repository": s["repository"], "issue": 160,
        "candidates": [s["prior_candidate"], {"target": target, "roster": new_roster}],
        "stack": {"schema": stack.SPEC, "repository": s["repository"], "issue": 160,
                  "stack": rows, "target": target},
    })


def freeze(scope, scope_pin, target, *, authorized=False):
    gate.require(authorized is True, "explicit private consolidation authorization required")
    s = normalize_scope(scope)
    same(gate.digest(s), gate._digest(scope_pin), "frozen consolidation scope pin differs")
    t = campaign._target(target)
    spec = _campaign_spec(s, t)
    campaign_plan = campaign.freeze(spec, gate.digest(spec))
    return gate.seal(PLAN, {
        "scope": s, "scope_sha256": scope_pin, "target": t,
        "source_campaign_plan_sha256": campaign_plan["sha256"],
        "prior_audit_sha256": s["prior_audit_sha256"],
        "private_custody_required": True, "independent_review_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })


def _plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    same(value, freeze(p["scope"], p["scope_sha256"], p["target"], authorized=True),
         "consolidation plan does not reproduce")
    return p


def _provider_snapshot(snapshot, expected):
    return provider._snapshot(snapshot, expected)


def provider_observation(s, target, before, after):
    """Observe listing consistency independently of source and CI.

    Reuse the canonical provider page and repository validators. Listing
    evidence is deliberately distinct from a full exact-attempt CI export
    or independent provider approval.
    """
    repo = {"id": s["repository_id"], "full_name": s["repository"]}
    a, b = (_provider_snapshot(x, repo) for x in (before, after))
    provider._consistent_ids(a["rows"], b["rows"])
    wanted = {row["number"]: row for row in s["observed_open_prs"]}
    expected_numbers = set(wanted) | {target["pr_number"]}
    snapshots = []
    for obs in (a, b):
        rows = obs["rows"]
        changed = []
        for n in sorted(set(wanted) & set(rows)):
            r = rows[n]
            current = {**provider._frozen_row(r), "head_ref": r["head"]["ref"]}
            fields = sorted(key for key in wanted[n] if wanted[n][key] != current[key])
            if r["head"]["repository"] != repo:
                fields.append("head_repository")
            if fields:
                changed.append({"pr_number": n, "changed_fields": fields})
        candidate = rows.get(target["pr_number"])
        matches = candidate is not None and (
            candidate["base"]["ref"] == target["base_ref"]
            and candidate["head"]["ref"] == target["head_ref"]
            and candidate["base"]["sha"] == target["base_sha"]
            and candidate["head"]["sha"] == target["head_sha"]
            and candidate["head"]["repository"] == repo)
        snapshots.append({
            "main_matches_frozen": obs["main_commit"] == target["base_sha"],
            "open_pr_count": len(rows),
            "missing_expected_prs": sorted(expected_numbers - set(rows)),
            "unclassified_open_prs": sorted(set(rows) - expected_numbers),
            "changed_dependency_metadata": changed,
            "candidate_exact_identity_observed": matches,
        })
    stable = a["main_commit"] == b["main_commit"] and a["rows"] == b["rows"]
    blockers = []
    if not stable:
        blockers.append("provider_listings_differ")
    for name, row in zip(("before", "after"), snapshots):
        if not row["main_matches_frozen"]:
            blockers.append(name + ":main_moved")
        if row["missing_expected_prs"]:
            blockers.append(name + ":expected_pr_missing")
        if row["unclassified_open_prs"]:
            blockers.append(name + ":unclassified_prs")
        if row["changed_dependency_metadata"]:
            blockers.append(name + ":dependency_metadata_changed")
        if not row["candidate_exact_identity_observed"]:
            blockers.append(name + ":candidate_identity_not_observed")
    return {
        "before_snapshot_sha256": gate.digest(before),
        "after_snapshot_sha256": gate.digest(after),
        "before": snapshots[0], "after": snapshots[1],
        "two_projected_listings_match": stable,
        "declared_listing_matches_observations": not blockers,
        "provider_scope_blockers": blockers,
        "listing_atomicity_established": False,
        "listing_completeness_established": False,
        "provider_authenticity_established": False,
    }


def _unresolved(current, prior_tree, prior_numbers):
    """Group exact nonmatching proposal references for actual human review.

    Shared paths remain separate branch references, but a reviewer can
    navigate one path with all relevant immutable proposal identities.
    No historical review transfers to a later object or context.
    """
    result = {}
    count = 0
    for branch in current["payload"]["branches"]:
        for row in branch["paths"]:
            if row["candidate_state"] == "matches_proposal":
                continue
            path = row["path"]
            grouped = result.setdefault(path, {
                "path": path, "category": boundary.category(path),
                "prior_candidate_entry": prior_tree.get(path),
                "current_candidate_entry": row["candidate_entry"], "references": [],
            })
            same(grouped["current_candidate_entry"], row["candidate_entry"],
                 "candidate path entry inconsistent across proposals")
            grouped["references"].append({
                "dependency_pr": branch["number"],
                "historical_dependency": branch["number"] in prior_numbers,
                "fork_commit": branch["fork_commit"],
                "head_commit": branch["head_commit"],
                "fork_entry": row["fork_entry"], "proposed_entry": row["proposed_entry"],
                "candidate_state": row["candidate_state"],
                "change_kind": row["change_kind"],
                "independent_review_required": True,
            })
            count += 1
            gate.require(count <= MAX_REVIEW_REFERENCES, "unresolved source review exceeds budget")
    rows = []
    for path in sorted(result):
        row = result[path]
        refs = row["references"]
        rows.append({
            **row, "reference_count": len(refs),
            "historical_reference_count": sum(x["historical_dependency"] for x in refs),
            "later_reference_count": sum(not x["historical_dependency"] for x in refs),
            "candidate_entry_unchanged_from_prior": (
                row["prior_candidate_entry"] == row["current_candidate_entry"]),
            "review_context_id": gate.digest({"current_audit_sha256": current["sha256"], **row}),
            "review_completed": False,
        })
    return rows


def capture(previous_repository, current_repository, plan, plan_pin,
            before, after, *, authorized=False):
    gate.require(authorized is True, "explicit private consolidation replay required")
    p = _plan(plan, plan_pin)
    s, t = p["scope"], p["target"]
    spec = _campaign_spec(s, t)
    cp = campaign.freeze(spec, gate.digest(spec))
    same(cp["sha256"], p["source_campaign_plan_sha256"], "source campaign plan differs")
    repos = {str(s["prior_candidate"]["target"]["pr_number"]): previous_repository,
             str(t["pr_number"]): current_repository}
    result = campaign.capture(repos, cp, cp["sha256"], authorized=True)
    observed = result["payload"]
    same(observed["previous"]["native_audit_sha256"], s["prior_audit_sha256"],
         "original independently retained native audit does not reproduce")
    # Canonical audit rows remain private, but the nonmatching path worklist
    # must derive from that exact same report, not a second source engine.
    current_roster = spec["candidates"][1]["roster"]
    current = audit.capture(current_repository, current_roster, audit.pin_roster(current_roster))
    same(current["sha256"], observed["current"]["native_audit_sha256"],
         "current source audit differs from campaign")
    old_tree = gate.Git(previous_repository).tree(s["prior_candidate"]["target"]["checkout_sha"])
    reader = gate.Git(current_repository)
    final = reader.tree(t["checkout_sha"])
    tip = s["observed_open_prs"][-1]
    gate.require(tip["number"] == s["stack_prs"][-1], "stack tip is not final declared PR")
    gate.require(reader.ancestor(tip["head_commit"], t["head_sha"]),
                 "new candidate does not descend from exact frozen stack tip")
    delta = boundary._change_rows(old_tree, final)
    summary = boundary._summarize(old_tree, final, delta)
    original_changes = [row for row in delta if row["path"] in old_tree]
    outside = [row for row in delta if not row["within_additive_declared_scope"]]
    prior_numbers = {row["number"] for row in s["prior_candidate"]["roster"]["branches"]}
    unresolved = _unresolved(current, old_tree, prior_numbers)
    states = observed["current"]["candidate_state_counts"]
    same(sum(row["reference_count"] for row in unresolved),
         states["matches_fork_base"] + states["different_from_both"],
         "unresolved proposal reference denominator differs")
    provider_report = provider_observation(s, t, before, after)
    payload = {
        "plan_sha256": plan_pin,
        "scope_sha256": p["scope_sha256"],
        "target": t,
        "source_campaign_sha256": result["sha256"],
        "native_source_campaign": observed,
        "current_audit_sha256": current["sha256"],
        "source_proposal_count": observed["current"]["proposal_reference_count"],
        "candidate_state_counts": states,
        "original_checkout_to_candidate_delta": summary,
        "original_entry_change_count": len(original_changes),
        "outside_additive_scope_count": len(outside),
        "all_original_checkout_entries_preserved": not original_changes,
        "all_candidate_delta_paths_within_declared_additive_scope": not outside,
        "unresolved_reference_count": sum(row["reference_count"] for row in unresolved),
        "unresolved_path_count": len(unresolved),
        "unresolved_path_roster_sha256": gate.digest(unresolved),
        "unresolved_review_paths": unresolved,
        "provider_listing_observation": provider_report,
        "independent_review_required": True,
        "private_custody_required": True,
        "closed_dependency_count": 0,
        "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    }
    value = gate.seal(REPORT, payload)
    gate.require(len(gate.canonical(value)) <= gate.MAX_DOC_BYTES, "consolidation report exceeds budget")
    return value


def verify(report, pin, *inputs, authorized=False):
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=authorized)
    same(report, result, "main-target consolidation report does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--output", required=True)
    for name in ("scope", "scope-sha256", "target", "plan", "plan-sha256",
                 "previous-repository", "current-repository", "before", "after",
                 "report", "report-sha256"):
        parser.add_argument("--" + name)
    a = parser.parse_args(argv)
    try:
        gate.require(a.confirm_private_custody, "explicit private consolidation required")
        out = private._target(a.output, *[x for x in (
            a.scope, a.target, a.plan, a.previous_repository, a.current_repository,
            a.before, a.after, a.report) if x is not None])
        native = (a.plan, a.plan_sha256, a.previous_repository, a.current_repository, a.before, a.after)
        if a.action == "freeze":
            gate.require(a.scope and a.scope_sha256 and a.target and all(x is None for x in
                         (*native, a.report, a.report_sha256)), "freeze requires only pinned scope and target")
            result = freeze(gate.read_json(a.scope), a.scope_sha256, gate.read_json(a.target),
                            authorized=True)
        else:
            gate.require(all(native) and a.scope is None and a.scope_sha256 is None and a.target is None,
                         "exact frozen plan and native inputs required")
            inputs = (a.previous_repository, a.current_repository, gate.read_json(a.plan),
                      a.plan_sha256, gate.read_json(a.before), gate.read_json(a.after))
            if a.action == "capture":
                gate.require(a.report is None and a.report_sha256 is None,
                             "capture does not accept a report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(a.report and a.report_sha256, "retained report and pin required")
                result = verify(gate.read_json(a.report), a.report_sha256, *inputs, authorized=True)
        gate.write_json(out, result)
        print(result["sha256"])
    except (ValueError, OSError) as exc:
        print("main-target consolidation refused: " + str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
