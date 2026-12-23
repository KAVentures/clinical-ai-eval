"""Historical detached pairs preserve fixed native evidence commitments."""
import copy
from collections import Counter

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_detached_pair as pair
from caeval import citation_retained_detached_aggregates as aggregates
from caeval import citation_retained_study_export as export
from caeval import citation_retained_study_bundle_cli as cli
from caeval import citation_private_directory as private
from tests_unit.test_citation_retained_study_bundle import prepare, snapshot
from tests_unit.test_citation_retained_detached_aggregates import (
    synthetic_bucket, summary, table, route_table, replace_predictions, replace_routes,
)
from tests_unit.test_citation_applicability import d


def native_exports(scope, selected=None):
    common,refs,pin,_=prepare(scope,selected=["source_lineage"] if selected is None else selected)
    a=snapshot(common,dict(refs,evidence=[]),pin)
    b=snapshot(common,refs,pin)
    manifest,prepared=common[1],common[3]
    results=[]
    for s in (a,b):
        files=export._project(manifest,prepared,s["attachment"],s["result"])
        index=export._index(manifest,prepared,s["attachment"],s["result"],files)
        results.append((index,index["sha256"],files))
    return results


@pytest.fixture(scope="module",params=["matched","protected"])
def historical(request):
    return native_exports(request.param)


def inspect(historical):
    return pair.inspect(*historical[0],*historical[1])


def test_actual_historical_exports_share_frozen_evidence(historical):
    receipt=inspect(historical)
    assert pair.verify(*historical[0],*historical[1],receipt,receipt["sha256"])==receipt
    p=receipt["payload"]
    assert p["both_detached_transports_inspected"]
    assert p["fixed_native_receipts_equal"]
    assert p["fixed_aggregate_prediction_and_route_margins_equal"]
    assert p["previous_index_sha256"]==historical[0][1]
    assert p["current_index_sha256"]==historical[1][1]
    assert not p["same_reference_attachment"]
    assert not p["same_study_result"]
    for field in ("individual_predictions_independently_replayed","individual_reference_transitions_reconstructed",
                  "original_bundles_independently_replayed","chronological_order_independently_verified",
                  "qualification_and_external_pooled","previous_reference_superseded",
                  "current_reference_selected_as_truth","actual_provider_execution_verified",
                  "clinical_validation","decision_grade","deployment_authorized"):
        assert not p[field]
    if p["scope"]=="protected":
        assert {v["partition"] for v in p["views"]}=={"qualification","external"}
    else:
        assert len(p["views"])==1 and p["views"][0]["partition"] is None
    for v in p["views"]:
        assert v["overall"]["known_task_roster_response_count"]<=v["planned_response_count"]
        assert sum(a["known_task_roster_response_count"] for a in v["by_arm"])==v["overall"]["known_task_roster_response_count"]


def test_identical_snapshots_remain_identical_without_asserting_actual_chronology(historical):
    a=historical[0]
    p=pair.inspect(*a,*a)["payload"]
    assert p["same_reference_attachment"]
    assert p["same_study_result"]
    assert not p["chronological_order_independently_verified"]
    assert not p["original_bundles_independently_replayed"]


def test_pair_order_is_a_declared_comparison_not_a_timestamp(historical):
    a,b=historical
    forward=pair.inspect(*a,*b)
    reverse=pair.inspect(*b,*a)
    assert forward["sha256"]!=reverse["sha256"]
    assert forward["payload"]["views"]==reverse["payload"]["views"]
    assert reverse["payload"]["previous_index_sha256"]==b[1]
    assert not reverse["payload"]["previous_reference_superseded"]


def test_independent_index_pins_required(historical):
    a,b=historical
    with pytest.raises(ValueError):
        pair.inspect(a[0],"0"*64,a[2],*b)
    with pytest.raises(ValueError):
        pair.inspect(*a,b[0],"0"*64,b[2])


