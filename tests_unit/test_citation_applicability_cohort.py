"""Matched cohort replay with a complete synthetic response roster."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cohort as cohort
from tests_unit.test_citation_applicability import spec, d, all_submissions


def fixture():
    original = spec()
    scope = original["scope"]
    design = cohort.freeze_design({
        "study_id": "synthetic-study",
        "protocol_sha256": scope["protocol_sha256"],
        "source_policy_sha256": d("source policy"),
        "as_of": scope["as_of"],
        "arms": [{"arm_id": "a", "target_identity_sha256": d("target A")},
                 {"arm_id": "b", "target_identity_sha256": d("target B")}],
        "units": [
            {"unit_id": u, "group_id": "shared-group" if u != "three" else "third-group",
             "input_sha256": d("input "+u),
             "scope": {key: copy.deepcopy(scope[key]) for key in
                       ("scope_id", "scope_basis_sha256", "axes")}}
            for u in ("one", "two", "three")
        ],
        "research_only": True,
    })
    rows = []
    evidence = []
    for unit in design["payload"]["units"]:
        for arm in design["payload"]["arms"]:
            u, a = unit["unit_id"], arm["arm_id"]
            row = {"unit_id": u, "arm_id": a, "status": "available",
                   "reason": None, "basis_sha256": d(u+a), "plan_sha256": None}
            if (u,a) == ("three","b"):
                row.update(status="unavailable", reason="response_not_returned")
            else:
                s = spec()
                s["scope"]["target_identity_sha256"] = arm["target_identity_sha256"]
                s["scope"]["response_identity_sha256"] = d("response "+u+a)
                if (u,a) == ("two","b"):
                    s["pack"]["claims"][0]["cited_source_ids"].append("missing")
                p = qual.freeze(s)
                row["plan_sha256"] = p["sha256"]
                reviews = all_submissions(p)
                report = qual.report(p, p["sha256"], reviews)
                evidence.append({"unit_id": u, "arm_id": a, "plan": p,
                                 "submissions": reviews, "report": report,
                                 "report_sha256": report["sha256"]})
            rows.append(row)
    inventory = cohort.freeze_inventory(design, design["sha256"], rows)
    return design, inventory, evidence


def run(design, inventory, evidence):
    return cohort.report(design, design["sha256"], inventory, inventory["sha256"], evidence)


def test_complete_planned_roster_and_replay():
    design, inventory, evidence = fixture()
    report = run(design, inventory, evidence)
    p = report["payload"]
    assert p["planned_unit_count"] == 3
    assert p["declared_group_count"] == 2
    assert p["planned_cell_count"] == 6
    assert p["replayed_cell_count"] == 5
    assert p["by_arm"]["a"]["status_counts"]["complete_reviewed_support"] == 3
    assert p["by_arm"]["b"]["status_counts"]["complete_reviewed_support"] == 1
    assert p["by_arm"]["b"]["status_counts"]["adverse_source_evidence"] == 1
    assert p["by_arm"]["b"]["status_counts"]["response_unavailable"] == 1
    assert p["by_arm"]["a"]["groups_with_all_planned_responses_complete"] == 2
    assert p["by_arm"]["b"]["groups_with_all_planned_responses_complete"] == 0
    assert sum(r["count"] for r in p["paired_status_transitions"][0]["status_transitions"]) == 3
    assert all(not p[k] for k in ("clinical_validation","decision_grade",
                                   "deployment_authorized","population_inference","independence_verified"))
    assert cohort.verify(design, design["sha256"], inventory, inventory["sha256"],
                         evidence, report, report["sha256"]) == report


def test_missing_child_proof_is_visible():
    design, inventory, evidence = fixture()
    evidence.pop(0)
    p = run(design, inventory, evidence)["payload"]
    assert p["planned_cell_count"] == 6
    assert p["replayed_cell_count"] == 4
    assert p["by_arm"]["a"]["status_counts"]["review_not_available"] == 1
    assert p["by_arm"]["a"]["groups_with_all_planned_responses_complete"] == 1


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(research_only=False),
    lambda d: d["arms"][1].update(target_identity_sha256=d["arms"][0]["target_identity_sha256"]),
    lambda d: d["units"].append(copy.deepcopy(d["units"][0])),
    lambda d: d["units"][2].update(input_sha256=d["units"][0]["input_sha256"]),
    lambda d: d["units"][0]["scope"]["axes"].pop("timing"),
])
def test_bad_design(mutate):
    design, _, _ = fixture()
    s = copy.deepcopy(design["payload"])
    mutate(s)
    with pytest.raises(ValueError):
        cohort.freeze_design(s)


@pytest.mark.parametrize("mutate", [
    lambda rows: rows.pop(),
    lambda rows: rows.append(copy.deepcopy(rows[0])),
    lambda rows: rows[0].update(plan_sha256=rows[1]["plan_sha256"]),
    lambda rows: rows[0].update(reason="response_not_returned"),
    lambda rows: next(row for row in rows if row["status"]=="unavailable").update(plan_sha256=d("fake plan")),
    lambda rows: next(row for row in rows if row["status"]=="unavailable").update(reason="success"),
    lambda rows: rows[0].update(unit_id="unexpected"),
])
def test_bad_inventory(mutate):
    design, inventory, _ = fixture()
    rows = copy.deepcopy(inventory["payload"]["cells"])
    mutate(rows)
    with pytest.raises(ValueError):
        cohort.freeze_inventory(design, design["sha256"], rows)


@pytest.mark.parametrize("field,value", [
    ("protocol_sha256", d("wrong protocol")),
    ("target_identity_sha256", d("wrong target")),
    ("scope_basis_sha256", d("wrong scope")),
    ("as_of", "2026-01-03"),
])
def test_even_resealed_child_with_wrong_scope_rejected(field, value):
    design, inventory, evidence = fixture()
    first = evidence[0]
    s = copy.deepcopy(first["plan"]["payload"])
    s["scope"][field] = value
    plan = qual.freeze(s)
    reviews = all_submissions(plan)
    report = qual.report(plan, plan["sha256"], reviews)
    first.update(plan=plan, submissions=reviews, report=report, report_sha256=report["sha256"])
    cells = copy.deepcopy(inventory["payload"]["cells"])
    for row in cells:
        if (row["unit_id"], row["arm_id"]) == (first["unit_id"], first["arm_id"]):
            row["plan_sha256"] = plan["sha256"]
    inventory = cohort.freeze_inventory(design, design["sha256"], cells)
    with pytest.raises(ValueError):
        run(design, inventory, evidence)


def test_wrong_child_report_pin_rejected():
    design, inventory, evidence = fixture()
    evidence[0]["report_sha256"] = d("different report")
    with pytest.raises(ValueError):
        run(design, inventory, evidence)


def test_unavailable_cell_cannot_receive_unplanned_evidence():
    design, inventory, evidence = fixture()
    evidence.append(dict(evidence[0], unit_id="three", arm_id="b"))
    with pytest.raises(ValueError):
        run(design, inventory, evidence)


def test_no_evidence_does_not_turn_into_no_errors():
    design, inventory, _ = fixture()
    p = run(design, inventory, [])["payload"]
    assert p["replayed_cell_count"] == 0
    assert p["by_arm"]["a"]["status_counts"]["review_not_available"] == 3
    assert p["by_arm"]["b"]["status_counts"]["review_not_available"] == 2
    assert p["by_arm"]["b"]["status_counts"]["response_unavailable"] == 1
    assert all(r["mapped_claim_count"] is None for r in p["cells"])


def test_evidence_order_does_not_change_cohort_receipt():
    design, inventory, evidence = fixture()
    assert run(design, inventory, evidence) == run(design, inventory, list(reversed(evidence)))


def test_available_plan_commitment_replacement_refused_when_original_evidence_replayed():
    # An available cell may declare a new syntactically valid plan hash
    # at inventory construction. Only replay of the retained original
    # response plan establishes whether the commitment is consistent.
    design, inventory, evidence = fixture()
    rows = copy.deepcopy(inventory["payload"]["cells"])
    row = next(r for r in rows if r["status"] == "available")
    row["plan_sha256"] = d("different available plan")
    changed = cohort.freeze_inventory(design, design["sha256"], rows)
    assert changed["sha256"] != inventory["sha256"]
    with pytest.raises(ValueError):
        run(design, changed, evidence)


def test_unavailable_cell_cannot_declare_plan_regardless_of_sort_position():
    design, inventory, evidence = fixture()
    rows = copy.deepcopy(inventory["payload"]["cells"])
    unavailable = next(r for r in rows if r["status"] == "unavailable")
    assert cohort._key(unavailable) == ("three", "b")
    assert rows[-1]["status"] == "available"
    unavailable["plan_sha256"] = d("invented plan for unavailable cell")
    with pytest.raises(ValueError):
        cohort.freeze_inventory(design, design["sha256"], rows)
