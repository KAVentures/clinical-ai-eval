"""Disclosed investigation preflight preserves the native evidence boundary."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_investigation_preflight as check
from caeval import citation_retained_bundle_investigation as adapter
from caeval import citation_retained_bundle_investigation_cli as cli
from caeval import citation_retained_investigation as native
from caeval import citation_retained_investigation_worklist as work
from caeval import citation_retained_investigation_inspection as inspection
from tests_unit.test_citation_retained_bundle_investigation import prepared, selection
from tests_unit.test_citation_retained_investigation_inspection import spec as inspection_spec
from tests_unit.test_citation_retained_wrapped_preflight import reseal, arguments
from tests_unit.test_citation_retained_study_bundle_cli import Workspace
from tests_unit.test_citation_applicability import d


def inventory_args(prepared):
    scope,args,receipt=prepared
    return scope,args[2],args[4],args[5],args[3],receipt


def verify_inventory(prepared,receipt=None):
    args=inventory_args(prepared)
    return check.check_inventory(*args[:-1],args[-1] if receipt is None else receipt)


def native_view(p):
    return p if "findings" in p else next(row for row in p["by_partition"] if row["findings"])


def changed_inventory(prepared,mutation):
    wrapper=prepared[2]
    value=reseal(wrapper["payload"]["native_inventory"],mutation)
    return reseal(wrapper,lambda p:p.update(native_inventory=value))


def rehash(row,design_pin):
    return native._item(design_pin,row,row["kind"],row["subject"],row["detail"],row["observed_count"])


def rebuild_summary(view):
    cells,findings=view["cells"],view["findings"]
    for row in cells:
        row["finding_count"]=sum((f["unit_id"],f["arm_id"])==(row["unit_id"],row["arm_id"]) for f in findings)
    findings.sort(key=lambda r:r["finding_id"])
    view["overall"]=native._summary(cells,findings)
    view["by_arm"]=[{"arm_id":arm["arm_id"],**native._summary(
        [r for r in cells if r["arm_id"]==arm["arm_id"]],
        [r for r in findings if r["arm_id"]==arm["arm_id"]])} for arm in view["by_arm"]]


def test_native_inventory_preflight_does_not_replay_original_study(prepared,monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail("unexpected original study replay")
    monkeypatch.setattr(native,"verify",forbidden)
    monkeypatch.setattr(native,"verify_protected",forbidden)
    monkeypatch.setattr(adapter,"_context",forbidden)
    assert verify_inventory(prepared)==prepared[2]["payload"]["native_inventory"]


@pytest.mark.parametrize("mutate",[
    lambda p:p.update(cohort_design_sha256=d("different cohort")),
    lambda p:p.update(cohort_inventory_sha256=d("different inventory")),
    lambda p:p.update(study_design_sha256=d("different design")),
    lambda p:p.update(pre_reference_artifact_lock_sha256=d("different lock")),
    lambda p:p.update(base_report_sha256=d("different report")),
    lambda p:p.update(finding_absence_establishes_safety=True),
    lambda p:p.update(investigation_only=False),
    lambda p:p.update(reviewer_independence_verified=True),
    lambda p:p.update(actual_remediation_performed=True),
    lambda p:native_view(p)["cells"].pop(),
    lambda p:native_view(p)["cells"].reverse(),
    lambda p:native_view(p)["cells"].append(copy.deepcopy(native_view(p)["cells"][0])),
    lambda p:native_view(p)["cells"][0].update(unit_id="different"),
    lambda p:native_view(p)["cells"][0].update(group_id="different"),
    lambda p:native_view(p)["cells"][0].update(reference_status="invented"),
    lambda p:native_view(p)["cells"][0].update(finding_count=True),
    lambda p:native_view(p)["cells"][0].update(finding_count=999),
    lambda p:native_view(p)["findings"].reverse(),
    lambda p:native_view(p)["findings"].append(copy.deepcopy(native_view(p)["findings"][0])),
    lambda p:native_view(p)["findings"][0].update(finding_id=d("invented")),
    lambda p:native_view(p)["findings"][0].update(fingerprint_sha256=d("invented")),
    lambda p:native_view(p)["findings"][0].update(kind="invented"),
    lambda p:native_view(p)["findings"][0].update(subject=[]),
    lambda p:native_view(p)["findings"][0].update(detail=[]),
    lambda p:native_view(p)["findings"][0].update(observed_count=True),
    lambda p:native_view(p)["findings"][0].update(observed_count=-1),
    lambda p:native_view(p)["findings"][0].update(plan_sha256=d("different")),
    lambda p:native_view(p)["overall"].update(finding_count=999),
    lambda p:native_view(p)["by_arm"].pop(),
])
def test_resealed_inventory_metadata_drift_refused(prepared,mutate):
    with pytest.raises(ValueError):
        verify_inventory(prepared,changed_inventory(prepared,mutate))


def test_rehashed_finding_group_must_match_original_response(prepared):
    def mutate(p):
        row=native_view(p)["findings"][0]
        row["group_id"]="unrelated"
        row.update(rehash(row,p["study_design_sha256"]))
    with pytest.raises(ValueError,match="finding group differs"):
        verify_inventory(prepared,changed_inventory(prepared,mutate))


def test_missing_response_finding_cannot_be_removed_even_with_recomputed_counts(prepared):
    def mutate(p):
        view=native_view(p)
        item=next((r for r in view["findings"] if r["kind"] in check.MISSING_RESPONSE_KINDS),None)
        if item is None:
            pytest.skip("fixture has no missing response")
        view["findings"].remove(item)
        rebuild_summary(view)
    with pytest.raises(ValueError,match="must retain its missing response finding"):
        verify_inventory(prepared,changed_inventory(prepared,mutate))


def test_matched_evaluator_finding_is_derived_from_exact_original_lock(prepared):
    if prepared[0]!="matched":
        pytest.skip("protected lock omits evaluator-level artifacts")
    def mutate(p):
        view=native_view(p)
        item=next(r for r in view["findings"] if r["kind"] in check.EVALUATOR_KINDS)
        view["findings"].remove(item)
        rebuild_summary(view)
    with pytest.raises(ValueError,match="evaluator findings differ from lock"):
        verify_inventory(prepared,changed_inventory(prepared,mutate))


def test_missing_reference_finding_cannot_be_removed_even_with_recomputed_counts(prepared):
    def mutate(p):
        view=native_view(p)
        row=next((r for r in view["findings"] if r["kind"]=="reference_not_supplied"),None)
        if row is None:
            pytest.skip("fixture has no absent reference")
        view["findings"].remove(row)
        rebuild_summary(view)
    with pytest.raises(ValueError,match="missing reference finding differs"):
        verify_inventory(prepared,changed_inventory(prepared,mutate))


def test_outer_inventory_wrapper_cannot_invent_finding_count(prepared):
    changed=reseal(prepared[2],lambda p:p["views"][0].update(finding_count=999))
    with pytest.raises(ValueError,match="inventory wrapper differs"):
        verify_inventory(prepared,changed)


@pytest.fixture(scope="module")
def work_items(prepared):
    scope,args,receipt=prepared
    spec=selection(prepared)
    worklist=adapter.worklist(*args,receipt,receipt["sha256"],spec)
    inv=receipt["payload"]["native_inventory"]
    wl=worklist["payload"]["native_worklist"]
    design=inspection._freeze(inv,wl,inspection_spec(spec["finding_ids"]))
    rows=[]
    for page in wl["payload"]["pages"]:
        for actor in ("one","two"):
            packet=inspection._packet(inv,wl,design,design["sha256"],actor,page["page_index"])
            for item in packet["payload"]["assignments"]:
                finding=item["finding"]
                rows.append({"finding_id":finding["finding_id"],"fingerprint_sha256":finding["fingerprint_sha256"],
                             "actor_id":actor,"packet_sha256":packet["sha256"],"status":"inspected",
                             "basis_sha256":d("basis "+finding["finding_id"])})
    return worklist,design,rows


def verify_worklist(prepared,worklist):
    scope,args,receipt=prepared
    return check.check_worklist(scope,args[2],args[4],args[5],receipt,receipt["sha256"],worklist)


def inspection_args(prepared,work_items):
    scope,args,inventory=prepared
    worklist,design,rows=work_items
    return scope,args[2],args[4],args[5],inventory,inventory["sha256"],worklist,worklist["sha256"],design,design["sha256"]


def test_native_worklist_and_inspection_metadata_replay(prepared,work_items):
    worklist,design,rows=work_items
    assert verify_worklist(prepared,worklist)==worklist["payload"]["native_worklist"]
    expected=adapter.report_inspection(*prepared[1],prepared[2],prepared[2]["sha256"],
                                       worklist,worklist["sha256"],design,design["sha256"],rows)
    assert check.check_inspection(*inspection_args(prepared,work_items),rows,expected) is None


@pytest.mark.parametrize("field",["selected_finding_count","unselected_finding_count","page_count"])
def test_outer_worklist_count_cannot_drift(prepared,work_items,field):
    changed=reseal(work_items[0],lambda p:p.update({field:p[field]+1}))
    with pytest.raises(ValueError,match="worklist wrapper differs"):
        verify_worklist(prepared,changed)


@pytest.mark.parametrize("mutate",[
    lambda p:p["pages"][0].update(stop=999),
    lambda p:p["pages"][0].update(start=True),
    lambda p:p["pages"][0].update(entry_roster_sha256=d("changed page")),
    lambda p:p["selected_entries"][0].update(fingerprint_sha256=d("changed fingerprint")),
    lambda p:p["spec"]["finding_ids"].append(d("unselected")),
    lambda p:p["spec"].update(research_only=False),
])
def test_native_worklist_pagination_and_selection_cannot_drift(prepared,work_items,mutate):
    wrapper=work_items[0]
    if not wrapper["payload"]["native_worklist"]["payload"]["selected_entries"]:
        pytest.skip("empty selection")
    wl=reseal(wrapper["payload"]["native_worklist"],mutate)
    changed=reseal(wrapper,lambda p:p.update(native_worklist=wl))
    with pytest.raises(ValueError):
        verify_worklist(prepared,changed)


@pytest.mark.parametrize("field,value",[
    ("finding_id",d("outside selection")),("fingerprint_sha256",d("other fingerprint")),
    ("actor_id","unknown"),("packet_sha256",d("other packet")),
    ("status","closed"),("basis_sha256","invalid"),
])
def test_disclosed_inspection_records_bind_exact_native_packet(prepared,work_items,field,value):
    rows=copy.deepcopy(work_items[2])
    if not rows:
        pytest.skip("empty selection")
    rows[0][field]=value
    with pytest.raises(ValueError):
        check.check_inspection(*inspection_args(prepared,work_items),rows)


def test_disclosed_inspection_duplicate_record_refused(prepared,work_items):
    rows=copy.deepcopy(work_items[2])
    if not rows:
        pytest.skip("empty selection")
    rows.append(rows[0])
    with pytest.raises(ValueError,match="duplicate"):
        check.check_inspection(*inspection_args(prepared,work_items),rows)


def test_empty_inspection_records_are_not_remediation(prepared,work_items):
    assert check.check_inspection(*inspection_args(prepared,work_items),[]) is None
    worklist,design,_=work_items
    native_report=inspection._report(prepared[2]["payload"]["native_inventory"],
        worklist["payload"]["native_worklist"],design,design["sha256"],[])
    assert native_report["payload"]["supplied_record_count"]==0
    assert not native_report["payload"]["finding_closed"]
    assert not native_report["payload"]["actual_remediation_performed"]


def common_flags(ws,prepared):
    scope,args,inventory=prepared
    common,flags,result=arguments(ws,(args[1],args[3],args[5]["attachment"],args[5]["result"]))
    return [*common,*flags,*result]


def no_input_access(monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail("unexpected original study input read")
    monkeypatch.setattr(cli.files,"_pre_inputs",forbidden)
    monkeypatch.setattr(cli.files,"_reference_inputs",forbidden)


def refuse(ws,params,action):
    out=ws.path/"refused.json"
    assert cli.main([action,*params,"--out",str(out)])==2
    assert not out.exists()


def test_cli_rehashed_inventory_refused_before_raw_files(prepared,tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    params=common_flags(ws,prepared)
    changed=changed_inventory(prepared,lambda p:native_view(p)["findings"][0].update(
        fingerprint_sha256=d("wrong fingerprint")))
    params.extend(("--receipt",ws.put("inventory",changed),"--receipt-pin",changed["sha256"]))
    no_input_access(monkeypatch)
    refuse(ws,params,"verify-inventory")


def test_cli_invalid_worklist_spec_refused_before_raw_files(prepared,tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    params=common_flags(ws,prepared)
    inventory=prepared[2]
    settings=selection(prepared)
    settings["finding_ids"].append(d("unknown"))
    params.extend(("--inventory",ws.put("inventory",inventory),"--inventory-pin",inventory["sha256"],
                   "--spec",ws.put("selection",settings)))
    no_input_access(monkeypatch)
    refuse(ws,params,"worklist")


def test_cli_rehashed_worklist_refused_before_raw_files(prepared,work_items,tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    params=common_flags(ws,prepared)
    inventory=prepared[2]
    changed=reseal(work_items[0],lambda p:p.update(page_count=p["page_count"]+1))
    params.extend(("--inventory",ws.put("inventory",inventory),"--inventory-pin",inventory["sha256"],
                   "--receipt",ws.put("worklist",changed),"--receipt-pin",changed["sha256"]))
    no_input_access(monkeypatch)
    refuse(ws,params,"verify-worklist")


def test_cli_wrong_inspection_packet_refused_before_raw_files(prepared,work_items,tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    params=common_flags(ws,prepared)
    inventory=prepared[2]
    worklist,design,rows=work_items
    if not rows:
        pytest.skip("empty selection")
    rows=copy.deepcopy(rows)
    rows[0]["packet_sha256"]=d("other packet")
    params.extend(("--inventory",ws.put("inventory",inventory),"--inventory-pin",inventory["sha256"],
                   "--worklist",ws.put("worklist",worklist),"--worklist-pin",worklist["sha256"],
                   "--design",ws.put("design",design),"--design-pin",design["sha256"],
                   "--records",ws.put("records",rows)))
    no_input_access(monkeypatch)
    refuse(ws,params,"report-inspection")
