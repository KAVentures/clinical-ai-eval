"""Pin and association preflight must not open unrelated raw study inputs."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_study_bundle as bundle
from caeval import citation_retained_study_bundle_cli as cli
from caeval import citation_applicability_cli as io
from tests_unit.test_citation_retained_study_bundle_cli import Workspace, stage, attach


def replace_pin(args, flag, value):
    out=list(args)
    out[out.index(flag)+1]=value
    return out


def forbid_reads(monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail("raw study inputs opened before pinned metadata was verified")
    monkeypatch.setattr(cli,"_pre_inputs",forbidden)
    monkeypatch.setattr(cli,"_reference_inputs",forbidden)


@pytest.fixture(scope="module")
def headers(tmp_path_factory):
    ws=Workspace(tmp_path_factory.mktemp("preflight"))
    common,prepared,refs,pin,direct=stage(ws,"matched",selected=[])
    flags,attachment=attach(ws,common,prepared,refs,pin)
    path,result=ws.execute("report",[*common,*flags])
    return ws,common,flags,prepared,attachment,path,result


@pytest.mark.parametrize("flag",["--manifest-pin","--prepared-pin","--attachment-pin"])
def test_report_bad_header_pin_refused_before_raw_reads(headers,monkeypatch,flag,tmp_path):
    ws,common,flags,prepared,attachment,path,result=headers
    forbid_reads(monkeypatch)
    output=tmp_path/"refused.json"
    args=replace_pin([*common,*flags],flag,"0"*64)
    assert cli.main(["report",*args,"--out",str(output)])==2
    assert not output.exists()


@pytest.mark.parametrize("field,value",[
    ("scope","protected"),("input_manifest_sha256","0"*64),
])
def test_prepared_resealed_wrong_association_refused(headers,monkeypatch,field,value,tmp_path):
    ws,common,flags,prepared,attachment,path,result=headers
    tmp_path.chmod(0o700)
    p=copy.deepcopy(prepared["payload"])
    p[field]=value
    changed=qual.seal(bundle.PREPARED,p)
    file=tmp_path/"changed.json"
    io.write(file,changed)
    args=replace_pin(common,"--prepared",str(file))
    args=replace_pin(args,"--prepared-pin",changed["sha256"])
    forbid_reads(monkeypatch)
    assert cli.main(["report",*args,*flags,"--out",str(tmp_path/"refused.json")])==2


@pytest.mark.parametrize("field,value",[("scope","protected"),("prepared_sha256","0"*64)])
def test_attachment_resealed_wrong_association_refused(headers,monkeypatch,field,value,tmp_path):
    ws,common,flags,prepared,attachment,path,result=headers
    tmp_path.chmod(0o700)
    p=copy.deepcopy(attachment["payload"])
    p[field]=value
    changed=qual.seal(bundle.ATTACHMENT,p)
    file=tmp_path/"changed.json"
    io.write(file,changed)
    args=replace_pin(flags,"--attachment",str(file))
    args=replace_pin(args,"--attachment-pin",changed["sha256"])
    forbid_reads(monkeypatch)
    assert cli.main(["report",*common,*args,"--out",str(tmp_path/"refused.json")])==2


@pytest.mark.parametrize("field,value",[
    ("scope","protected"),("input_manifest_sha256","0"*64),
    ("prepared_sha256","0"*64),("reference_attachment_sha256","0"*64),
])
def test_verify_resealed_wrong_result_association_refused(headers,monkeypatch,field,value,tmp_path):
    ws,common,flags,prepared,attachment,path,result=headers
    tmp_path.chmod(0o700)
    p=copy.deepcopy(result["payload"])
    p[field]=value
    changed=qual.seal(bundle.RESULT,p)
    file=tmp_path/"changed.json"
    io.write(file,changed)
    forbid_reads(monkeypatch)
    assert cli.main(["verify",*common,*flags,"--receipt",str(file),
                     "--receipt-pin",changed["sha256"],"--out",str(tmp_path/"refused.json")])==2


def test_verify_wrong_result_pin_refused(headers,monkeypatch,tmp_path):
    ws,common,flags,prepared,attachment,path,result=headers
    forbid_reads(monkeypatch)
    assert cli.main(["verify",*common,*flags,"--receipt",path,
                     "--receipt-pin","0"*64,"--out",str(tmp_path/"refused.json")])==2


def test_export_wrong_result_pin_refused_before_raw_reads(headers,monkeypatch,tmp_path):
    ws,common,flags,prepared,attachment,path,result=headers
    forbid_reads(monkeypatch)
    output=tmp_path/"detached"
    assert cli.main(["export",*common,*flags,"--result",path,
                     "--result-pin","0"*64,"--out-dir",str(output)])==2
    assert not output.exists()


def test_both_history_snapshot_headers_checked_before_raw_reads(headers,monkeypatch,tmp_path):
    ws,common,flags,prepared,attachment,path,result=headers
    args=[]
    for label in ("previous","current"):
        current=[*flags,"--result",path,"--result-pin",result["sha256"]]
        for i in range(0,len(current),2):
            args.extend(("--"+label+"-"+current[i][2:],current[i+1]))
    args=replace_pin(args,"--current-result-pin","0"*64)
    forbid_reads(monkeypatch)
    assert cli.main(["compare-references",*common,*args,"--out",str(tmp_path/"refused.json")])==2


def test_valid_resealed_header_does_not_bypass_full_replay(headers,tmp_path):
    ws,common,flags,prepared,attachment,path,result=headers
    tmp_path.chmod(0o700)
    p=copy.deepcopy(result["payload"])
    p["clinical_validation"]=True
    changed=qual.seal(bundle.RESULT,p)
    file=tmp_path/"changed.json"
    io.write(file,changed)
    out=tmp_path/"refused.json"
    assert cli.main(["verify",*common,*flags,"--receipt",str(file),
                     "--receipt-pin",changed["sha256"],"--out",str(out)])==2
    assert not out.exists()