def test_missing_transport_member_refused_before_historical_comparison(historical):
    a,b=historical
    changed=dict(b[2])
    del changed["original_report"]
    with pytest.raises(ValueError):
        pair.inspect(*a,b[0],b[1],changed)


@pytest.mark.parametrize("field",["clinical_validation","individual_predictions_independently_replayed",
                                  "original_bundles_independently_replayed","current_reference_selected_as_truth"])
def test_historical_receipt_cannot_claim_unestablished_authority(historical,field):
    result=inspect(historical)
    p=copy.deepcopy(result["payload"])
    p[field]=True
    changed=qual.seal(pair.SCHEMA,p)
    with pytest.raises(ValueError,match="does not replay"):
        pair.verify(*historical[0],*historical[1],changed,changed["sha256"])


@pytest.mark.parametrize("field",["scope","input_manifest_sha256","prepared_sha256"])
def test_index_link_conflict_refused_in_pair_composition(historical,field):
    a,b=historical
    changed=copy.deepcopy(b[0])
    p=changed["payload"]
    p[field]=("protected" if p["scope"]=="matched" else "matched") if field=="scope" else d("different")
    with pytest.raises(ValueError,match="share frozen study"):
        pair._index_links(a[0],changed)


@pytest.mark.parametrize("role",pair.IMMUTABLE_ROLES+("source_lineage",))
def test_reference_free_native_receipt_must_be_exactly_preserved(historical,role):
    a,b=historical
    changed=copy.deepcopy(b[2])
    changed[role]["payload"]["unexpected"]=True
    with pytest.raises(ValueError):
        pair._fixed_receipts(a[0]["payload"]["scope"],a[2],changed)


def test_protected_audit_commitments_cannot_change_with_reference(historical):
    a,b=historical
    if a[0]["payload"]["scope"]!="protected":
        pytest.skip("protected separation only")
    changed=copy.deepcopy(b[2]["reference_attachment"])
    row=next(r for r in changed["payload"]["entries"] if r["role"]=="access")
    row["role_bound_sha256"]=d("other audit")
    with pytest.raises(ValueError,match="separation commitments"):
        pair._attachment_links("protected",a[2]["reference_attachment"],changed)


def test_fixed_cells_keep_group_and_task_roster_even_when_reference_changes(historical):
    a,b=historical
    scope=a[0]["payload"]["scope"]
    left=pair._view_index(scope,a[2]["original_report"]["payload"])
    right=pair._view_index(scope,b[2]["original_report"]["payload"])
    part=next(k for k in right if right[k]["children"])
    changed=copy.deepcopy(right[part])
    changed["children"][0]["group_id"]="unrelated"
    with pytest.raises(ValueError,match="fixed response metadata"):
        pair._fixed_cells(left[part],changed)


def test_fixed_cells_refuse_removed_response(historical):
    a,b=historical
    scope=a[0]["payload"]["scope"]
    left=pair._view_index(scope,a[2]["original_report"]["payload"])
    right=pair._view_index(scope,b[2]["original_report"]["payload"])
    part=next(k for k in right if right[k]["children"])
    changed=copy.deepcopy(right[part])
    changed["children"].pop()
    with pytest.raises(ValueError,match="response cell roster"):
        pair._fixed_cells(left[part],changed)


def test_equal_margins_do_not_require_equal_reference_counts():
    left=summary(synthetic_bucket(3))
    right=copy.deepcopy(left)
    # Relabel every reference adverse, preserving each individual
    # table's outcome margins and exact native metric arithmetic.
    for domain in aggregates.ev.DOMAINS:
        for ident in ("first","second"):
            original=table(right,domain,ident)
            changed=Counter()
            for (_,pred),n in original.items():
                changed["adverse",pred]+=n
            replace_predictions(right,ident,domain,changed)
        for ident in ("all","single"):
            original=route_table(right,domain,ident)
            changed=Counter()
            for (_,route),n in original.items():
                changed["adverse",route]+=n
            replace_routes(right,ident,domain,changed)
    assert left!=right
    result=pair._fixed_margins(left,right)
    assert result["evaluator_domain_margins_checked"]==4
    assert result["policy_domain_margins_checked"]==4


