"""Private publication acceptance for consolidated handoff and reference revisions."""
import copy

import pytest

from caeval import citation_evaluator_cohort_retained_cli as cli
from caeval import citation_retained_cohort_handoff as handoff
from caeval import citation_retained_reference_revision as revision
from tests_unit.test_citation_retained_cohort_cli import PrivateFiles
from tests_unit.test_citation_retained_cohort_handoff import fixture, protected_fixture, spec
from tests_unit.test_citation_retained_reference_revision import fixture as revision_fixture, snapshot
from tests_unit.test_citation_protected_retained_cohort import setup as protected_setup
from caeval import citation_protected_retained_cohort as protected


def inputs(fs, args, scoped):
    if scoped:
        cd,cp,inv,ip,split,sp,ed,ep,pd,pp,rd,rp,design,dp,plans,attempts,lock,lp=args
        freeze=[*fs.pin("cohort-design",cd,"cohort-pin"),*fs.pin("split",split),
                *fs.pin("evaluator-design",ed,"evaluator-pin"),
                *fs.pin("policy-design",pd,"policy-pin"),*fs.pin("retained-design",rd,"retained-pin"),
                *fs.pin("design",design)]
    else:
        cd,cp,inv,ip,ed,ep,design,dp,plans,attempts,lock,lp=args
        freeze=[*fs.pin("cohort-design",cd,"cohort-pin"),*fs.pin("evaluator-design",ed,"evaluator-pin"),
                *fs.pin("design",design)]
    locked=[*freeze,*fs.pin("inventory",inv),"--plans",fs.put("plans",plans),
            "--attempt-sets",fs.put("attempts",attempts),*fs.pin("lock-receipt",lock,"lock-pin")]
    return freeze,locked


def audit_flags(fs,audit):
    access,attestations,as_of,separation,sep_pin=audit
    return ["--access",fs.put("access",access),"--attestations",fs.put("attestations",attestations),
            "--as-of",as_of,*fs.pin("separation-receipt",separation,"separation-pin")]


@pytest.mark.parametrize("scoped",[False,True])
def test_handoff_cli_freeze_replay_verify(scoped,tmp_path,capsys):
    fs=PrivateFiles(tmp_path)
    args=protected_fixture() if scoped else fixture()
    prefix="protected-" if scoped else ""
    length=18 if scoped else 12
    freeze,locked=inputs(fs,args[:length],scoped)
    evidence=args[length]
    audit=args[length+1:length+6] if scoped else ()
    base,bp,hd,hp,supplements=args[-5:]
    hd_path,actual=fs.run(prefix+"handoff-freeze",[*freeze,"--spec",fs.put("spec",spec())])
    assert hd==actual
    command=[*locked,"--evidence",fs.put("evidence",evidence),
             *(audit_flags(fs,audit) if scoped else []),
             *fs.pin("base-report",base),"--handoff-design",hd_path,"--handoff-pin",hp,
             "--supplements",fs.put("supplements",supplements)]
    path,result=fs.run(prefix+"handoff-report",command)
    fn=handoff.protected_report if scoped else handoff.report
    assert result==fn(*args)
    assert result["payload"]["all_required_components_replayed"]
    _,verified=fs.run(prefix+"handoff-verify",[*command,"--receipt",path,"--receipt-pin",result["sha256"]])
    assert verified==result
    assert cli.main([prefix+"handoff-report",*command,"--out",path])==2
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err


@pytest.mark.parametrize("scoped",[False,True])
def test_reference_revision_cli_replays_both_pinned_snapshots(scoped,tmp_path,capsys):
    fs=PrivateFiles(tmp_path)
    if scoped:
        common,plans,attempts,evidence,audit=protected_setup()
        lock=protected.lock(*common,plans,attempts)
        locked=(*common,plans,attempts,lock,lock["sha256"])
    else:
        locked,evidence=revision_fixture()
        audit=()
    _,base=inputs(fs,locked,scoped)
    old=snapshot(locked,[],scoped,audit)
    new=snapshot(locked,evidence,scoped,audit)
    command=[*base,*(audit_flags(fs,audit) if scoped else []),
             "--previous",fs.put("previous",old),"--current",fs.put("current",new)]
    prefix="protected-" if scoped else ""
    path,result=fs.run(prefix+"reference-revision",command)
    fn=revision.protected_report if scoped else revision.report
    assert result==fn(*locked,*audit,old,new)
    _,verified=fs.run(prefix+"verify-reference-revision",[*command,"--receipt",path,"--receipt-pin",result["sha256"]])
    assert verified==result
    assert not result["payload"]["previous_reference_superseded"]
    assert cli.main([prefix+"reference-revision",*command,"--out",path])==2
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err


def test_handoff_cli_wrong_component_pin_refuses_publication(tmp_path):
    fs=PrivateFiles(tmp_path)
    args=fixture()
    _,locked=inputs(fs,args[:12],False)
    evidence,base,bp,hd,hp,supplements=args[12:]
    wrong=copy.deepcopy(supplements)
    wrong["source_lineage"]["receipt_sha256"]="0"*64
    command=[*locked,"--evidence",fs.put("evidence",evidence),
             *fs.pin("base-report",base),*fs.pin("handoff-design",hd,"handoff-pin"),
             "--supplements",fs.put("supplements",wrong)]
    fs.fail("handoff-report",command,"refused")


def test_revision_cli_wrong_snapshot_pin_refuses_publication(tmp_path):
    fs=PrivateFiles(tmp_path)
    locked,evidence=revision_fixture()
    _,base=inputs(fs,locked,False)
    old=snapshot(locked,[])
    new=snapshot(locked,evidence)
    new["receipt_sha256"]="0"*64
    command=[*base,"--previous",fs.put("previous",old),"--current",fs.put("current",new)]
    fs.fail("reference-revision",command,"refused")
