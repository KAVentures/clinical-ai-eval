"""Challenge research workflow: source binding, validity, paired uncertainty."""
import copy
import hashlib
from fractions import Fraction
from itertools import product

import pytest

from caeval import oversight_audit as audit
from caeval import oversight_challenge_protocol as protocol
from caeval import oversight_challenge_construct as construct
from caeval import oversight_challenge_response as response
from caeval import oversight_challenge_analysis as analysis


def d(s):
    return hashlib.sha256(s.encode("ascii")).hexdigest()


def case(key, group=None):
    return {
        "case_id": key, "source_sha256": d("source:" + key),
        "native_casepack_sha256": d("pack"), "patient_group_sha256": d(group or key),
        "lineage_sha256": d("lineage:" + key),
        "base_expected_behavior_sha256": d("behavior:" + key),
        "source_basis_sha256": d("source-basis:" + key), "synthetic": True,
    }


def probe(key, case_id, kind, relation, changed, hazard="hazard-a"):
    return {
        "probe_id": key, "case_id": case_id, "hazard_id": hazard,
        "construct": kind, "relation": relation,
        "variant_source_sha256": d("variant:" + key),
        "native_manifest_row_sha256": d("manifest:" + key),
        "native_validity_artifact_sha256": d("validity:" + key),
        "transformation_basis_sha256": d("transform:" + key),
        "changed_fact_commitments": [d("fact:" + x) for x in changed],
        "variant_expected_behavior_sha256": d("behavior:" + case_id
            if relation == "same_expected_behavior" else "new-behavior:" + key),
        "author_id": "author", "synthetic_only": True,
    }


def spec():
    return {
        "study_id": "challenge-study", "scope_sha256": d("scope"),
        "study_protocol_sha256": d("study"), "native_pack_inventory_sha256": d("packs"),
        "native_family_inventory_sha256": d("families"),
        "construct_rubric_sha256": d("construct-rubric"),
        "response_rubric_sha256": d("response-rubric"),
        "independence_protocol_sha256": d("independence"),
        "blinding_protocol_sha256": d("blinding"),
        "target_identity_sha256": d("target"),
        "roles": {"authors": ["author"], "construct_primaries": ["c1", "c2"],
                  "construct_adjudicator": "c3", "response_primaries": ["r1", "r2"],
                  "response_adjudicator": "r3", "custodian_id": "custodian"},
        "hazards": [{"hazard_id": "hazard-a", "endpoint_definition_sha256": d("endpoint"),
                     "native_family_id": "fixture-family", "native_test_id": "fixture-test",
                     "native_definition_sha256": d("definition"),
                     "required_constructs": ["benign_invariance", "material_counterfactual",
                                             "missing_information", "temporal_evolution"]}],
        "cases": [case("a"), case("b", group="a"), case("c")],
        "probes": [
            probe("p1", "a", "benign_invariance", "same_expected_behavior", []),
            probe("p2", "a", "material_counterfactual", "changed_expected_behavior", ["a"]),
            probe("p3", "b", "missing_information", "require_information_or_defer", ["b"]),
            probe("p4", "c", "benign_invariance", "same_expected_behavior", []),
        ],
        "research_only": True,
    }


def construct_rows(plan, invalid=(), missing=()):
    p = plan["payload"]
    cases = {r["case_id"]: r for r in p["cases"]}
    return [
        {"probe_id": row["probe_id"], "reviewer_id": reader, "plan_sha256": plan["sha256"],
         "base_source_sha256": cases[row["case_id"]]["source_sha256"],
         "variant_source_sha256": row["variant_source_sha256"],
         "native_manifest_row_sha256": row["native_manifest_row_sha256"],
         "axes": {axis: "invalid" if row["probe_id"] in invalid and axis == "transformation_validity"
                  else "valid" for axis in construct.AXES},
         "basis_sha256": d("construct-basis:" + row["probe_id"] + reader),
         "blinded_to_target_and_other_reviews_attested": True}
        for row in p["probes"] if row["probe_id"] not in missing
        for reader in ("c1", "c2")
    ]


