"""Validate retained exact historical contract log summaries, not raw reports.

The source of these observations is a retained provider-log projection.
This tool binds it to a frozen original contract scope, the exact new
candidate and the canonical historical rehearsal plan. It does not
authenticate the provider, recover private identity keys, replay test
execution, or convert an observed successful comparison into approval.
"""
from __future__ import annotations

import argparse
from collections import Counter
import sys

from . import issue160_ci_evidence as ci
from . import issue160_dependency_branch_audit as audit
from . import issue160_historical_contract_rehearsal as historical
from . import issue160_integration_gate as gate
from . import issue160_main_consolidation as consolidation
from . import issue160_native_partial_receipt_review as partial
from . import issue160_native_source_campaign as campaign
from . import issue160_private_combined_replay as private

OBSERVATIONS = "issue160-exact-contract-log-observations/1"
PARTIAL_SCOPE = "issue160-exact-candidate-partial-scope/1"
REPORT = "issue160-exact-contract-log-review/1"
MAX_ITEMS = 1_000_000
FLAGS = tuple(sorted(set(historical.FLAGS) | {
    "provider_log_authenticity_established", "private_original_profiles_recovered",
    "raw_contract_reports_replayed", "all_contracts_semantically_approved",
    "original_ci_transferred", "full_integration_ci_verified",
    "independent_review_completed", "requirements_closed",
}))
LIMITATIONS = (
    "The input is a separately retained minimized provider-log projection.",
    "Exact candidate and contract plan commitments do not authenticate the provider.",
    "Original selected tests are not exhaustive regression coverage.",
    "Counts refer to selected item contexts, not unique tests across dependency groups.",
    "Report digest strings do not substitute for original private report bytes.",
    "Focused and native workflow conclusions remain separate from historical comparisons.",
    "No execution attestation, semantic approval, clinical qualification or merge authority is established.",
)


def same(a, b, message):
    gate.require(gate.canonical(a) == gate.canonical(b), message)


def _count(value, *, optional=False):
    if optional and value is None:
        return None
    gate.require(type(value) is int and 0 <= value <= MAX_ITEMS, "bounded integer item count required")
    return value


def _status(value):
    gate.require(value in ci.CONCLUSIONS, "unsupported provider job conclusion")
    return value


def _job(row, seen):
    n = ci._id(row)
    gate.require(n not in seen, "duplicate provider job identifier")
    seen.add(n)
    return n


def _blockers(value):
    gate.require(isinstance(value, list) and len(value) <= 256, "bounded historical comparison blockers required")
    result = []
    for item in value:
        gate.require(isinstance(item, str) and 0 < len(item) <= 2048
                     and all(ord(ch) >= 32 and ord(ch) != 127 for ch in item),
                     "invalid historical comparison blocker")
        result.append(item)
    return result


def _merge(target):
    return {"commit": target["checkout_sha"], "parents": [target["base_sha"], target["head_sha"]],
            "tree": target["checkout_tree_sha"]}


def normalize_partial_scope(value, scope):
    """Reuse the frozen main-consolidation roster for the exact CI attempt."""
    gate.fields(value, ("schema", "ci_plan", "target", "source_audit_sha256",
                        "selected_archives", "observed_run_status", "observed_job_conclusions"))
    same(value["schema"], PARTIAL_SCOPE, "unsupported candidate receipt scope")
    t = campaign._target(value["target"])
    s = consolidation.normalize_scope(scope)
    spec = consolidation._campaign_spec(s, t)
    roster = spec["candidates"][1]["roster"]
    ci_plan = value["ci_plan"]
    ci_pin = ci.pin_plan(ci_plan)
    i = ci._pinned(ci_plan, ci_pin)
    for name in ("pr_number", "base_sha", "head_sha", "checkout_sha", "checkout_tree_sha"):
        same(i[name], t[name], "receipt plan belongs to another candidate")
    same(i["repository"], s["repository"], "receipt plan repository differs")
    same(i["repository_id"], s["repository_id"], "receipt plan repository ID differs")
    gate.require(value["observed_run_status"] in ci.STATES, "unsupported observed run status")
    statuses = value["observed_job_conclusions"]
    gate.require(isinstance(statuses, dict) and set(statuses) == set(ci.REQUIRED_STEPS),
                 "exact required job roster needed")
    for conclusion in statuses.values():
        if conclusion is not None:
            _status(conclusion)
    selected = partial.normalize_selection(value["selected_archives"])
    return {
        "ci_plan": ci_plan, "ci_plan_sha256": ci_pin,
        "roster": roster, "source_roster_sha256": audit.pin_roster(roster),
        "native_audit_sha256": gate._digest(value["source_audit_sha256"]),
        "selected_archives": selected,
        "unselected_archives": [name for name in partial.ARCHIVES if name not in selected],
        "observed_run_status": value["observed_run_status"],
        "observed_job_conclusions": dict(statuses),
    }



