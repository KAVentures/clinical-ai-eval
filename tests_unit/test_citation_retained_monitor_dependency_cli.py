"""Private CLI acceptance for monitoring, history and handoff dependencies."""
import copy

import pytest

from caeval import citation_evaluator_cohort_retained_cli as cli
from caeval import citation_research_controls_cli as control_cli
from caeval import citation_retained_cohort_monitor as impact
from caeval import citation_retained_monitor_history as history
from caeval import citation_retained_handoff_dependency as dependency
from tests_unit.test_citation_retained_cohort_cli import PrivateFiles
from tests_unit.test_citation_retained_handoff_revision_cli import inputs, audit_flags
from tests_unit.test_citation_retained_cohort_monitor import (
    BASE, NEXT, LATER, setup, all_observations, observation,
)
from tests_unit.test_citation_retained_monitor_history import snapshot
from tests_unit.test_citation_retained_handoff_dependency import setup as dependency_setup
from tests_unit.test_citation_retained_handoff_dependency import snapshot as handoff_snapshot


def monitor_inputs(fs,common,scoped):
    args,receipt,pin,design,dp=common
    length=18 if scoped else 12
    freeze,locked=inputs(fs,args[:length],scoped)
    evidence=args[length]
    audit=args[length+1:length+6] if scoped else ()
    base,bp,hd,hp,supplements=args[-5:]
    partition=["--partition","qualification"] if scoped else []
    flags=[*locked,*partition,"--evidence",fs.put("evidence",evidence),
           *(audit_flags(fs,audit) if scoped else []),
           *fs.pin("base-report",base),*fs.pin("handoff-design",hd,"handoff-pin"),
           "--supplements",fs.put("supplements",supplements),
           *fs.pin("handoff-receipt",receipt)]
    return [*freeze,*partition],flags


@pytest.mark.parametrize("scoped",[False,True])
def test_monitor_cli_roster_freeze_baseline_and_report(scoped,tmp_path,capsys):
    fs=PrivateFiles(tmp_path)
    common=setup(scoped=scoped)
    args,receipt,pin,design,dp=common
    prefix="protected-" if scoped else ""
    freeze,flags=monitor_inputs(fs,common,scoped)
    _,roster=fs.run(prefix+"monitor-roster",freeze)
    assert roster["payload"]["entries"]==design["payload"]["entry_roster"]
    path,actual=fs.run(prefix+"monitor-freeze",[*flags,"--spec",fs.put("spec",design["payload"]["spec"])])
    assert actual==design
    values=[*flags,"--monitor-design",path,"--monitor-pin",dp]
    baseline_path,baseline=fs.run(prefix+"monitor-baseline",values)
    assert baseline==design["payload"]["original_monitor_baseline"]
    obs=all_observations(common)
    # Use the original canonical monitor CLI for a retained observation.
    observation_path=fs.put("observation",obs[0]["observation"]["payload"]["observation"])
    out=str(tmp_path/"observation-receipt.json")
    assert control_cli.main(["monitor-observe","--baseline",baseline_path,
                             "--baseline-pin",baseline["sha256"],
                             "--observation",observation_path,"--out",out])==0
    from caeval import citation_applicability_cli as io
    assert io.read(out)==obs[0]["observation"]
    command=[*values,"--observations",fs.put("observations",obs),"--monitor-as-of",NEXT]
    path,result=fs.run(prefix+"monitor-report",command)
    assert result==impact.report(*common,obs,NEXT)
    _,verified=fs.run(prefix+"monitor-verify",[*command,"--receipt",path,"--receipt-pin",result["sha256"]])
    assert result==verified
    assert cli.main([prefix+"monitor-report",*command,"--out",path])==2
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err


