"""Join exact source-preservation and CI evidence for one combined candidate.

The existing canonical source and CI engines remain authoritative. This
adapter verifies their associations against local immutable Git objects
and independently retained input pins. It does not execute candidate
code, access GitHub, authenticate a provider export or authorize a merge.

A PR head and the synthetic merge commit are different objects. A
source observation of the head may only be reused if the complete
head and checkout trees are identical. Otherwise the source roster
must explicitly name the checkout. Never compare a green run against
an unrelated, stale or merely similarly named source candidate.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_ci_evidence as ci
from . import issue160_citation_ci_evidence as citation
from . import issue160_citation_traceability as source
from . import issue160_dependency_branch_audit as audit
from . import issue160_integration_gate as gate
from . import issue160_independent_replay as independent
from . import issue160_release_evidence as release
from . import issue160_payload_receipts as payload
from . import issue160_release_payload as app

PLAN = "issue160-combined-candidate-evidence-plan/1"
REPORT = "issue160-combined-candidate-evidence/1"
PIN_FIELDS = ("checklist_sha256", "mapping_sha256", "capability_spec_sha256",
              "extension_sha256", "dependency_roster_sha256", "citation_ci_plan_sha256")
FLAGS = tuple(sorted(set(source.FLAGS) | set(citation.AUTHORITY) | set(release.FLAGS) | {
    "live_pr_roster_verified", "clinical_qualification_established",
    "full_repository_ci_independently_reproduced", "actual_hospital_acceptance",
}))
LIMITATIONS = (
    "Source observations and exported CI metadata refer to the same exact Git checkout tree.",
    "A source-head observation is accepted only if its complete tree equals the tested checkout tree.",
    "Both canonical acceptance archives and the payload comparison archive are required and bound to the separate approved core and signing releases.",
    "Declared application source paths and blob commitments are compared to local Git objects; installed bytes are not independently replayed.",
    "Exact source equality and successful exported CI are software observations, not independent review.",
    "Every clinical and external governance gate remains open; no PR closure or deployment is authorized.",
    "Repository objects and provider exports are operator supplied; authenticity and completeness are not independently established.",
)


def _same(actual, expected, message):
    gate.require(gate.canonical(actual) == gate.canonical(expected), message)


def _identity(roster, ci_plan):
    ident = citation._pinned(ci_plan, citation.pin_plan(ci_plan))
    _same(roster["repository"].casefold(), ident["repository"].casefold(),
          "source roster and CI repository differ")
    _same(roster["candidate_pr"], ident["pr_number"], "source roster and CI PR differ")
    _same(roster["main_commit"], ident["base_sha"], "source roster and CI base differ")
    _same(roster["object_format"], "sha1", "GitHub checkout requires SHA-1")
    gate.require(roster["candidate_commit"] in (ident["head_sha"], ident["checkout_sha"]),
                 "source candidate is neither exact PR head nor tested checkout")
    return ident


def freeze(roster, roster_pin, extension, extension_pin, ci_plan, ci_pin, *baseline):
    """Bind all pre-existing independently retained plans without reading Git."""
    gate.require(len(baseline) == 6, "exact baseline document and pin roster required")
    frozen = source._roster(roster, roster_pin)
    citation._pinned(ci_plan, ci_pin)
    source.verify_extension(extension, extension_pin, *baseline)
    ident = _identity(frozen, ci_plan)
    return gate.seal(PLAN, {
        "checklist_sha256": gate._digest(baseline[1]),
        "mapping_sha256": gate._digest(baseline[3]),
        "capability_spec_sha256": gate._digest(baseline[5]),
        "extension_sha256": gate._digest(extension_pin),
        "dependency_roster_sha256": gate._digest(roster_pin),
        "citation_ci_plan_sha256": gate._digest(ci_pin),
        "identity": ident,
        "core_release_id": ci_plan["core_release_id"],
        "signing_release_id": ci_plan["signing_release_id"],
        "source_candidate_commit": frozen["candidate_commit"],
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })


def _header(plan, pin):
    p = gate.open_envelope(plan, PLAN, pin)
    gate.fields(p, (*PIN_FIELDS, "identity", "core_release_id", "signing_release_id",
                    "source_candidate_commit", *FLAGS, "limitations"))
    for name in (*PIN_FIELDS, "core_release_id", "signing_release_id"):
        gate._digest(p[name])
    gate.require(p["core_release_id"] != p["signing_release_id"], "distinct approved release IDs required")
    ident = ci._identity_fields(p["identity"])
    gate.require(p["source_candidate_commit"] in (ident["head_sha"], ident["checkout_sha"]),
                 "invalid retained source candidate")
    for flag in FLAGS:
        gate.require(p[flag] is False, "combined candidate plan claims unestablished authority")
    _same(p["limitations"], list(LIMITATIONS), "combined candidate plan limitations differ")
    return p


def check_plan(plan, pin, roster, roster_pin, extension, extension_pin, ci_plan, ci_pin, *baseline):
    p = _header(plan, pin)
    for field, value in zip(PIN_FIELDS, (baseline[1], baseline[3], baseline[5],
                                       extension_pin, roster_pin, ci_pin)):
        _same(p[field], gate._digest(value), "combined candidate input commitment differs")
    expected = freeze(roster, roster_pin, extension, extension_pin, ci_plan, ci_pin, *baseline)
    _same(plan, expected, "combined candidate plan does not reproduce")
    return p


def checkout_binding(repository, p):
    """Read pinned objects, independent of the worktree HEAD or branch names."""
    ident = p["identity"]
    git = gate.Git(repository)
    _same(git.object_format, "sha1", "GitHub checkout requires SHA-1")
    for name in ("base_sha", "head_sha", "checkout_sha"):
        git.commit(ident[name])
    checked = independent.local_merge_identity(repository, ident)
    trees, parents = [checked["tree"]], checked["parents"]
    checkout = git.tree(ident["checkout_sha"])
    digest = gate._tree_digest(checkout)
    head = git.tree(ident["head_sha"])
    same_head = head == checkout
    if p["source_candidate_commit"] == ident["head_sha"]:
        gate.require(same_head, "source head tree differs from tested checkout; review checkout instead")
    return {
        "checkout_commit": ident["checkout_sha"],
        "checkout_tree_git_oid": trees[0],
        "checkout_complete_tree_sha256": digest,
        "checkout_path_count": len(checkout),
        "ordered_checkout_parents": parents,
        "head_complete_tree_sha256": gate._tree_digest(head),
        "head_tree_identical_to_checkout": same_head,
        "source_candidate_commit": p["source_candidate_commit"],
        "source_candidate_kind": "pr_head" if p["source_candidate_commit"] == ident["head_sha"] else "pr_checkout",
    }


def _source_summary(value, p, binding):
    result = gate.open_envelope(value, source.REPORT, value["sha256"])
    _same(result["extension_sha256"], p["extension_sha256"], "source extension differs")
    _same(result["dependency_roster_sha256"], p["dependency_roster_sha256"], "source roster differs")
    _same(result["main_commit"], p["identity"]["base_sha"], "source base differs")
    _same(result["candidate_commit"], p["source_candidate_commit"], "source candidate differs")
    _same(result["candidate_tree_sha256"], binding["checkout_complete_tree_sha256"],
          "source observation tree differs from tested checkout")
    gate.require(all(result[k] is False for k in source.FLAGS) and
                 type(result["closed_requirement_count"]) is int and result["closed_requirement_count"] == 0,
                 "source report claims unestablished authority")
    master = result["master_traceability"]["payload"]
    rows = master["requirements"]
    missing = [row["id"] for row in rows if row["source_state"] == "selected_anchors_unavailable"]
    unanchored = [row["id"] for row in rows if row["source_state"] == "no_selected_source_anchors"]
    _same(missing, result["master_requirements_with_unavailable_anchors"], "source missing anchor roster differs")
    branches = result["dependency_branches"]
    different = [row["number"] for row in branches if row["source_review_needed"]]
    _same(different, result["dependency_prs_requiring_source_review"], "source branch difference roster differs")
    return {
        "report_sha256": value["sha256"],
        "master_traceability_sha256": result["master_traceability_sha256"],
        "dependency_report_sha256": result["dependency_report_sha256"],
        "declared_dependency_count": len(branches),
        "dependency_prs_requiring_source_review": different,
        "master_requirement_count": len(rows),
        "master_requirements_with_unavailable_anchors": missing,
        "master_requirements_without_selected_anchors": unanchored,
        "master_mapping_kind_counts": master["mapping_kind_counts"],
        "master_source_state_counts": master["source_state_counts"],
        "closed_requirement_count": 0,
        "all_declared_branch_proposals_match_candidate": not different,
        "all_selected_anchors_present": not missing,
    }


def _ci_summary(value, p):
    result = gate.open_envelope(value, citation.REPORT, value["sha256"])
    _same(result["plan_sha256"], p["citation_ci_plan_sha256"], "CI observation plan differs")
    _same(result["identity"], p["identity"], "CI observation identity differs")
    _same(result["core_release_id"], p["core_release_id"], "CI observation core release differs")
    _same(result["signing_release_id"], p["signing_release_id"], "CI observation signing release differs")
    gate.require(all(result[k] is False for k in citation.AUTHORITY), "CI observation claims unestablished authority")
    original = result["original_ci_evidence"]
    op = original["payload"]
    old = op["installed"]
    new = result["citation_acceptance"]
    gate.require(old is None or old["release_id"] == p["signing_release_id"], "CI signing acceptance release differs")
    gate.require(new is None or new["release_id"] == p["core_release_id"], "CI core acceptance release differs")
    return {
        "report_sha256": value["sha256"],
        "original_ci_evidence_sha256": original["sha256"],
        "workflow": op["workflow"],
        "jobs": op["jobs"],
        "citation_steps": result["citation_steps"],
        "original_installed_report_sha256": None if old is None else old["report_sha256"],
        "original_installed_version": result["original_installed_version"],
        "citation_installed_version": None if new is None else new["version"],
        "citation_installed_report_sha256": None if new is None else new["report_sha256"],
        "citation_interface_inventory_sha256": None if new is None else new["interface_inventory_sha256"],
        "original_installed_archive_supplied": old is not None,
        "citation_installed_archive_supplied": new is not None,
        "required_success_evidence_observed": result["required_success_evidence_observed"],
        "blockers": result["blockers"],
    }


def _source_payload_binding(repository, binding, documents, release_ids):
    """Match every declared application source blob to the exact local tree.

    The native receipt validator checks the archive's internal arithmetic;
    this helper additionally verifies the complete source-side declaration.
    It does not read the original wheel bytes, execute candidate code, or
    inspect installed files. A genuine adverse wheel observation is kept
    adverse; only a contradiction in the claimed source roster is refused.
    """
    if not documents:
        return {profile: None for profile in payload.PROFILES}
    git = gate.Git(repository)
    tree = git.tree(binding["checkout_commit"])
    _same(gate._tree_digest(tree), binding["checkout_complete_tree_sha256"],
          "source payload binding tree changed")
    result = {}
    expected = None
    for profile in payload.PROFILES:
        document = documents.get(profile + "-application.json")
        if document is None:
            result[profile] = None
            continue
        if expected is None:
            expected = app.expected_sources(tree)
        native = payload.validate_application(document, binding["checkout_commit"], release_ids[profile])
        _same(native["source_tree_sha256"], binding["checkout_complete_tree_sha256"],
              "payload source tree differs from tested checkout")
        declared = {row["path"]: row["source"] for row in native["source_rows"] if row["source"] is not None}
        _same(declared, expected, "payload application source roster or blob commitments differ from tested checkout")
        result[profile] = {
            "application_receipt_sha256": document["sha256"],
            "source_path_count": len(expected),
            "source_roster_sha256": gate.digest(expected),
            "all_declared_source_paths_and_blob_ids_match_checkout": True,
            "source_payload_matches": native["source_payload_matches"],
            "original_wheel_bytes_independently_read": False,
        }
    return result


def _step_order(payload_steps, citation_steps):
    """Check the actual combined wheel workflow's cross-lane ordering."""
    left = [r["number"] for r in payload_steps if r["number"] is not None]
    right = [r["number"] for r in citation_steps if r["number"] is not None]
    gate.require(not left or not right or max(left) < min(right),
                 "citation acceptance precedes required payload comparison")