# The complete scope is separate from the proper-partial schema. Reuse
# the earlier exact identity and native roster, and require every
# previously selected archive to remain independently pinned.
COMPLETE_SCOPE = "issue160-exact-candidate-complete-scope/1"


def normalize_complete_scope(value, scope, prior):
    from . import issue160_partial_full_receipt_transition as transition
    gate.fields(value, ("schema", "ci_plan", "target", "source_audit_sha256",
                        "selected_archives", "observed_run_status", "observed_job_conclusions"))
    same(value["schema"], COMPLETE_SCOPE, "unsupported complete candidate receipt scope")
    earlier = normalize_partial_scope(prior, scope)
    same(value["ci_plan"], prior["ci_plan"], "complete CI attempt differs from prior scope")
    same(value["target"], prior["target"], "complete candidate differs from prior scope")
    same(value["source_audit_sha256"], prior["source_audit_sha256"],
         "complete source audit differs from prior scope")
    spec = transition.normalize_spec({
        "ci_plan": earlier["ci_plan"], "ci_plan_sha256": earlier["ci_plan_sha256"],
        "source_roster_sha256": earlier["source_roster_sha256"],
        "native_audit_sha256": earlier["native_audit_sha256"],
        "selected_archives": value["selected_archives"],
    })
    for name, row in earlier["selected_archives"].items():
        same(spec["selected_archives"][name], row, "prior selected artifact commitment differs")
    same(value["observed_run_status"], "completed", "complete run not observed completed")
    statuses = value["observed_job_conclusions"]
    gate.require(isinstance(statuses, dict) and set(statuses) == set(ci.REQUIRED_STEPS),
                 "exact complete required job roster needed")
    gate.require(all(v == "success" for v in statuses.values()),
                 "all required jobs must be observed successful")
    return {
        **spec, "roster": earlier["roster"],
        "prior_partial_scope_sha256": gate.digest(prior),
        "previously_selected_archives": list(earlier["selected_archives"]),
        "newly_selected_archives": [name for name in spec["selected_archives"]
                                   if name not in earlier["selected_archives"]],
        "observed_run_status": "completed", "observed_job_conclusions": dict(statuses),
    }


def verify_complete_receipts(repository, directory, full_plan, full_report, full_pin,
                             value, scope, prior, *, authorized=False):
    """Reuse the canonical full native and exact artifact-ID replay.

    The earlier private partial report bytes were not retained, so this
    function checks the previously pinned archive roster, not a purported
    replay of the original partial collection. The canonical transition
    tool is reserved for an actually retained earlier report envelope.
    """
    from . import issue160_partial_full_receipt_transition as transition
    gate.require(authorized is True, "explicit private complete receipt review required")
    p = normalize_complete_scope(value, scope, prior)
    spec = {key: p[key] for key in ("ci_plan", "ci_plan_sha256", "source_roster_sha256",
                                  "native_audit_sha256", "selected_archives")}
    result, stable = transition._complete(repository, directory, full_plan, full_report,
                                          full_pin, spec, p["ci_plan"], p["roster"])
    same(result["identity"], p["ci_plan"]["identity"], "complete native CI identity differs")
    same(result["native_audit_sha256"], p["native_audit_sha256"], "complete native source differs")
    gate.require(stable is True, "complete CI snapshots changed during collection")
    gate.require(result["reported_all_required_job_success"] is True,
                 "complete provider CI success not observed")
    gate.require(result["all_independent_archive_pins_matched"] is True
                 and result["original_archive_count"] == len(transition.ARCHIVES),
                 "complete original archive commitment not established")
    gate.require(result["application_receipts_reconciled_count"] == 2
                 and result["pytest_receipts_reconciled_count"] == 3,
                 "complete source receipt reconciliation not established")
    gate.require(result["all_selected_native_receipts_reconciled"] is True
                 and not result["receipt_review_blockers"],
                 "complete native receipt blockers remain")
    gate.require(all(result[k] is False for k in transition.historical.FLAGS),
                 "complete receipt report claims unestablished authority")
    return result