def test_prediction_change_detected_despite_valid_native_metrics():
    left=summary(synthetic_bucket(3))
    right=copy.deepcopy(left)
    c=table(right)
    ref,pred=next(key for key,n in c.items() if n and key[1]!="unavailable")
    other=next(p for p in aggregates.ev.PREDICTIONS if p not in (pred,"unavailable"))
    c[ref,pred]-=1
    c[ref,other]+=1
    replace_predictions(right,"first","coverage",c)
    aggregates._summary(right)
    with pytest.raises(ValueError,match="prediction margins"):
        pair._fixed_margins(left,right)


def test_route_change_detected_despite_valid_native_metrics():
    left=summary(synthetic_bucket(3))
    right=copy.deepcopy(left)
    c=route_table(right)
    ref,route=next(key for key,n in c.items() if n)
    other=next(r for r in aggregates.routing.ROUTES if r!=route)
    c[ref,route]-=1
    c[ref,other]+=1
    replace_routes(right,"single","coverage",c)
    aggregates._summary(right)
    with pytest.raises(ValueError,match="policy route margins"):
        pair._fixed_margins(left,right)


def test_changed_artifact_parse_category_detected_without_prediction_change():
    left=summary(synthetic_bucket(3))
    right=copy.deepcopy(left)
    rows=right["artifact_inventory_by_evaluator"]
    r=next(x for x in rows if x["retained_parse_state_counts"]["unavailable"]>0)
    r["retained_parse_state_counts"]["unavailable"]-=1
    r["retained_parse_state_counts"]["invalid_json"]+=1
    aggregates._summary(right)
    with pytest.raises(ValueError,match="artifact inventory"):
        pair._fixed_margins(left,right)


def publish(tmp_path,name,value):
    index,pin,files=value
    root=tmp_path/name
    private.publish_indexed_directory(root,files,index,cli.MAX_DIRECTORY_BYTES)
    return ["--"+name+"-export-dir",str(root),"--"+name+"-index-pin",pin]


def test_cli_pair_and_verify_need_no_raw_evidence(historical,tmp_path,monkeypatch,capsys):
    tmp_path.chmod(0o700)
    args=[*publish(tmp_path,"previous",historical[0]),*publish(tmp_path,"current",historical[1])]
    monkeypatch.setattr(cli,"_pre_inputs",lambda *a,**kw:pytest.fail("unexpected raw read"))
    monkeypatch.setattr(cli,"_reference_inputs",lambda *a,**kw:pytest.fail("unexpected reference read"))
    out=tmp_path/"pair.json"
    assert cli.main(["inspect-export-pair",*args,"--out",str(out)])==0
    receipt=private.read_private_file(out)
    assert receipt==inspect(historical)
    checked=tmp_path/"checked.json"
    assert cli.main(["verify-export-pair",*args,"--receipt",str(out),"--receipt-pin",receipt["sha256"],
                     "--out",str(checked)])==0
    assert private.read_private_file(checked)==receipt
    output=capsys.readouterr()
    assert str(tmp_path) not in output.out+output.err
    assert "Synthetic" not in output.out+output.err


def test_cli_wrong_receipt_index_pin_refuses_before_export_reads(historical,tmp_path,monkeypatch):
    tmp_path.chmod(0o700)
    receipt=inspect(historical)
    changed=copy.deepcopy(receipt["payload"])
    changed["current_index_sha256"]=d("unrelated index")
    value=qual.seal(pair.SCHEMA,changed)
    path=tmp_path/"receipt.json"
    private.write_private_file(path,value)
    args=["--previous-export-dir","unused","--previous-index-pin",historical[0][1],
          "--current-export-dir","unused","--current-index-pin",historical[1][1]]
    monkeypatch.setattr(cli,"_read_export",lambda *a,**kw:pytest.fail("unexpected transport read"))
    out=tmp_path/"refused.json"
    assert cli.main(["verify-export-pair",*args,"--receipt",str(path),"--receipt-pin",value["sha256"],
                     "--out",str(out)])==2
    assert not out.exists()


