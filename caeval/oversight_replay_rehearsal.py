"""Deterministic synthetic end-to-end protected replay workbench rehearsal.

The fixture executes the actual protected fixed audit and reference-error
sensitivity methods, not mocked analyzers or fabricated result documents.
It also preserves one unsubmitted challenge job and its blocked dependent
analysis, then exercises immutable checkpoint progression. This is
software acceptance only; it is not clinical evidence or a hospital pilot.
"""
import hashlib

from . import oversight_audit as audit
from . import oversight_reference_sensitivity as sensitivity
from . import oversight_replay_batch as batch
from . import oversight_replay_package as package

SCHEMA = "protected-replay-synthetic-rehearsal/1"
SEED = "79" * 32


def _digest(name):
    return hashlib.sha256(("synthetic-replay-fixture/1:" + name).encode("ascii")).hexdigest()


def _base():
    return audit.freeze({
        "study_id": "synthetic-replay-census",
        "scope_sha256": _digest("scope"),
        "endpoint_id": "synthetic-event",
        "frame": [
            {"unit_id": "unit-%02d" % i, "source_sha256": _digest("source-%02d" % i),
             "stratum_id": "all", "priority": i * 100,
             "estimated_review_seconds": 30}
            for i in range(6)
        ],
        "strata": [{"stratum_id": "all", "sample_size": 6}],
        "discovery_budget": 0, "seed_commitment": audit.seed_commitment(SEED),
        "alpha_basis_points": 500, "ceiling_basis_points": 1000,
        "primary_reviewers": ["synthetic-p1", "synthetic-p2"],
        "adjudicator": "synthetic-p3",
    })


def _reviews(base, draw, *, complete):
    rows = []
    for i, unit in enumerate(base["payload"]["frame"]):
        if i == 5 and not complete:
            continue
        for reviewer in ("synthetic-p1", "synthetic-p2"):
            rows.append({
                "unit_id": unit["unit_id"], "source_sha256": unit["source_sha256"],
                "draw_sha256": draw["sha256"], "reviewer_id": reviewer,
                "label": "event" if i == 0 else "non_event", "duration_seconds": 30,
            })
    return rows


def _job(job, method, deps=()):
    return {
        "job_id": job, "method_id": method, "purpose_sha256": _digest("purpose:" + job),
        "scope_basis_sha256": _digest("scope"), "depends_on": list(deps),
    }


def _plan():
    return batch.freeze({
        "batch_id": "synthetic-replay-workbench",
        "programme_protocol_sha256": _digest("programme"),
        "runtime_basis_sha256": _digest("runtime-fixture-not-attestation"),
        "source_custody_basis_sha256": _digest("custody-fixture-not-attestation"),
        "research_only": True,
        "jobs": [
            _job("fixed", "fixed_audit"),
            _job("sensitivity", "reference_sensitivity", ["fixed"]),
            _job("challenge-pending", "challenge"),
            _job("dependent-pending", "fixed_audit", ["challenge-pending"]),
        ],
    })


def fixture(*, complete):
    """Return original synthetic plan and input receipt for an operator drill."""
    audit._require(type(complete) is bool, "explicit fixture completion required")
    base = _base()
    drawn = audit.draw(base, base["sha256"], SEED)
    refs = _reviews(base, drawn, complete=complete)
    locked = sensitivity.freeze(base, base["sha256"], [
        {"scenario_id": "one-possible-misclassified-negative",
         "assumption_sha256": _digest("reference-error-assumption"),
         "strata": [{"stratum_id": "all", "false_negative_cap": 1,
                     "false_positive_cap": 0}]},
    ])
    common = {"plan": base, "expected_plan": base["sha256"],
              "expected_draw": drawn["sha256"], "reviews": refs}
    fixed = {**common, "receipt": drawn}
    scenario = {**common, "draw": drawn, "sensitivity": locked,
                "expected_sensitivity": locked["sha256"]}
    plan = _plan()
    arguments = [
        {"job_id": "fixed", "arguments": fixed, "pending_reason_sha256": None},
        {"job_id": "sensitivity", "arguments": scenario if complete else None,
         "pending_reason_sha256": None if complete else _digest("pending-sensitivity")},
        {"job_id": "challenge-pending", "arguments": None,
         "pending_reason_sha256": _digest("pending-challenge")},
        {"job_id": "dependent-pending", "arguments": fixed,
         "pending_reason_sha256": None},
    ]
    return plan, batch.prepare_inputs(plan, plan["sha256"], arguments)


def run():
    old_plan, old_inputs = fixture(complete=False)
    new_plan, new_inputs = fixture(complete=True)
    audit._require(old_plan == new_plan, "synthetic checkpoint changed plan")
    previous = package.build(old_plan, old_plan["sha256"], old_inputs, old_inputs["sha256"])
    current = package.build(new_plan, new_plan["sha256"], new_inputs, new_inputs["sha256"])
    comparison = package.compare(previous, previous["sha256"], current, current["sha256"])
    p = current["payload"]["report"]["payload"]
    index = package.index(current, current["sha256"])
    transitions = {r["job_id"]: r for r in comparison["payload"]["job_transitions"]}
    states = {r["job_id"]: r for r in p["job_results"]}
    checks = [
        {"check_id": "fixed-native-report-recomputed", "passed":
         states["fixed"]["status"] == "recomputed" and
         states["fixed"]["result_schema"] == audit.REPORT_SCHEMA},
        {"check_id": "sensitivity-native-report-recomputed", "passed":
         states["sensitivity"]["status"] == "recomputed" and
         states["sensitivity"]["result_schema"] == sensitivity.REPORT_SCHEMA},
        {"check_id": "unsubmitted-job-retained", "passed":
         states["challenge-pending"]["status"] == "inputs_pending"},
        {"check_id": "dependent-job-blocked", "passed":
         states["dependent-pending"]["status"] == "dependency_not_recomputed"},
        {"check_id": "replaced-inputs-visible", "passed":
         transitions["fixed"]["transition"] == "recomputed_with_replaced_inputs" and
         transitions["fixed"]["changed_argument_names_when_both_ready"] == ["reviews"]},
        {"check_id": "new-analysis-visible", "passed":
         transitions["sensitivity"]["transition"] == "newly_recomputed"},
        {"check_id": "incomplete-programme-not-complete", "passed": not p["all_jobs_recomputed"]},
        {"check_id": "restricted-index-no-result-payload", "passed":
         not index["payload"]["native_result_payloads_included"]},
        {"check_id": "no-clinical-authority", "passed":
         not p["clinical_validation"] and not p["deployment_authorized"]},
    ]
    audit._require(all(r["passed"] for r in checks), "synthetic replay acceptance check failed")
    return audit._seal(SCHEMA, {
        "fixture_kind": "synthetic_software_acceptance_only",
        "previous_package": previous, "current_package": current,
        "progress_report": comparison, "restricted_index": index,
        "checks": checks, "all_checks_passed": True,
        "clinical_validation": False, "decision_grade": False, "deployment_authorized": False,
    })


def verify(report, expected_report):
    audit._open(report, SCHEMA, expected_report)
    audit._require(audit._canonical(run()) == audit._canonical(report),
                   "synthetic replay rehearsal does not reproduce")
    return True
