"""CLI acceptance for native bundle monitoring and dependency diagnostics."""
import json

import pytest

from caeval import citation_retained_bundle_lifecycle_cli as cli
from caeval import citation_retained_bundle_lifecycle as lifecycle
from caeval import citation_applicability_cli as io
from tests_unit.test_citation_retained_study_bundle_cli import Workspace, stage
from tests_unit.test_citation_retained_bundle_investigation_cli import snapshot_flags
from tests_unit.test_citation_retained_cohort_monitor import spec, NEXT, LATER


def execute(ws, action, args, name=None):
    path=ws.path/((name or action)+".json")
    assert cli.main([action,*map(str,args),"--out",str(path)])==0
    return str(path),io.read(path)


@pytest.mark.parametrize("scope",["matched","protected"])
def test_monitor_cli_native_baseline_and_history(tmp_path,scope,capsys):
    ws=Workspace(tmp_path)
    common,prepared,refs,pin,direct=stage(ws,scope,selected=[])
    partition=["--partition","qualification"] if scope=="protected" else []
    _,roster=execute(ws,"roster",[*common,*partition])
    expected=lifecycle.roster(*direct,partition="qualification" if scope=="protected" else None)
    assert roster["payload"]["entries"]==expected
    assert not roster["payload"]["reference_labels_consumed"]
    flags,snap=snapshot_flags(ws,common,prepared,refs,pin,"reference")
    args=[*common,*flags]
    path,design=execute(ws,"freeze",[*args,*partition,"--spec",ws.put("monitor-spec",spec(expected))],"monitor-freeze")
    dargs=[*args,"--design",path,"--design-pin",design["sha256"]]
    checkpoints=[]
    for label,day in (("first",NEXT),("second",LATER)):
        args=[*dargs,"--observations",ws.put(label+"-observations",[]),"--as-of",day]
        path,receipt=execute(ws,"report",args,label+"-report")
        _,checked=execute(ws,"verify",[*args,"--receipt",path,"--receipt-pin",receipt["sha256"]],label+"-checked")
        assert checked==receipt
        assert receipt["payload"]["entries_requiring_declared_dependency_review"]==len(expected)
        checkpoints.append({"observations":[],"as_of":day,"receipt":receipt,"receipt_sha256":receipt["sha256"]})
    first=lifecycle.history_report(*direct,snap,design,design["sha256"],checkpoints[:1])
    prior=first["payload"]["latest_checkpoint_sha256"]
    hargs=[*dargs,"--checkpoints",ws.put("checkpoints",checkpoints),"--expected-prior",prior]
    hpath,report=execute(ws,"history",hargs)
    assert report==lifecycle.history_report(*direct,snap,design,design["sha256"],checkpoints,expected_prior=prior)
    _,checked=execute(ws,"verify-history",[*hargs,"--receipt",hpath,"--receipt-pin",report["sha256"]])
    assert checked==report
    assert report["payload"]["prior_checkpoint_pin_matched"]
    assert not report["payload"]["qualification_extended"]
    assert cli.main(["history",*hargs,"--out",hpath])==2
    assert io.read(hpath)==report
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err
    for line in captured.out.splitlines():
        assert set(json.loads(line))=={"schema","sha256","research_only"}


@pytest.mark.parametrize("scope",["matched","protected"])
def test_dependency_cli_replays_reference_snapshots(tmp_path,scope):
    ws=Workspace(tmp_path)
    common,prepared,refs,pin,direct=stage(ws,scope,selected=[])
    args=[]
    snapshots=[]
    for label,values in (("previous",dict(refs,evidence=[])),("current",refs)):
        flags,snap=snapshot_flags(ws,common,prepared,values,pin,label)
        snapshots.append(snap)
        for i in range(0,len(flags),2):
            args.extend(("--"+label+"-"+flags[i][2:],flags[i+1]))
    path,receipt=execute(ws,"dependencies",[*common,*args])
    assert receipt==lifecycle.compare_dependencies(*direct,*snapshots)
    _,checked=execute(ws,"verify-dependencies",[*common,*args,"--receipt",path,"--receipt-pin",receipt["sha256"]])
    assert checked==receipt
    assert not receipt["payload"]["monitor_baseline_automatically_rebound"]


def test_roster_does_not_read_reference_directory(tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    common,prepared,refs,pin,direct=stage(ws,"matched",selected=[])
    monkeypatch.setattr(cli.inputs,"_snapshot",lambda *a:pytest.fail("unexpected reference access"))
    _,receipt=execute(ws,"roster",common)
    assert receipt["payload"]["entries"]
    assert not receipt["payload"]["reference_labels_consumed"]


def test_wrong_partition_refused_without_publication(tmp_path):
    ws=Workspace(tmp_path)
    common,prepared,refs,pin,direct=stage(ws,"matched",selected=[])
    path=tmp_path/"refused.json"
    assert cli.main(["roster",*common,"--partition","qualification","--out",str(path)])==2
    assert not path.exists()
