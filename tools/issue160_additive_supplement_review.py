"""Native additive-only review of supplemental PR source boundaries.

The baseline is an already tested exact merge checkout. A supplemental
head is not the tested checkout and no historical test result is transferred.
The report describes exact Git tree observations and a deliberately narrow
file class; it is not a semantic review or a merge authorization.
"""
from __future__ import annotations

import argparse
from collections import Counter
import re
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_private_combined_replay as private

SPEC = "issue160-additive-supplement-spec/1"
PLAN = "issue160-additive-supplement-plan/1"
REPORT = "issue160-additive-supplement-review/1"
MAX_SUPPLEMENTS = 24
FLAGS = (
    "supplements_independently_approved", "supplement_semantics_verified",
    "original_ci_transferred_to_supplements", "supplement_full_ci_verified",
    "provider_scope_resolution_established", "provider_listing_completeness_established",
    "source_code_execution_independently_verified", "clinical_qualification_established",
    "release_authorized", "merge_authorized", "supersession_authorized", "deployment_authorized",
)
LIMITATIONS = (
    "Exact native Git objects, original merge parents, ordered supplemental ancestry and complete tree deltas are checked.",
    "All existing baseline entries and each intermediate boundary are checked; a reverted intermediate change remains visible.",
    "A revision to an ordinary supplemental file introduced earlier in the stack is distinguished from a change to an original baseline entry.",
    "The named path classes are a narrow developer-declared scope, not semantic safety or file-content approval.",
    "Additive scripts, tests, documentation or workflows can alter behavior when executed and require independent review.",
    "The supplemental heads are not the original CI checkout; original CI evidence is never transferred to them.",
    "The declared PR list is not a provider roster or resolution of its unclassified entries.",
    "No review, release, clinical, deployment, merge or supersession authority is established.",
)
PATTERNS = (
    ("review_workflow", r"\.github/workflows/issue160-[a-z0-9][a-z0-9-]*\.yml"),
    ("review_tool", r"tools/issue160_[a-z0-9][a-z0-9_]*\.py"),
    ("review_test", r"tests_unit/test_issue160_[a-z0-9][a-z0-9_]*\.py"),
    ("operator_documentation", r"docs/ISSUE160_[A-Z0-9_]+\.md"),
    ("retained_specification_or_observation", r"docs/issue160/(?:[a-z0-9][a-z0-9-]*/)*[a-z0-9][a-z0-9-]*\.json"),
)
CATEGORIES = tuple(name for name, _ in PATTERNS) + ("outside_declared_supplement_scope",)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def normalize(spec):
    gate.fields(spec, ("schema", "repository", "issue", "baseline", "supplements"))
    same(spec["schema"], SPEC, "unsupported supplemental scope")
    same(spec["repository"], audit.REPOSITORY, "wrong supplemental repository")
    same(spec["issue"], 160, "wrong supplemental issue")
    b = gate.fields(spec["baseline"], ("pr_number", "base_sha", "head_sha", "checkout_sha",
                                     "checkout_tree_sha", "checkout_complete_tree_sha256"))
    baseline = {"pr_number": audit._number(b["pr_number"]), **{
        key: gate._oid(b[key], "sha1") for key in ("base_sha", "head_sha", "checkout_sha", "checkout_tree_sha")},
        "checkout_complete_tree_sha256": gate._digest(b["checkout_complete_tree_sha256"])}
    seen = {baseline["base_sha"], baseline["head_sha"], baseline["checkout_sha"]}
    gate.require(len(seen) == 3, "distinct original merge parents and checkout required")
    rows = spec["supplements"]
    gate.require(isinstance(rows, list) and 1 <= len(rows) <= MAX_SUPPLEMENTS,
                 "bounded ordered supplemental roster required")
    result, previous, previous_number = [], baseline["head_sha"], baseline["pr_number"]
    for row in rows:
        gate.fields(row, ("pr_number", "base_sha", "head_sha"))
        number = audit._number(row["pr_number"])
        base, head = (gate._oid(row[key], "sha1") for key in ("base_sha", "head_sha"))
        gate.require(number > previous_number and base == previous and head not in seen,
                     "exact forward supplemental boundary required")
        seen.add(head)
        result.append({"pr_number": number, "base_sha": base, "head_sha": head})
        previous, previous_number = head, number
    return {"schema": SPEC, "repository": audit.REPOSITORY, "issue": 160,
            "baseline": baseline, "supplements": result}


