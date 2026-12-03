"""Native parity for bundle investigation, worklist and inspection adapters."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_bundle_investigation as adapter
from caeval import citation_retained_investigation as investigation
from caeval import citation_retained_investigation_worklist as work
from caeval import citation_retained_investigation_inspection as inspection
from tests_unit.test_citation_retained_study_bundle import prepare, snapshot
from tests_unit.test_citation_retained_investigation_inspection import spec as inspection_spec
from tests_unit.test_citation_applicability import d


@pytest.fixture(scope="module",params=["matched","protected"])
def prepared(request):
    scope=request.param
    common,refs,pin,original=prepare(scope,selected=[])
    snap=snapshot(common,refs,pin)
    args=(*common,snap)
    receipt=adapter.inventory(*args)
    return scope,args,receipt


def native_context(prepared):
    scope,args,receipt=prepared
    scoped=scope=="protected"
    common, snap = args[:5],args[5]
    _,native,audit,original=adapter._context(*args)
    ns={"evidence":original["evidence"],"base_report":original["receipt"],
        "base_report_sha256":original["receipt_sha256"],
        "inventory":receipt["payload"]["native_inventory"],
        "inventory_sha256":receipt["payload"]["native_inventory"]["sha256"]}
    return native,audit,ns,scoped


def selection(prepared,empty=False):
    scope,args,receipt=prepared
    part="qualification" if scope=="protected" else None
    view=work._views(receipt["payload"]["native_inventory"])[part]
    ids=sorted(r["finding_id"] for r in view["findings"])
    return {"worklist_id":"bundle-worklist","selection_basis_sha256":d("selection"),
            "partition":part,"finding_ids":[] if empty else ids[:3],"page_size":2,"research_only":True}


def selected(prepared,empty=False):
    _,args,receipt=prepared
    spec=selection(prepared,empty)
    common=(*args,receipt,receipt["sha256"])
    wl=adapter.worklist(*common,spec)
    return (*common,wl,wl["sha256"]),spec


def test_native_inventory_parity(prepared):
    scope,args,receipt=prepared
    common,audit,ns,scoped=native_context(prepared)
    fn=investigation.protected_report if scoped else investigation.report
    expected=fn(*common,ns["evidence"],*audit,ns["base_report"],ns["base_report_sha256"])
    assert receipt["payload"]["native_inventory"]==expected
    assert adapter.verify_inventory(*args,receipt,receipt["sha256"])==receipt
    assert receipt["payload"]["scope"]==scope
    assert receipt["payload"]["study_result_sha256"]==args[-1]["result_sha256"]
    assert sum(v["finding_count"] for v in receipt["payload"]["views"])==sum(
        v["overall"]["finding_count"] for v in work._views(expected).values())
    assert not receipt["payload"]["finding_absence_establishes_safety"]
    assert b"Synthetic action" not in qual.canonical(receipt)


def test_native_worklist_and_page_parity(prepared):
    args,spec=selected(prepared)
    wl,wp=args[-2:]
    common,audit,snap,scoped=native_context(prepared)
    original=work.protected_worklist(common,audit,snap,spec) if scoped else work.worklist(common,snap,spec)
    assert wl["payload"]["native_worklist"]==original
    assert adapter.verify_worklist(*args)==wl
    count=0
    for p in original["payload"]["pages"]:
        i=p["page_index"]
        page=adapter.page(*args,i)
        expected=(work.protected_page(common,audit,snap,original,original["sha256"],i)
                  if scoped else work.page(common,snap,original,original["sha256"],i))
        assert page==expected
        count+=len(page["payload"]["findings"])
    assert count==len(spec["finding_ids"])
    assert wl["payload"]["selected_finding_count"]==count
    assert wl["payload"]["operator_selection_is_not_clinical_priority"]


def test_native_inspection_packet_and_report_parity(prepared):
    args,spec=selected(prepared)
    common,audit,snap,scoped=native_context(prepared)
    native=args[-2]["payload"]["native_worklist"]
    native_args=(common,snap,native,native["sha256"])
    options={"scoped":scoped,"audit":audit}
    raw=inspection_spec(spec["finding_ids"])
    design=adapter.freeze_inspection(*args,raw)
    assert design==inspection.freeze(*native_args,raw,**options)
    inspect_args=(*args,design,design["sha256"])
    rows=[]
    for page in native["payload"]["pages"]:
        i=page["page_index"]
        for actor in ("one","two"):
            packet=adapter.packet(*inspect_args,actor,i)
            assert packet==inspection.packet(*native_args,design,design["sha256"],actor,i,**options)
            for item in packet["payload"]["assignments"]:
                finding=item["finding"]
                rows.append({"finding_id":finding["finding_id"],
                             "fingerprint_sha256":finding["fingerprint_sha256"],
                             "actor_id":actor,"packet_sha256":packet["sha256"],
                             "status":"inspected","basis_sha256":d("basis "+finding["finding_id"])})
    receipt=adapter.report_inspection(*inspect_args,rows)
    expected=inspection.report(*native_args,design,design["sha256"],rows,**options)
    assert receipt["payload"]["native_inspection_report"]==expected
    assert adapter.verify_inspection(*inspect_args,rows,receipt,receipt["sha256"])==receipt
    assert receipt["payload"]["supplied_record_count"]==len(rows)
    for field in ("actual_inspection_verified","actual_remediation_performed",
                  "finding_closed","clinical_validation","decision_grade","deployment_authorized"):
        assert not receipt["payload"][field]
    if rows:
        partial=adapter.report_inspection(*inspect_args,rows[:-1])
        assert partial["payload"]["status_counts"]["not_supplied"]==1
        assert partial["payload"]["supplied_record_count"]==len(rows)-1


def test_empty_selection_remains_empty(prepared):
    args,spec=selected(prepared,empty=True)
    wl=args[-2]["payload"]
    assert wl["selected_finding_count"]==wl["page_count"]==0
    with pytest.raises(ValueError):
        adapter.page(*args,0)
    design=adapter.freeze_inspection(*args,inspection_spec([]))
    receipt=adapter.report_inspection(*args,design,design["sha256"],[])
    assert receipt["payload"]["selected_finding_count"]==0
    assert not receipt["payload"]["finding_closed"]


def test_resealed_inventory_cannot_change_count_or_authority(prepared):
    _,args,receipt=prepared
    p=copy.deepcopy(receipt["payload"])
    p["views"][0]["finding_count"]+=1
    forged=qual.seal(adapter.INVENTORY,p)
    with pytest.raises(ValueError,match="does not replay"):
        adapter.verify_inventory(*args,forged,forged["sha256"])
    p=copy.deepcopy(receipt["payload"])
    p["clinical_validation"]=True
    forged=qual.seal(adapter.INVENTORY,p)
    with pytest.raises(ValueError,match="does not replay"):
        adapter.worklist(*args,forged,forged["sha256"],selection(prepared))


def test_resealed_worklist_cannot_replace_inventory_association(prepared):
    args,spec=selected(prepared)
    p=copy.deepcopy(args[-2]["payload"])
    p["bundle_inventory_sha256"]=d("other inventory")
    changed=qual.seal(adapter.WORKLIST,p)
    with pytest.raises(ValueError,match="does not replay"):
        adapter.page(*args[:-2],changed,changed["sha256"],0)


def test_selection_rejects_unknown_finding(prepared):
    _,args,receipt=prepared
    spec=selection(prepared)
    spec["finding_ids"]=[d("outside original inventory")]
    with pytest.raises(ValueError):
        adapter.worklist(*args,receipt,receipt["sha256"],spec)


def test_reference_revision_keeps_native_findings_and_original_snapshots(prepared):
    scope,args,current=prepared
    snap=args[-1]
    refs=dict(snap["reference_inputs"],evidence=[])
    pin=snap["attachment"]["payload"]["separation_receipt_sha256"]
    prior=snapshot(args[:5],refs,pin)
    old=adapter.inventory(*args[:5],prior)
    call=(*args[:5],prior,snap,old,old["sha256"],current,current["sha256"])
    result=adapter.compare(*call)
    assert adapter.verify_change(*call,result,result["sha256"])==result
    p=result["payload"]
    assert p["previous_result_sha256"]==prior["result_sha256"]
    assert p["current_result_sha256"]==snap["result_sha256"]
    assert not p["previous_inventory_superseded"]
    assert not p["disappearance_establishes_remediation"]
    assert not p["clinical_validation"]
    for row in p["native_change"]["payload"]["views"]:
        c=row["change_counts"]
        assert row["previous_finding_count"]==c["changed"]+c["unchanged"]+c["no_longer_observed"]
        assert row["current_finding_count"]==c["changed"]+c["unchanged"]+c["newly_observed"]
    with pytest.raises(ValueError):
        adapter.compare(*args[:5],prior,snap,current,current["sha256"],current,current["sha256"])


def test_wrong_bundle_pin_refuses_investigation(prepared):
    _,args,_=prepared
    snap=copy.deepcopy(args[-1])
    snap["result_sha256"]=d("wrong result")
    with pytest.raises(ValueError):
        adapter.inventory(*args[:-1],snap)


def test_worklist_reuses_only_inventory_verified_within_current_call(prepared,monkeypatch):
    _,args,receipt=prepared
    expected=adapter.worklist(*args,receipt,receipt["sha256"],selection(prepared))
    original=adapter._inventory_context
    calls=[]
    def record(*a,**kw):
        result=original(*a,**kw)
        calls.append(result[3]["inventory_sha256"])
        return result
    monkeypatch.setattr(adapter,"_inventory_context",record)
    monkeypatch.setattr(work,"_verified",lambda *a,**kw:pytest.fail("redundant native replay"))
    assert adapter.worklist(*args,receipt,receipt["sha256"],selection(prepared))==expected
    assert calls==[receipt["payload"]["native_inventory"]["sha256"]]
    # A subsequent call must independently revalidate the bundle.
    assert adapter.worklist(*args,receipt,receipt["sha256"],selection(prepared))==expected
    assert len(calls)==2


def test_page_and_inspection_do_not_repeat_native_inventory_replay(prepared,monkeypatch):
    args,raw=selected(prepared)
    design=adapter.freeze_inspection(*args,inspection_spec(raw["finding_ids"]))
    expected=adapter.report_inspection(*args,design,design["sha256"],[])
    original=adapter._inventory_context
    calls=[]
    def record(*a,**kw):
        result=original(*a,**kw)
        calls.append(result[3]["inventory_sha256"])
        return result
    monkeypatch.setattr(adapter,"_inventory_context",record)
    monkeypatch.setattr(work,"_verified",lambda *a,**kw:pytest.fail("redundant native replay"))
    if raw["finding_ids"]:
        page=adapter.page(*args,0)
        assert page["payload"]["findings"]
        packet=adapter.packet(*args,design,design["sha256"],"one",0)
        assert packet["payload"]["actor_id"]=="one"
    assert adapter.freeze_inspection(*args,inspection_spec(raw["finding_ids"]))==design
    assert adapter.report_inspection(*args,design,design["sha256"],[])==expected
    assert len(calls)==(4 if raw["finding_ids"] else 2)


def test_optimized_page_still_refuses_wrong_worklist_pin(prepared,monkeypatch):
    args,raw=selected(prepared)
    calls=[]
    original=adapter._inventory_context
    def record(*a,**kw):
        calls.append(1)
        return original(*a,**kw)
    monkeypatch.setattr(adapter,"_inventory_context",record)
    with pytest.raises(ValueError):
        adapter.page(*args[:-1],d("wrong worklist pin"),0)
    assert calls==[1]


def test_optimized_inspection_still_checks_actor_and_fingerprint(prepared):
    args,raw=selected(prepared)
    design=adapter.freeze_inspection(*args,inspection_spec(raw["finding_ids"]))
    if not raw["finding_ids"]:
        return
    with pytest.raises(ValueError):
        adapter.packet(*args,design,design["sha256"],"unknown",0)
    for actor in ("one","two"):
        packet=adapter.packet(*args,design,design["sha256"],actor,0)
        if packet["payload"]["assignments"]:
            f=packet["payload"]["assignments"][0]["finding"]
            row={"finding_id":f["finding_id"],"fingerprint_sha256":d("wrong fingerprint"),
                 "actor_id":actor,"packet_sha256":packet["sha256"],"status":"inspected",
                 "basis_sha256":d("basis")}
            with pytest.raises(ValueError):
                adapter.report_inspection(*args,design,design["sha256"],[row])
            break
