"""Private directory bundle CLI: two-stage acceptance and file boundary tests."""
import json
import os
from pathlib import Path

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cli as io
from caeval import citation_retained_study_bundle as bundle
from caeval import citation_retained_study_bundle_cli as cli
from tests_unit.test_citation_retained_study_bundle import fixture, spec


class Workspace:
    def __init__(self, path):
        self.path = path
        path.chmod(0o700)

    def put(self, name, value):
        path = self.path / (name + ".json")
        io.write(path, value)
        return str(path)

    def directory(self, name, values):
        root = self.path / name
        root.mkdir(mode=0o700)
        for role, value in values.items():
            io.write(root / (role + ".json"), value)
        return root

    def execute(self, action, args, name=None):
        path = self.path / ((name or action) + ".json")
        result = cli.main([action, *map(str,args), "--out", str(path)])
        assert result == 0
        return str(path), io.read(path)

    def refuse(self, action, args, name="refused"):
        path = self.path / (name + ".json")
        assert cli.main([action, *map(str,args), "--out", str(path)]) == 2
        assert not path.exists()


def stage(ws, scope, selected=None):
    inputs,pins,refs,sep_pin,original=fixture(scope)
    directory=ws.directory("pre",inputs)
    mp,manifest=ws.execute("freeze",["--scope",scope,"--input-dir",directory,
                                     "--pins",ws.put("pins",pins),"--spec",ws.put("spec",spec(selected))])
    assert manifest==bundle.freeze(scope,spec(selected),inputs,pins)
    base=["--input-dir",str(directory),"--manifest",mp,"--manifest-pin",manifest["sha256"]]
    sp,prepared=ws.execute("prepare",base)
    assert prepared==bundle.prepare(inputs,manifest,manifest["sha256"])
    common=[*base,"--prepared",sp,"--prepared-pin",prepared["sha256"]]
    _,checked=ws.execute("verify-prepared",common)
    assert checked==prepared
    return common,prepared,refs,sep_pin,(inputs,manifest,manifest["sha256"],prepared,prepared["sha256"])


def attach(ws, common, prepared, refs, sep_pin, name="refs"):
    directory=ws.directory(name,refs)
    args=["--prepared",common[-3],"--prepared-pin",prepared["sha256"],"--reference-dir",str(directory)]
    if sep_pin is not None:
        args+=["--separation-pin",sep_pin]
    path,receipt=ws.execute("freeze-attachment",args,name+"-attachment")
    assert receipt==bundle.freeze_attachment(prepared,prepared["sha256"],refs,sep_pin)
    return ["--reference-dir",str(directory),"--attachment",path,"--attachment-pin",receipt["sha256"]],receipt


@pytest.mark.parametrize("scope",["matched","protected"])
def test_full_cli_matches_direct_bundle_replay(tmp_path,scope,capsys):
    ws=Workspace(tmp_path)
    common,prepared,refs,sep_pin,direct=stage(ws,scope)
    flags,attachment=attach(ws,common,prepared,refs,sep_pin)
    args=[*common,*flags]
    path,receipt=ws.execute("report",args)
    assert receipt==bundle.report(*direct,refs,attachment,attachment["sha256"])
    _,verified=ws.execute("verify",[*args,"--receipt",path,"--receipt-pin",receipt["sha256"]])
    assert verified==receipt
    assert receipt["payload"]["all_required_components_replayed"]
    assert cli.main(["report",*args,"--out",path])==2
    assert io.read(path)==receipt
    output=capsys.readouterr()
    assert "Synthetic" not in output.out+output.err
    assert str(tmp_path) not in output.out+output.err
    for line in output.out.splitlines():
        p=json.loads(line)
        assert set(p)=={"schema","sha256","research_only"}
        assert p["research_only"] is True


@pytest.mark.parametrize("scope",["matched","protected"])
def test_cli_historical_snapshots_replay_against_identical_stage(tmp_path,scope):
    ws=Workspace(tmp_path)
    common,prepared,refs,sep_pin,direct=stage(ws,scope,selected=[])
    prior=dict(refs,evidence=[])
    snapshots=[]
    arguments=[]
    for label,values in (("previous",prior),("current",refs)):
        flags,attachment=attach(ws,common,prepared,values,sep_pin,label)
        path,result=ws.execute("report",[*common,*flags],label+"-result")
        snapshots.append({"reference_inputs":values,"attachment":attachment,
                          "attachment_sha256":attachment["sha256"],
                          "result":result,"result_sha256":result["sha256"]})
        for i in range(0,len(flags),2):
            arguments.extend(("--"+label+"-"+flags[i][2:],flags[i+1]))
        arguments.extend(("--"+label+"-result",path,"--"+label+"-result-pin",result["sha256"]))
    path,receipt=ws.execute("compare-references",[*common,*arguments])
    assert receipt==bundle.compare_references(*direct,*snapshots)
    _,verified=ws.execute("verify-change",[*common,*arguments,"--receipt",path,"--receipt-pin",receipt["sha256"]])
    assert verified==receipt
    assert not receipt["payload"]["previous_reference_superseded"]