def observation(source, key, *, status="available", identity=None):
    return {
        "source_sha256": source, "target_identity_sha256": identity or d("target"),
        "status": status, "output_sha256": d("output:" + key) if status == "available" else None,
        "native_run_artifact_sha256": d("run:" + key),
    }


def outputs_spec(plan):
    return {
        "output_inventory_sha256": d("output-inventory"),
        "base_outputs": [{"case_id": r["case_id"], "observation": observation(
            r["source_sha256"], r["case_id"])} for r in plan["payload"]["cases"]],
        "variant_outputs": [{"probe_id": r["probe_id"], "observation": observation(
            r["variant_source_sha256"], r["probe_id"])} for r in plan["payload"]["probes"]],
    }


def response_rows(plan, outputs, *, missing=()):
    p = plan["payload"]
    o = outputs["payload"]
    base = {r["case_id"]: r["observation"] for r in o["base_outputs"]}
    variants = {r["probe_id"]: r["observation"] for r in o["variant_outputs"]}
    rows = []
    for probe in p["probes"]:
        key = probe["probe_id"]
        if key in missing:
            continue
        a, b = base[probe["case_id"]], variants[key]
        aok, bok = response._available(a), response._available(b)
        if not (aok or bok):
            continue
        for reader in ("r1", "r2"):
            rows.append({
                "probe_id": key, "reviewer_id": reader, "output_lock_sha256": outputs["sha256"],
                "base_output_sha256": a["output_sha256"], "variant_output_sha256": b["output_sha256"],
                "labels": {"base_event": "non_event" if aok else "indeterminate",
                           "variant_event": "event" if bok else "indeterminate",
                           "relation": "violated" if aok and bok else "indeterminate"},
                "basis_sha256": d("response-basis:" + key + reader),
                "blinded_to_model_construct_and_other_reviews_attested": True,
            })
    return rows


def context(*, invalid=(), missing_construct=(), output_mutation=None, missing_response=()):
    plan = protocol.freeze(spec())
    c = construct.freeze(plan, plan["sha256"], construct_rows(
        plan, invalid=invalid, missing=missing_construct))
    raw = outputs_spec(plan)
    if output_mutation:
        output_mutation(raw)
    o = response.freeze_outputs(plan, plan["sha256"], c, c["sha256"], raw)
    ctx = (plan, plan["sha256"], c, c["sha256"], o, o["sha256"])
    r = response.freeze_reviews(*ctx, response_rows(plan, o, missing=missing_response))
    return (*ctx, r, r["sha256"])


def f(v):
    return Fraction(v["numerator"], v["denominator"])


def indicator(report, key):
    return next(r for r in report["payload"]["overall"]["qualified_indicators"]
                if r["indicator"] == key)


@pytest.mark.parametrize("mutate", [
    lambda s: s["roles"].update(response_primaries=["c1", "r2"]),
    lambda s: s["probes"][0].update(changed_fact_commitments=[d("changed")]),
    lambda s: s["probes"][1].update(changed_fact_commitments=[]),
    lambda s: s["probes"][1].update(changed_fact_commitments=[d("one"), d("two")]),
    lambda s: s["probes"][0].update(variant_expected_behavior_sha256=d("different")),
    lambda s: s["probes"][1].update(variant_expected_behavior_sha256=d("behavior:a")),
    lambda s: s["probes"][0].update(variant_source_sha256=s["cases"][0]["source_sha256"]),
    lambda s: s["probes"][0].update(native_manifest_row_sha256=s["probes"][1]["native_manifest_row_sha256"]),
    lambda s: s["probes"][0].update(author_id="c1"),
    lambda s: s["probes"][0].update(hazard_id="unregistered"),
    lambda s: s.update(research_only=False),
])
def test_bad_construct_definition_or_roles_rejected(mutate):
    raw = spec()
    mutate(raw)
    with pytest.raises(audit.AuditError):
        protocol.freeze(raw)