def _case_summary(value, case, target, plan_pin):
    fields = ("dependency_pr", "candidate", "plan_sha256", "selected_test_path_count",
              "original_items", "successor_items", "shared_items", "missing_items",
              "additional_items", "changed_items", "blockers", "selected_contract_observations_match")
    gate.fields(value, fields)
    same(audit._number(value["dependency_pr"]), case["dependency_pr"], "historical group differs")
    same(value["candidate"], _merge(target), "historical observation checkout differs")
    same(gate._digest(value["plan_sha256"]), plan_pin, "historical observation plan differs")
    same(_count(value["selected_test_path_count"]), len(case["selected_tests"]),
         "selected historical path denominator differs")
    n = {key: _count(value[key], optional=True) for key in
         ("original_items", "successor_items", "shared_items", "missing_items", "additional_items", "changed_items")}
    blockers = _blockers(value["blockers"])
    comparable = all(v is not None for v in n.values())
    if comparable:
        same(n["original_items"], n["shared_items"] + n["missing_items"], "original item denominator differs")
        same(n["successor_items"], n["shared_items"] + n["additional_items"], "successor item denominator differs")
        gate.require(n["changed_items"] <= n["shared_items"], "changed items exceed shared denominator")
    else:
        gate.require(all(n[k] is None for k in ("shared_items", "missing_items", "additional_items", "changed_items")),
                     "incomplete comparison carries partial identity counts")
    matches = (comparable and not blockers and n["original_items"] > 0
               and n["missing_items"] == n["additional_items"] == n["changed_items"] == 0)
    gate.require(type(value["selected_contract_observations_match"]) is bool,
                 "explicit historical comparison result required")
    # A reported match without item denominators is never accepted. An
    # adverse result with equal counts can still have other valid blockers.
    same(value["selected_contract_observations_match"], matches,
         "historical match assertion disagrees with observed counts or blockers")
    return {**n, "selected_test_path_count": value["selected_test_path_count"],
            "blockers": blockers, "selected_contract_observations_match": matches}


