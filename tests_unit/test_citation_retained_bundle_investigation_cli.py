"""Private bundle investigation CLI acceptance, pin failures and exclusive output."""
import json

import pytest

from caeval import citation_retained_bundle_investigation_cli as cli
from caeval import citation_retained_bundle_investigation as adapter
from caeval import citation_retained_investigation_worklist as work
from caeval import citation_applicability_cli as io
from tests_unit.test_citation_retained_study_bundle_cli import Workspace, stage, attach
from tests_unit.test_citation_retained_investigation_inspection import spec as inspection_spec
from tests_unit.test_citation_applicability import d


def execute(ws, action, args, name=None):
    path=ws.path/((name or action)+".json")
    assert cli.main([action,*map(str,args),"--out",str(path)])==0
    return str(path),io.read(path)


def refuse(ws, action, args, name="refused"):
    path=ws.path/(name+".json")
    assert cli.main([action,*map(str,args),"--out",str(path)])==2
    assert not path.exists()


def snapshot_flags(ws, common, prepared, refs, pin, name):
    flags,attachment=attach(ws,common,prepared,refs,pin,name)
    path,result=ws.execute("report",[*common,*flags],name+"-result")
    snap={"reference_inputs":refs,"attachment":attachment,"attachment_sha256":attachment["sha256"],
          "result":result,"result_sha256":result["sha256"]}
    return [*flags,"--result",path,"--result-pin",result["sha256"]],snap


@pytest.mark.parametrize("scope",["matched","protected"])
def test_full_investigation_cli_replays_native_receipts(tmp_path,scope,capsys):
    ws=Workspace(tmp_path)
    common,prepared,refs,pin,direct=stage(ws,scope,selected=[])
    flags,snap=snapshot_flags(ws,common,prepared,refs,pin,"reference")
    args=[*common,*flags]
    direct_args=(*direct,snap)
    path,inventory=execute(ws,"inventory",args)
    assert inventory==adapter.inventory(*direct_args)
    _,verified=execute(ws,"verify-inventory",[*args,"--receipt",path,"--receipt-pin",inventory["sha256"]])
    assert verified==inventory
    inv_args=[*args,"--inventory",path,"--inventory-pin",inventory["sha256"]]
    part=None if scope=="matched" else "qualification"
    view=work._views(inventory["payload"]["native_inventory"])[part]
    ids=[r["finding_id"] for r in view["findings"]][:2]
    raw={"worklist_id":"cli-work","selection_basis_sha256":d("selection"),
         "partition":part,"finding_ids":ids,"page_size":2,"research_only":True}
    wpath,wl=execute(ws,"worklist",[*inv_args,"--spec",ws.put("worklist-spec",raw)])
    _,verified=execute(ws,"verify-worklist",[*inv_args,"--receipt",wpath,"--receipt-pin",wl["sha256"]])
    assert verified==wl
    wargs=[*inv_args,"--worklist",wpath,"--worklist-pin",wl["sha256"]]
    if ids:
        ppath,page=execute(ws,"page",[*wargs,"--page-index","0"])
        _,checked=execute(ws,"verify-page",[*wargs,"--page-index","0","--receipt",ppath,"--receipt-pin",page["sha256"]])
        assert checked==page
    design_path,design=execute(ws,"freeze-inspection",[*wargs,"--spec",ws.put("inspection-spec",inspection_spec(ids))])
    iargs=[*wargs,"--design",design_path,"--design-pin",design["sha256"]]
    records=[]
    if ids:
        for actor in ("one","two"):
            _,packet=execute(ws,"packet",[*iargs,"--actor-id",actor,"--page-index","0"],"packet-"+actor)
            for item in packet["payload"]["assignments"]:
                f=item["finding"]
                records.append({"finding_id":f["finding_id"],"fingerprint_sha256":f["fingerprint_sha256"],
                                "actor_id":actor,"packet_sha256":packet["sha256"],
                                "status":"inspected","basis_sha256":d("basis "+f["finding_id"])})
    flags=[*iargs,"--records",ws.put("records",records)]
    rpath,receipt=execute(ws,"report-inspection",flags)
    _,checked=execute(ws,"verify-inspection",[*flags,"--receipt",rpath,"--receipt-pin",receipt["sha256"]])
    assert checked==receipt
    assert receipt["payload"]["supplied_record_count"]==len(records)
    assert not receipt["payload"]["clinical_validation"]
    assert cli.main(["report-inspection",*flags,"--out",rpath])==2
    assert io.read(rpath)==receipt
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err
    for line in captured.out.splitlines():
        assert set(json.loads(line))=={"schema","sha256","research_only"}