def test_cli_second_index_conflict_rejected_before_member_reads(historical,tmp_path,monkeypatch):
    tmp_path.chmod(0o700)
    args=publish(tmp_path,"previous",historical[0])
    a,b=historical
    p=copy.deepcopy(b[0]["payload"])
    p["prepared_sha256"]=d("different prepared stage")
    changed=qual.seal(export.INDEX,p)
    root=tmp_path/"current"
    root.mkdir(mode=0o700)
    private.write_private_file(root/"index.json",changed)
    args.extend(("--current-export-dir",str(root),"--current-index-pin",changed["sha256"]))
    reads=[]
    original=private.read_indexed_directory
    def track(path,callback,limit,**kwargs):
        if str(path)==str(root):
            def checked(index):
                reads.append("index")
                return callback(index)
            return original(path,checked,limit,**kwargs)
        return original(path,callback,limit,**kwargs)
    monkeypatch.setattr(private,"read_indexed_directory",track)
    out=tmp_path/"refused.json"
    assert cli.main(["inspect-export-pair",*args,"--out",str(out)])==2
    assert reads==["index"]
    assert not out.exists()


@pytest.fixture(scope="module",params=["matched","protected"])
def historical_all(request):
    return native_exports(request.param, selected=["source_lineage","group_routing","group_integrity"])


def test_native_historical_supplement_projections_preserve_reference_free_counts(historical_all):
    a,b=historical_all
    scope=a[0]["payload"]["scope"]
    pair._fixed_supplement_projections(scope,a[2],b[2])
    result=pair.inspect(*a,*b)
    assert result["payload"]["fixed_aggregate_prediction_and_route_margins_equal"]
    assert not result["payload"]["original_bundles_independently_replayed"]


def test_identical_attachment_cannot_have_a_different_native_receipt(historical_all):
    a,_=historical_all
    changed=copy.deepcopy(a[2])
    changed["original_report"]["payload"]["unexpected"]=True
    with pytest.raises(ValueError,match="identical detached attachment"):
        pair._fixed_receipts(a[0]["payload"]["scope"],a[2],changed)


@pytest.mark.parametrize("field",pair.CHILD_PINS)
def test_unchanged_cell_reference_requires_same_child_report_pin(historical,field):
    a,_=historical
    views=pair._view_index(a[0]["payload"]["scope"],a[2]["original_report"]["payload"])
    original=next(v for v in views.values() if any(r["planned_task_counts"] is not None for r in v["children"]))
    changed=copy.deepcopy(original)
    row=next(r for r in changed["children"] if r["planned_task_counts"] is not None)
    row[field]=d("different child")
    with pytest.raises(ValueError,match="unchanged detached reference"):
        pair._fixed_cells(original,changed)


def test_unknown_roster_cannot_gain_child_pin_during_historical_comparison(historical):
    a,_=historical
    views=pair._view_index(a[0]["payload"]["scope"],a[2]["original_report"]["payload"])
    original=next((v for v in views.values() if any(r["planned_task_counts"] is None for r in v["children"])),None)
    if original is None:
        pytest.skip("fixture has no unknown task roster")
    changed=copy.deepcopy(original)
    row=next(r for r in changed["children"] if r["planned_task_counts"] is None)
    row["comparison_report_sha256"]=d("invented")
    with pytest.raises(ValueError,match="unchanged detached reference"):
        pair._fixed_cells(original,changed)


def test_reference_status_change_is_not_itself_a_fixed_child_pin_violation(historical):
    a,b=historical
    scope=a[0]["payload"]["scope"]
    left=pair._view_index(scope,a[2]["original_report"]["payload"])
    right=pair._view_index(scope,b[2]["original_report"]["payload"])
    for key in left:
        assert pair._fixed_cells(left[key],right[key])==len(left[key]["children"])