@pytest.mark.parametrize("scoped",[False,True])
def test_monitor_history_cli_with_independent_prior_pin(scoped,tmp_path):
    fs=PrivateFiles(tmp_path)
    common=setup(scoped=scoped)
    prefix="protected-" if scoped else ""
    _,flags=monitor_inputs(fs,common,scoped)
    values=[*flags,*fs.pin("monitor-design",common[3],"monitor-pin")]
    first=snapshot(common,all_observations(common))
    anchor=history.report(*common,[first])["payload"]["latest_checkpoint_sha256"]
    obs=[*first["observations"],observation(common,"a","one",LATER,field="prompt_sha256")]
    second=snapshot(common,obs,LATER)
    snapshots=[first,second]
    command=[*values,"--snapshots",fs.put("snapshots",snapshots),"--expected-prior",anchor]
    path,result=fs.run(prefix+"monitor-history",command)
    assert result==history.report(*common,snapshots,expected_prior=anchor)
    _,verified=fs.run(prefix+"monitor-history-verify",[*command,"--receipt",path,"--receipt-pin",result["sha256"]])
    assert verified==result
    assert result["payload"]["prior_checkpoint_pin_matched"]
    assert cli.main([prefix+"monitor-history",*command,"--out",path])==2


def test_monitor_history_cli_omission_refuses_publication(tmp_path):
    fs=PrivateFiles(tmp_path)
    common=setup()
    _,flags=monitor_inputs(fs,common,False)
    values=[*flags,*fs.pin("monitor-design",common[3],"monitor-pin")]
    changed=observation(common,"a","one",BASE,field="prompt_sha256")
    old=snapshot(common,[changed,*all_observations(common)])
    new=snapshot(common,all_observations(common,LATER),LATER)
    command=[*values,"--snapshots",fs.put("snapshots",[old,new])]
    fs.fail("monitor-history",command,"refused")


def test_monitor_cli_wrong_partition_refuses_before_reporting(tmp_path):
    fs=PrivateFiles(tmp_path)
    common=setup(scoped=True)
    _,flags=monitor_inputs(fs,common,True)
    flags[flags.index("--partition")+1]="external"
    values=[*flags,*fs.pin("monitor-design",common[3],"monitor-pin")]
    command=[*values,"--observations",fs.put("observations",[]),"--monitor-as-of",NEXT]
    fs.fail("protected-monitor-report",command,"refused")


@pytest.mark.parametrize("scoped",[False,True])
def test_handoff_dependency_cli_exact_replay(scoped,tmp_path,capsys):
    fs=PrivateFiles(tmp_path)
    common,hd,evidence,audit=dependency_setup(scoped=scoped)
    prefix="protected-" if scoped else ""
    _,flags=inputs(fs,common,scoped)
    old=handoff_snapshot(common,hd,[],scoped=scoped,audit=audit)
    new=handoff_snapshot(common,hd,evidence,scoped=scoped,audit=audit)
    values=[*flags,*(audit_flags(fs,audit) if scoped else []),
            *fs.pin("handoff-design",hd,"handoff-pin"),
            "--previous",fs.put("previous",old),"--current",fs.put("current",new)]
    path,result=fs.run(prefix+"handoff-dependency",values)
    expected=(dependency.protected_report(common,audit,hd,hd["sha256"],old,new) if scoped
              else dependency.report(common,hd,hd["sha256"],old,new))
    assert result==expected
    _,verified=fs.run(prefix+"verify-handoff-dependency",[*values,"--receipt",path,"--receipt-pin",result["sha256"]])
    assert result==verified
    assert cli.main([prefix+"handoff-dependency",*values,"--out",path])==2
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err


def test_dependency_cli_wrong_current_handoff_pin_refuses_publication(tmp_path):
    fs=PrivateFiles(tmp_path)
    common,hd,evidence,audit=dependency_setup()
    _,flags=inputs(fs,common,False)
    old=handoff_snapshot(common,hd,[])
    new=handoff_snapshot(common,hd,evidence)
    new["handoff_sha256"]=old["handoff_sha256"]
    values=[*flags,*fs.pin("handoff-design",hd,"handoff-pin"),
            "--previous",fs.put("previous",old),"--current",fs.put("current",new)]
    fs.fail("handoff-dependency",values,"refused")