def freeze(spec, spec_pin):
    s = normalize(spec)
    same(gate.digest(s), gate._digest(spec_pin), "supplemental specification pin differs")
    return gate.seal(PLAN, {"spec": s, "spec_sha256": spec_pin,
        "declared_path_categories": list(CATEGORIES), "private_custody_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})


def check_plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    same(value, freeze(p["spec"], p["spec_sha256"]), "supplemental scope plan differs")
    return p


def category(path):
    path = gate._path(path)
    for name, pattern in PATTERNS:
        if re.fullmatch(pattern, path, flags=re.ASCII):
            return name
    return CATEGORIES[-1]


def _change_rows(old, new):
    rows = []
    for path in sorted(set(old) | set(new)):
        a, b = old.get(path), new.get(path)
        if a == b:
            continue
        change = "added" if a is None else "removed" if b is None else "modified"
        kind = category(path)
        ordinary = b is not None and b["type"] == "blob" and b["mode"] == "100644"
        rows.append({"path": path, "before_entry": a, "after_entry": b, "change": change,
                     "category": kind, "ordinary_nonexecutable_blob": ordinary,
                     "within_additive_declared_scope": change == "added" and ordinary and kind != CATEGORIES[-1]})
        gate.require(len(rows) <= gate.MAX_PATHS, "supplemental change budget exceeded")
    return rows


def _summarize(old, new, rows):
    states = Counter(row["change"] for row in rows)
    kinds = Counter(row["category"] for row in rows)
    return {"before_tree_sha256": gate._tree_digest(old), "after_tree_sha256": gate._tree_digest(new),
            "before_leaf_count": len(old), "after_leaf_count": len(new),
            "unchanged_existing_entry_count": len(old) - states["removed"] - states["modified"],
            "change_counts": {key: states[key] for key in ("added", "removed", "modified")},
            "change_category_counts": {name: kinds[name] for name in CATEGORIES},
            "change_roster_sha256": gate.digest(rows), "changed_path_count": len(rows),
            "outside_additive_scope_count": sum(not row["within_additive_declared_scope"] for row in rows),
            "existing_entries_preserved": not states["modified"] and not states["removed"],
            "all_changes_within_declared_additive_scope": bool(rows) and all(
                row["within_additive_declared_scope"] for row in rows)}


def capture(baseline_repository, supplement_repository, plan, plan_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private native supplemental source review required")
    p = check_plan(plan, plan_pin)
    s = p["spec"]
    target = s["baseline"]
    before_reader, current_reader = gate.Git(baseline_repository), gate.Git(supplement_repository)
    for reader in (before_reader, current_reader):
        gate.require(reader.object_format == "sha1"
                     and reader._run("rev-parse", "--is-shallow-repository") == b"false\n",
                     "complete native SHA-1 history required")
    merge = independent.local_merge_identity(baseline_repository, target)
    before = before_reader.tree(merge["commit"])
    same(gate._tree_digest(before), target["checkout_complete_tree_sha256"], "baseline complete tree differs")
    original_head = before_reader.tree(target["head_sha"])
    same(current_reader.tree(target["head_sha"]), original_head, "baseline head trees differ between repositories")
    rows = []
    original_delta = _change_rows(before, original_head)
    baseline_head_matches_checkout = not original_delta
    previous = original_head
    changed_paths = set()
    introduced = set()
    for supplement in s["supplements"]:
        base, head = supplement["base_sha"], supplement["head_sha"]
        gate.require(current_reader.ancestor(base, head), "supplemental head must descend from exact base")
        current = current_reader.tree(head)
        changes = _change_rows(previous, current)
        scoped_revisions = [row for row in changes if row["change"] == "modified"
            and row["path"] in introduced and row["path"] not in before
            and row["ordinary_nonexecutable_blob"] and row["before_entry"]["type"] == "blob"
            and row["before_entry"]["mode"] == "100644" and row["category"] != CATEGORIES[-1]]
        scope_revision_paths = {row["path"] for row in scoped_revisions}
        strict_blockers = [row for row in changes if not row["within_additive_declared_scope"]]
        baseline_touches = [row for row in changes if row["path"] in before]
        introduced.update(row["path"] for row in changes if row["within_additive_declared_scope"])
        changed_paths.update(row["path"] for row in changes)
        gate.require(len(changed_paths) <= gate.MAX_PATHS, "aggregate supplemental path budget exceeded")
        rows.append({**supplement, "base_is_ancestor_of_head": True,
                     "source_observation": _summarize(previous, current, changes),
                     "original_baseline_entries_touched": len(baseline_touches),
                     "earlier_supplement_file_revision_count": len(scoped_revisions),
                     "earlier_supplement_file_revision_sha256": gate.digest(scoped_revisions),
                     "nonadditive_change_outside_earlier_supplement_count": sum(
                         row["path"] not in scope_revision_paths for row in strict_blockers)})
        previous = current
    net = _change_rows(before, previous)
    cumulative = _summarize(before, previous, net)
    changed_back = changed_paths - {row["path"] for row in net}
    blockers = []
    if not baseline_head_matches_checkout:
        blockers.append("original_head_tree_differs_from_tested_checkout")
    for row in rows:
        if not row["source_observation"]["all_changes_within_declared_additive_scope"]:
            blockers.append("supplement_outside_declared_additive_scope:" + str(row["pr_number"]))
    if not cumulative["all_changes_within_declared_additive_scope"]:
        blockers.append("cumulative_scope_not_additive")
    if changed_back:
        blockers.append("intermediate_changes_not_visible_in_final_delta")
    preservation_blockers = []
    if not baseline_head_matches_checkout:
        preservation_blockers.append("original_head_tree_differs_from_tested_checkout")
    if not cumulative["all_changes_within_declared_additive_scope"]:
        preservation_blockers.append("cumulative_scope_not_additive")
    if changed_back:
        preservation_blockers.append("intermediate_changes_not_visible_in_final_delta")
    for row in rows:
        if row["original_baseline_entries_touched"] or row["nonadditive_change_outside_earlier_supplement_count"]:
            preservation_blockers.append("original_or_outside_scope_change:" + str(row["pr_number"]))
    result = gate.seal(REPORT, {"plan_sha256": plan_pin, "spec_sha256": p["spec_sha256"],
        "baseline_pr_number": target["pr_number"], "baseline_merge_identity": merge,
        "baseline_head_tree_matches_tested_checkout": baseline_head_matches_checkout,
        "baseline_head_checkout_delta": _summarize(before, original_head, original_delta),
        "supplement_count": len(rows), "supplement_observations": rows, "cumulative_observation": cumulative,
        "intermediate_changed_path_count": len(changed_paths),
        "intermediate_changed_path_not_in_final_delta_count": len(changed_back),
        "intermediate_changed_path_not_in_final_delta_sha256": gate.digest(sorted(changed_back)),
        "all_declared_supplements_observed_additive_only": not blockers,
        "scope_blockers": blockers,
        "original_baseline_preserved_with_only_declared_supplement_additions_or_revisions": not preservation_blockers,
        "baseline_preservation_blockers": preservation_blockers,
        "private_custody_required": True, "independent_review_required": True, "closed_requirement_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS)})
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "supplemental report exceeds budget")
    return result


def verify(report, pin, *inputs, authorized=False):
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=authorized)
    same(result, report, "native supplemental scope report does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--output", required=True)
    for name in ("spec", "spec-sha256", "plan", "plan-sha256", "baseline-repository",
                 "supplement-repository", "report", "report-sha256"):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        gate.require(args.confirm_private_custody, "explicit private source review required")
        locations = (args.spec, args.plan, args.baseline_repository, args.supplement_repository, args.report)
        out = private._target(args.output, *[x for x in locations if x is not None])
        if args.action == "freeze":
            gate.require(args.spec and args.spec_sha256 and all(x is None for x in
                         (*locations[1:], args.plan_sha256, args.report_sha256)), "freeze requires only pinned spec")
            result = freeze(gate.read_json(args.spec), args.spec_sha256)
        else:
            gate.require(all(locations[1:4]) and args.plan_sha256 and args.spec is None and args.spec_sha256 is None,
                         "exact native repositories and frozen plan required")
            inputs = (args.baseline_repository, args.supplement_repository, gate.read_json(args.plan), args.plan_sha256)
            if args.action == "capture":
                gate.require(args.report is None and args.report_sha256 is None, "capture does not accept a report")
                result = capture(*inputs, authorized=True)
            else:
                gate.require(args.report and args.report_sha256, "retained scope report and pin required")
                result = verify(gate.read_json(args.report), args.report_sha256, *inputs, authorized=True)
        gate.write_json(out, result)
        print(result["sha256"])
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("private native additive supplement review refused", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