def supplemental_views(historical,role):
    a,b=historical
    scope=a[0]["payload"]["scope"]
    left=pair._view_index(scope,a[2][role]["payload"])
    right=pair._view_index(scope,b[2][role]["payload"])
    return left,right


def integrity_view(historical):
    left,right=supplemental_views(historical,"group_integrity")
    part=next(k for k in left if any(r["plan_counts"] is not None for r in left[k]["cells"]))
    return left[part],right[part]


def routing_view(historical):
    left,right=supplemental_views(historical,"group_routing")
    part=next(k for k in left if left[k]["by_target_arm"])
    return left[part],right[part]


@pytest.mark.parametrize("field",[
    "mapped_claim_count","uncited_mapped_claim_count","segment_count",
    "citation_pair_count","source_count","citation_pairs_excluded_from_semantic_evaluation",
])
def test_reference_revision_cannot_change_retained_plan_counts(historical_all,field):
    a,b=integrity_view(historical_all)
    changed=copy.deepcopy(b)
    row=next(r for r in changed["cells"] if r["plan_counts"] is not None)
    row["plan_counts"][field]+=1
    with pytest.raises(ValueError,match="integrity plan metadata differs"):
        pair._fixed_integrity(a,changed)


def test_reference_revision_cannot_rebind_integrity_plan_pin(historical_all):
    a,b=integrity_view(historical_all)
    changed=copy.deepcopy(b)
    row=next(r for r in changed["cells"] if r["plan_counts"] is not None)
    row["plan_sha256"]=d("other plan")
    with pytest.raises(ValueError,match="integrity plan metadata differs"):
        pair._fixed_integrity(a,changed)


def test_unchanged_reference_cannot_have_changed_integrity_projection(historical_all):
    a,_=integrity_view(historical_all)
    changed=copy.deepcopy(a)
    row=next(r for r in changed["cells"] if r["reference_counts"] is not None)
    row["reference_counts"]["missing_reviewer_count"]+=1
    with pytest.raises(ValueError,match="unchanged detached reference"):
        pair._fixed_integrity(a,changed)


@pytest.mark.parametrize("field",pair.ROUTING_ARM_FIELDS)
def test_reference_revision_cannot_change_frozen_group_denominators(historical_all,field):
    a,b=routing_view(historical_all)
    changed=copy.deepcopy(b)
    changed["by_target_arm"][0][field]+=1
    with pytest.raises(ValueError,match="routing group denominator"):
        pair._fixed_routing(a,changed)


@pytest.mark.parametrize("field",["known_task_route_counts","groups_with_at_least_one_known_task_routed"])
def test_reference_revision_cannot_change_group_route_counts(historical_all,field):
    a,b=routing_view(historical_all)
    changed=copy.deepcopy(b)
    row=changed["by_target_arm"][0]["domains"]["combined"]["policy_results"][0]
    row[field]["review"]+=1
    with pytest.raises(ValueError,match="group route counts differ"):
        pair._fixed_routing(a,changed)


def test_reference_revision_cannot_change_routing_policy_roster(historical_all):
    a,b=routing_view(historical_all)
    changed=copy.deepcopy(b)
    changed["by_target_arm"][0]["domains"]["combined"]["policy_results"].pop()
    with pytest.raises(ValueError,match="routing policy roster"):
        pair._fixed_routing(a,changed)


def test_reference_revision_may_change_reference_dependent_event_bounds(historical_all):
    a,b=routing_view(historical_all)
    changed=copy.deepcopy(b)
    # This direct fixed-field comparison is deliberately not standalone
    # inspection. The transport's own arithmetic checks reject malformed
    # event rows, but those rows need not be equal across valid revisions.
    changed["by_target_arm"][0]["domains"]["combined"]["policy_results"][0]["events"]=[]
    pair._fixed_routing(a,changed)
