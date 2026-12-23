"""Multiple-endpoint family multiplicity and replay contracts."""
import copy
import hashlib
from fractions import Fraction

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_inference_family as family
from caeval import oversight_model_assisted as assisted
from caeval import oversight_sequential as sequential

SEED = "93" * 32


def digest(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def make_base(endpoint, *, alpha=100, sample=4):
    return audit.freeze({
        "study_id": "multi-endpoint",
        "scope_sha256": digest("scope-" + endpoint),
        "endpoint_id": endpoint,
        "frame": [{"unit_id": "u%d" % i,
                   "source_sha256": digest("source-%d" % i),
                   "stratum_id": "all", "priority": i,
                   "estimated_review_seconds": 30} for i in range(4)],
        "strata": [{"stratum_id": "all", "sample_size": sample}],
        "discovery_budget": 0,
        "seed_commitment": audit.seed_commitment(SEED),
        "alpha_basis_points": alpha,
        "ceiling_basis_points": 2500,
        "primary_reviewers": ["p1", "p2"], "adjudicator": "p3",
    })


def member(key, base, method="fixed", protocol=None):
    return {
        "member_id": key, "method": method, "plan": base,
        "plan_sha256": base["sha256"], "protocol": protocol,
        "protocol_sha256": protocol["sha256"] if protocol else None,
    }


def row_input(definition, *, status="available", events=(), completed=True):
    key, base, method = [definition[k] for k in ("member_id", "plan", "method")]
    raw = {"member_id": key, "status": status, "draw": None,
           "draw_sha256": None, "reviews": None, "schedule": None,
           "schedule_sha256": None, "snapshots": None}
    if status == "not_started":
        return raw
    draw = audit.draw(base, base["sha256"], SEED)
    raw.update(draw=draw, draw_sha256=draw["sha256"])
    selected, _ = audit._selection(draw["payload"])
    reviews = [{"unit_id": item["unit_id"],
                "source_sha256": item["source_sha256"],
                "reviewer_id": reader, "draw_sha256": draw["sha256"],
                "label": "event" if item["unit_id"] in events else "non_event",
                "duration_seconds": 20}
               for item in base["payload"]["frame"] if item["unit_id"] in selected
               for reader in ("p1", "p2")]
    if method != "sequential":
        raw["reviews"] = reviews
        return raw
    protocol = definition["protocol"]
    schedule = sequential.schedule(base, base["sha256"], draw, draw["sha256"],
                                   protocol, protocol["sha256"])
    raw.update(schedule=schedule, schedule_sha256=schedule["sha256"])
    snapshots = []
    for look in schedule["payload"]["looks"]:
        ids = {u for r in look["strata"] for u in r["unit_ids"]}
        snapshots.append({"look": look["look"],
                          "reviews": [r for r in reviews if r["unit_id"] in ids]})
        if not completed:
            break
    raw["snapshots"] = snapshots
    return raw


def fixture():
    x = make_base("severe-harm")
    y = make_base("unnecessary-escalation")
    z = make_base("delay")
    zprotocol = assisted.freeze(z, z["sha256"], {
        "auxiliary_sha256": digest("proxy"),
        "rows": [{"unit_id": r["unit_id"], "source_sha256": r["source_sha256"],
                  "score_bp": 5000} for r in z["payload"]["frame"]],
        "band_boundaries_bp": [5000], "missing_fallback_bp": 5000,
        "direct_alpha_bp": 30, "difference_alpha_bp": 30,
        "poststratified_alpha_bp": 40,
    })
    seq = sequential.freeze(y, y["sha256"], [
        {"alpha_basis_points": 20,
         "strata": [{"stratum_id": "all", "sample_size": 2}]},
        {"alpha_basis_points": 60,
         "strata": [{"stratum_id": "all", "sample_size": 4}]},
    ])
    members = [member("x", x), member("y", y, "sequential", seq),
               member("z", z, "model_assisted", zprotocol)]
    spec = {"family_id": "primary-safety-endpoints",
            "purpose_sha256": digest("purpose"),
            "family_alpha_basis_points": 300,
            "member_ids": ["z", "x", "y"]}
    frozen = family.freeze(spec, members)
    return spec, members, frozen


def ratio(v):
    return Fraction(v["numerator"], v["denominator"])


def test_family_complete_roster_and_joint_allocation():
    spec, members, locked = fixture()
    assert locked["payload"]["allocated_alpha_basis_points"] == 280
    assert locked["payload"]["unallocated_alpha_basis_points"] == 20
    assert family.freeze(spec, list(reversed(members))) == locked
    inputs = [row_input(m, events=("u0",)) for m in members]
    report = family.analyze(locked, locked["sha256"], members, inputs)
    out = report["payload"]
    assert out["member_count"] == 3 and out["available_member_count"] == 3
    assert ratio(out["family_alpha"]) == Fraction(3, 100)
    assert ratio(out["allocated_alpha"]) == Fraction(7, 250)
    assert out["arithmetic_family_status"] == (
        "all_members_arithmetic_bounds_at_or_below_respective_ceilings")
    assert out["pooled_patient_denominator"] is None
    assert not out["member_independence_claimed"]
    assert not out["deployment_authorized"]
    for row in out["complete_member_inventory"]:
        assert ratio(row["upper_rate"]) == Fraction(1, 4)
    assert family.verify_report(locked, locked["sha256"], members, inputs,
                                report, report["sha256"])
    assert report == family.analyze(locked, locked["sha256"],
                                    list(reversed(members)), list(reversed(inputs)))


def test_family_not_started_remains_visible_and_blocks_completion():
    _, members, locked = fixture()
    inputs = [row_input(m, status="not_started" if m["member_id"] == "z"
                        else "available") for m in members]
    out = family.analyze(locked, locked["sha256"], members, inputs)["payload"]
    assert out["available_member_count"] == 2
    assert out["arithmetic_family_status"] == "family_incomplete"
    assert out["complete_member_inventory"][-1]["arithmetic_status"] == "not_assessed"
    assert out["restricted_member_reports"][-1]["report"] is None
    with pytest.raises(audit.AuditError):
        family.analyze(locked, locked["sha256"], members, inputs[:-1])


def test_family_does_not_hide_unfavorable_or_interim_member():
    _, members, locked = fixture()
    inputs = [row_input(m, events=("u0", "u1") if m["member_id"] == "x"
                        else ()) for m in members]
    out = family.analyze(locked, locked["sha256"], members, inputs)["payload"]
    assert out["arithmetic_family_status"] == (
        "at_least_one_member_has_known_events_above_ceiling")
    inputs = [row_input(m, completed=m["member_id"] != "y") for m in members]
    out = family.analyze(locked, locked["sha256"], members, inputs)["payload"]
    y = next(r for r in out["complete_member_inventory"] if r["member_id"] == "y")
    assert not y["all_planned_looks_completed"]
    assert out["arithmetic_family_status"] != (
        "all_members_arithmetic_bounds_at_or_below_respective_ceilings")


def test_family_alpha_overbudget_and_duplicate_analysis_rejected():
    spec, members, _ = fixture()
    changed = dict(spec, family_alpha_basis_points=279)
    with pytest.raises(audit.AuditError, match="alpha"):
        family.freeze(changed, members)
    other = copy.deepcopy(members[0])
    other["member_id"] = "z"
    with pytest.raises(audit.AuditError, match="duplicate analysis"):
        family.freeze(spec, [members[0], members[1], other])


def test_member_cannot_hide_report_data_behind_not_started():
    _, members, locked = fixture()
    inputs = [row_input(m) for m in members]
    inputs[0]["status"] = "not_started"
    with pytest.raises(audit.AuditError):
        family.analyze(locked, locked["sha256"], members, inputs)


def test_family_reseal_and_member_plan_changes_rejected():
    _, members, locked = fixture()
    inputs = [row_input(m) for m in members]
    report = family.analyze(locked, locked["sha256"], members, inputs)
    p = copy.deepcopy(report["payload"])
    p["deployment_authorized"] = True
    forged = audit._seal(family.REPORT_SCHEMA, p)
    with pytest.raises(audit.AuditError, match="replay"):
        family.verify_report(locked, locked["sha256"], members, inputs,
                             forged, forged["sha256"])
    modified = copy.deepcopy(members)
    modified[0] = member("x", make_base("different-endpoint"))
    with pytest.raises(audit.AuditError, match="replay"):
        family.analyze(locked, locked["sha256"], modified, inputs)


def test_family_no_shared_evidence_as_independent_replication():
    _, members, locked = fixture()
    # The same eligible source IDs occur in different endpoint plans.
    ids = [{r["unit_id"] for r in m["plan"]["payload"]["frame"]} for m in members]
    assert ids[0] == ids[1] == ids[2]
    report = family.analyze(locked, locked["sha256"], members,
                            [row_input(m) for m in members])["payload"]
    assert report["pooled_patient_denominator"] is None
    assert report["member_independence_claimed"] is False
