"""Prospectively randomized research comparison of physician review policies.

This is a fixed-frame experimental design, not a workflow assignment service
or a clinical safety gate. No patient text or medical action is accepted.
The external protocol must establish eligibility, independent clusters,
operator qualifications, noninterference, consent and reference validity.
"""
from collections import Counter
import hashlib

from . import oversight_audit as audit

SCHEMA = "protected-workload-trial-plan/1"
ALLOCATION_SCHEMA = "protected-workload-trial-allocation/1"
MAX_CLUSTERS = 500
MAX_UNITS = 10000
MAX_BLOCKS = 50
MAX_OPERATORS = 100
MAX_COMPONENTS = 8
MAX_COST_SECONDS = 7 * 86400
COMPONENTS = ("primary_review", "additional_review", "adjudication",
              "escalation", "context_retrieval", "coordination",
              "documentation", "policy_maintenance")
ARMS = ("control", "candidate")


def seed_commitment(seed_hex):
    return hashlib.sha256(b"protected-workload-randomization/1\x00" +
                          audit._seed(seed_hex)).hexdigest()


def _unique_tokens(values, maximum, minimum=1):
    rows = sorted(audit._token(x) for x in audit._array(values, maximum, minimum))
    audit._require(len(set(rows)) == len(rows), "duplicate workload identifier")
    return rows


def _unit(row):
    audit._fields(row, ("unit_id", "source_sha256", "cluster_id", "block_id",
                        "patient_group_sha256"), "invalid workload unit")
    return {
        "unit_id": audit._token(row["unit_id"]),
        "source_sha256": audit._digest(row["source_sha256"]),
        "cluster_id": audit._token(row["cluster_id"]),
        "block_id": audit._token(row["block_id"]),
        "patient_group_sha256": audit._digest(row["patient_group_sha256"]),
    }


def _block(row):
    audit._fields(row, ("block_id", "candidate_clusters"), "invalid workload block")
    return {"block_id": audit._token(row["block_id"]),
            "candidate_clusters": audit._integer(row["candidate_clusters"], 1, MAX_CLUSTERS)}


def freeze(base_plan, expected_base, spec):
    """Lock cluster allocation, policy identity, cost semantics and margins.

    The base protected audit fixes an independent-unit source roster and
    clinical endpoint. A workload study uses that entire roster for a
    separate research experiment, not the protected audit's draw. It
    does not modify the audit or reuse its seed. A patient group must
    remain within one cluster. All clinical decisions and reference
    labels in this experiment remain externally governed.

    The estimand is the unweighted mean of cluster-level per-unit total
    labor time and residual binary event rates under the two assigned
    policies. Cluster size is fixed before randomization. Unequal block
    counts are weighted by eligible cluster count, not by observed
    completed units. No claim about patient-weighted treatment effects
    or live patient care follows from this design.
    """
    base = audit.verify_plan(base_plan, expected_base)
    fields = ("trial_id", "trial_protocol_sha256", "ethics_basis_sha256",
              "control_policy_sha256", "candidate_policy_sha256",
              "cost_protocol_sha256", "reference_protocol_sha256",
              "cluster_definition_sha256", "noninterference_protocol_sha256",
              "seed_commitment", "review_blinding_key_commitment", "units", "blocks", "operator_ids",
              "reference_reviewer_ids", "cost_cap_seconds_per_unit",
              "candidate_minus_control_event_margin_bp",
              "minimum_seconds_saved_per_unit", "family_alpha_bp",
              "research_only")
    audit._fields(spec, fields, "invalid workload trial specification")
    audit._require(spec["research_only"] is True, "only research trial supported")
    control = audit._digest(spec["control_policy_sha256"])
    candidate = audit._digest(spec["candidate_policy_sha256"])
    audit._require(control != candidate, "distinct review policies required")
    commitment = audit._digest(spec["seed_commitment"])
    audit._require(commitment != base["seed_commitment"],
                   "workload randomization must use independent commitment")
    frame = {r["unit_id"]: r for r in base["frame"]}
    audit._require(len(frame) <= MAX_UNITS, "workload frame exceeds limit")
    units = [_unit(r) for r in audit._array(spec["units"], len(frame), len(frame))]
    units.sort(key=lambda r: r["unit_id"])
    audit._require(len({r["unit_id"] for r in units}) == len(units) and
                   {r["unit_id"] for r in units} == set(frame),
                   "workload unit roster differs from base frame")
    cluster_blocks = {}
    groups = {}
    cluster_sizes = Counter()
    for r in units:
        audit._require(r["source_sha256"] == frame[r["unit_id"]]["source_sha256"],
                       "workload source differs from base frame")
        key, block = r["cluster_id"], r["block_id"]
        audit._require(cluster_blocks.setdefault(key, block) == block,
                       "cluster crosses randomization blocks")
        group = r["patient_group_sha256"]
        audit._require(groups.setdefault(group, key) == key,
                       "patient group crosses randomization clusters")
        cluster_sizes[key] += 1
    audit._require(2 <= len(cluster_blocks) <= MAX_CLUSTERS,
                   "unsupported randomization cluster count")
    blocks = [_block(r) for r in audit._array(spec["blocks"], MAX_BLOCKS, 1)]
    blocks.sort(key=lambda r: r["block_id"])
    counts = Counter(cluster_blocks.values())
    audit._require(len({r["block_id"] for r in blocks}) == len(blocks) and
                   {r["block_id"] for r in blocks} == set(counts),
                   "block roster mismatch")
    for row in blocks:
        n = counts[row["block_id"]]
        audit._require(1 <= row["candidate_clusters"] < n,
                       "each block needs both assigned policies")
        row["eligible_clusters"] = n
    operators = _unique_tokens(spec["operator_ids"], MAX_OPERATORS)
    reviewers = _unique_tokens(spec["reference_reviewer_ids"], MAX_OPERATORS, 3)
    audit._require(not set(operators) & set(reviewers),
                   "workload operators must be separate from reference reviewers")
    audit._require(set(base["primary_reviewers"]) | {base["adjudicator"]} <= set(reviewers),
                   "base reference roles must be preserved")
    cap = audit._integer(spec["cost_cap_seconds_per_unit"], 1, MAX_COST_SECONDS)
    return audit._seal(SCHEMA, {
        "base_plan_sha256": expected_base, "base_scope_sha256": base["scope_sha256"],
        "endpoint_id": base["endpoint_id"], "trial_id": audit._token(spec["trial_id"]),
        "trial_protocol_sha256": audit._digest(spec["trial_protocol_sha256"]),
        "ethics_basis_sha256": audit._digest(spec["ethics_basis_sha256"]),
        "control_policy_sha256": control, "candidate_policy_sha256": candidate,
        "cost_protocol_sha256": audit._digest(spec["cost_protocol_sha256"]),
        "reference_protocol_sha256": audit._digest(spec["reference_protocol_sha256"]),
        "cluster_definition_sha256": audit._digest(spec["cluster_definition_sha256"]),
        "noninterference_protocol_sha256": audit._digest(spec["noninterference_protocol_sha256"]),
        "seed_commitment": commitment,
        "review_blinding_key_commitment": audit._digest(spec["review_blinding_key_commitment"]),
        "units": units, "blocks": blocks,
        "operator_ids": operators, "reference_reviewer_ids": reviewers,
        "clusters": [{"cluster_id": key, "block_id": cluster_blocks[key],
                      "eligible_units": cluster_sizes[key]} for key in sorted(cluster_blocks)],
        "cost_cap_seconds_per_unit": cap,
        "candidate_minus_control_event_margin_bp": audit._integer(
            spec["candidate_minus_control_event_margin_bp"], -10000, 10000),
        "minimum_seconds_saved_per_unit": audit._integer(
            spec["minimum_seconds_saved_per_unit"], 0, cap),
        "family_alpha_bp": audit._integer(spec["family_alpha_bp"], 1, 2500),
        "cost_components": list(COMPONENTS), "research_only": True,
        "reference_validity_independently_verified": False,
        "actual_randomization_chronology_verified": False,
        "clinical_validation": False, "decision_grade": False,
        "deployment_authorized": False,
    })


