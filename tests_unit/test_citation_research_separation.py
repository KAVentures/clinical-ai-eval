"""Exact split lineage and exposure inventory checks on synthetic cohort units."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_research_separation as sep
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_applicability_cohort import fixture as cohort_fixture


CUTOFF = "2026-02-01"
START = "2026-01-03"


def fixture():
    design, _, _ = cohort_fixture()
    # Units one and two share the same declared group; keep them together.
    units = []
    for row in design["payload"]["units"]:
        ident = row["unit_id"]
        units.append({
            "unit_id": ident,
            "partition": "qualification" if ident == "three" else "development",
            "partition_basis_sha256": d("partition"+ident),
            "lineage": {
                dimension: {"status": "declared_complete",
                            "commitments": [d(dimension+ident)],
                            "basis_sha256": d("lineage"+dimension+ident)}
                for dimension in sep.LINEAGES
            },
        })
    actors = [{"actor_id": ident, "identity_sha256": d("identity"+ident),
               "role": role, "role_basis_sha256": d("role"+role)}
              for ident, role in (("dev","prompt_development"),
                                   ("test","qualification_execution"),
                                   ("reader","reference_review"))]
    spec = {"protocol_sha256": d("protocol"), "lineage_policy_sha256": d("lineage policy"),
            "access_policy_sha256": d("access policy"), "partition_lock_on": "2026-01-01",
            "qualification_not_before": START, "units": units, "actors": actors,
            "research_only": True}
    entries = [
        {"access_id":"a1","actor_id":"dev","unit_id":"one","purpose":"prompt_development",
         "accessed_on":"2026-01-02","evidence_sha256":d("access1")},
        {"access_id":"a2","actor_id":"test","unit_id":"three","purpose":"qualification_execution",
         "accessed_on":START,"evidence_sha256":d("access2")},
        {"access_id":"a3","actor_id":"reader","unit_id":"three","purpose":"reference_review",
         "accessed_on":START,"evidence_sha256":d("access3")},
    ]
    return design, spec, entries


def attest(spec, entries):
    return [{"actor_id": a["actor_id"], "status": "declared_complete",
             "entry_count": sum(e["actor_id"]==a["actor_id"] for e in entries),
             "inventory_sha256": sep.access_inventory_sha256(a["actor_id"], entries),
             "basis_sha256": d("attest"+a["actor_id"]), "through_on": CUTOFF}
            for a in spec["actors"]]


def run(cohort, spec, entries, attestations=None):
    design = sep.freeze(cohort, cohort["sha256"], spec)
    rows = attest(spec, entries) if attestations is None else attestations
    args = (cohort, cohort["sha256"], design, design["sha256"], entries, rows, CUTOFF)
    receipt = sep.report(*args)
    assert sep.verify(*args, receipt, receipt["sha256"]) == receipt
    return receipt["payload"]


def test_complete_declared_inventory_does_not_prove_blinding():
    cohort, spec, entries = fixture()
    p = run(cohort, spec, entries)
    assert p["partition_counts"]["development"] == 2
    assert p["partition_counts"]["qualification"] == 1
    assert p["declared_metadata_checks_clear"]
    assert p["exact_lineage_collision_diagnostics"]["protected_collision_count"] == 0
    for field in ("actual_access_log_completeness_verified", "actual_lineage_independently_verified",
                  "provider_training_contamination_excluded", "reviewer_blinding_verified",
                  "clinical_validation", "decision_grade", "deployment_authorized"):
        assert not p[field]


@pytest.mark.parametrize("dimension", sep.LINEAGES)
def test_cross_split_lineage_overlap_visible(dimension):
    cohort, spec, entries = fixture()
    spec["units"][2]["lineage"][dimension]["commitments"] = list(
        spec["units"][0]["lineage"][dimension]["commitments"])
    p = run(cohort, spec, entries)
    diagnostics = p["exact_lineage_collision_diagnostics"]
    assert diagnostics["protected_collision_count"] == 1
    assert diagnostics["affected_protected_unit_count"] == 1
    assert diagnostics["collision_examples"][0]["dimension"] == dimension
    assert not p["declared_metadata_checks_clear"]
    # The diagnostic never includes the original patient or source hash.
    assert spec["units"][0]["lineage"][dimension]["commitments"][0] not in str(p)


def test_cohort_group_split_detected_without_exact_input_overlap():
    cohort, spec, entries = fixture()
    spec["units"][1]["partition"] = "qualification"
    p = run(cohort, spec, entries)
    assert p["exact_lineage_collision_diagnostics"]["protected_collision_count"] == 1
    assert p["exact_lineage_collision_diagnostics"]["collision_examples"][0]["dimension"] == "cohort_group"


def test_identical_hash_in_different_dimensions_not_conflated():
    cohort, spec, entries = fixture()
    spec["units"][2]["lineage"]["patient"]["commitments"] = list(
        spec["units"][0]["lineage"]["source_document"]["commitments"])
    p = run(cohort, spec, entries)
    assert p["exact_lineage_collision_diagnostics"]["protected_collision_count"] == 0


@pytest.mark.parametrize("dimension",sep.LINEAGES)
def test_unknown_lineage_never_counts_as_complete(dimension):
    cohort, spec, entries = fixture()
    spec["units"][2]["lineage"][dimension].update(status="unknown", commitments=[])
    p = run(cohort, spec, entries)
    assert p["protected_units_with_unknown_lineage"] == 1
    assert p["no_detected_metadata_violation"]
    assert not p["declared_metadata_complete"]
    assert not p["declared_metadata_checks_clear"]


def test_unknown_lineage_with_partial_known_commitments_still_detects_overlap():
    cohort, spec, entries = fixture()
    line = spec["units"][2]["lineage"]["patient"]
    line.update(status="unknown", commitments=spec["units"][0]["lineage"]["patient"]["commitments"])
    p = run(cohort, spec, entries)
    assert p["protected_units_with_unknown_lineage"] == 1
    assert p["exact_lineage_collision_diagnostics"]["protected_collision_count"] == 1


@pytest.mark.parametrize("purpose,partition,allowed", [
    (purpose,partition,(
        purpose=="reference_review" or
        purpose=="construction" and partition=="construction" or
        purpose in ("prompt_development","policy_training") and partition in ("construction","development") or
        purpose=="calibration" and partition=="calibration" or
        purpose=="qualification_execution" and partition=="qualification" or
        purpose=="external_execution" and partition=="external"
    )) for purpose in sep.ACCESS for partition in sep.PARTITIONS
])
def test_explicit_access_matrix(purpose,partition,allowed):
    assert sep._allowed(purpose,partition)==allowed


def test_development_access_to_qualification_is_violation_even_after_lock():
    cohort, spec, entries = fixture()
    entries[0]["unit_id"] = "three"
    entries[0]["accessed_on"] = START
    p = run(cohort, spec, entries)
    assert p["access_violation_counts"] == {"partition_purpose_mismatch":1}
    assert p["protected_units_with_detected_access_violation"] == 1
    assert not p["no_detected_metadata_violation"]


def test_protected_early_access_and_actor_role_mismatch():
    cohort, spec, entries = fixture()
    entries[1].update(accessed_on="2026-01-02", purpose="reference_review")
    p = run(cohort, spec, entries)
    assert p["access_violation_counts"] == {"actor_role_mismatch":1,"protected_access_before_start":1}
    assert p["protected_units_with_detected_access_violation"] == 1


@pytest.mark.parametrize("mode",("absent","incomplete","unknown","stale"))
def test_attestation_coverage_gap(mode):
    cohort, spec, entries = fixture()
    rows = attest(spec, entries)
    if mode=="absent":
        rows.pop(0)
    elif mode=="stale":
        rows[0]["through_on"]="2026-01-10"
    else:
        rows[0]["status"]=mode
    p = run(cohort, spec, entries, rows)
    assert p["actors_with_declared_complete_current_access_inventory"] == 2
    assert not p["declared_metadata_complete"]
    assert not p["declared_metadata_checks_clear"]


@pytest.mark.parametrize("mutate",[
    lambda s:s["units"].pop(),
    lambda s:s["units"].append(copy.deepcopy(s["units"][0])),
    lambda s:s["units"][0].update(partition="unknown"),
    lambda s:s["units"][0]["lineage"].pop("patient"),
    lambda s:s["units"][0]["lineage"]["patient"].update(commitments=[]),
    lambda s:s["units"][0]["lineage"]["patient"].update(status="not_applicable"),
    lambda s:s["units"][0]["lineage"]["patient"]["commitments"].append(
        s["units"][0]["lineage"]["patient"]["commitments"][0]),
    lambda s:s.update(partition_lock_on=START),
    lambda s:s.update(research_only=False),
    lambda s:s["actors"][0].update(identity_sha256=s["actors"][1]["identity_sha256"]),
])
def test_invalid_split_refused(mutate):
    cohort, spec, entries = fixture()
    mutate(spec)
    with pytest.raises(ValueError):
        run(cohort,spec,entries)


@pytest.mark.parametrize("mutate",[
    lambda e:e.append(copy.deepcopy(e[0])),
    lambda e:e[0].update(actor_id="unknown"),
    lambda e:e[0].update(unit_id="unknown"),
    lambda e:e[0].update(accessed_on="2026-02-02"),
    lambda e:e[0].update(purpose="unknown"),
    lambda e:e[0].update(evidence_sha256="bad"),
])
def test_invalid_access_inventory_refused(mutate):
    cohort, spec, entries = fixture()
    mutate(entries)
    with pytest.raises(ValueError):
        run(cohort,spec,entries)


@pytest.mark.parametrize("mutate",[
    lambda a:a[0].update(entry_count=0),
    lambda a:a[0].update(inventory_sha256=d("different inventory")),
    lambda a:a[0].update(through_on="2026-01-01"),
    lambda a:a[0].update(through_on="2026-02-02"),
    lambda a:a.append(copy.deepcopy(a[0])),
])
def test_invalid_attestation_refused(mutate):
    cohort, spec, entries = fixture()
    rows=attest(spec,entries)
    mutate(rows)
    with pytest.raises(ValueError):
        run(cohort,spec,entries,rows)


def test_order_independent_access_inventory():
    cohort,spec,entries=fixture()
    assert run(cohort,spec,entries)==run(cohort,spec,list(reversed(entries)))


def test_resealed_report_cannot_add_blinding_authority():
    cohort,spec,entries=fixture()
    design=sep.freeze(cohort,cohort["sha256"],spec)
    args=(cohort,cohort["sha256"],design,design["sha256"],entries,attest(spec,entries),CUTOFF)
    receipt=sep.report(*args)
    p=copy.deepcopy(receipt["payload"])
    p["reviewer_blinding_verified"]=True
    forged=qual.seal(sep.REPORT,p)
    with pytest.raises(ValueError):
        sep.verify(*args,forged,forged["sha256"])
