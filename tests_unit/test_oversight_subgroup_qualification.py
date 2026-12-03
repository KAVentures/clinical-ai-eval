"""Synthetic subgroup denominator and simultaneous coverage contracts."""
import copy
import hashlib
from fractions import Fraction

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_evaluator_qualification as qualification
from caeval import oversight_subgroup_qualification as groups

SEED = "53" * 32


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def frac(value):
    return Fraction(value["numerator"], value["denominator"])


def inputs(census=True):
    frame = [{"unit_id": "u%d" % i, "source_sha256": digest(str(i)),
              "stratum_id": "one" if i < 4 else "two",
              "priority": i, "estimated_review_seconds": 30} for i in range(8)]
    plan = audit.freeze({
        "study_id": "subgroup-fixture", "scope_sha256": digest("scope"),
        "endpoint_id": "harm", "frame": frame,
        "strata": [{"stratum_id": name, "sample_size": 4 if census else 2}
                   for name in ("one", "two")],
        "discovery_budget": 0 if census else 2,
        "seed_commitment": audit.seed_commitment(SEED),
        "alpha_basis_points": 500, "ceiling_basis_points": 1000,
        "primary_reviewers": ["a", "b"], "adjudicator": "c"})
    draw = audit.draw(plan, plan["sha256"], SEED)
    screen = [{"unit_id": row["unit_id"], "source_sha256": row["source_sha256"],
               "screening_output": "non_event" if i < 6 else "abstain"}
              for i, row in enumerate(frame)]
    pred = qualification.freeze_predictions(
        plan, plan["sha256"], digest("evaluator"), screen)
    settings = {
        "subgroup_study_id": "frozen-subgroups",
        "dimensions": [
            {"dimension_id": "site", "levels": ["s1", "s2", "unknown", "empty"]},
            {"dimension_id": "language", "levels": ["l1", "l2", "unknown"]}],
        "membership": [
            {"unit_id": row["unit_id"], "source_sha256": row["source_sha256"],
             "membership": {
                 "site": "s1" if i < 4 else ("s2" if i < 7 else "unknown"),
                 "language": "l1" if i % 2 == 0 else "l2"}}
            for i, row in enumerate(frame)],
        "minimum_sampled_units": 2, "minimum_resolved_units": 2,
        "residual_ceiling_basis_points": 1000,
    }
    locked = groups.freeze(plan, plan["sha256"], pred, pred["sha256"], settings)
    probability, discovery = audit._selection(draw["payload"])
    source = {r["unit_id"]: r["source_sha256"] for r in frame}
    reviews = [{"unit_id": u, "reviewer_id": who,
                "source_sha256": source[u], "draw_sha256": draw["sha256"],
                "label": "event" if u == "u0" else "non_event",
                "duration_seconds": 30}
               for u in sorted(probability | discovery) for who in ("a", "b")]
    return (plan, plan["sha256"], draw, draw["sha256"], pred, pred["sha256"],
            locked, locked["sha256"]), settings, reviews


def test_census_subgroup_denominators_and_sparse_coverage():
    args, _, reviews = inputs()
    report = groups.analyze(*args, reviews)
    out = report["payload"]
    rows = {(r["dimension_id"], r["level"]): r for r in out["groups"]}
    assert out["simultaneous_one_sided_test_count"] == 2 * 7 * 2 * 3
    assert frac(out["per_test_alpha"]) == Fraction(1, 20 * 84)
    for dimension in ("site", "language"):
        assert sum(r["population"] for r in rows.values()
                   if r["dimension_id"] == dimension) == 8
        assert sum(r["probability_sampled"] for r in rows.values()
                   if r["dimension_id"] == dimension) == 8
    s1 = rows[("site", "s1")]
    assert s1["population"] == 4
    assert s1["non_event_output_population"] == 4
    assert [frac(x) for x in s1["metrics"][
        "residual_event_rate_among_non_event_outputs"]] == [Fraction(1, 4)] * 2
    assert s1["interpretation_status"] == "arithmetic_lower_bound_above_ceiling"
    s2 = rows[("site", "s2")]
    assert s2["population"] == 3
    assert s2["interpretation_status"] == "arithmetic_upper_bound_at_or_below_ceiling"
    assert rows[("site", "empty")]["interpretation_status"] == "empty_group"
    assert rows[("site", "unknown")]["interpretation_status"] == (
        "insufficient_group_reference_coverage")
    assert out["unknown_membership_by_dimension"] == [
        {"dimension_id": "language", "population": 0},
        {"dimension_id": "site", "population": 1}]
    assert out["clinical_validation"] is False
    assert groups.verify_report(*args, reviews, report, report["sha256"])


def test_all_unknown_never_supports_favorable_group_comparison():
    args, _, _ = inputs()
    out = groups.analyze(*args, [])["payload"]
    for row in out["groups"]:
        assert not row["interpretation_status"].startswith("arithmetic_")
        if row["non_event_output_population"]:
            assert [frac(x) for x in row["metrics"][
                "residual_event_rate_among_non_event_outputs"]] == [0, 1]


def test_discovery_does_not_change_subgroup_probability_intervals():
    args, _, reviews = inputs(census=False)
    probability, _ = audit._selection(args[2]["payload"])
    prob = [row for row in reviews if row["unit_id"] in probability]
    a = groups.analyze(*args, prob)["payload"]
    b = groups.analyze(*args, reviews)["payload"]
    for left, right in zip(a["groups"], b["groups"]):
        for x, y in zip(left["categories"], right["categories"]):
            assert x["event_count_range"] == y["event_count_range"]
            assert x["non_event_count_range"] == y["non_event_count_range"]
    assert b["discovery_used_for_probability_inference"] is False


@pytest.mark.parametrize("mutate", [
    lambda d: d["membership"].pop(),
    lambda d: d["membership"].append(copy.deepcopy(d["membership"][0])),
    lambda d: d["membership"][0]["membership"].pop("site"),
    lambda d: d["membership"][0]["membership"].update(site="undeclared"),
    lambda d: d["membership"][0].update(source_sha256="0" * 64),
    lambda d: d["dimensions"][0]["levels"].remove("unknown"),
    lambda d: d["dimensions"][0]["levels"].append("s1"),
    lambda d: d.update(minimum_sampled_units=True),
    lambda d: d.update(minimum_resolved_units=3),
])
def test_bad_subgroup_spec_rejected(mutate):
    args, settings, _ = inputs()
    mutate(settings)
    with pytest.raises(audit.AuditError):
        groups.freeze(*args[:2], *args[4:6], settings)


def test_resealed_plan_and_report_rejected():
    args, _, reviews = inputs()
    plan = copy.deepcopy(args[6]["payload"])
    plan["decision_grade"] = True
    forged = audit._seal(groups.PLAN_SCHEMA, plan)
    with pytest.raises(audit.AuditError):
        groups.analyze(*args[:6], forged, forged["sha256"], reviews)
    report = groups.analyze(*args, reviews)
    payload = copy.deepcopy(report["payload"])
    payload["deployment_authorized"] = True
    forged = audit._seal(groups.REPORT_SCHEMA, payload)
    with pytest.raises(audit.AuditError):
        groups.verify_report(*args, reviews, forged, forged["sha256"])
