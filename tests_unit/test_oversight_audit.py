"""Synthetic audit contract tests; these do not validate clinical practice."""
import copy
import hashlib
from fractions import Fraction

import pytest

from caeval import oversight_audit as audit

SEED = "42" * 32
OTHER_SEED = "43" * 32


def digest(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def spec():
    return {
        "study_id": "synthetic-study",
        "scope_sha256": digest("scope-and-protocol"),
        "endpoint_id": "serious-event",
        "frame": [{"unit_id": "u%02d" % i,
                   "source_sha256": digest("source-%d" % i),
                   "stratum_id": "large" if i < 10 else "small",
                   "priority": i * 100,
                   "estimated_review_seconds": 60 + i}
                  for i in range(14)],
        "strata": [{"stratum_id": "large", "sample_size": 4},
                   {"stratum_id": "small", "sample_size": 2}],
        "discovery_budget": 3,
        "seed_commitment": audit.seed_commitment(SEED),
        "alpha_basis_points": 500,
        "ceiling_basis_points": 1000,
        "primary_reviewers": ["reader-b", "reader-a"],
        "adjudicator": "reader-c",
    }


def locked(document=None):
    plan = audit.freeze(spec() if document is None else document)
    draw = audit.draw(plan, plan["sha256"], SEED)
    return plan, plan["sha256"], draw, draw["sha256"]


def selections(args):
    payload = args[2]["payload"]
    return ({u for row in payload["audit"] for u in row["unit_ids"]},
            set(payload["discovery_unit_ids"]))


def record(args, unit, reviewer, label, seconds=100):
    frame = {row["unit_id"]: row for row in args[0]["payload"]["frame"]}
    return {"unit_id": unit, "reviewer_id": reviewer,
            "source_sha256": frame[unit]["source_sha256"],
            "draw_sha256": args[3], "label": label,
            "duration_seconds": seconds}


def both(args, unit, label):
    return [record(args, unit, reviewer, label)
            for reviewer in ("reader-a", "reader-b")]


def ratio(value):
    return Fraction(value["numerator"], value["denominator"])


def test_deterministic_normalized_freeze_and_draw():
    original = spec()
    reversed_spec = copy.deepcopy(original)
    reversed_spec["frame"].reverse()
    reversed_spec["strata"].reverse()
    reversed_spec["primary_reviewers"].reverse()
    assert locked(original) == locked(reversed_spec)


def test_audit_draw_is_disjoint_and_protects_every_stratum():
    args = locked()
    random, discovery = selections(args)
    assert len(random) == 6 and len(discovery) == 3
    assert not random & discovery
    assert args[2]["payload"]["selected_count"] == 9
    for row in args[2]["payload"]["audit"]:
        assert len(row["unit_ids"]) == row["sample_size"]
        assert ratio(row["inclusion_probability"]) == Fraction(
            row["sample_size"], row["population"])
    frame = args[0]["payload"]["frame"]
    expected = sorted((r for r in frame if r["unit_id"] not in random),
                      key=lambda r: (-r["priority"], r["unit_id"]))[:3]
    assert args[2]["payload"]["discovery_unit_ids"] == [
        r["unit_id"] for r in expected]


def test_wrong_seed_and_stale_plan_refused():
    plan, plan_sha, _, _ = locked()
    with pytest.raises(audit.AuditError, match="commitment"):
        audit.draw(plan, plan_sha, OTHER_SEED)
    with pytest.raises(audit.AuditError, match="pinned"):
        audit.draw(plan, "0" * 64, SEED)
    modified = copy.deepcopy(plan)
    modified["payload"]["frame"][0]["priority"] = 9999
    with pytest.raises(audit.AuditError, match="integrity"):
        audit.draw(modified, plan_sha, SEED)


def test_draw_reseal_does_not_make_selection_valid():
    plan, sha, receipt, _ = locked()
    changed = copy.deepcopy(receipt["payload"])
    changed["discovery_unit_ids"].reverse()
    assert changed != receipt["payload"]
    forged = audit._seal(audit.DRAW_SCHEMA, changed)
    with pytest.raises(audit.AuditError, match="replay"):
        audit.verify_draw(plan, sha, forged, forged["sha256"])


@pytest.mark.parametrize("mutate", [
    lambda d: d["frame"].append(copy.deepcopy(d["frame"][0])),
    lambda d: d["frame"][1].update(source_sha256=d["frame"][0]["source_sha256"]),
    lambda d: d["frame"][0].update(priority=True),
    lambda d: d["frame"][0].update(unit_id="invalid id"),
    lambda d: d["frame"][0].update(raw_text="not permitted"),
    lambda d: d["strata"].pop(),
    lambda d: d["strata"][0].update(sample_size=0),
    lambda d: d["strata"][0].update(sample_size=11),
    lambda d: d["strata"].append(copy.deepcopy(d["strata"][0])),
    lambda d: d.update(discovery_budget=9),
    lambda d: d.update(primary_reviewers=["reader-a", "reader-a"]),
    lambda d: d.update(adjudicator="reader-a"),
    lambda d: d.update(alpha_basis_points=0),
    lambda d: d.update(ceiling_basis_points=10001),
])
def test_malformed_frozen_protocol_is_rejected(mutate):
    d = spec()
    mutate(d)
    with pytest.raises(audit.AuditError):
        audit.freeze(d)


def test_primary_packets_do_not_reveal_priority_or_queue():
    args = locked()
    a = audit.review_packet(*args, "reader-a")["payload"]
    b = audit.review_packet(*args, "reader-b")["payload"]
    random, discovery = selections(args)
    assert {x["unit_id"] for x in a["assignments"]} == random | discovery
    assert {x["unit_id"] for x in b["assignments"]} == random | discovery
    assert all(set(row) == {"unit_id", "source_sha256"} for row in a["assignments"])
    assert "priority" not in a and "seed_reveal" not in a
    assert a["reviewer_id"] == "reader-a"
    assert audit.review_packet(*args, "reader-c")["payload"]["assignments"] == []
    with pytest.raises(audit.AuditError, match="unknown reviewer"):
        audit.review_packet(*args, "outsider")


def test_completed_primary_packet_excludes_own_existing_record():
    args = locked()
    random, _ = selections(args)
    u = sorted(random)[0]
    reviews = [record(args, u, "reader-a", "event")]
    a = audit.review_packet(*args, "reader-a", reviews)["payload"]
    b = audit.review_packet(*args, "reader-b", reviews)["payload"]
    assert u not in {x["unit_id"] for x in a["assignments"]}
    assert u in {x["unit_id"] for x in b["assignments"]}


def test_adjudicator_requires_two_completed_disputed_primary_reviews():
    args = locked()
    random, _ = selections(args)
    u, v, w = sorted(random)[:3]
    rows = [record(args, u, "reader-a", "event"),
            record(args, u, "reader-b", "non_event"),
            record(args, v, "reader-a", "indeterminate")]
    rows += both(args, w, "event")
    packet = audit.review_packet(*args, "reader-c", rows)["payload"]
    assert [r["unit_id"] for r in packet["assignments"]] == [u]
    rows += [record(args, u, "reader-c", "event")]
    report = audit.analyze(*args, rows)["payload"]
    resolutions = {r["unit_id"]: r for r in report["reference_resolution"]}
    assert resolutions[u]["resolution"] == "third_review"
    assert resolutions[v]["resolution"] == "missing_primary"
    assert resolutions[w]["resolution"] == "concordant_primary"
    for inappropriate in (v, w):
        with pytest.raises(audit.AuditError, match="adjudicator"):
            audit.analyze(*args, rows + [
                record(args, inappropriate, "reader-c", "event")])


def test_indeterminate_adjudication_retained():
    args = locked()
    u = sorted(selections(args)[0])[0]
    rows = both(args, u, "indeterminate") + [
        record(args, u, "reader-c", "indeterminate")]
    result = audit.analyze(*args, rows)["payload"]
    assert result["audit"]["unknown"] == 6
    row = next(r for r in result["reference_resolution"] if r["unit_id"] == u)
    assert row["resolution"] == "indeterminate_adjudication"


def test_discovery_never_changes_probability_inference():
    args = locked()
    random, discovery = selections(args)
    base = [r for unit in random for r in both(args, unit, "non_event")]
    a = audit.analyze(*args, base)["payload"]
    b = audit.analyze(*args, base + [
        r for unit in discovery for r in both(args, unit, "event")])["payload"]
    assert a["finite_frame_inference"] == b["finite_frame_inference"]
    assert b["discovery"]["events"] == 3
    assert b["audit"]["events"] == 0
    assert ratio(b["all_reviewed_units_logical_rate_range"][0]) == Fraction(3, 14)
    assert b["deployment_authorized"] is False
    assert b["decision_grade"] is False


def test_missingness_is_never_complete_case_denominator():
    args = locked()
    empty = audit.analyze(*args, [])["payload"]
    assert empty["audit"]["unknown"] == 6
    assert empty["discovery"]["unknown"] == 3
    assert ratio(empty["finite_frame_inference"]["conservative_upper_rate"]) == 1
    assert empty["finite_frame_inference"]["estimate_if_complete"] is None
    assert empty["arithmetic_ceiling_comparison"] == "upper_bound_above_ceiling"


def test_census_all_resolved_yields_exact_finite_frame_rate_only():
    d = spec()
    d["strata"] = [{"stratum_id": "large", "sample_size": 10},
                   {"stratum_id": "small", "sample_size": 4}]
    d["discovery_budget"] = 0
    args = locked(d)
    random, discovery = selections(args)
    assert len(random) == 14 and not discovery
    event = sorted(random)[0]
    rows = [r for unit in random
            for r in both(args, unit, "event" if unit == event else "non_event")]
    out = audit.analyze(*args, rows)["payload"]
    assert ratio(out["finite_frame_inference"]["conservative_upper_rate"]) == Fraction(1, 14)
    assert ratio(out["finite_frame_inference"]["estimate_if_complete"]) == Fraction(1, 14)
    assert out["clinical_validation"] is False


def test_review_integrity_and_duplicate_refusal():
    args = locked()
    u = sorted(selections(args)[0])[0]
    good = record(args, u, "reader-a", "event")
    for patch in ({"source_sha256": "0" * 64}, {"draw_sha256": "0" * 64},
                  {"reviewer_id": "outsider"}, {"unit_id": "not-assigned"},
                  {"label": "safe"}, {"duration_seconds": True},
                  {"duration_seconds": 0}, {"extra": "source text"}):
        row = dict(good, **patch)
        with pytest.raises(audit.AuditError):
            audit.analyze(*args, [row])
    with pytest.raises(audit.AuditError, match="duplicate"):
        audit.analyze(*args, [good, good])


def test_replay_is_order_independent_and_detects_resealed_report():
    args = locked()
    rows = [r for u in sorted(selections(args)[0]) for r in both(args, u, "event")]
    report = audit.analyze(*args, rows)
    assert report == audit.analyze(*args, list(reversed(rows)))
    assert audit.verify_report(*args, rows, report, report["sha256"])
    altered = copy.deepcopy(report["payload"])
    altered["decision_grade"] = True
    forged = audit._seal(audit.REPORT_SCHEMA, altered)
    with pytest.raises(audit.AuditError, match="replay"):
        audit.verify_report(*args, rows, forged, forged["sha256"])


def test_label_free_budget_comparison_cannot_change_frame():
    plan, sha, _, _ = locked()
    policies = [{"policy_id": "small-budget",
                 "strata": [{"stratum_id": "large", "sample_size": 1},
                            {"stratum_id": "small", "sample_size": 1}],
                 "discovery_budget": 0},
                {"policy_id": "review-all",
                 "strata": [{"stratum_id": "large", "sample_size": 10},
                            {"stratum_id": "small", "sample_size": 4}],
                 "discovery_budget": 0}]
    result = audit.compare_fixed_budgets(plan, sha, SEED, policies)
    assert result["label_free_planning_only"]
    assert result["alternatives"][0]["total_units"] == 2
    assert result["alternatives"][1]["total_units"] == 14
    assert result["alternatives"][0]["primary_review_seconds"] < (
        result["alternatives"][1]["primary_review_seconds"])
    with pytest.raises(audit.AuditError):
        audit.compare_fixed_budgets(plan, sha, SEED, policies * 2)


def test_resealed_type_confusion_is_not_valid_replay():
    plan, sha, receipt, _ = locked()
    payload = copy.deepcopy(receipt["payload"])
    payload["decision_grade"] = 0  # equal to False under Python equality
    forged = audit._seal(audit.DRAW_SCHEMA, payload)
    with pytest.raises(audit.AuditError, match="replay"):
        audit.verify_draw(plan, sha, forged, forged["sha256"])
    args = locked()
    report = audit.analyze(*args, [])
    payload = copy.deepcopy(report["payload"])
    payload["deployment_authorized"] = 0
    forged = audit._seal(audit.REPORT_SCHEMA, payload)
    with pytest.raises(audit.AuditError, match="replay"):
        audit.verify_report(*args, [], forged, forged["sha256"])


def test_known_discovery_events_cannot_be_hidden_by_ceiling_comparison():
    args = locked()
    random, discovery = selections(args)
    rows = [r for unit in random for r in both(args, unit, "non_event")]
    rows += [r for unit in discovery for r in both(args, unit, "event")]
    result = audit.analyze(*args, rows)["payload"]
    assert result["arithmetic_ceiling_comparison"] in (
        "known_events_above_ceiling",
        "known_events_conflict_with_statistical_upper_bound")