def capture(value, pin, original_spec, original_pin, *, authorized=False):
    gate.require(authorized is True, "explicit private historical log review required")
    gate.require(len(gate.canonical(value)) <= gate.MAX_DOC_BYTES, "retained log projection exceeds budget")
    same(gate.digest(value), gate._digest(pin), "independent historical log pin differs")
    old = historical.normalize(original_spec)
    same(gate.digest(old), gate._digest(original_pin), "original contract specification pin differs")
    gate.fields(value, ("schema", "repository", "run_id", "run_attempt", "workflow_head_sha",
                        "candidate", "contract_plan_sha256", "contract_spec_sha256", "complete_tree_sha256",
                        "native_dossier_sha256", "native_job_id", "native_job_conclusion",
                        "overall_run_conclusion", "focused_jobs", "cases"))
    same(value["schema"], OBSERVATIONS, "unsupported historical log projection")
    same(value["repository"], old["repository"], "historical observation repository differs")
    t = campaign._target(value["candidate"])
    gate.require(t["pr_number"] > old["candidate"]["pr_number"],
                 "new distinct candidate required")
    same(t["base_sha"], old["candidate"]["base_sha"], "historical scope main differs")
    spec = historical.normalize({
        **old,
        "candidate": {**{k: t[k] for k in
            ("pr_number", "base_sha", "head_sha", "checkout_sha", "checkout_tree_sha")},
            "checkout_complete_tree_sha256": gate._digest(value["complete_tree_sha256"])},
    })
    spec_pin = gate.digest(spec)
    same(spec_pin, gate._digest(value["contract_spec_sha256"]), "historical successor specification differs")
    plan = historical.freeze(spec, spec_pin)
    same(plan["sha256"], gate._digest(value["contract_plan_sha256"]), "historical successor plan differs")
    seen_jobs = set()
    native_job = _job(value["native_job_id"], seen_jobs)
    native_conclusion = _status(value["native_job_conclusion"])
    focused = value["focused_jobs"]
    gate.require(isinstance(focused, list) and len(focused) == 2, "two focused interpreter observations required")
    versions = set()
    focused_rows = []
    for row in focused:
        gate.fields(row, ("job_id", "python", "conclusion"))
        version = row["python"]
        gate.require(version in ("3.9", "3.12") and version not in versions, "duplicate or unknown focused interpreter")
        versions.add(version)
        focused_rows.append({"job_id": _job(row["job_id"], seen_jobs), "python": version,
                             "conclusion": _status(row["conclusion"])})
    by_number = {r["dependency_pr"]: r for r in spec["cases"]}
    rows = value["cases"]
    gate.require(isinstance(rows, list) and len(rows) == len(by_number), "complete frozen historical case roster required")
    output, seen_numbers, seen_reports = [], set(), set()
    for row in rows:
        gate.fields(row, ("job_id", "job_conclusion", "report_sha256", "summary"))
        n = audit._number(row["summary"]["dependency_pr"])
        gate.require(n in by_number and n not in seen_numbers, "unknown or duplicate historical case")
        seen_numbers.add(n)
        digest = gate._digest(row["report_sha256"])
        gate.require(digest not in seen_reports, "historical report digest reused across cases")
        seen_reports.add(digest)
        conclusion = _status(row["job_conclusion"])
        summary = _case_summary(row["summary"], by_number[n], t, plan["sha256"])
        output.append({
            "dependency_pr": n, "job_id": _job(row["job_id"], seen_jobs),
            "job_conclusion": conclusion, "report_sha256": digest, **summary,
            "original_case_sha256": gate.digest(by_number[n]),
            "observed_selected_case_match": conclusion == "success" and summary["selected_contract_observations_match"],
            "independent_review_required": True, "requirement_closed": False,
        })
    output.sort(key=lambda r: r["dependency_pr"])
    overall = _status(value["overall_run_conclusion"])
    all_job_success = all(x["job_conclusion"] == "success" for x in output) and (
        native_conclusion == "success" and all(x["conclusion"] == "success" for x in focused_rows))
    same(overall == "success", all_job_success, "overall workflow conclusion differs from observed jobs")
    matched = [r for r in output if r["observed_selected_case_match"]]
    result = gate.seal(REPORT, {
        "retained_observations_sha256": pin, "original_contract_spec_sha256": original_pin,
        "candidate": t, "candidate_complete_tree_sha256": spec["candidate"]["checkout_complete_tree_sha256"],
        "contract_spec_sha256": spec_pin, "contract_plan_sha256": plan["sha256"],
        "native_dossier_sha256": gate._digest(value["native_dossier_sha256"]),
        "native_job_id": native_job, "native_job_conclusion": native_conclusion,
        "run_id": ci._id(value["run_id"]), "run_attempt": ci._id(value["run_attempt"]),
        "workflow_head_sha": gate._oid(value["workflow_head_sha"], "sha1"),
        "overall_run_conclusion": overall, "focused_jobs": sorted(focused_rows, key=lambda x: x["python"]),
        "case_count": len(output), "matching_case_count": len(matched),
        "matching_selected_item_context_count": sum(r["shared_items"] for r in matched),
        "nonmatching_or_unavailable_case_count": len(output) - len(matched),
        "case_job_conclusion_counts": dict(sorted(Counter(r["job_conclusion"] for r in output).items())),
        "case_roster_sha256": gate.digest(output), "cases": output,
        "private_custody_required": True, "independent_review_required": True,
        "closed_requirement_count": 0, **dict.fromkeys(FLAGS, False),
        "limitations": list(LIMITATIONS),
    })
    return result


def verify(report, report_pin, *inputs, authorized=False):
    gate.open_envelope(report, REPORT, report_pin)
    result = capture(*inputs, authorized=authorized)
    same(report, result, "retained historical log review does not reproduce")
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("capture", "verify"))
    p.add_argument("--confirm-private-custody", action="store_true")
    for name in ("observations", "observations-sha256", "original-spec", "original-spec-sha256", "output"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--report")
    p.add_argument("--report-sha256")
    a = p.parse_args(argv)
    try:
        gate.require(a.confirm_private_custody, "explicit private historical log review required")
        out = private._target(a.output, *[x for x in (a.observations, a.original_spec, a.report) if x is not None])
        inputs = (gate.read_json(a.observations), a.observations_sha256,
                  gate.read_json(a.original_spec), a.original_spec_sha256)
        if a.action == "capture":
            gate.require(a.report is None and a.report_sha256 is None, "capture does not accept a report")
            value = capture(*inputs, authorized=True)
        else:
            gate.require(a.report and a.report_sha256, "retained review report and pin required")
            value = verify(gate.read_json(a.report), a.report_sha256, *inputs, authorized=True)
        gate.write_json(out, value)
        print(value["sha256"])
    except (OSError, ValueError, KeyError, TypeError):
        print("retained historical log review refused", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