def _payload_summary(value, p, citation_value, binding, repository, raw):
    result = gate.open_envelope(value, release.REPORT, value["sha256"])
    _same(result["identity"], p["identity"], "payload observation identity differs")
    _same(result["release_ids"], {"core": p["core_release_id"], "signing": p["signing_release_id"]},
          "payload observation release IDs differ")
    _same(result["original_ci_report"], citation_value["payload"]["original_ci_evidence"],
          "canonical original CI observations differ")
    gate.require(all(result[k] is False for k in release.FLAGS), "payload observation claims unestablished authority")
    _step_order(result["required_payload_steps"], citation_value["payload"]["citation_steps"])
    retained = result["payload_consistency_report"]
    documents = {} if raw is None else payload.read_archive(raw, result["payload_artifact"]["archive_sha256"])
    source_binding = _source_payload_binding(repository, binding, documents, result["release_ids"])
    if retained is not None:
        checked = gate.open_envelope(retained, payload.SCHEMA, retained["sha256"])
        for profile in payload.PROFILES:
            pair = checked["pairs"][profile]
            if pair is None:
                continue
            _same(pair["source_tree_sha256"], binding["checkout_complete_tree_sha256"],
                  "payload source tree differs from tested checkout")
            selected = [r for r in pair["distributions"] if r["distribution"] == "clinical-ai-eval"]
            gate.require(len(selected) == 1, "payload application distribution roster differs")
            observed = citation_value["payload"]
            versions = (observed["original_installed_version"],
                        None if observed["citation_acceptance"] is None else observed["citation_acceptance"]["version"])
            for version in versions:
                if version is not None:
                    _same(selected[0]["version"], version, "payload and installed acceptance package versions differ")
    return {
        "report_sha256": value["sha256"],
        "payload_consistency_sha256": None if retained is None else retained["sha256"],
        "payload_archive_supplied": retained is not None,
        "application_source_bindings": source_binding,
        "required_payload_steps": result["required_payload_steps"],
        "required_combined_evidence_observed": result["required_combined_evidence_observed"],
        "blockers": result["blockers"],
    }


