"""External cohort roster, overlap, multiplicity and missing-cohort tests."""
import copy
from fractions import Fraction

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_panel_replication as replication
from tests_unit.test_oversight_panel import context, reviews, d, interval, TRUTH


def member(prefix, seed, role):
    ctx = context(prefix=prefix, seed=seed, alpha=250)
    base, base_sha, draw, draw_sha, evaluators, panel, panel_sha = ctx
    links = [{"unit_id": r["unit_id"], "source_sha256": r["source_sha256"],
              "patient_group_sha256": d(prefix + ":patient:" + r["unit_id"]),
              "lineage_sha256": d(prefix + ":lineage:" + r["unit_id"]),
              "content_sha256": d(prefix + ":content:" + r["unit_id"])}
             for r in base["payload"]["frame"]]
    row = {
        "cohort_id": prefix, "site_id": prefix + "-site", "role": role,
        "cohort_protocol_sha256": d(prefix + ":protocol"),
        "linkage_protocol_sha256": d("common-linkage"),
        "plan": base, "plan_sha256": base_sha, "evaluators": evaluators,
        "panel": panel, "panel_sha256": panel_sha, "links": links,
    }
    return row, ctx


def inputs():
    items = [member("dev", "11"*32, "development"), member("ext1", "12"*32, "external"),
             member("ext2", "13"*32, "external")]
    members = [r for r, _ in items]
    spec = {
        "replication_id": "replication", "replication_protocol_sha256": d("replication"),
        "selection_basis_sha256": d("selection"), "comparability_basis_sha256": d("comparability"),
        "shared_linkage_protocol_sha256": d("common-linkage"),
        "selected_policy_id": "strict", "family_alpha_bp": 500,
        "require_distinct_external_sites": True,
    }
    results = [{"cohort_id": r["cohort_id"], "draw": c[2], "draw_sha256": c[3],
                "reviews": reviews(c)} for r, c in items if r["role"] == "external"]
    return members, spec, results, items


def test_replication_complete_roster_no_development_labels():
    members, spec, results, _ = inputs()
    plan = replication.freeze(members, spec)
    result = replication.analyze(members, plan, plan["sha256"], results)
    p = result["payload"]
    assert p["external_cohort_count"] == 2
    assert p["submitted_external_cohorts"] == 2
    assert p["all_external_arithmetic_criteria_met"]
    assert interval(p["missed_event_external_mixture"][
        "fixed_external_roster_weighted_rate_range"]) == (Fraction(1,8), Fraction(1,8))
    assert not p["development_labels_used_for_external_inference"]
    assert not p["policy_transfer_to_unseen_sites_established"]
    assert replication.verify_report(members, plan, plan["sha256"], results,
                                     result, result["sha256"])


def test_missing_cohort_retained_and_not_replaced_by_favorable_site():
    members, spec, results, _ = inputs()
    plan = replication.freeze(members, spec)
    p = replication.analyze(members, plan, plan["sha256"], results[:1])["payload"]
    assert p["external_cohort_status_counts"]["not_submitted"] == 1
    assert not p["all_external_arithmetic_criteria_met"]
    assert interval(p["missed_event_external_mixture"][
        "fixed_external_roster_weighted_rate_range"]) == (Fraction(1,16), Fraction(9,16))
    assert interval(p["missed_event_external_mixture"][
        "worst_external_cohort_rate_range"]) == (Fraction(1,8), 1)


def test_unfavorable_external_cohort_blocks_family_result():
    members, spec, results, items = inputs()
    results[1]["reviews"] = reviews(items[2][1], truth=["event"]*len(TRUTH))
    plan = replication.freeze(members, spec)
    p = replication.analyze(members, plan, plan["sha256"], results)["payload"]
    assert not p["all_external_arithmetic_criteria_met"]
    assert p["external_cohort_status_counts"]["arithmetic_criteria_not_met_or_inconclusive"] == 1


@pytest.mark.parametrize("field", replication.LINK_FIELDS)
def test_cross_cohort_linkage_overlap_rejected(field):
    members, spec, _, _ = inputs()
    members[1]["links"][0][field] = members[0]["links"][0][field]
    with pytest.raises(audit.AuditError, match="cross-cohort"):
        replication.freeze(members, spec)


@pytest.mark.parametrize("mutation", [
    lambda m,s: m[1]["links"].pop(),
    lambda m,s: m[1].update(site_id=m[0]["site_id"]),
    lambda m,s: m[1].update(role="development"),
    lambda m,s: m[1].update(linkage_protocol_sha256=d("different-linkage")),
    lambda m,s: s.update(family_alpha_bp=499),
    lambda m,s: s.update(selected_policy_id="review-all"),
    lambda m,s: m[1]["links"][0].update(source_sha256=d("different")),
])
def test_invalid_replication_design(mutation):
    members, spec, _, _ = inputs()
    mutation(members, spec)
    with pytest.raises(audit.AuditError):
        replication.freeze(members, spec)


def test_tampered_report_and_duplicate_or_development_result_rejected():
    members, spec, results, _ = inputs()
    plan = replication.freeze(members, spec)
    result = replication.analyze(members, plan, plan["sha256"], results)
    forged = audit._seal(replication.REPORT_SCHEMA,
                         dict(result["payload"], deployment_authorized=True))
    with pytest.raises(audit.AuditError, match="replay"):
        replication.verify_report(members, plan, plan["sha256"], results, forged, forged["sha256"])
    with pytest.raises(audit.AuditError):
        replication.analyze(members, plan, plan["sha256"], [results[0], results[0]])
    with pytest.raises(audit.AuditError):
        replication.analyze(members, plan, plan["sha256"], [dict(results[0], cohort_id="dev")])
