"""Exact unresolved proposal review and historical-contract replay for a frozen candidate.

The original native audit and unresolved roster pins are mandatory. Source
differences remain obligations, even if an original regression suite passes.
This tool reads immutable Git blobs, never executes candidate code; execution
is delegated to the separate canonical historical rehearsal.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_dependency_branch_audit as audit
from . import issue160_historical_contract_rehearsal as historical
from . import issue160_independent_replay as independent
from . import issue160_integration_gate as gate
from . import issue160_main_consolidation as consolidation
from . import issue160_private_combined_replay as private
from . import issue160_private_source_preview as preview
from . import issue160_native_source_campaign as campaign

SPEC = "issue160-exact-review-dossier-spec/1"
PLAN = "issue160-exact-review-dossier-plan/1"
REPORT = "issue160-exact-review-dossier/1"
MAX_PATHS = 256
MAX_REFERENCES = 512
MAX_REPORT_BYTES = 16 * 1024 * 1024
FLAGS = tuple(sorted(set(consolidation.FLAGS) | set(historical.FLAGS) | {
    "source_text_reviewed_by_human", "semantic_preservation_verified",
    "all_nonmatching_references_resolved", "regression_coverage_established",
    "historical_contract_results_transferred", "private_dossier_safe_to_publish",
}))
LIMITATIONS = (
    "The exact candidate and historical original audit reproduce on native Git objects.",
    "All nonmatching proposal references remain in their exact historical fork and head contexts.",
    "Bounded source previews and diffs are private review aids, not patches or semantic decisions.",
    "A historical case is linked by declared dependency PR, not inferred test coverage.",
    "The historical test campaign changes only the candidate identity, not original selected contracts.",
    "Execution results are not contained in this source-only dossier.",
    "No review, supersession, merge, requirement closure or clinical qualification is authorized.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def normalize(spec):
    gate.fields(spec, ("schema", "scope", "target", "current_audit_sha256",
                       "unresolved_path_roster_sha256", "historical_spec"))
    same(spec["schema"], SPEC, "unsupported exact review dossier specification")
    scope = consolidation.normalize_scope(spec["scope"])
    target = campaign._target(spec["target"])
    consolidation._campaign_spec(scope, target)
    h = historical.normalize(spec["historical_spec"])
    old = scope["prior_candidate"]["target"]
    for k in ("pr_number", "base_sha", "head_sha", "checkout_sha", "checkout_tree_sha"):
        same(h["candidate"][k], old[k], "original historical rehearsal identity differs")
    rows = {r["number"]: r for r in scope["observed_open_prs"]}
    for case in h["cases"]:
        n = case["dependency_pr"]
        gate.require(n in rows, "historical case is not in frozen dependency roster")
        same(case["original_head"], rows[n]["head_commit"], "historical test proposal head differs")
    return {
        "schema": SPEC, "scope": scope, "target": target,
        "current_audit_sha256": gate._digest(spec["current_audit_sha256"]),
        "unresolved_path_roster_sha256": gate._digest(spec["unresolved_path_roster_sha256"]),
        "historical_spec": h,
    }


def freeze(spec, spec_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private dossier authorization required")
    s = normalize(spec)
    same(gate.digest(s), gate._digest(spec_pin), "independent dossier specification pin differs")
    return gate.seal(PLAN, {
        "spec": s, "spec_sha256": spec_pin,
        "private_custody_required": True, "independent_review_required": True,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    })


def _plan(value, pin):
    p = gate.open_envelope(value, PLAN, pin)
    same(value, freeze(p["spec"], p["spec_sha256"], authorized=True),
         "exact review dossier plan differs")
    return p["spec"]


def _native(previous_repository, current_repository, s):
    spec = consolidation._campaign_spec(s["scope"], s["target"])
    previous, current = spec["candidates"]
    old_git, git = gate.Git(previous_repository), gate.Git(current_repository)
    for reader in (old_git, git):
        gate.require(reader.object_format == "sha1" and
                     reader._run("rev-parse", "--is-shallow-repository") == b"false\n",
                     "complete native SHA-1 history required")
    independent.local_merge_identity(previous_repository, previous["target"])
    merge = independent.local_merge_identity(current_repository, current["target"])
    old = audit.capture(previous_repository, previous["roster"],
                        audit.pin_roster(previous["roster"]))
    same(old["sha256"], s["scope"]["prior_audit_sha256"],
         "original independently retained audit differs")
    new = audit.capture(current_repository, current["roster"],
                        audit.pin_roster(current["roster"]))
    same(new["sha256"], s["current_audit_sha256"], "current independently retained audit differs")
    old_tree = old_git.tree(previous["target"]["checkout_sha"])
    current_tree = git.tree(current["target"]["checkout_sha"])
    same(gate._tree_digest(old_tree), s["historical_spec"]["candidate"]["checkout_complete_tree_sha256"],
         "original historical complete tree differs")
    prior_numbers = {r["number"] for r in previous["roster"]["branches"]}
    rows = consolidation._unresolved(new, old_tree, prior_numbers)
    same(gate.digest(rows), s["unresolved_path_roster_sha256"],
         "independently retained unresolved roster differs")
    gate.require(len(rows) <= MAX_PATHS and sum(r["reference_count"] for r in rows) <= MAX_REFERENCES,
                 "unresolved source context budget exceeded")
    # Bind every declared historical contract to the native original
    # test blob, even before any regression subprocess is scheduled.
    for case in s["historical_spec"]["cases"]:
        original = git.tree(case["original_head"])
        for test in case["selected_tests"]:
            entry = original.get(test["path"])
            gate.require(entry is not None and entry["type"] == "blob"
                         and entry["mode"] in ("100644", "100755"),
                         "declared original contract path not a regular Git blob")
            same(entry["oid"], test["blob_oid"], "declared original test blob differs")
    shared = campaign._shared(old, new)
    return git, merge, current_tree, rows, shared


def _contract_spec(s, tree):
    t = s["target"]
    return historical.normalize({
        **s["historical_spec"],
        "candidate": {**{k: t[k] for k in
            ("pr_number", "base_sha", "head_sha", "checkout_sha", "checkout_tree_sha")},
            "checkout_complete_tree_sha256": gate._tree_digest(tree)},
    })


def _compare(reader, left, right, names):
    a, x = reader.side(left)
    b, y = reader.side(right)
    diff = preview._diff(a, b, x, y, names)
    # The source-free dossier commits the complete bounded difference
    # without publishing source text. Explicit availability is preserved.
    lines = diff["diff_lines"]
    return {
        "left": a, "right": b, "state": diff["state"],
        "diff_line_count": None if lines is None else len(lines),
        "diff_sha256": None if lines is None else gate.digest(lines),
    }


def _rows(git, rows, cases):
    reader = preview.BlobReader(git)
    by_pr = {r["dependency_pr"]: r for r in cases}
    result = []
    for row in rows:
        path = row["path"]
        refs = []
        for ref in row["references"]:
            proposal = ref["proposed_entry"]
            observed = row["current_candidate_entry"]
            # The native audit has already bound each fork and proposal to
            # its exact commit tree. Read actual immutable object bytes.
            comparisons = {
                "fork_to_proposal": _compare(reader, ref["fork_entry"], proposal,
                                             ("fork", "proposal")),
                "proposal_to_candidate": _compare(reader, proposal, observed,
                                                  ("proposal", "candidate")),
            }
            case = by_pr.get(ref["dependency_pr"])
            refs.append({
                **ref, "comparisons": comparisons,
                "linked_original_contract_case": case,
                "contract_case_link_is_coverage": False,
                "reference_review_completed": False,
            })
        result.append({
            **row, "references": refs,
            "prior_to_current": _compare(reader, row["prior_candidate_entry"],
                                          row["current_candidate_entry"], ("prior", "current")),
            "unlinked_contract_reference_count": sum(r["linked_original_contract_case"] is None for r in refs),
        })
    return result, reader.read_bytes


def capture(previous_repository, current_repository, plan, plan_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private dossier replay required")
    s = _plan(plan, plan_pin)
    git, merge, tree, unresolved, shared = _native(previous_repository, current_repository, s)
    contracts = _contract_spec(s, tree)
    rows, read_bytes = _rows(git, unresolved, contracts["cases"])
    refs = [r for row in rows for r in row["references"]]
    state_counts = Counter(r["comparisons"]["proposal_to_candidate"]["state"] for r in refs)
    link_counts = Counter(str(r["dependency_pr"]) for r in refs if r["linked_original_contract_case"])
    contract_plan = historical.freeze(contracts, gate.digest(contracts))
    payload = {
        "plan_sha256": plan_pin, "current_audit_sha256": s["current_audit_sha256"],
        "unresolved_path_roster_sha256": s["unresolved_path_roster_sha256"],
        "candidate_merge_identity": merge,
        "candidate_complete_tree_sha256": gate._tree_digest(tree),
        "shared_prior_proposals": shared,
        "unresolved_path_count": len(rows),
        "unresolved_reference_count": len(refs),
        "proposal_to_candidate_diff_state_counts": dict(sorted(state_counts.items())),
        "linked_contract_reference_counts": dict(sorted(link_counts.items())),
        "unlinked_contract_reference_count": sum(r["linked_original_contract_case"] is None for r in refs),
        "unique_blob_bytes_read": read_bytes,
        "review_rows_sha256": gate.digest(rows), "review_rows": rows,
        "candidate_historical_contract_spec": contracts,
        "candidate_historical_contract_spec_sha256": gate.digest(contracts),
        "candidate_historical_contract_plan_sha256": contract_plan["sha256"],
        "historical_case_count": len(contracts["cases"]),
        "historical_test_path_reference_count": sum(len(r["selected_tests"]) for r in contracts["cases"]),
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, "closed_dependency_count": 0,
        **dict.fromkeys(FLAGS, False), "limitations": list(LIMITATIONS),
    }
    value = gate.seal(REPORT, payload)
    gate.require(len(gate.canonical(value)) <= MAX_REPORT_BYTES, "exact dossier exceeds budget")
    return value


def verify(report, pin, *inputs, authorized=False):
    gate.open_envelope(report, REPORT, pin)
    result = capture(*inputs, authorized=authorized)
    same(report, result, "native exact dossier does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "capture", "verify"))
    parser.add_argument("--confirm-private-custody", action="store_true")
    parser.add_argument("--output", required=True)
    for name in ("spec", "spec-sha256", "plan", "plan-sha256", "previous-repository",
                 "current-repository", "report", "report-sha256"):
        parser.add_argument("--" + name)
    a = parser.parse_args(argv)
    try:
        gate.require(a.confirm_private_custody, "explicit private dossier authorization required")
        out = private._target(a.output, *[x for x in (
            a.spec, a.plan, a.previous_repository, a.current_repository, a.report) if x is not None])
        native = (a.plan, a.plan_sha256, a.previous_repository, a.current_repository)
        if a.action == "freeze":
            gate.require(a.spec and a.spec_sha256 and all(x is None for x in
                         (*native, a.report, a.report_sha256)), "freeze requires only pinned spec")
            value = freeze(gate.read_json(a.spec), a.spec_sha256, authorized=True)
        else:
            gate.require(all(native) and a.spec is None and a.spec_sha256 is None,
                         "exact frozen plan and repositories required")
            inputs = (a.previous_repository, a.current_repository,
                      gate.read_json(a.plan), a.plan_sha256)
            if a.action == "capture":
                gate.require(a.report is None and a.report_sha256 is None, "capture does not accept report")
                value = capture(*inputs, authorized=True)
            else:
                gate.require(a.report and a.report_sha256, "retained dossier and pin required")
                value = verify(gate.read_json(a.report), a.report_sha256, *inputs, authorized=True)
        gate.write_json(out, value)
        print(value["sha256"])
    except (ValueError, OSError) as exc:
        print("exact proposal dossier refused: " + str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
