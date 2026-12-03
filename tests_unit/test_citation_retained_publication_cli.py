"""CLI publication boundary tests without invoking scientific evaluation.

These tests exercise the actual command parsers, early destination checks
and writer, using a synthetic execution result. They are not substitutes
for the full bundle workflow or clinical research tests.
"""
import os

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cli as io
from caeval import citation_private_directory as private
from caeval import citation_retained_study_bundle_cli as bundle
from caeval import citation_retained_bundle_investigation_cli as inv
from caeval import citation_retained_bundle_lifecycle_cli as mon


P="0"*64
COMMON=["--input-dir","unused","--manifest","unused","--manifest-pin",P,
        "--prepared","unused","--prepared-pin",P]
SNAP=["--reference-dir","unused","--attachment","unused","--attachment-pin",P,
      "--result","unused","--result-pin",P]


@pytest.fixture(params=[
    (bundle,["prepare","--input-dir","unused","--manifest","unused","--manifest-pin",P]),
    (inv,["inventory",*COMMON,*SNAP]),
    (mon,["roster",*COMMON]),
],ids=["bundle","investigation","lifecycle"])
def command(request,tmp_path):
    tmp_path.chmod(0o700)
    return request.param


def test_private_writer_used_by_every_cli(command,tmp_path,monkeypatch,capsys):
    module,args=command
    result=qual.seal("synthetic-publication/1",{"research_only":True})
    monkeypatch.setattr(module,"_execute",lambda a:result)
    actual=private.write_private_file
    calls=[]
    def record(path,value):
        calls.append(value)
        actual(path,value)
    monkeypatch.setattr(private,"write_private_file",record)
    target=tmp_path/"receipt.json"
    assert module.main([*args,"--out",str(target)])==0
    assert calls==[result]
    assert private.read_private_file(target)==result
    output=capsys.readouterr()
    assert result["sha256"] in output.out
    assert str(tmp_path) not in output.out+output.err


def test_existing_destination_rejected_before_execution(command,tmp_path,monkeypatch,capsys):
    module,args=command
    target=tmp_path/"prior.json"
    io.write(target,{"prior":True})
    monkeypatch.setattr(module,"_execute",lambda *a:pytest.fail("unexpected scientific execution"))
    assert module.main([*args,"--out",str(target)])==2
    assert io.read(target)=={"prior":True}
    output=capsys.readouterr()
    assert not output.out
    assert str(tmp_path) not in output.err


@pytest.mark.skipif(os.name!="posix",reason="POSIX permission bits")
def test_shared_destination_rejected_before_execution(command,tmp_path,monkeypatch,capsys):
    module,args=command
    shared=tmp_path/"shared"
    shared.mkdir(mode=0o755)
    shared.chmod(0o755)
    target=shared/"receipt.json"
    monkeypatch.setattr(module,"_execute",lambda *a:pytest.fail("unexpected scientific execution"))
    assert module.main([*args,"--out",str(target)])==2
    assert not target.exists()
    output=capsys.readouterr()
    assert not output.out
    assert str(tmp_path) not in output.err


def test_publication_failure_never_prints_receipt_pin(command,tmp_path,monkeypatch,capsys):
    module,args=command
    result=qual.seal("synthetic-publication/1",{"research_only":True})
    monkeypatch.setattr(module,"_execute",lambda a:result)
    def fail(path,value):
        raise OSError("private synthetic path "+str(path))
    monkeypatch.setattr(private,"write_private_file",fail)
    target=tmp_path/"receipt.json"
    assert module.main([*args,"--out",str(target)])==2
    assert not target.exists()
    output=capsys.readouterr()
    assert not output.out
    assert result["sha256"] not in output.err
    assert str(tmp_path) not in output.err


def test_intervening_destination_creation_cannot_replace_existing_file(command,tmp_path,monkeypatch,capsys):
    module,args=command
    target=tmp_path/"receipt.json"
    result=qual.seal("synthetic-publication/1",{"research_only":True})
    def execute(a):
        io.write(target,{"intervening":True})
        return result
    monkeypatch.setattr(module,"_execute",execute)
    assert module.main([*args,"--out",str(target)])==2
    assert io.read(target)=={"intervening":True}
    output=capsys.readouterr()
    assert not output.out
    assert result["sha256"] not in output.err


def test_projection_comparison_respects_individual_json_budget(monkeypatch):
    expected={"first":{"text":"a"*100},"second":{"text":"b"*100}}
    limit=max(len(qual.canonical(value)) for value in expected.values())
    monkeypatch.setattr(qual,"MAX_JSON",limit)
    with pytest.raises(ValueError):
        qual.canonical(expected)
    bundle._same_projected_files(dict(expected),expected)


def test_projection_comparison_rejects_changed_member_and_roster():
    expected={"first":{"x":1},"second":{"x":2}}
    for candidate in ({"first":{"x":1}},
                      {"first":{"x":1},"second":{"x":2},"extra":{}},
                      {"first":{"x":1},"second":{"x":3}}):
        with pytest.raises(ValueError):
            bundle._same_projected_files(candidate,expected)
