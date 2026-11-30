"""End-to-end offline research command contract using synthetic evidence."""
import json

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_cli as io
from caeval import citation_evaluator_comparison as ev
from caeval import citation_reference_research_cli as cli
from caeval import citation_third_reader as third
from caeval import citation_evaluator_cohort_cli as cohort_cli
from tests_unit.test_citation_applicability import plan,all_submissions,rows_for
from tests_unit.test_citation_evaluator_comparison import design
from tests_unit.test_citation_third_reader import design as third_design
from tests_unit.test_citation_evaluator_artifacts import fixture as artifact_fixture
from tests_unit.test_citation_evaluator_cohort import fixture as cohort_fixture


def put(root,name,value):
    p=root/name
    io.write(p,value)
    return p


def run(root,action,args,name=None,handler=cli.main):
    dest=root/(name or action+".json")
    assert handler([action,*map(str,args),"--out",str(dest)])==0
    return dest,io.read(dest)


def test_reference_research_cli(tmp_path,capsys):
    tmp_path.chmod(0o700)
    p,z,packet,attempts=artifact_fixture()
    root=tmp_path
    plan_path=put(root,"plan.json",p)
    common=["--plan",plan_path,"--plan-pin",p["sha256"]]
    spec_path=put(root,"evaluator-spec.json",z["payload"]["spec"])
    design_path,created=run(root,"evaluator-design",[*common,"--spec",spec_path])
    assert created==z
    scoped=[*common,"--design",design_path,"--design-pin",z["sha256"]]
    packet_path,issued=run(root,"evaluator-packet",[*scoped,"--evaluator","one"])
    assert issued==packet
    attempts_path=put(root,"attempts.json",attempts)
    execution=[*scoped,"--evaluator","one","--packet-pin",packet["sha256"],
               "--attempts",attempts_path]
    _,result=run(root,"artifact-replay",execution)
    output=result["output"]
    receipt=result["receipt"]
    output_path=put(root,"screening-output.json",output)
    receipt_path=put(root,"artifact-receipt.json",receipt)
    _,verified=run(root,"verify-artifacts",[*execution,"--output",output_path,
                   "--output-pin",output["sha256"],"--receipt",receipt_path,
                   "--receipt-pin",receipt["sha256"]])
    assert verified==result
    output_inventory=put(root,"outputs.json",[{"output":output,"output_sha256":output["sha256"]}])
    reviews=all_submissions(p)
    reference=qual.report(p,p["sha256"],reviews)
    review_path=put(root,"reviews.json",reviews)
    reference_path=put(root,"reference.json",reference)
    ref_args=["--submissions",review_path,"--reference",reference_path,
              "--reference-pin",reference["sha256"]]
    comparison_args=[*scoped,*ref_args,"--outputs",output_inventory]
    comparison_path,comparison=run(root,"compare",comparison_args)
    assert comparison["payload"]["supplied_evaluator_output_count"]==1
    _,verified=run(root,"verify-comparison",[*comparison_args,"--receipt",comparison_path,
                                             "--receipt-pin",comparison["sha256"]])
    assert verified==comparison
    paired_path,paired=run(root,"paired",comparison_args)
    assert paired["payload"]["matched_pair_count"]==1
    _,verified=run(root,"verify-paired",[*comparison_args,"--receipt",paired_path,
                                        "--receipt-pin",paired["sha256"]])
    assert verified==paired
    agreement_path,agreement=run(root,"agreement",[*common,"--submissions",review_path])
    _,verified=run(root,"verify-agreement",[*common,"--submissions",review_path,
                                           "--receipt",agreement_path,"--receipt-pin",agreement["sha256"]])
    assert verified==agreement
    t=third_design(p)
    t_spec=put(root,"third-spec.json",t["payload"]["spec"])
    t_design,created=run(root,"third-design",[*common,"--spec",t_spec])
    assert created==t
    t_common=[*common,"--design",t_design,"--design-pin",t["sha256"]]
    extra=[]
    for role,original in (("coverage","c-one"),("source","s-one")):
        _,packet=run(root,"third-packet",[*t_common,"--role",role],name=role+"-packet.json")
        _,rows=rows_for(p,original)
        path=put(root,role+"-rows.json",rows)
        _,review=run(root,"third-submit",[*t_common,"--role",role,
                     "--reviewer",packet["payload"]["reviewer"],"--packet-pin",packet["sha256"],
                     "--rows",path],name=role+"-submission.json")
        extra.append({"submission":review,"submission_sha256":review["sha256"]})
    extra_path=put(root,"third-submissions.json",extra)
    report_args=[*t_common,*ref_args,"--third-submissions",extra_path]
    third_path,report=run(root,"third-report",report_args)
    assert report["payload"]["source_pairs_unanimous_on_all_dimensions"]==2
    _,verified=run(root,"verify-third",[*report_args,"--receipt",third_path,
                                       "--receipt-pin",report["sha256"]])
    assert verified==report
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(root) not in captured.out+captured.err


def test_cohort_command_replay(tmp_path):
    tmp_path.chmod(0o700)
    d,inventory,z,evidence,outputs=cohort_fixture()
    path=put(tmp_path,"cohort.json",d)
    base=["--cohort-design",path,"--cohort-pin",d["sha256"]]
    spec=put(tmp_path,"evaluator-spec.json",z["payload"]["evaluator_spec"])
    design_path,created=run(tmp_path,"freeze",[*base,"--evaluator-spec",spec],handler=cohort_cli.main)
    assert created==z
    inv_path=put(tmp_path,"inventory.json",inventory)
    common=[*base,"--inventory",inv_path,"--inventory-pin",inventory["sha256"],
            "--design",design_path,"--design-pin",z["sha256"]]
    proof=evidence[0]
    plan_path=put(tmp_path,"plan.json",proof["plan"])
    _,child=run(tmp_path,"child-design",[*common,"--unit",proof["unit_id"],
               "--arm",proof["arm_id"],"--plan",plan_path],handler=cohort_cli.main)
    assert child["payload"]["plan_sha256"]==proof["plan"]["sha256"]
    proof_path=put(tmp_path,"evidence.json",evidence)
    outputs_path=put(tmp_path,"outputs-by-cell.json",outputs)
    report_args=[*common,"--evidence",proof_path,"--outputs-by-cell",outputs_path]
    report_path,report=run(tmp_path,"report",report_args,handler=cohort_cli.main)
    assert report["payload"]["unknown_task_roster_response_cell_count"]==1
    _,verified=run(tmp_path,"verify",[*report_args,"--receipt",report_path,
                   "--receipt-pin",report["sha256"]],handler=cohort_cli.main)
    assert verified==report


def test_cli_refuses_wrong_pin_and_preserves_existing_output(tmp_path):
    tmp_path.chmod(0o700)
    p=plan()
    path=put(tmp_path,"plan.json",p)
    spec=put(tmp_path,"spec.json",design(p)["payload"]["spec"])
    out=tmp_path/"design.json"
    args=["evaluator-design","--plan",str(path),"--plan-pin",p["sha256"],
          "--spec",str(spec),"--out",str(out)]
    assert cli.main(args)==0
    original=io.read(out)
    assert cli.main(args)==2
    assert io.read(out)==original
    args[args.index("--plan-pin")+1]="0"*64
    args[args.index("--out")+1]=str(tmp_path/"wrong.json")
    assert cli.main(args)==2
    assert not (tmp_path/"wrong.json").exists()
