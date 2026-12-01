"""Read-only comparison of independently pinned combined candidate observations.

An observation is a historical receipt, not a release decision. This tool
checks both local Git checkout identities and compares the *reported*
observations. It does not replay the native assessments or authenticate
the provider exports. No prior success is carried into a new candidate.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from . import issue160_ci_evidence as ci
from . import issue160_citation_ci_evidence as citation
from . import issue160_combined_candidate_evidence as combined
from . import issue160_integration_gate as gate
from . import issue160_release_evidence as release

SCHEMA = "issue160-combined-candidate-continuity/1"
FLAGS = tuple(sorted(set(combined.FLAGS) | {
    "previous_assessment_independently_replayed",
    "current_assessment_independently_replayed",
    "historical_success_carried_forward",
    "review_completed",
    "requirements_closed",
}))
LIMITATIONS = (
    "Only exact independently retained observation pins and local Git objects are checked.",
    "Underlying source captures, CI exports, native archives and clinical studies are not replayed.",
    "A disappearance of an observed blocker is not independent resolution or approval.",
    "Every current observation and all external governance gates require independent review.",
)
MAX_ITEMS = 10000
MAX_TEXT = 1000


def _same(actual, expected, message):
    gate.require(gate.canonical(actual) == gate.canonical(expected), message)


def _text(value):
    gate.require(isinstance(value, str) and 0 < len(value) <= MAX_TEXT
                 and all(c.isprintable() for c in value), "invalid observation label")
    return value


def _labels(value):
    gate.require(isinstance(value, list) and len(value) <= MAX_ITEMS,
                 "bounded observation labels required")
    result = [_text(x) for x in value]
    gate.require(len(set(result)) == len(result), "duplicate observation label")
    return result


def _numbers(value):
    gate.require(isinstance(value, list) and len(value) <= MAX_ITEMS,
                 "bounded dependency roster required")
    result = [ci._id(x) for x in value]
    gate.require(len(set(result)) == len(result), "duplicate dependency number")
    return result


def _bool(value):
    gate.require(type(value) is bool, "boolean observation required")
    return value


def _count(value):
    gate.require(type(value) is int and 0 <= value <= MAX_ITEMS, "bounded count required")
    return value


def _optional_pin(value):
    return None if value is None else gate._digest(value)


def _records(rows, names, name_key, expected_keys):
    gate.require(isinstance(rows, list) and len(rows) == len(names), "fixed observation roster required")
    result = {}
    for row in rows:
        gate.require(isinstance(row, dict) and all(k in row for k in expected_keys),
                     "incomplete observation row")
        name = _text(row[name_key])
        gate.require(name in names and name not in result, "unexpected or duplicate observation row")
        result[name] = row
    gate.require(set(result) == set(names), "incomplete fixed observation roster")
    return result


def _execution(row):
    state = row["status"]
    if state == "not_observed":
        gate.require(row["conclusion"] is None, "unobserved execution has a conclusion")
        return {"status": state, "conclusion": None}
    state, conclusion = ci._status(row)
    return {"status": state, "conclusion": conclusion}


def _steps(rows, names):
    index = _records(rows, names, "name", ("name", "number", "status", "conclusion"))
    values = {}
    observed = []
    for name in names:
        row = index[name]
        execution = _execution(row)
        number = row["number"]
        if execution["status"] == "not_observed":
            gate.require(number is None, "unobserved step has a number")
        else:
            observed.append(ci._id(number))
        values[name] = dict(execution, number=number)
    gate.require(observed == sorted(set(observed)), "step order differs")
    return values


def _jobs(rows):
    index = _records(rows, ci.REQUIRED_STEPS, "name",
                     ("name", "status", "conclusion", "required_success_observed", "required_steps"))
    return {name: {
        **_execution(index[name]),
        "required_success_observed": _bool(index[name]["required_success_observed"]),
        "required_steps": _steps(index[name]["required_steps"], ci.REQUIRED_STEPS[name]),
    } for name in ci.REQUIRED_STEPS}


def _snapshot(repository, report, pin):
    p = gate.open_envelope(report, combined.REPORT, pin)
    gate.fields(p, ("plan_sha256", "identity", "core_release_id", "signing_release_id",
                    "checkout_binding", "source", "ci", "release_payload",
                    "integration_observation_blockers", "declared_source_and_ci_observations_complete",
                    "master_requirements_without_source_anchors_remain_open",
                    "independent_review_required", "closed_requirement_count",
                    *combined.FLAGS, "limitations"))
    gate._digest(p["plan_sha256"])
    ident = ci._identity_fields(p["identity"])
    core = gate._digest(p["core_release_id"])
    signing = gate._digest(p["signing_release_id"])
    gate.require(core != signing, "distinct approved release IDs required")
    gate.require(all(p[k] is False for k in combined.FLAGS), "unestablished observation authority")
    _same(p["limitations"], list(combined.LIMITATIONS), "observation limitations differ")
    gate.require(p["independent_review_required"] is True
                 and p["master_requirements_without_source_anchors_remain_open"] is True
                 and _count(p["closed_requirement_count"]) == 0,
                 "observation cannot close master requirements")
    gate.require(p["checkout_binding"]["source_candidate_commit"] in (ident["head_sha"], ident["checkout_sha"]),
                 "invalid retained source candidate")
    binding = combined.checkout_binding(repository, {
        "identity": ident, "source_candidate_commit": p["checkout_binding"]["source_candidate_commit"]})
    _same(binding, p["checkout_binding"], "retained checkout binding differs from local Git")
    s, c, r = p["source"], p["ci"], p["release_payload"]
    for row in (s, c, r):
        gate._digest(row["report_sha256"])
    for key in ("master_traceability_sha256", "dependency_report_sha256"):
        gate._digest(s[key])
    gate._digest(c["original_ci_evidence_sha256"])
    missing = _labels(s["master_requirements_with_unavailable_anchors"])
    unanchored = _labels(s["master_requirements_without_selected_anchors"])
    branches = _numbers(s["dependency_prs_requiring_source_review"])
    gate.require(not set(missing) & set(unanchored), "inconsistent source anchor rosters")
    gate.require(len(branches) <= _count(s["declared_dependency_count"])
                 and len(missing) + len(unanchored) <= _count(s["master_requirement_count"])
                 and _count(s["closed_requirement_count"]) == 0, "source count inconsistency")
    _same(s["all_declared_branch_proposals_match_candidate"], not branches, "source branch state differs")
    _same(s["all_selected_anchors_present"], not missing, "source anchor state differs")
    ci_blockers = _labels(c["blockers"])
    payload_blockers = _labels(r["blockers"])
    _same(c["required_success_evidence_observed"], not ci_blockers, "CI completeness differs")
    _same(r["required_combined_evidence_observed"], not payload_blockers, "payload completeness differs")
    expected = (["source_dependency_review_required:" + str(n) for n in branches]
                + ["source_anchor_unavailable:" + name for name in missing]
                + ["ci:" + value for value in ci_blockers]
                + ["release:" + value for value in payload_blockers if not value.startswith("original_ci:")])
    blockers = _labels(p["integration_observation_blockers"])
    _same(blockers, expected, "integration blocker roster differs")
    _same(p["declared_source_and_ci_observations_complete"], not blockers,
          "integration completeness differs")
    archives = {
        "signing_acceptance": _optional_pin(c["original_installed_report_sha256"]),
        "citation_acceptance": _optional_pin(c["citation_installed_report_sha256"]),
        "payload_comparison": _optional_pin(r["payload_consistency_sha256"]),
    }
    for key, actual in (("original_installed_archive_supplied", archives["signing_acceptance"]),
                        ("citation_installed_archive_supplied", archives["citation_acceptance"])):
        _same(c[key], actual is not None, "CI archive presence differs")
    _same(r["payload_archive_supplied"], archives["payload_comparison"] is not None,
          "payload archive presence differs")
    inv = _optional_pin(c["citation_interface_inventory_sha256"])
    gate.require((inv is None) == (archives["citation_acceptance"] is None),
                 "citation inventory presence differs")
    return {
        "report_sha256": pin, "plan_sha256": p["plan_sha256"], "identity": ident,
        "checkout_binding": binding, "core_release_id": core, "signing_release_id": signing,
        "source": {"report_sha256": s["report_sha256"], "missing_anchors": missing,
                   "unanchored_requirements": unanchored, "dependencies_requiring_review": branches},
        "workflow": _execution(c["workflow"]), "jobs": _jobs(c["jobs"]),
        "citation_steps": _steps(c["citation_steps"], citation.STEPS),
        "payload_steps": _steps(r["required_payload_steps"], release.STEPS),
        "archive_report_pins": archives, "citation_inventory_sha256": inv,
        "blockers": blockers, "observed_complete": not blockers,
    }


def _delta(old, new):
    before, after = set(old), set(new)
    return {"still_observed": sorted(before & after), "newly_observed": sorted(after - before),
            "no_longer_observed": sorted(before - after)}


def _changes(old, new):
    gate.require(set(old) == set(new), "observation comparison roster differs")
    return [{"name": key, "previous": old[key], "current": new[key],
             "changed": gate.canonical(old[key]) != gate.canonical(new[key])} for key in sorted(old)]


def _relation(git, old, new):
    if old == new:
        return "same"
    if git.ancestor(old, new):
        return "descendant"
    if git.ancestor(new, old):
        return "ancestor"
    return "divergent"


def compare(repository, previous, previous_pin, current, current_pin):
    """Compare two pinned summaries; never infer order from wall-clock times."""
    a = _snapshot(repository, previous, previous_pin)
    b = _snapshot(repository, current, current_pin)
    old, new = a["identity"], b["identity"]
    for key in ("repository_id", "pr_number"):
        _same(old[key], new[key], "observations belong to different PRs")
    _same(old["repository"].casefold(), new["repository"].casefold(),
          "observations belong to different repositories")
    git = gate.Git(repository)
    head = _relation(git, old["head_sha"], new["head_sha"])
    base = _relation(git, old["base_sha"], new["base_sha"])
    same_attempt = (old["run_id"], old["run_attempt"]) == (new["run_id"], new["run_attempt"])
    if old["run_id"] == new["run_id"]:
        for key in ("head_sha", "base_sha", "checkout_sha", "checkout_tree_sha"):
            _same(old[key], new[key], "one workflow run cannot change checkout identity")
        gate.require(new["run_attempt"] >= old["run_attempt"], "attempt sequence is reversed")
    same_tree = old["checkout_tree_sha"] == new["checkout_tree_sha"]
    return gate.seal(SCHEMA, {
        "previous": a, "current": b,
        "head_relation": head, "base_relation": base,
        "same_workflow_attempt": same_attempt,
        "same_checkout_commit": old["checkout_sha"] == new["checkout_sha"],
        "same_checkout_tree": same_tree,
        "same_core_release": a["core_release_id"] == b["core_release_id"],
        "same_signing_release": a["signing_release_id"] == b["signing_release_id"],
        "blocker_delta": _delta(a["blockers"], b["blockers"]),
        "missing_source_anchor_delta": _delta(a["source"]["missing_anchors"], b["source"]["missing_anchors"]),
        "unanchored_requirement_delta": _delta(a["source"]["unanchored_requirements"], b["source"]["unanchored_requirements"]),
        "dependency_review_delta": _delta(a["source"]["dependencies_requiring_review"],
                                          b["source"]["dependencies_requiring_review"]),
        "job_changes": _changes(a["jobs"], b["jobs"]),
        "citation_step_changes": _changes(a["citation_steps"], b["citation_steps"]),
        "payload_step_changes": _changes(a["payload_steps"], b["payload_steps"]),
        "archive_report_changes": _changes(a["archive_report_pins"], b["archive_report_pins"]),
        "current_observation_complete": b["observed_complete"],
        "independent_review_required": True, "closed_requirement_count": 0,
        **{flag: False for flag in FLAGS}, "limitations": list(LIMITATIONS),
    })


def verify(report, pin, *inputs):
    gate.open_envelope(report, SCHEMA, pin)
    result = compare(*inputs)
    _same(report, result, "candidate continuity report does not reproduce")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("compare", "verify"):
        cmd = commands.add_parser(action)
        for key in ("repository", "previous", "previous-sha256", "current", "current-sha256", "output"):
            cmd.add_argument("--" + key, required=True)
        if action == "verify":
            cmd.add_argument("--report", required=True)
            cmd.add_argument("--report-sha256", required=True)
    a = parser.parse_args(argv)
    try:
        root = Path(a.repository).resolve(strict=True)
        out = Path(a.output)
        gate.require(not out.exists() and not out.is_symlink() and out.parent.is_dir(),
                     "new continuity output required")
        resolved = out.resolve()
        gate.require(resolved != root and root not in resolved.parents,
                     "write outside reviewed repository")
        inputs = (a.repository, gate.read_json(a.previous), a.previous_sha256,
                  gate.read_json(a.current), a.current_sha256)
        result = (verify(gate.read_json(a.report), a.report_sha256, *inputs)
                  if a.action == "verify" else compare(*inputs))
        gate.require(len(gate.canonical(result)) <= gate.MAX_DOC_BYTES, "continuity report exceeds limit")
        gate.write_json(out, result)
        print(result["sha256"])
        return 0 if result["payload"]["current_observation_complete"] else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, RecursionError):
        print("Candidate continuity unavailable; no release conclusion.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