def assess(repository, plan, plan_pin, roster, roster_pin, extension, extension_pin,
           ci_plan, ci_pin, baseline, run, jobs, artifacts, original_archive=None, citation_archive=None, payload_archive=None):
    """Recompute both existing observations, then associate rather than merge claims."""
    p = check_plan(plan, plan_pin, roster, roster_pin, extension, extension_pin, ci_plan, ci_pin, *baseline)
    binding = checkout_binding(repository, p)
    # Validate attempt association first, before lengthy source capture.
    ci._check_run(run, p["identity"], ci_plan["ci_plan"]["workflow_id"])
    ci_value = citation.assess(ci_plan, ci_pin, run, jobs, artifacts, original_archive, citation_archive)
    release_plan = release.freeze(ci_plan["ci_plan"], ci.pin_plan(ci_plan["ci_plan"]),
                                  {"core": p["core_release_id"], "signing": p["signing_release_id"]})
    payload_value = release.assess(release_plan, release_plan["sha256"], run, jobs, artifacts,
                                   original_archive, payload_archive)
    observed = source.capture(repository, roster, roster_pin, extension, extension_pin, *baseline)
    ss, cs = _source_summary(observed, p, binding), _ci_summary(ci_value, p)
    ps = _payload_summary(payload_value, p, ci_value, binding, repository, payload_archive)
    blockers = ["source_dependency_review_required:" + str(n) for n in ss["dependency_prs_requiring_source_review"]]
    blockers.extend("source_anchor_unavailable:" + ident for ident in ss["master_requirements_with_unavailable_anchors"])
    blockers.extend("ci:" + value for value in cs["blockers"])
    blockers.extend("release:" + value for value in ps["blockers"] if not value.startswith("original_ci:"))
    result = gate.seal(REPORT, {
        "plan_sha256": plan_pin,
        "identity": p["identity"],
        "core_release_id": p["core_release_id"],
        "signing_release_id": p["signing_release_id"],
        "checkout_binding": binding,
        "source": ss,
        "ci": cs,
        "release_payload": ps,
        "integration_observation_blockers": blockers,
        "declared_source_and_ci_observations_complete": not blockers,
        "master_requirements_without_source_anchors_remain_open": True,
        "independent_review_required": True,
        "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS},
        "limitations": list(LIMITATIONS),
    })
    gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "combined candidate report exceeds limit")
    return result