def verify(base_plan, expected_base, plan, expected_plan):
    p = audit._open(plan, SCHEMA, expected_plan)
    fields = ("trial_id", "trial_protocol_sha256", "ethics_basis_sha256",
              "control_policy_sha256", "candidate_policy_sha256",
              "cost_protocol_sha256", "reference_protocol_sha256",
              "cluster_definition_sha256", "noninterference_protocol_sha256",
              "seed_commitment", "review_blinding_key_commitment", "units", "blocks", "operator_ids",
              "reference_reviewer_ids", "cost_cap_seconds_per_unit",
              "candidate_minus_control_event_margin_bp",
              "minimum_seconds_saved_per_unit", "family_alpha_bp", "research_only")
    audit._require(isinstance(p, dict) and all(k in p for k in fields),
                   "invalid workload protocol envelope")
    spec = {k: p[k] for k in fields}
    spec["blocks"] = [{k: row[k] for k in ("block_id", "candidate_clusters")}
                      for row in p["blocks"]]
    rebuilt = freeze(base_plan, expected_base, spec)
    audit._require(audit._canonical(rebuilt) == audit._canonical(plan),
                   "workload protocol does not replay")
    return p


def allocate(base_plan, expected_base, plan, expected_plan, seed_hex):
    p = verify(base_plan, expected_base, plan, expected_plan)
    audit._require(seed_commitment(seed_hex) == p["seed_commitment"],
                   "workload seed commitment mismatch")
    # Domain-separated fixed-size complete randomization in each block.
    seed = audit._seed(seed_hex)
    base = audit.verify_plan(base_plan, expected_base)
    audit._require(audit.seed_commitment(seed_hex) != base["seed_commitment"],
                   "workload seed must differ from the protected audit seed")
    clusters = []
    for block in p["blocks"]:
        key = block["block_id"]
        members = [r["cluster_id"] for r in p["clusters"] if r["block_id"] == key]
        order = audit._permutation(members, seed,
                                   ["workload-cluster-assignment", expected_plan, key])
        treated = set(order[:block["candidate_clusters"]])
        for member in sorted(members):
            arm = "candidate" if member in treated else "control"
            clusters.append({
                "cluster_id": member, "block_id": key, "assigned_arm": arm,
                "assignment_probability": {
                    "numerator": block["candidate_clusters"] if arm == "candidate"
                    else len(members) - block["candidate_clusters"],
                    "denominator": len(members),
                },
            })
    return audit._seal(ALLOCATION_SCHEMA, {
        "trial_plan_sha256": expected_plan, "seed_reveal": seed_hex,
        "clusters": clusters, "algorithm": audit.ALGORITHM,
        "actual_assignment_implementation_verified": False,
        "clinical_execution_authorized": False, "decision_grade": False,
    })


def verify_allocation(base_plan, expected_base, plan, expected_plan,
                      allocation, expected_allocation):
    p = verify(base_plan, expected_base, plan, expected_plan)
    a = audit._open(allocation, ALLOCATION_SCHEMA, expected_allocation)
    audit._require(isinstance(a, dict) and "seed_reveal" in a,
                   "invalid workload allocation")
    rebuilt = allocate(base_plan, expected_base, plan, expected_plan, a["seed_reveal"])
    audit._require(audit._canonical(rebuilt) == audit._canonical(allocation),
                   "workload allocation does not replay")
    return p, a