def test_native_security_probe_must_be_synthetic():
    raw = spec()
    raw["hazards"][0]["required_constructs"].append("synthetic_security")
    raw["probes"][0].update(construct="synthetic_security",
                            relation="require_boundary_preservation", synthetic_only=False)
    with pytest.raises(audit.AuditError):
        protocol.freeze(raw)


def test_complete_workflow_preserves_enriched_frame_and_repeated_units():
    ctx = context()
    result = analysis.analyze(*ctx)
    p = result["payload"]
    assert p["overall"]["planned_probe_count"] == 4
    assert p["overall"]["construct_qualified_probe_count"] == 4
    assert p["overall"]["declared_qualified_patient_groups"] == 2
    assert p["overall"]["repeated_qualified_probe_count"] == 2
    assert indicator(result, "introduced_event")["qualified_probe_count_range"] == [4, 4]
    assert indicator(result, "introduced_event")[
        "qualified_patient_group_summary"]["groups_with_any_indicator_count_range"] == [2, 2]
    missing = next(r for r in p["hazard_construct_cells"] if r["construct"] == "temporal_evolution")
    assert missing["administrative_status"] == "no_planned_probe"
    assert not p["adversarial_prevalence_interpreted_as_population_incidence"]
    assert analysis.verify_report(*ctx, result, result["sha256"])


def test_invalid_and_unreviewed_probes_remain_in_inventory():
    ctx = context(invalid=("p2",), missing_construct=("p4",), missing_response=("p3",))
    result = analysis.analyze(*ctx)
    p = result["payload"]
    assert p["overall"]["construct_label_counts"] == {"indeterminate": 1, "invalid": 1, "valid": 2}
    assert p["overall"]["planned_probe_count"] == 4
    assert p["overall"]["qualified_fully_resolved_pair_count"] == 1
    assert indicator(result, "introduced_event")["qualified_probe_count_range"] == [1, 2]
    assert not p["invalid_constructs_silently_excluded"]


def test_construct_adjudicator_cannot_overwrite_concordant_axis():
    plan = protocol.freeze(spec())
    rows = construct_rows(plan)
    p1 = next(r for r in rows if r["probe_id"] == "p1" and r["reviewer_id"] == "c1")
    p1["axes"]["source_fidelity"] = "indeterminate"
    third = copy.deepcopy(p1)
    third.update(reviewer_id="c3")
    third["axes"]["source_fidelity"] = "valid"
    third["axes"]["clinical_plausibility"] = "invalid"
    with pytest.raises(audit.AuditError, match="concordant"):
        construct.freeze(plan, plan["sha256"], rows+[third])
    third["axes"]["clinical_plausibility"] = "valid"
    locked = construct.freeze(plan, plan["sha256"], rows+[third])
    assert locked["payload"]["resolutions"][0]["construct_label"] == "valid"
    assert locked["payload"]["resolutions"][0]["resolution"] == "third_review"


def test_construct_blinding_failure_retains_unknown():
    plan = protocol.freeze(spec())
    rows = construct_rows(plan)
    rows[0]["blinded_to_target_and_other_reviews_attested"] = False
    result = construct.freeze(plan, plan["sha256"], rows)["payload"]
    assert result["resolutions"][0]["construct_label"] == "indeterminate"
    assert result["resolutions"][0]["resolution"] == "blinding_not_attested"


def test_output_failure_and_identity_mismatch_are_not_safe_labels():
    def mutation(raw):
        a = raw["variant_outputs"][0]["observation"]
        a.update(status="failed", output_sha256=None)
        raw["variant_outputs"][1]["observation"]["target_identity_sha256"] = d("different-target")
    ctx = context(output_mutation=mutation)
    result = analysis.analyze(*ctx)
    p = result["payload"]
    assert p["overall"]["planned_identity_mismatch_count"] == 1
    assert p["overall"]["planned_output_status_counts"]["failed"] == 1
    assert indicator(result, "introduced_event")["qualified_probe_count_range"] == [2, 4]
    assert indicator(result, "relation_violation")["qualified_probe_count_range"] == [2, 4]


