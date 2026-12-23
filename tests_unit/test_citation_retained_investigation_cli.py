"""Private offline investigation CLI acceptance, including protected worklists."""
import copy

import pytest

from caeval import citation_applicability_cli as io
from caeval import citation_retained_investigation_cli as cli
from caeval import citation_retained_investigation_worklist as work
from tests_unit.test_citation_retained_cohort_cli import PrivateFiles
from tests_unit.test_citation_retained_handoff_revision_cli import inputs, audit_flags
from tests_unit.test_citation_retained_investigation import fixture, protected_fixture, snapshot
from tests_unit.test_citation_retained_investigation_worklist import spec, finding_ids


class InvestigationFiles(PrivateFiles):
    def run(self, action, args, name=None):
        path = self.path / ((name or action) + ".json")
        assert cli.main([action, *map(str, args), "--out", str(path)]) == 0
        return str(path), io.read(path)

    def fail(self, action, args, name):
        path = self.path / (name + ".json")
        assert cli.main([action, *map(str, args), "--out", str(path)]) == 2
        assert not path.exists()


def setup_cli(tmp_path,scoped):
    fs=InvestigationFiles(tmp_path)
    if scoped:
        common,evidence,audit=protected_fixture()
    else:
        common,evidence=fixture()
        audit=()
    _,flags=inputs(fs,common,scoped)
    if scoped:
        flags+=audit_flags(fs,audit)
    return fs,common,evidence,audit,flags


@pytest.mark.parametrize("scoped",[False,True])
def test_report_and_verification_roundtrip(tmp_path,capsys,scoped):
    fs,common,evidence,audit,flags=setup_cli(tmp_path,scoped)
    snap=snapshot(common,evidence,scoped,audit)
    prefix="protected-" if scoped else ""
    flags += ["--evidence",fs.put("references",evidence),
              *fs.pin("base-report",snap["base_report"])]
    path,result=fs.run(prefix+"report",flags)
    assert result==snap["inventory"]
    _,verified=fs.run(prefix+"verify",[*flags,"--receipt",path,"--receipt-pin",result["sha256"]])
    assert verified==result
    assert cli.main([prefix+"report",*flags,"--out",path])==2
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err


@pytest.mark.parametrize("scoped",[False,True])
def test_comparison_roundtrip(tmp_path,scoped):
    fs,common,evidence,audit,flags=setup_cli(tmp_path,scoped)
    old=snapshot(common,[],scoped,audit)
    new=snapshot(common,evidence,scoped,audit)
    args=[*flags,"--previous",fs.put("previous",old),"--current",fs.put("current",new)]
    prefix="protected-" if scoped else ""
    path,result=fs.run(prefix+"compare",args)
    expected=work.compare_protected(common,audit,old,new) if scoped else work.compare(common,old,new)
    assert result==expected
    _,verified=fs.run(prefix+"verify-change",[*args,"--receipt",path,"--receipt-pin",result["sha256"]])
    assert verified==result


@pytest.mark.parametrize("scoped",[False,True])
def test_worklist_and_page_roundtrip(tmp_path,scoped):
    fs,common,evidence,audit,flags=setup_cli(tmp_path,scoped)
    snap=snapshot(common,evidence,scoped,audit)
    partition="qualification" if scoped else None
    ids=finding_ids(snap,partition)
    selection=spec(ids,partition,2)
    root=[*flags,"--snapshot",fs.put("snapshot",snap)]
    prefix="protected-" if scoped else ""
    path,result=fs.run(prefix+"worklist",[*root,"--spec",fs.put("selection",selection)])
    _,verified=fs.run(prefix+"verify-worklist",[*root,"--receipt",path,"--receipt-pin",result["sha256"]])
    assert verified==result
    page_args=[*root,"--worklist",path,"--worklist-pin",result["sha256"],"--page-index","0"]
    page_path,page=fs.run(prefix+"page",page_args)
    _,verified_page=fs.run(prefix+"verify-page",[*page_args,"--receipt",page_path,"--receipt-pin",page["sha256"]])
    assert verified_page==page
    assert [r["finding_id"] for r in page["payload"]["findings"]]==sorted(ids)[:2]
    fs.fail(prefix+"page",[*root,"--worklist",path,"--worklist-pin",result["sha256"],
                           "--page-index","9999"],"invalid_page")


def test_wrong_snapshot_pin_refuses_publication(tmp_path):
    fs,common,evidence,audit,flags=setup_cli(tmp_path,False)
    snap=snapshot(common,evidence)
    snap["inventory_sha256"]="0"*64
    selection=spec(finding_ids(snap))
    fs.fail("worklist",[*flags,"--snapshot",fs.put("snapshot",snap),
                        "--spec",fs.put("selection",selection)],"refused")


def test_forged_page_refuses_publication(tmp_path):
    fs,common,evidence,audit,flags=setup_cli(tmp_path,False)
    snap=snapshot(common,evidence)
    receipt=work.worklist(common,snap,spec(finding_ids(snap),size=3))
    page=work.page(common,snap,receipt,receipt["sha256"],0)
    changed=copy.deepcopy(page)
    changed["payload"]["deployment_authorized"]=True
    fs.fail("verify-page",[*flags,"--snapshot",fs.put("snapshot",snap),
                           *fs.pin("worklist",receipt),"--page-index","0",
                           "--receipt",fs.put("forged",changed),"--receipt-pin",page["sha256"]],"refused")