@pytest.mark.parametrize("scope",["matched","protected"])
def test_compare_reference_snapshots_cli(tmp_path,scope):
    ws=Workspace(tmp_path)
    common,prepared,refs,pin,direct=stage(ws,scope,selected=[])
    args=[]
    snapshots=[]
    inventories=[]
    for label,values in (("previous",dict(refs,evidence=[])),("current",refs)):
        flags,snap=snapshot_flags(ws,common,prepared,values,pin,label)
        path,inventory=execute(ws,"inventory",[*common,*flags],label+"-inventory")
        snapshots.append(snap)
        inventories.extend((inventory,inventory["sha256"]))
        flags.extend(("--inventory",path,"--inventory-pin",inventory["sha256"]))
        for i in range(0,len(flags),2):
            args.extend(("--"+label+"-"+flags[i][2:],flags[i+1]))
    path,receipt=execute(ws,"compare",[*common,*args])
    assert receipt==adapter.compare(*direct,*snapshots,*inventories)
    _,checked=execute(ws,"verify-change",[*common,*args,"--receipt",path,"--receipt-pin",receipt["sha256"]])
    assert checked==receipt
    assert not receipt["payload"]["disappearance_establishes_remediation"]


def test_wrong_result_pin_refuses_before_reference_directory_read(tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    common,prepared,refs,pin,direct=stage(ws,"matched",selected=[])
    flags,snap=snapshot_flags(ws,common,prepared,refs,pin,"reference")
    flags[-1]="0"*64
    monkeypatch.setattr(cli.files,"_reference_inputs",lambda *a:pytest.fail("unexpected reference read"))
    refuse(ws,"inventory",[*common,*flags])


def test_wrong_manifest_pin_refuses_before_pre_input_directory_read(tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    common,prepared,refs,pin,direct=stage(ws,"matched",selected=[])
    flags,snap=snapshot_flags(ws,common,prepared,refs,pin,"reference")
    common[5]="0"*64
    monkeypatch.setattr(cli.files,"_pre_inputs",lambda *a:pytest.fail("unexpected input read"))
    refuse(ws,"inventory",[*common,*flags])


def test_invalid_page_and_inventory_pin_never_publish(tmp_path):
    ws=Workspace(tmp_path)
    common,prepared,refs,pin,direct=stage(ws,"matched",selected=[])
    flags,snap=snapshot_flags(ws,common,prepared,refs,pin,"reference")
    args=[*common,*flags]
    path,inventory=execute(ws,"inventory",args)
    raw={"worklist_id":"empty","selection_basis_sha256":d("selection"),
         "partition":None,"finding_ids":[],"page_size":1,"research_only":True}
    sp=ws.put("selection",raw)
    refuse(ws,"worklist",[*args,"--inventory",path,"--inventory-pin","0"*64,"--spec",sp])
    iargs=[*args,"--inventory",path,"--inventory-pin",inventory["sha256"]]
    wpath,wl=execute(ws,"worklist",[*iargs,"--spec",sp])
    refuse(ws,"page",[*iargs,"--worklist",wpath,"--worklist-pin",wl["sha256"],"--page-index","0"],"invalid-page")