def verify(report, report_pin, repository, plan, plan_pin, *inputs):
    p = gate.open_envelope(report, REPORT, report_pin)
    _same(p["plan_sha256"], gate._digest(plan_pin), "combined observation belongs to different plan")
    for flag in FLAGS:
        gate.require(p[flag] is False, "combined observation claims unestablished authority")
    result = assess(repository, plan, plan_pin, *inputs)
    _same(result, report, "combined candidate observation does not reproduce")
    return result


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    for action in ("freeze", "assess", "verify"):
        command = commands.add_parser(action)
        for key in ("checklist", "mapping", "spec", "roster", "extension", "ci-plan"):
            command.add_argument("--" + key, required=True)
            command.add_argument("--" + key + "-sha256", required=True)
        command.add_argument("--output", required=True)
        if action != "freeze":
            for key in ("repository", "plan", "plan-sha256", "run", "jobs", "artifacts"):
                command.add_argument("--" + key, required=True)
            command.add_argument("--original-archive")
            command.add_argument("--citation-archive")
            command.add_argument("--payload-archive")
        if action == "verify":
            command.add_argument("--report", required=True)
            command.add_argument("--report-sha256", required=True)
    return p


def _execute(a):
    target = Path(a.output)
    gate.require(not target.exists() and not target.is_symlink() and target.parent.is_dir(),
                 "new combined observation output required")
    for key in ("checklist", "mapping", "spec", "roster", "extension", "ci_plan"):
        gate._digest(getattr(a, key + "_sha256"))
    prior = None
    if a.action != "freeze":
        root = Path(a.repository).resolve(strict=True)
        out = target.resolve()
        gate.require(out != root and root not in out.parents, "write outside reviewed repository")
        gate._digest(a.plan_sha256)
        if a.action == "verify":
            gate._digest(a.report_sha256)
            prior = gate.read_json(a.report)
            prior_payload = gate.open_envelope(prior, REPORT, a.report_sha256)
            _same(prior_payload["plan_sha256"], a.plan_sha256, "combined observation belongs to different plan")
            gate.require(all(prior_payload[k] is False for k in FLAGS), "combined observation claims unestablished authority")
        plan = gate.read_json(a.plan)
        _header(plan, a.plan_sha256)
    baseline = tuple(item for key in ("checklist", "mapping", "spec")
                     for item in (gate.read_json(getattr(a, key)), getattr(a, key + "_sha256")))
    values = tuple(item for key in ("roster", "extension", "ci_plan")
                   for item in (gate.read_json(getattr(a, key)), getattr(a, key + "_sha256")))
    if a.action == "freeze":
        return freeze(*values, *baseline)
    p = check_plan(plan, a.plan_sha256, *values, *baseline)
    checkout_binding(a.repository, p)
    run = gate.read_json(a.run)
    ci._check_run(run, p["identity"], values[4]["ci_plan"]["workflow_id"])
    inputs = (*values, baseline, run, gate.read_json(a.jobs), gate.read_json(a.artifacts),
              ci._archive_bytes(a.original_archive) if a.original_archive else None,
              citation.archive_bytes(a.citation_archive) if a.citation_archive else None,
              payload.archive_bytes(a.payload_archive) if a.payload_archive else None)
    if prior is not None:
        return verify(prior, a.report_sha256, a.repository, plan, a.plan_sha256, *inputs)
    return assess(a.repository, plan, a.plan_sha256, *inputs)


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        result = _execute(a)
        gate.write_json(a.output, result)
        print(result["sha256"])
        if a.action == "freeze":
            return 0
        return 0 if result["payload"]["declared_source_and_ci_observations_complete"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Combined candidate evidence unavailable or inconsistent; no release authorization.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
