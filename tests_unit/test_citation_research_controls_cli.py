"""Offline research-control command acceptance using synthetic artifacts."""
import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cli as io
from caeval import citation_research_controls_cli as cli
from caeval import citation_protected_policy_cohort_cli as protected_cli
from tests_unit.test_citation_applicability import plan, all_submissions
from tests_unit.test_citation_evaluator_comparison import design as evaluator_design, output
from tests_unit.test_citation_research_separation import fixture as split_fixture, attest, CUTOFF
from tests_unit.test_citation_screening_policy import spec as policy_spec
from tests_unit.test_citation_evaluator_version_monitor import spec as monitor_spec, observation
from tests_unit.test_citation_protected_policy_cohort import fixture as protected_fixture
from caeval import citation_evaluator_version_monitor as monitor


def put(root,name,value):
    p=root/name
    io.write(p,value)
    return str(p)


def run(root,action,args,name=None,handler=cli.main):
    destination=root/(name or action+".json")
    assert handler([action,*map(str,args),"--out",str(destination)])==0
    return str(destination),io.read(destination)


def test_split_cli_replays_exact_attested_inventory(tmp_path):
    tmp_path.chmod(0o700)
    cohort,spec,entries=split_fixture()
    root=tmp_path
    common=["--cohort-design",put(root,"cohort.json",cohort),"--cohort-pin",cohort["sha256"]]
    path,design=run(root,"split-freeze",[*common,"--spec",put(root,"split-spec.json",spec)])
    report_args=[*common,"--design",path,"--design-pin",design["sha256"],
                 "--access",put(root,"access.json",entries),
                 "--attestations",put(root,"attest.json",attest(spec,entries)),"--as-of",CUTOFF]
    receipt_path,report=run(root,"split-report",report_args)
    assert report["payload"]["declared_metadata_checks_clear"]
    _,verified=run(root,"split-verify",[*report_args,"--receipt",receipt_path,
                                        "--receipt-pin",report["sha256"]])
    assert verified==report


def test_policy_cli_keeps_unknown_references(tmp_path,capsys):
    tmp_path.chmod(0o700)
    root=tmp_path
    p=plan()
    z=evaluator_design(p)
    common=["--plan",put(root,"plan.json",p),"--plan-pin",p["sha256"],
            "--comparison",put(root,"comparison.json",z),"--comparison-pin",z["sha256"]]
    path,design=run(root,"policy-freeze",[*common,"--spec",put(root,"policy-spec.json",policy_spec())])
    ref=qual.report(p,p["sha256"],[])
    args=[*common,"--design",path,"--design-pin",design["sha256"],
          "--outputs",put(root,"outputs.json",[output(p,z,"one")]),
          "--submissions",put(root,"reviews.json",[]),
          "--reference",put(root,"reference.json",ref),"--reference-pin",ref["sha256"]]
    receipt,report=run(root,"policy-report",args)
    assert report["payload"]["policy_count"]==5
    assert not report["payload"]["clinical_validation"]
    _,verified=run(root,"policy-verify",[*args,"--receipt",receipt,"--receipt-pin",report["sha256"]])
    assert verified==report
    stdout=capsys.readouterr().out
    assert "Synthetic" not in stdout and str(root) not in stdout


def test_monitor_cli_preserves_sticky_historical_change(tmp_path):
    tmp_path.chmod(0o700)
    root=tmp_path
    raw=monitor_spec()
    path,baseline=run(root,"monitor-freeze",["--spec",put(root,"baseline-spec.json",raw)])
    assert baseline==monitor.freeze(raw)
    common=["--baseline",path,"--baseline-pin",baseline["sha256"]]
    row=observation(baseline,field="prompt_sha256")
    raw=row["observation"]["payload"]["observation"]
    _,issued=run(root,"monitor-observe",[*common,"--observation",put(root,"observation.json",raw)])
    assert issued==row["observation"]
    args=[*common,"--observations",put(root,"history.json",[row]),"--as-of","2026-01-05"]
    receipt,report=run(root,"monitor-report",args)
    assert report["payload"]["entries_with_declared_change"]==1
    _,verified=run(root,"monitor-verify",[*args,"--receipt",receipt,"--receipt-pin",report["sha256"]])
    assert verified==report


def test_protected_cohort_cli_replays_exact_composed_study(tmp_path):
    tmp_path.chmod(0o700)
    root=tmp_path
    (cohort,cp,inventory,ip,split,sp,evaluator,ep,design,dp,evidence,outputs,
     access,attestations,cutoff,audit,ap)=protected_fixture()
    base=["--cohort-design",put(root,"cohort.json",cohort),"--cohort-pin",cp,
          "--split",put(root,"split.json",split),"--split-pin",sp,
          "--evaluator-design",put(root,"evaluator.json",evaluator),"--evaluator-pin",ep]
    path,created=run(root,"freeze",[*base,"--policy-spec",put(root,"spec.json",design["payload"]["policy_spec"])],
                     handler=protected_cli.main)
    assert created==design
    common=[*base,"--design",path,"--design-pin",dp,
            "--inventory",put(root,"inventory.json",inventory),"--inventory-pin",ip]
    proof=next(row for row in evidence if row["unit_id"]=="three" and row["arm_id"]=="a")
    _,child=run(root,"child-design",[*common,"--unit","three","--arm","a",
                "--plan",put(root,"plan.json",proof["plan"])],handler=protected_cli.main)
    assert child["comparison"]["payload"]["plan_sha256"]==proof["plan"]["sha256"]
    args=[*common,"--evidence",put(root,"evidence.json",evidence),
          "--outputs-by-cell",put(root,"outputs.json",outputs),
          "--access",put(root,"access.json",access),"--attestations",put(root,"attest.json",attestations),
          "--as-of",cutoff,"--separation-receipt",put(root,"audit.json",audit),
          "--separation-receipt-pin",ap]
    receipt,report=run(root,"report",args,handler=protected_cli.main)
    assert report["payload"]["protected_planned_response_cell_count"]==2
    _,verified=run(root,"verify",[*args,"--receipt",receipt,"--receipt-pin",report["sha256"]],
                   handler=protected_cli.main)
    assert verified==report


def test_cli_refusal_does_not_overwrite_artifact(tmp_path):
    tmp_path.chmod(0o700)
    root=tmp_path
    path=put(root,"spec.json",monitor_spec())
    receipt,baseline=run(root,"monitor-freeze",["--spec",path])
    assert cli.main(["monitor-freeze","--spec",path,"--out",receipt])==2
    assert io.read(receipt)==baseline
    with pytest.raises(SystemExit):
        cli.main(["monitor-report","--out",str(root/"bad.json")])
    assert not (root/"bad.json").exists()
