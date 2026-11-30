"""Ordered private reads retain the exact roster and fail on changed commitments.

Native design validation occurs before raw attempt/plan reads. Protected
reference reads validate the original separation commitments before
opening physician evidence. No successful callback replaces scientific
replay or the descriptor-level roster and identity checks.
"""
import copy
import os
from pathlib import Path

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cli as io
from caeval import citation_private_directory as private
from caeval import citation_retained_study_bundle as bundle
from caeval import citation_retained_study_bundle_cli as cli
from tests_unit.test_citation_retained_study_bundle import prepare
from tests_unit.test_citation_retained_study_bundle_cli import Workspace


@pytest.fixture(params=[False,True],ids=["native","portable"])
def mode(request,monkeypatch):
    if request.param:
        monkeypatch.setattr(private,"supported",lambda:False)
    return request.param


def directory(tmp_path,values):
    tmp_path.chmod(0o700)
    path=tmp_path/"inputs"
    path.mkdir(mode=0o700)
    for name,value in values.items():
        io.write(path/(name+".json"),value)
    return path


def test_ordered_validation_observes_each_exact_value_once(tmp_path,mode):
    values={"first":{"x":1},"second":{"x":2},"third":{"x":3}}
    path=directory(tmp_path,values)
    visits=[]
    result=private.read_directory(path,tuple(values),4096,order=["third","first","second"],
                                  validate=lambda role,value:visits.append((role,value)))
    assert result==values
    assert visits==[(name,values[name]) for name in ("third","first","second")]


@pytest.mark.parametrize("order",[[],["first"],["first","first"],["first","unknown"],
                                ["first",None],"first,second",{"first","second"}])
def test_invalid_order_refused_before_any_file_open(tmp_path,mode,monkeypatch,order):
    path=directory(tmp_path,{"first":1,"second":2})
    monkeypatch.setattr(private,"_read_descriptor",lambda *a,**kw:pytest.fail("unexpected read"))
    monkeypatch.setattr(private,"_read_path",lambda *a,**kw:pytest.fail("unexpected read"))
    with pytest.raises(ValueError,match="read order"):
        private.read_directory(path,("first","second"),4096,order=order)


@pytest.mark.parametrize("validator",[False,"validator",{},[]])
def test_invalid_callback_refused_before_any_file_open(tmp_path,mode,monkeypatch,validator):
    path=directory(tmp_path,{"first":1})
    monkeypatch.setattr(private,"_read_descriptor",lambda *a,**kw:pytest.fail("unexpected read"))
    monkeypatch.setattr(private,"_read_path",lambda *a,**kw:pytest.fail("unexpected read"))
    with pytest.raises(ValueError,match="validator"):
        private.read_directory(path,("first",),4096,validate=validator)


def test_failed_validation_never_reads_later_files(tmp_path,mode,monkeypatch):
    path=directory(tmp_path,{"first":1,"second":2,"third":3})
    reads=[]
    if private.supported():
        original=private._read_at
        def track(fd,name,expected):
            reads.append(name)
            return original(fd,name,expected)
        monkeypatch.setattr(private,"_read_at",track)
    else:
        original=io.read
        def track(path):
            reads.append(Path(path).name)
            return original(path)
        monkeypatch.setattr(private.io,"read",track)
    def validate(role,value):
        if role=="second":
            raise ValueError("synthetic validation failure")
    with pytest.raises(ValueError,match="synthetic validation failure"):
        private.read_directory(path,("first","second","third"),4096,
                               order=("second","third","first"),validate=validate)
    assert reads==["second.json"]


def test_ordered_reader_checks_aggregate_budget_before_callback(tmp_path,mode):
    path=directory(tmp_path,{"first":1,"second":2})
    with pytest.raises(ValueError,match="aggregate study input"):
        private.read_directory(path,("first","second"),1,order=("second","first"),
                               validate=lambda *a:pytest.fail("unexpected callback"))


def test_ordered_reader_checks_missing_roster_before_callback(tmp_path,mode):
    path=directory(tmp_path,{"first":1})
    with pytest.raises(ValueError,match="roster incomplete"):
        private.read_directory(path,("first","second"),4096,order=("second","first"),
                               validate=lambda *a:pytest.fail("unexpected callback"))


def test_successful_callback_does_not_bypass_final_identity_check(tmp_path,mode):
    path=directory(tmp_path,{"first":1,"second":2})
    def validate(role,value):
        if role=="second":
            replacement=path/"replacement.json"
            io.write(replacement,1)
            replacement.replace(path/"first.json")
    with pytest.raises(ValueError,match="file changed"):
        private.read_directory(path,("first","second"),4096,order=("first","second"),validate=validate)


def test_successful_callback_does_not_bypass_final_roster_check(tmp_path,mode):
    path=directory(tmp_path,{"first":1,"second":2})
    def validate(role,value):
        if role=="second":
            io.write(path/"extra.json",{})
    with pytest.raises(ValueError,match="unexpected study input file"):
        private.read_directory(path,("first","second"),4096,order=("first","second"),validate=validate)


