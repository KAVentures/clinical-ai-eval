"""Independent checks for bounded cluster-randomized research comparisons."""
import copy
import hashlib
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from itertools import combinations, product

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_workload_protocol as protocol
from caeval import oversight_workload_measurement as measurement
from caeval import oversight_workload_inference as inference


SEED = "42" * 32
AUDIT_SEED = "43" * 32


def d(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def frac(value):
    return Fraction(value["numerator"], value["denominator"])


def interval(value):
    return tuple(frac(v) for v in value)


def base():
    return audit.freeze({
        "study_id": "synthetic-base", "scope_sha256": d("scope"),
        "endpoint_id": "synthetic-residual-event",
        "frame": [{"unit_id": "u%d" % i, "source_sha256": d("source:%d" % i),
                   "stratum_id": "all", "priority": i * 100,
                   "estimated_review_seconds": 60} for i in range(8)],
        "strata": [{"stratum_id": "all", "sample_size": 4}],
        "discovery_budget": 0, "seed_commitment": audit.seed_commitment(AUDIT_SEED),
        "alpha_basis_points": 500, "ceiling_basis_points": 500,
        "primary_reviewers": ["p1", "p2"], "adjudicator": "p3",
    })


def settings(b, seed=SEED):
    return {
        "trial_id": "synthetic-workload", "trial_protocol_sha256": d("trial"),
        "ethics_basis_sha256": d("ethics"),
        "control_policy_sha256": d("control"), "candidate_policy_sha256": d("candidate"),
        "cost_protocol_sha256": d("cost"), "reference_protocol_sha256": d("reference"),
        "cluster_definition_sha256": d("cluster"),
        "noninterference_protocol_sha256": d("noninterference"),
        "seed_commitment": protocol.seed_commitment(seed),
        "review_blinding_key_commitment": hashlib.sha256(
            b"protected-workload-reference-key/1\x00" + bytes.fromhex("71" * 32)).hexdigest(),
        "units": [{"unit_id": r["unit_id"], "source_sha256": r["source_sha256"],
                   "cluster_id": "c%d" % (i // 2),
                   "block_id": "b%d" % (i // 4),
                   "patient_group_sha256": d("patient:%d" % i)}
                  for i, r in enumerate(b["payload"]["frame"])],
        "blocks": [{"block_id": "b0", "candidate_clusters": 1},
                   {"block_id": "b1", "candidate_clusters": 1}],
        "operator_ids": ["worker-a", "worker-b"],
        "reference_reviewer_ids": ["p1", "p2", "p3"],
        "cost_cap_seconds_per_unit": 1000,
        "candidate_minus_control_event_margin_bp": 500,
        "minimum_seconds_saved_per_unit": 30,
        "family_alpha_bp": 500,
        "research_only": True,
    }


def context(transform=None, seed=SEED):
    b = base()
    spec = settings(b, seed)
    if transform is not None:
        transform(spec)
    p = protocol.freeze(b, b["sha256"], spec)
    a = protocol.allocate(b, b["sha256"], p, p["sha256"], seed)
    return b, b["sha256"], p, p["sha256"], a, a["sha256"]


def session(key, target, component, start, active, actor="worker-a"):
    dt = datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=start)
    end = dt + timedelta(seconds=max(1, active))
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    return {"session_id": key, "operator_id": actor, "target_id": target,
            "component": component, "started_at": dt.strftime(fmt),
            "ended_at": end.strftime(fmt), "active_seconds": active,
            "measurement_source_sha256": d("measurement:" + key)}


def observed(ctx):
    p, allocation = ctx[2]["payload"], ctx[4]["payload"]
    arms = {r["cluster_id"]: r["assigned_arm"] for r in allocation["clusters"]}
    policies = {"control": p["control_policy_sha256"], "candidate": p["candidate_policy_sha256"]}
    statuses, shared, sessions, overhead, refs = [], [], [], [], []
    for i, row in enumerate(p["units"]):
        key = row["unit_id"]
        arm = arms[row["cluster_id"]]
        output = d("output:" + key)
        statuses.append({
            "unit_id": key, "source_sha256": row["source_sha256"],
            "measurement_state": "complete_attested",
            "actual_policy_sha256": policies[arm], "adherence": "as_assigned",
            "measurement_basis_sha256": d("basis:" + key),
            "policy_output_sha256": output, "output_status": "available",
        })
        sessions.append(session("session-" + key, key, "primary_review",
                                i*1000, 40 if arm == "candidate" else 120))
        for actor in ("p1", "p2"):
            refs.append({"unit_id": key, "source_sha256": row["source_sha256"],
                         "allocation_sha256": ctx[5], "reviewer_id": actor,
                         "label": "event" if i == 0 else "non_event",
                         "reference_basis_sha256": d("reference:" + key + actor),
                         "policy_output_sha256": output, "blinded_attested": True})
    for i, row in enumerate(p["clusters"]):
        key = row["cluster_id"]
        shared.append({"cluster_id": key, "measurement_state": "complete_attested",
                       "measurement_basis_sha256": d("shared:" + key)})
        overhead.append(session("shared-" + key, key, "policy_maintenance",
                                10000+i*1000, 20, "worker-b"))
    return {"observation_protocol_sha256": d("observation"), "unit_statuses": statuses,
            "shared_statuses": shared, "unit_sessions": sessions,
            "shared_sessions": overhead, "reference_reviews": refs}


def report(ctx, raw):
    obs = measurement.freeze(*ctx, raw)
    return inference.analyze(*ctx, obs, obs["sha256"]), obs


def test_allocation_preserves_fixed_clusters_and_block_counts():
    ctx = context()
    p, a = protocol.verify_allocation(*ctx)
    assert len(p["clusters"]) == 4
    assert len(p["units"]) == 8
    for block in p["blocks"]:
        rows = [r for r in a["clusters"] if r["block_id"] == block["block_id"]]
        assert len(rows) == 2
        assert sorted(r["assigned_arm"] for r in rows) == ["candidate", "control"]
        assert all(r["assignment_probability"] == {"numerator": 1, "denominator": 2}
                   for r in rows)
    assert protocol.allocate(*ctx[:4], SEED) == ctx[4]


def test_protected_audit_seed_cannot_be_reused():
    with pytest.raises(audit.AuditError, match="seed must differ"):
        context(seed=AUDIT_SEED)


@pytest.mark.parametrize("mutate", [
    lambda s: s["units"].pop(),
    lambda s: s["units"][0].update(source_sha256=d("wrong")),
    lambda s: s["units"][0].update(block_id="b1"),
    lambda s: s["units"][0].update(patient_group_sha256=s["units"][2]["patient_group_sha256"]),
    lambda s: s["blocks"][0].update(candidate_clusters=2),
    lambda s: s["blocks"].pop(),
    lambda s: s.update(operator_ids=["p1"]),
    lambda s: s.update(reference_reviewer_ids=["p1", "p2", "p4"]),
    lambda s: s.update(control_policy_sha256=s["candidate_policy_sha256"]),
    lambda s: s.update(research_only=False),
    lambda s: s.update(cost_cap_seconds_per_unit=True),
    lambda s: s.update(family_alpha_bp=0),
])
def test_invalid_trial_design_rejected(mutate):
    with pytest.raises(audit.AuditError):
        context(mutate)


def test_measured_cost_includes_shared_overhead_and_preserves_denominators():
    ctx = context()
    out, obs = report(ctx, observed(ctx))
    p = out["payload"]
    assert p["eligible_clusters"] == 4 and p["eligible_units"] == 8
    arms = {r["assigned_arm"]: r for r in p["arm_descriptive_results"]}
    candidate, control = arms["candidate"], arms["control"]
    assert candidate["observed_uncapped_labor_seconds"] == 200
    assert control["observed_uncapped_labor_seconds"] == 520
    assert candidate["observed_shared_labor_seconds"] == 40
    assert interval(p["capped_labor_candidate_minus_control"][
        "candidate_minus_control_estimator_range"]) == (-80, -80)
    assert not p["arithmetic_criteria"]["clinical_noninferiority_established"]
    assert inference.verify_report(*ctx, obs, obs["sha256"], out, out["sha256"])


def test_partial_labor_and_unavailable_output_do_not_become_zero_or_safe():
    ctx = context()
    raw = observed(ctx)
    first = raw["unit_statuses"][0]
    first.update(measurement_state="partial", output_status="unavailable",
                 policy_output_sha256=None, adherence="not_delivered", actual_policy_sha256=None)
    raw["reference_reviews"] = [r for r in raw["reference_reviews"] if r["unit_id"] != first["unit_id"]]
    result, _ = report(ctx, raw)
    cluster = next(r for r in result["payload"]["cluster_outcomes"]
                   if r["cluster_id"] == "c0")
    assert cluster["reference_counts"]["indeterminate"] == 1
    assert cluster["policy_output_status_counts"]["unavailable"] == 1
    assert frac(cluster["capped_labor_seconds_per_unit_range"][1]) == 1000
    assert cluster["actual_policy_crossover_or_nonadherence"]
    assert result["payload"]["all_assigned_clusters_retained"]


def test_crossover_remains_in_original_arm():
    ctx = context()
    raw = observed(ctx)
    first = raw["unit_statuses"][0]
    plan = ctx[2]["payload"]
    original = first["actual_policy_sha256"]
    other = (plan["candidate_policy_sha256"] if original == plan["control_policy_sha256"]
             else plan["control_policy_sha256"])
    first.update(adherence="crossed_over", actual_policy_sha256=other)
    result, _ = report(ctx, raw)
    cluster = next(r for r in result["payload"]["cluster_outcomes"] if r["cluster_id"] == "c0")
    assigned = next(r for r in ctx[4]["payload"]["clusters"] if r["cluster_id"] == "c0")
    assert cluster["assigned_arm"] == assigned["assigned_arm"]
    assert cluster["adherence_counts"]["crossed_over"] == 1


@pytest.mark.parametrize("mutate", [
    lambda r: r["unit_statuses"].pop(),
    lambda r: r["shared_statuses"].pop(),
    lambda r: r["unit_sessions"].append(copy.deepcopy(r["unit_sessions"][0])),
    lambda r: r["unit_sessions"].append(dict(r["unit_sessions"][0], session_id="overlap")),
    lambda r: r["unit_sessions"][0].update(active_seconds=9999),
    lambda r: r["unit_sessions"][0].update(operator_id="p1"),
    lambda r: r["shared_sessions"][0].update(component="primary_review"),
    lambda r: r["reference_reviews"][0].update(policy_output_sha256=d("other-output")),
    lambda r: r["reference_reviews"][0].update(allocation_sha256=d("other-allocation")),
    lambda r: r["unit_statuses"][0].update(measurement_state="unavailable"),
])
def test_invalid_observed_workload_or_reference_rejected(mutate):
    ctx = context()
    raw = observed(ctx)
    mutate(raw)
    with pytest.raises(audit.AuditError):
        measurement.freeze(*ctx, raw)


def test_unblinded_references_retained_as_unknown():
    ctx = context()
    raw = observed(ctx)
    raw["reference_reviews"][0]["blinded_attested"] = False
    result, _ = report(ctx, raw)
    cluster = next(r for r in result["payload"]["cluster_outcomes"] if r["cluster_id"] == "c0")
    assert cluster["reference_resolution_counts"]["blinding_not_attested"] == 1
    assert cluster["reference_counts"]["indeterminate"] == 1


def test_capped_estimand_does_not_hide_measured_cost_above_cap():
    ctx = context(lambda s: s.update(cost_cap_seconds_per_unit=10,
                                     minimum_seconds_saved_per_unit=5))
    result, _ = report(ctx, observed(ctx))
    for row in result["payload"]["cluster_outcomes"]:
        assert row["actual_observed_cost_exceeds_cap"]
        assert interval(row["capped_labor_seconds_per_unit_range"]) == (10, 10)
        assert frac(row["uncapped_observed_labor_seconds_per_unit"]) > 10
    assert not result["payload"]["arithmetic_criteria"]["actual_uncapped_workload_reduction_established"]


def test_resealed_report_cannot_add_deployment_authority():
    ctx = context()
    out, obs = report(ctx, observed(ctx))
    forged = audit._seal(inference.SCHEMA, dict(out["payload"], deployment_authorized=True))
    with pytest.raises(audit.AuditError, match="replay"):
        inference.verify_report(*ctx, obs, obs["sha256"], forged, forged["sha256"])


@pytest.mark.parametrize("n", range(2, 6))
def test_exact_randomization_variance_and_logical_range(n):
    """Enumerate binary potential outcomes and all complete assignments."""
    for m in range(1, n):
        assignments = list(combinations(range(n), m))
        for potential in product((0, 1), repeat=2*n):
            y0, y1 = potential[:n], potential[n:]
            truth = Fraction(sum(y1)-sum(y0), n)
            estimates = []
            for chosen in assignments:
                rows = [{"cluster_id": str(i), "block_id": "b",
                         "assigned_arm": "candidate" if i in chosen else "control",
                         "outcome": [Fraction(y1[i] if i in chosen else y0[i])]*2}
                        for i in range(n)]
                block = [{"block_id": "b", "eligible_clusters": n, "candidate_clusters": m}]
                out = inference._metric(rows, block, "outcome", Fraction(1), Fraction(1, 20))
                point = out["candidate_minus_control_estimator_range"][0]
                estimates.append(point)
                lo, hi = out["deterministic_potential_outcome_range"]
                assert lo <= truth <= hi
            assert sum(estimates, Fraction(0))/len(assignments) == truth
            variance = sum(((v-truth)**2 for v in estimates), Fraction(0))/len(assignments)
            assert variance <= inference._block_variance_bound(n, m, Fraction(1))


@pytest.mark.parametrize("value", [Fraction(0), Fraction(1, 3), Fraction(2),
                                   Fraction(1000000000), Fraction(1, 10**30)])
def test_outward_square_root_rounding(value):
    root = inference._sqrt_up(value)
    assert root * root >= value
    step = Fraction(1, inference.ROUNDING)
    if root > 0:
        assert (root-step)**2 < value


def test_exploratory_sharp_null_exact_and_incomplete_guard():
    rows = [{"cluster_id": str(i), "block_id": "b",
             "assigned_arm": "candidate" if i < 2 else "control",
             "y": [Fraction(int(i < 2))]*2} for i in range(4)]
    blocks = [{"block_id": "b", "candidate_clusters": 2}]
    out = inference._sharp_null_test(rows, blocks, "y")
    assert out["assignments"] == 6 and out["extreme_assignments"] == 2
    assert out["exact_two_sided_p_value"] == Fraction(1, 3)
    rows[0]["y"] = [Fraction(0), Fraction(1)]
    assert inference._sharp_null_test(rows, blocks, "y")["exact_two_sided_p_value"] is None