def test_pre_reference_directory_refuses_extra_reference_file_without_reading_it(tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    inputs,pins,refs,_,_=fixture()
    root=ws.directory("pre",inputs)
    io.write(root/"evidence.json",refs["evidence"])
    reads=[]
    original=io.read
    def track(path):
        reads.append(Path(path).name)
        return original(path)
    monkeypatch.setattr(cli.io,"read",track)
    with pytest.raises(ValueError,match="unexpected study input file"):
        cli._pre_inputs(root,"matched")
    assert reads==[]


def test_directory_exact_roster_missing_file_fails_before_parse(tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    root=ws.directory("input",{"plans":[]})
    monkeypatch.setattr(cli.io,"read",lambda path:pytest.fail("unexpected read"))
    with pytest.raises(ValueError,match="roster incomplete"):
        cli.read_directory(root,("plans","attempt_sets"))


def test_directory_roster_is_fixed_not_controlled_by_content(tmp_path):
    ws=Workspace(tmp_path)
    root=ws.directory("input",{"plans":[{"path":"../outside.json"}],"attempt_sets":[]})
    assert cli.read_directory(root,("plans","attempt_sets"))=={
        "plans":[{"path":"../outside.json"}],"attempt_sets":[]}


@pytest.mark.skipif(os.name!="posix",reason="POSIX permission bits")
def test_nonprivate_input_directory_refused(tmp_path):
    ws=Workspace(tmp_path)
    root=ws.directory("input",{"plans":[]})
    root.chmod(0o755)
    with pytest.raises(ValueError,match="input directory must be private"):
        cli.read_directory(root,("plans",))


@pytest.mark.skipif(os.name!="posix",reason="POSIX permission bits")
def test_nonprivate_input_file_refused(tmp_path):
    ws=Workspace(tmp_path)
    root=ws.directory("input",{"plans":[]})
    (root/"plans.json").chmod(0o644)
    with pytest.raises(ValueError,match="input file must be private"):
        cli.read_directory(root,("plans",))


@pytest.mark.skipif(os.name!="posix",reason="symlink support")
def test_linked_directory_refused(tmp_path):
    ws=Workspace(tmp_path)
    root=ws.directory("input",{"plans":[]})
    link=tmp_path/"linked"
    link.symlink_to(root,target_is_directory=True)
    with pytest.raises(ValueError,match="private input directory"):
        cli.read_directory(link,("plans",))


@pytest.mark.skipif(os.name!="posix",reason="symlink support")
def test_linked_file_refused(tmp_path):
    ws=Workspace(tmp_path)
    root=ws.directory("input",{})
    external=ws.put("external",[])
    (root/"plans.json").symlink_to(external)
    with pytest.raises(ValueError,match="nonregular"):
        cli.read_directory(root,("plans",))


@pytest.mark.skipif(os.name!="posix",reason="FIFO support")
def test_fifo_refused_without_blocking(tmp_path):
    ws=Workspace(tmp_path)
    root=ws.directory("input",{})
    os.mkfifo(root/"plans.json",0o600)
    with pytest.raises(ValueError,match="nonregular"):
        cli.read_directory(root,("plans",))


def test_aggregate_raw_byte_budget_before_json_parse(tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    root=ws.directory("input",{"plans":[],"attempt_sets":[]})
    n=sum(f.stat().st_size for f in root.iterdir())
    monkeypatch.setattr(cli,"MAX_DIRECTORY_BYTES",n)
    assert cli.read_directory(root,("plans","attempt_sets"))=={"plans":[],"attempt_sets":[]}
    monkeypatch.setattr(cli,"MAX_DIRECTORY_BYTES",n-1)
    monkeypatch.setattr(cli.io,"read",lambda path:pytest.fail("unexpected read"))
    with pytest.raises(ValueError,match="aggregate study input file budget"):
        cli.read_directory(root,("plans","attempt_sets"))


def test_file_replacement_during_read_refused(tmp_path,monkeypatch):
    # Exercise the portable fallback; descriptor races are tested separately.
    monkeypatch.setattr(cli.private_dir,"supported",lambda:False)
    ws=Workspace(tmp_path)
    root=ws.directory("input",{"plans":[]})
    original=io.read
    def replace(path):
        value=original(path)
        path=Path(path)
        replacement=path.with_name("temporary.json")
        io.write(replacement,value)
        replacement.replace(path)
        return value
    monkeypatch.setattr(cli.io,"read",replace)
    with pytest.raises(ValueError,match="changed while loading"):
        cli.read_directory(root,("plans",))


def test_unexpected_file_appearing_during_read_refused(tmp_path,monkeypatch):
    # Exercise the portable fallback; descriptor races are tested separately.
    monkeypatch.setattr(cli.private_dir,"supported",lambda:False)
    ws=Workspace(tmp_path)
    root=ws.directory("input",{"plans":[]})
    original=io.read
    def insert(path):
        value=original(path)
        io.write(root/"unexpected.json",[])
        return value
    monkeypatch.setattr(cli.io,"read",insert)
    with pytest.raises(ValueError,match="unexpected study input file"):
        cli.read_directory(root,("plans",))


@pytest.mark.parametrize("raw",[b'{"x":1,"x":2}',b'NaN',b'\xff',b'[] trailing'])
def test_invalid_json_never_becomes_study_input(tmp_path,raw):
    ws=Workspace(tmp_path)
    root=ws.directory("input",{})
    path=root/"plans.json"
    path.write_bytes(raw)
    path.chmod(0o600)
    with pytest.raises(ValueError):
        cli.read_directory(root,("plans",))


def test_wrong_prepared_pin_no_reference_directory_access(tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    common,prepared,refs,sep_pin,direct=stage(ws,"matched",selected=[])
    monkeypatch.setattr(cli,"_reference_inputs",lambda *a:pytest.fail("unexpected reference read"))
    ws.refuse("freeze-attachment",["--prepared",common[-3],"--prepared-pin","0"*64,
                                   "--reference-dir",str(tmp_path/"missing")])


def test_wrong_manifest_pin_no_input_directory_access(tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    common,prepared,refs,sep_pin,direct=stage(ws,"matched",selected=[])
    monkeypatch.setattr(cli,"_pre_inputs",lambda *a:pytest.fail("unexpected pre input read"))
    ws.refuse("prepare",["--input-dir",str(tmp_path/"missing"),"--manifest",common[3],
                         "--manifest-pin","0"*64])