@pytest.mark.parametrize("scope",["matched","protected"])
def test_pre_input_reader_rejects_resealed_native_pin_before_raw_reads(tmp_path,scope,mode,monkeypatch):
    common,refs,pin,_=prepare(scope,selected=[])
    inputs,manifest=common[:2]
    path=directory(tmp_path,inputs)
    name="cohort_design"
    original=inputs[name]
    changed=qual.seal(original["schema"],{**original["payload"],"unexpected_field":True})
    file=path/(name+".json")
    file.unlink()
    io.write(file,changed)
    reads=[]
    if private.supported():
        original_read=private._read_at
        def track(fd,name,expected):
            reads.append(name)
            return original_read(fd,name,expected)
        monkeypatch.setattr(private,"_read_at",track)
    else:
        original_read=io.read
        def track(path):
            reads.append(Path(path).name)
            return original_read(path)
        monkeypatch.setattr(private.io,"read",track)
    with pytest.raises(ValueError):
        cli._pre_inputs(path,scope,manifest)
    assert reads==["cohort_design.json"]


@pytest.mark.parametrize("scope",["matched","protected"])
def test_committed_pre_input_reader_preserves_native_input_values(tmp_path,scope,mode):
    common,refs,pin,_=prepare(scope,selected=[])
    inputs,manifest=common[:2]
    path=directory(tmp_path,inputs)
    assert cli._pre_inputs(path,scope,manifest)==inputs


@pytest.mark.parametrize("scope",["matched","protected"])
def test_committed_array_change_is_refused_not_silently_discarded(tmp_path,scope,mode):
    common,refs,pin,_=prepare(scope,selected=[])
    inputs,manifest=common[:2]
    changed=copy.deepcopy(inputs)
    changed["attempt_sets"].append({"unexpected":"attempt"})
    path=directory(tmp_path,changed)
    with pytest.raises(ValueError,match="committed study input differs"):
        cli._pre_inputs(path,scope,manifest)


@pytest.mark.parametrize("scope",["matched","protected"])
def test_reference_commitment_reader_preserves_original_snapshot(tmp_path,scope,mode):
    common,refs,pin,_=prepare(scope,selected=[])
    attachment=bundle.freeze_attachment(common[3],common[4],refs,pin)
    path=directory(tmp_path,refs)
    assert cli._reference_inputs(path,scope,attachment)==refs


@pytest.mark.parametrize("field",["access","attestations","as_of","separation_receipt"])
def test_protected_audit_change_refused_before_evidence_read(tmp_path,mode,monkeypatch,field):
    common,refs,pin,_=prepare("protected",selected=[])
    attachment=bundle.freeze_attachment(common[3],common[4],refs,pin)
    changed=copy.deepcopy(refs)
    if field=="separation_receipt":
        item=changed[field]
        changed[field]=qual.seal(item["schema"],{**item["payload"],"unexpected_field":True})
    elif field=="as_of":
        changed[field]="2020-01-01"
    else:
        changed[field].append({"unexpected":"audit item"})
    path=directory(tmp_path,changed)
    read=[]
    if private.supported():
        original=private._read_at
        def track(fd,name,expected):
            read.append(name)
            return original(fd,name,expected)
        monkeypatch.setattr(private,"_read_at",track)
    else:
        original=io.read
        def track(path):
            read.append(Path(path).name)
            return original(path)
        monkeypatch.setattr(private.io,"read",track)
    with pytest.raises(ValueError):
        cli._reference_inputs(path,"protected",attachment)
    assert field+".json" in read
    assert "evidence.json" not in read


@pytest.mark.parametrize("scope",["matched","protected"])
def test_reference_evidence_changed_after_attachment_is_refused(tmp_path,scope,mode):
    common,refs,pin,_=prepare(scope,selected=[])
    attachment=bundle.freeze_attachment(common[3],common[4],refs,pin)
    changed=copy.deepcopy(refs)
    changed["evidence"].append({"unexpected":"reference"})
    path=directory(tmp_path,changed)
    with pytest.raises(ValueError,match="committed study input differs"):
        cli._reference_inputs(path,scope,attachment)


def test_committed_reader_does_not_allow_metadata_to_choose_filename(tmp_path,mode,monkeypatch):
    path=directory(tmp_path,{"first":1})
    entry=bundle._entry("first",1,None,None)
    entry["role"]="../other"
    monkeypatch.setattr(cli,"read_directory",lambda *a,**kw:pytest.fail("unexpected file access"))
    with pytest.raises(ValueError,match="committed input role"):
        cli._committed_reader(path,("first",),[entry],("first",))


def test_committed_reader_rejects_duplicate_role_without_file_access(tmp_path,mode,monkeypatch):
    path=directory(tmp_path,{"first":1,"second":2})
    entry=bundle._entry("first",1,None,None)
    monkeypatch.setattr(cli,"read_directory",lambda *a,**kw:pytest.fail("unexpected file access"))
    with pytest.raises(ValueError,match="committed input role"):
        cli._committed_reader(path,("first","second"),[entry,entry],("first","second"))
