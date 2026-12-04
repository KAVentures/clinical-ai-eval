"""Declared inspection records bind exact operator assignments, not clinical closure."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_investigation_inspection as inspection
from caeval import citation_retained_investigation_worklist as work
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_investigation import fixture, protected_fixture, snapshot
from tests_unit.test_citation_retained_investigation_worklist import spec as selection_spec, finding_ids
from tests_unit.test_citation_retained_investigation_cli import setup_cli
from caeval import citation_retained_investigation_cli as cli


def spec(ids):
    return {"protocol_sha256":d("inspection protocol"),"research_only":True,
            "actors":[{"actor_id":a,"identity_sha256":d("identity "+a),
                       "role_basis_sha256":d("role "+a)} for a in ("one","two")],
            "assignments":[{"finding_id":ident,"actor_id":"one" if i%2 else "two",
                            "assignment_basis_sha256":d("assignment "+ident)}
                           for i,ident in enumerate(ids)]}


def prepared(scoped=False, empty=False):
    if scoped:
        common,evidence,audit=protected_fixture()
    else:
        common,evidence=fixture()
        audit=()
    snap=snapshot(common,evidence,scoped,audit)
    partition="qualification" if scoped else None
    ids=[] if empty else finding_ids(snap,partition)
    selection=selection_spec(ids,partition,2)
    receipt=work.protected_worklist(common,audit,snap,selection) if scoped else work.worklist(common,snap,selection)
    options={"scoped":scoped,"audit":audit}
    args=(common,snap,receipt,receipt["sha256"])
    design=inspection.freeze(*args,spec(ids),**options)
    return (*args,design,design["sha256"]),options


def records(args,options):
    rows=[]
    for page in args[2]["payload"]["pages"]:
        for actor in ("one","two"):
            packet=inspection.packet(*args,actor,page["page_index"],**options)
            for item in packet["payload"]["assignments"]:
                finding=item["finding"]
                rows.append({"finding_id":finding["finding_id"],
                             "fingerprint_sha256":finding["fingerprint_sha256"],
                             "actor_id":actor,"packet_sha256":packet["sha256"],
                             "status":"inspected","basis_sha256":d("inspection "+finding["finding_id"])})
    return rows


@pytest.mark.parametrize("scoped",[False,True])
def test_exact_inspection_roster_and_packet_parity(scoped):
    args,options=prepared(scoped)
    rows=records(args,options)
    result=inspection.report(*args,rows,**options)
    assert inspection.verify(*args,rows,result,result["sha256"],**options)==result
    p=result["payload"]
    assert p["selected_finding_count"]==len(rows)
    assert p["supplied_record_count"]==len(rows)
    assert p["status_counts"]["inspected"]==len(rows)
    assert p["all_assigned_records_supplied"]
    assert sum(r["assigned_finding_count"] for r in p["by_actor"])==len(rows)
    assert len({r["finding_id"] for r in rows})==len(rows)
    for field in ("actual_inspection_verified","actual_inspector_identity_authenticated",
                  "finding_closed","actual_remediation_performed","clinical_validation","deployment_authorized"):
        assert not p[field]
    assert b"Synthetic action" not in qual.canonical(p)


def test_missing_records_and_declared_statuses_preserved():
    args,options=prepared()
    rows=records(args,options)
    rows[0]["status"]="investigation_required"
    rows[1]["status"]="unable_to_inspect"
    rows.pop()
    p=inspection.report(*args,rows,**options)["payload"]
    assert p["status_counts"]["investigation_required"]==1
    assert p["status_counts"]["unable_to_inspect"]==1
    assert p["status_counts"]["not_supplied"]==1
    assert not p["all_assigned_records_supplied"]
    assert not p["finding_closed"]
    absent=next(r for r in p["records"] if r["record_status"]=="not_supplied")
    assert absent["record_sha256"] is None
    assert absent["basis_sha256"] is None
    assert absent["expected_packet_sha256"] is not None


def test_empty_selection_remains_empty():
    args,options=prepared(empty=True)
    p=inspection.report(*args,[],**options)["payload"]
    assert p["selected_finding_count"]==p["supplied_record_count"]==0
    assert p["records"]==[]
    assert p["all_assigned_records_supplied"]
    assert not p["finding_closed"]


@pytest.mark.parametrize("mutate",[
    lambda s:s["actors"].append(copy.deepcopy(s["actors"][0])),
    lambda s:s["actors"][1].update(identity_sha256=s["actors"][0]["identity_sha256"]),
    lambda s:s["assignments"].pop(),
    lambda s:s["assignments"].append(copy.deepcopy(s["assignments"][0])),
    lambda s:s["assignments"][0].update(actor_id="unknown"),
    lambda s:s["assignments"][0].update(finding_id=d("outside roster")),
    lambda s:s.update(research_only=False),
])
def test_bad_assignments_refused(mutate):
    args,options=prepared()
    raw=copy.deepcopy(args[4]["payload"]["spec"])
    mutate(raw)
    with pytest.raises(ValueError):
        inspection.freeze(*args[:4],raw,**options)


@pytest.mark.parametrize("mutate",[
    lambda r:r.append(copy.deepcopy(r[0])),
    lambda r:r[0].update(finding_id=d("outside roster")),
    lambda r:r[0].update(fingerprint_sha256=d("stale fingerprint")),
    lambda r:r[0].update(packet_sha256=d("wrong packet")),
    lambda r:r[0].update(actor_id="unknown"),
    lambda r:r[0].update(actor_id="one" if r[0]["actor_id"]=="two" else "two"),
    lambda r:r[0].update(status="approved"),
    lambda r:r[0].update(status=[]),
    lambda r:r[0].update(basis_sha256="bad"),
])
def test_bad_inspection_records_refused(mutate):
    args,options=prepared()
    rows=records(args,options)
    mutate(rows)
    with pytest.raises(ValueError):
        inspection.report(*args,rows,**options)


def test_records_cannot_transfer_to_a_new_inspection_design():
    args,options=prepared()
    rows=records(args,options)
    raw=copy.deepcopy(args[4]["payload"]["spec"])
    raw["protocol_sha256"]=d("new protocol")
    updated=inspection.freeze(*args[:4],raw,**options)
    with pytest.raises(ValueError,match="packet differs"):
        inspection.report(*args[:4],updated,updated["sha256"],rows,**options)


def test_resealed_inspection_report_cannot_claim_closure():
    args,options=prepared()
    rows=records(args,options)
    receipt=inspection.report(*args,rows,**options)
    p=copy.deepcopy(receipt["payload"])
    p["finding_closed"]=True
    changed=qual.seal(inspection.RECEIPT,p)
    with pytest.raises(ValueError,match="does not replay"):
        inspection.verify(*args,rows,changed,changed["sha256"],**options)


@pytest.mark.parametrize("scoped",[False,True])
def test_inspection_cli_roundtrip(scoped,tmp_path):
    fs,common,evidence,audit,flags=setup_cli(tmp_path,scoped)
    snap=snapshot(common,evidence,scoped,audit)
    partition="qualification" if scoped else None
    ids=finding_ids(snap,partition)
    selection=selection_spec(ids,partition,2)
    manifest=work.protected_worklist(common,audit,snap,selection) if scoped else work.worklist(common,snap,selection)
    options={"scoped":scoped,"audit":audit}
    prefix="protected-" if scoped else ""
    root=[*flags,"--snapshot",fs.put("snapshot",snap),*fs.pin("worklist",manifest)]
    path,design=fs.run(prefix+"inspection-freeze",[*root,"--spec",fs.put("spec",spec(ids))])
    args=(*root,"--inspection-design",path,"--inspection-pin",design["sha256"])
    _,packet=fs.run(prefix+"inspection-packet",[*args,"--actor","one","--page-index","0"])
    actual=inspection.packet(common,snap,manifest,manifest["sha256"],design,design["sha256"],"one",0,**options)
    assert packet==actual
    rows=records((common,snap,manifest,manifest["sha256"],design,design["sha256"]),options)
    report_args=[*args,"--records",fs.put("records",rows)]
    path,result=fs.run(prefix+"inspection-report",report_args)
    _,verified=fs.run(prefix+"verify-inspection",[*report_args,"--receipt",path,"--receipt-pin",result["sha256"]])
    assert verified==result
    assert cli.main([prefix+"inspection-report",*report_args,"--out",path])==2
