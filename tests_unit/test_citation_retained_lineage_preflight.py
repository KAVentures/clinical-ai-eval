"""Reference-free lineage checks must not depend on physician labels."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_supplements as supplement
from caeval import citation_retained_study_bundle as bundle
from caeval import citation_retained_study_bundle_cli as cli
from caeval import citation_retained_study_export as export
from caeval import citation_retained_bundle_lifecycle_cli as mon
from tests_unit.test_citation_retained_study_bundle import prepare
from tests_unit.test_citation_retained_study_bundle_cli import Workspace
from tests_unit.test_citation_retained_wrapped_preflight import reseal
from tests_unit.test_citation_applicability import d


@pytest.fixture(scope="module",params=["matched","protected"])
def native(request):
    common,refs,pin,_=prepare(request.param,selected=["source_lineage"])
    manifest,stage=common[1],common[3]
    payload=stage["payload"]
    return request.param,manifest,stage,payload["lock_receipt"]["payload"],payload["source_lineage"]["payload"]


def check(native,mutate=None):
    scope,_,_,lock,lineage=native
    changed=copy.deepcopy(lineage)
    if mutate is not None:
        mutate(changed)
    return supplement.check_lineage_lock(scope,lock,changed)


def view(payload):
    if "cells" in payload:
        return payload
    return next(row for row in payload["by_partition"] if row["cells"])


def known(payload):
    return next(row for row in view(payload)["cells"] if row["catalog_occurrence_count"] is not None)


def unknown(payload):
    row=next((r for r in view(payload)["cells"] if r["catalog_occurrence_count"] is None),None)
    if row is None:
        pytest.skip("fixture has no unknown catalog")
    return row


def test_native_lineage_matches_reference_free_lock(native):
    assert check(native) is None


def test_lineage_checker_never_requires_original_reference_inputs(native,monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail("unexpected scientific report or reference access")
    monkeypatch.setattr(bundle,"report",forbidden)
    monkeypatch.setattr(cli,"_reference_inputs",forbidden)
    assert check(native) is None


@pytest.mark.parametrize("mutate",[
    lambda p:view(p)["cells"].pop(),
    lambda p:view(p)["cells"].append(copy.deepcopy(view(p)["cells"][0])),
    lambda p:view(p)["cells"].reverse(),
    lambda p:view(p)["cells"][0].update(unit_id="different-unit"),
    lambda p:view(p)["cells"][0].update(arm_id="different-arm"),
    lambda p:view(p)["cells"][0].update(extra=True),
])
def test_reference_free_lineage_roster_drift_refused(native,mutate):
    with pytest.raises(ValueError):
        check(native,mutate)


def test_reference_free_lineage_cannot_rebind_plan_pin(native):
    with pytest.raises(ValueError,match="plan pin differs"):
        check(native,lambda p:known(p).update(plan_sha256=d("different plan")))


def test_reference_free_lineage_cannot_change_response_status(native):
    with pytest.raises(ValueError,match="scope or response status"):
        check(native,lambda p:known(p).update(response_plan_status="response_unavailable"))


def test_reference_free_lineage_cannot_change_partition(native):
    def mutate(p):
        cell=known(p)
        cell["partition"]="development"
    with pytest.raises(ValueError,match="scope or response status"):
        check(native,mutate)


def test_reference_free_lineage_cannot_split_a_unit_across_groups(native):
    def mutate(p):
        first,second=view(p)["cells"][:2]
        assert first["unit_id"]==second["unit_id"]
        second["group_id"]="unrelated-group"
    with pytest.raises(ValueError,match="group"):
        check(native,mutate)


@pytest.mark.parametrize("field,value",[
    ("catalog_occurrence_count",True),
    ("catalog_occurrence_count",-1),
    ("citation_pair_count",None),
    ("missing_catalog_citation_pair_count",99999),
    ("catalog_currency_state_counts",{}),
    ("citation_currency_state_counts",{}),
])
def test_reference_free_lineage_cell_count_validation(native,field,value):
    with pytest.raises(ValueError):
        check(native,lambda p:known(p).update({field:value}))


def test_reference_free_lineage_unknown_catalog_not_converted_to_empty(native):
    with pytest.raises(ValueError,match="unknown detached lineage"):
        check(native,lambda p:unknown(p).update(catalog_occurrence_count=0))


def test_reference_free_lineage_current_source_tasks_must_match_lock(native):
    def mutate(p):
        cell=known(p)
        cell["citation_currency_state_counts"]["current_declared"]+=1
        cell["citation_pair_count"]+=1
    with pytest.raises(ValueError,match="current task count"):
        check(native,mutate)


@pytest.mark.parametrize("field",[
    "planned_response_count","response_plans_with_known_catalog","responses_with_unknown_catalog",
    "citation_pairs_on_known_plans","missing_catalog_citation_pair_count",
    "missing_catalog_cited_identity_count","distinct_declared_source_identity_count",
    "distinct_declared_source_version_count","distinct_exact_source_text_digest_count",
])
def test_reference_free_lineage_summary_denominators(native,field):
    def mutate(p):
        target=view(p)
        target[field]=target["catalog_and_cited_occurrences"]["catalog_occurrence_count"]+100000
    with pytest.raises(ValueError):
        check(native,mutate)


def test_reference_free_lineage_overlap_checks_reuse_existing_native_validator(native):
    def mutate(p):
        target=view(p)
        target["target_arm_overlap"][0]["overlap_establishes_contamination"]=True
    with pytest.raises(ValueError,match="claims contamination"):
        check(native,mutate)


def test_reference_free_lineage_conflict_checks_reuse_existing_native_validator(native):
    def mutate(p):
        target=view(p)
        target["lineage_issues"][0]["affected_key_count"]+=1
    with pytest.raises(ValueError,match="issue count differs"):
        check(native,mutate)


def test_protected_lineage_excluded_cells_must_match_lock(native):
    if native[0]!="protected":
        pytest.skip("protected study only")
    with pytest.raises(ValueError,match="excluded cells"):
        check(native,lambda p:p.update(nonprotected_cells_excluded={}))


def test_protected_lineage_count_must_match_lock(native):
    if native[0]!="protected":
        pytest.skip("protected study only")
    with pytest.raises(ValueError,match="protected denominator"):
        check(native,lambda p:p.update(protected_planned_response_count=99999))


def test_protected_lineage_partitions_cannot_be_duplicated(native):
    if native[0]!="protected":
        pytest.skip("protected study only")
    with pytest.raises(ValueError):
        check(native,lambda p:p["by_partition"].append(copy.deepcopy(p["by_partition"][0])))


def stage_with_changed_lineage(native,mutate):
    _,_,stage,_,_=native
    changed=reseal(stage["payload"]["source_lineage"],mutate)
    return reseal(stage,lambda p:p.update(source_lineage=changed))


@pytest.mark.parametrize("adapter,action",[(cli,"verify-prepared"),(mon,"roster"),(cli,"freeze-attachment")])
def test_pre_reference_cli_rejects_resealed_lineage_before_original_files(native,adapter,action,tmp_path,monkeypatch):
    scope,manifest,_,_,_=native
    changed=stage_with_changed_lineage(native,lambda p:known(p).update(plan_sha256=d("different")))
    ws=Workspace(tmp_path)
    prepared=["--prepared",ws.put("prepared",changed),"--prepared-pin",changed["sha256"]]
    if action=="freeze-attachment":
        args=[*prepared,"--reference-dir","unused"]
        if scope=="protected":
            args.extend(("--separation-pin",d("separation")))
    else:
        args=["--input-dir","unused","--manifest",ws.put("manifest",manifest),
              "--manifest-pin",manifest["sha256"],*prepared]
        if adapter is mon and scope=="protected":
            args.extend(("--partition","qualification"))
    def forbidden(*args,**kwargs):
        pytest.fail("unexpected original input read")
    monkeypatch.setattr(cli,"_pre_inputs",forbidden)
    monkeypatch.setattr(cli,"_reference_inputs",forbidden)
    path=tmp_path/"refused.json"
    assert adapter.main([action,*args,"--out",str(path)])==2
    assert not path.exists()


def test_detached_member_preflight_checks_lineage_without_reference_attachment(native,monkeypatch):
    scope,manifest,stage,_,_=native
    lineage=stage["payload"]["source_lineage"]
    seen={"input_manifest":manifest,"pre_reference_lock":stage["payload"]["lock_receipt"],
          "handoff_design":stage["payload"]["handoff_design"]}
    index={"payload":{"scope":scope}}
    visited=[]
    original=supplement.check_lineage_lock
    def track(*args):
        visited.append(True)
        return original(*args)
    monkeypatch.setattr(supplement,"check_lineage_lock",track)
    export._member_associations(index,"source_lineage",lineage,seen)
    assert visited==[True]
    assert "reference_attachment" not in seen


def test_reference_free_stage_lineage_never_claims_verified_retrieval(native):
    _,_,stage,_,_=native
    changed=reseal(stage["payload"]["source_lineage"],lambda p:p.update(actual_retrieval_verified=True))
    prepared=reseal(stage,lambda p:p.update(source_lineage=changed))
    with pytest.raises(ValueError,match="authority"):
        cli._prepared_payload(prepared,native[0],native[1])