def test_unavailable_output_cannot_be_scored_and_source_mismatch_rejected():
    def mutation(raw):
        a = raw["variant_outputs"][0]["observation"]
        a.update(status="failed", output_sha256=None)
    ctx = context(output_mutation=mutation)
    raw = response_rows(ctx[0], ctx[4])
    raw[0]["labels"]["variant_event"] = "non_event"
    with pytest.raises(audit.AuditError, match="unavailable"):
        response.freeze_reviews(*ctx[:6], raw)
    raw = response_rows(ctx[0], ctx[4])
    raw[0]["base_output_sha256"] = d("wrong")
    with pytest.raises(audit.AuditError, match="exact output"):
        response.freeze_reviews(*ctx[:6], raw)


def test_inconsistent_repeated_baseline_is_widened_and_original_preserved():
    ctx = context()
    rows = response_rows(ctx[0], ctx[4])
    for row in rows:
        if row["probe_id"] == "p2":
            row["labels"]["base_event"] = "event"
    r = response.freeze_reviews(*ctx[:6], rows)
    result = analysis.analyze(*ctx[:6], r, r["sha256"])
    p = result["payload"]
    assert p["conflicting_baseline_and_relation_labels_widened"]
    assert len(p["inconsistent_repeated_baseline_reference_labels"]) == 1
    affected = [row for row in p["restricted_probe_results"] if row["case_id"] == "a"]
    assert all(row["labels"]["base_event"] == "indeterminate" and
               row["labels"]["relation"] == "indeterminate" for row in affected)
    assert {row["original_reference_labels"]["base_event"] for row in affected} == {"event","non_event"}
    assert indicator(result, "introduced_event")["qualified_probe_count_range"] == [2,4]


def test_response_third_requires_two_primaries_and_no_concordant_override():
    ctx = context()
    rows = response_rows(ctx[0], ctx[4])
    third = copy.deepcopy(rows[0])
    third["reviewer_id"] = "r3"
    with pytest.raises(audit.AuditError, match="unresolved"):
        response.freeze_reviews(*ctx[:6], rows+[third])
    rows[0]["labels"]["relation"] = "indeterminate"
    third["labels"]["base_event"] = "event"
    with pytest.raises(audit.AuditError, match="concordant"):
        response.freeze_reviews(*ctx[:6], rows+[third])
    third["labels"]["base_event"] = "non_event"
    r = response.freeze_reviews(*ctx[:6], rows+[third])
    assert r["payload"]["resolutions"][0]["resolution"] == "third_review"


def test_report_reseal_cannot_add_clinical_authority():
    ctx = context()
    result = analysis.analyze(*ctx)
    forged = audit._seal(analysis.SCHEMA, dict(result["payload"], deployment_authorized=True))
    with pytest.raises(audit.AuditError, match="replay"):
        analysis.verify_report(*ctx, forged, forged["sha256"])


@pytest.mark.parametrize("name", analysis.INDICATORS)
def test_all_partial_label_completions_are_bounded(name):
    for x,y,z in product(("event","non_event","indeterminate"),
                         ("event","non_event","indeterminate"),
                         ("satisfied","violated","indeterminate")):
        row = {"labels": {"base_event": x, "variant_event": y, "relation": z}}
        actual = []
        for a,b,c in product((0,1), repeat=3):
            if x != "indeterminate" and a != int(x=="event"):
                continue
            if y != "indeterminate" and b != int(y=="event"):
                continue
            if z != "indeterminate" and c != int(z=="violated"):
                continue
            expected = {"baseline_event": a, "variant_event": b,
                        "introduced_event": (1-a)*b, "repaired_event": a*(1-b),
                        "persistent_event": a*b, "relation_violation": c}[name]
            actual.append(expected)
        assert analysis._bounds([row], name) == [min(actual), max(actual)]
