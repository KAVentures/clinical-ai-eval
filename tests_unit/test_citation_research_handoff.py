"""Replayed original dossier and supplemental research component handoff."""
import copy
import json

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_custody as custody
from caeval import citation_applicability_dossier as dossier
from caeval import citation_source_catalog as catalog
from caeval import citation_evaluator_comparison as ev
from caeval import citation_evaluator_paired as paired
from caeval import citation_evaluator_artifacts as artifacts
from caeval import citation_third_reader as third
from caeval import citation_research_handoff as handoff
from tests_unit.test_citation_applicability import d,submit
from tests_unit.test_citation_applicability_custody import AT,head
from tests_unit.test_citation_source_catalog import fixture as catalog_fixture
from tests_unit.test_citation_evaluator_comparison import design as evaluator_design
from tests_unit.test_citation_third_reader import design as third_design,third_review


def fixture(tmp_path,*,invalidated=False,partial=False):
    tmp_path.chmod(0o700)
    raw,cat,documents,_=catalog_fixture()
    p=qual.freeze(raw)
    pin=p["sha256"]
    db=tmp_path/"custody.sqlite3"
    custody.create(db,p,pin)
    current=custody.ZERO
    reviews=[]
    for reviewer in ("c-one","c-two","s-one","s-two"):
        current=head(custody.issue(db,p,pin,current,"owner",reviewer,AT))
        review=submit(p,reviewer)
        current=head(custody.register(db,p,pin,current,reviewer,AT,review))
        reviews.append(review)
    final=custody.finalize(db,p,pin,current,"owner",AT,reviews)
    reference=final["report"]
    ref_pin=reference["sha256"]
    current=head(final)
    if invalidated:
        current=head(custody.invalidate(db,p,pin,current,"owner",AT,"source_changed",d("change")))
    events=custody.export(db,p,pin,current)["events"]
    pack=dossier.build(p,pin,reviews,reference,ref_pin,events,current)
    match=catalog.match(p,pin,cat,cat["sha256"],documents,d("policy"))
    t=third_design(p)
    t_reviews=[third_review(p,t,"source")]
    if not partial:
        t_reviews.append(third_review(p,t,"coverage"))
    t_report=third.report(p,pin,t,t["sha256"],reviews,reference,ref_pin,t_reviews)
    e=evaluator_design(p)
    execution=[]
    outputs=[]
    for evaluator in (("one",) if partial else ("one","two")):
        packet=ev.evaluator_packet(p,pin,e,e["sha256"],evaluator)
        packet_pin=packet["sha256"]
        attempts=[]
        for i,task in enumerate(packet["payload"]["tasks"]):
            raw=json.dumps({"schema":artifacts.OUTPUT_SCHEMA,"packet_sha256":packet_pin,
                            "task":task,"prediction":"clear"})
            if i==0:
                raw="not valid JSON"
            attempts.append({"task":task,"attempt_status":"returned","raw_response":raw,
                             "failure_reason":None,"execution_basis_sha256":d("execution")})
        result=artifacts.replay(p,pin,e,e["sha256"],evaluator,packet_pin,attempts)
        output=result["output"]
        receipt=result["receipt"]
        outputs.append({"output":output,"output_sha256":output["sha256"]})
        execution.append({"evaluator_id":evaluator,"packet_sha256":packet_pin,
                          "attempts":attempts,"output":output,"output_sha256":output["sha256"],
                          "receipt":receipt,"receipt_sha256":receipt["sha256"]})
    comparison=ev.compare(p,pin,e,e["sha256"],outputs,reviews,reference,ref_pin)
    pair_report=paired.report(p,pin,e,e["sha256"],outputs,reviews,reference,ref_pin)
    design=handoff.freeze(p,pin,{
        "handoff_id":"synthetic-handoff","protocol_sha256":d("handoff protocol"),
        "required_components":list(handoff.COMPONENTS),"expected_source_policy_sha256":d("policy"),
        "third_design_sha256":t["sha256"],"evaluator_design_sha256":e["sha256"],"research_only":True,
    })
    supplements={
        "source_catalog":{"catalog":cat,"catalog_sha256":cat["sha256"],"documents":documents,
                          "receipt":match,"receipt_sha256":match["sha256"]},
        "third_reader":{"design":t,"submissions":t_reviews,"receipt":t_report,
                        "receipt_sha256":t_report["sha256"]},
        "evaluator_artifacts":{"design":e,"artifacts":execution,"comparison":comparison,
                               "comparison_sha256":comparison["sha256"],"paired":pair_report,
                               "paired_sha256":pair_report["sha256"]},
    }
    return design,pack,{"plan_pin":pin,"reference_pin":ref_pin,"head":current,
                        "supplements":supplements}


def report(design,pack,args):
    result=handoff.report(design,design["sha256"],pack,pack["sha256"],**args)
    assert handoff.verify(design,design["sha256"],pack,pack["sha256"],result,result["sha256"],
                          **args)==result
    return result["payload"]


@pytest.mark.parametrize("invalidated",[False,True])
@pytest.mark.parametrize("partial",[False,True])
def test_artifact_completeness_not_clinical_qualification(tmp_path,invalidated,partial):
    design,pack,args=fixture(tmp_path,invalidated=invalidated,partial=partial)
    p=report(design,pack,args)
    assert p["all_required_artifact_components_replayed"]==(not partial)
    assert p["current_required_artifact_replay_complete"]==(not partial and not invalidated)
    assert p["custody_invalidated"]==invalidated
    assert p["historical_reference_sha256"]==args["reference_pin"]
    assert p["current_reference_sha256"]==(None if invalidated else args["reference_pin"])
    assert p["components"]["evaluator_artifacts"]["unavailable_task_count"]==(6 if partial else 2)
    assert p["components"]["source_catalog"]["all_cited_sources_present"]
    assert p["required_components_not_fully_replayed"]==(
        ["evaluator_artifacts","third_reader"] if partial else [])
    for field in ("publisher_authenticity_verified","reviewer_identity_authenticated",
                  "provider_execution_independently_verified","independence_verified",
                  "clinical_validation","decision_grade","deployment_authorized"):
        assert not p[field]
    assert p["artifact_replay_is_not_clinical_qualification"]
    assert b"Synthetic action" not in qual.canonical(p)
    assert b"Synthetic evidence" not in qual.canonical(p)


@pytest.mark.parametrize("component",handoff.COMPONENTS)
def test_missing_required_component_visible(tmp_path,component):
    design,pack,args=fixture(tmp_path)
    args["supplements"][component]=None
    p=report(design,pack,args)
    assert p["components"][component]["status"]=="not_supplied"
    assert p["required_components_not_fully_replayed"]==[component]
    assert not p["current_required_artifact_replay_complete"]


@pytest.mark.parametrize("mutate",[
    lambda s:s["source_catalog"]["documents"][0].update(text="different"),
    lambda s:s["third_reader"]["submissions"].pop(),
    lambda s:s["evaluator_artifacts"]["artifacts"].pop(),
    lambda s:s["evaluator_artifacts"]["artifacts"][0]["attempts"][0].update(raw_response="different"),
    lambda s:s["evaluator_artifacts"].update(paired_sha256=d("different")),
])
def test_supplement_cannot_be_substituted_after_freeze(tmp_path,mutate):
    design,pack,args=fixture(tmp_path)
    mutate(args["supplements"])
    with pytest.raises(ValueError):
        report(design,pack,args)


def test_required_design_pin_is_not_optional(tmp_path):
    design,pack,args=fixture(tmp_path)
    s=copy.deepcopy(design["payload"]["spec"])
    s["third_design_sha256"]=None
    with pytest.raises(ValueError):
        handoff.freeze(pack["payload"]["plan"],args["plan_pin"],s)


def test_resealed_handoff_report_cannot_add_authority(tmp_path):
    design,pack,args=fixture(tmp_path)
    result=handoff.report(design,design["sha256"],pack,pack["sha256"],**args)
    p=copy.deepcopy(result["payload"])
    p["deployment_authorized"]=True
    forged=qual.seal(handoff.REPORT,p)
    with pytest.raises(ValueError):
        handoff.verify(design,design["sha256"],pack,pack["sha256"],forged,forged["sha256"],**args)


def test_offline_handoff_cli(tmp_path,capsys):
    from caeval import citation_applicability_cli as io
    from caeval import citation_research_handoff_cli as cli
    design,pack,args=fixture(tmp_path)
    def put(name,value):
        path=tmp_path/name
        io.write(path,value)
        return str(path)
    plan_path=put("plan.json",pack["payload"]["plan"])
    spec=put("spec.json",design["payload"]["spec"])
    design_path=str(tmp_path/"design.json")
    assert cli.main(["freeze","--plan",plan_path,"--plan-pin",args["plan_pin"],
                     "--spec",spec,"--out",design_path])==0
    assert io.read(design_path)==design
    package=put("dossier.json",pack)
    supplemental=put("supplements.json",args["supplements"])
    common=["--design",design_path,"--design-pin",design["sha256"],
            "--dossier",package,"--dossier-pin",pack["sha256"],
            "--plan-pin",args["plan_pin"],"--reference-pin",args["reference_pin"],
            "--head",args["head"],"--supplements",supplemental]
    dest=str(tmp_path/"report.json")
    assert cli.main(["report",*common,"--out",dest])==0
    receipt=io.read(dest)
    verified=str(tmp_path/"verified.json")
    assert cli.main(["verify",*common,"--receipt",dest,"--receipt-pin",receipt["sha256"],
                     "--out",verified])==0
    assert io.read(verified)==receipt
    assert cli.main(["report",*common,"--out",dest])==2
    assert io.read(dest)==receipt
    captured=capsys.readouterr()
    assert "Synthetic" not in captured.out+captured.err
    assert str(tmp_path) not in captured.out+captured.err


@pytest.mark.parametrize("partial_batch",[False,True])
def test_batched_artifact_replays_through_existing_dossier(tmp_path,partial_batch):
    from caeval import citation_evaluator_batches as batch
    from tests_unit.test_citation_evaluator_batches import attempts as build_attempts
    design,pack,args=fixture(tmp_path)
    p=pack["payload"]["plan"]
    primary=pack["payload"]["submissions"]
    reference=pack["payload"]["report"]
    pin=args["plan_pin"]
    ref_pin=args["reference_pin"]
    proof=args["supplements"]["evaluator_artifacts"]
    z=proof["design"]
    m=batch.freeze(p,pin,z,z["sha256"],"one",1,4096)
    params=(p,pin,z,z["sha256"],m,m["sha256"])
    attempts=build_attempts(params)
    if partial_batch:
        attempts.pop(0)
    result=batch.replay(*params,attempts)
    output,receipt=result["output"],result["receipt"]
    proof["artifacts"][0]={"evaluator_id":"one","manifest":m,"manifest_sha256":m["sha256"],
                           "batch_attempts":attempts,"output":output,"output_sha256":output["sha256"],
                           "receipt":receipt,"receipt_sha256":receipt["sha256"]}
    outputs=[{"output":row["output"],"output_sha256":row["output_sha256"]}
             for row in proof["artifacts"]]
    comparison=ev.compare(p,pin,z,z["sha256"],outputs,primary,reference,ref_pin)
    pair_report=paired.report(p,pin,z,z["sha256"],outputs,primary,reference,ref_pin)
    proof.update(comparison=comparison,comparison_sha256=comparison["sha256"],
                 paired=pair_report,paired_sha256=pair_report["sha256"])
    result=report(design,pack,args)
    artifact=result["components"]["evaluator_artifacts"]
    assert artifact["status"]==("partial_replay" if partial_batch else "replayed")
    assert artifact["replayed_artifact_evaluator_count"]==2
    assert artifact["batch_artifact_details"][0]["missing_batch_task_count"]==int(partial_batch)
    assert artifact["unavailable_task_count"]==1+int(partial_batch)
    assert result["all_required_artifact_components_replayed"]==(not partial_batch)
    assert not result["clinical_validation"]
    assert not result["deployment_authorized"]


@pytest.mark.parametrize("partial_batch",[False,True])
def test_third_reader_batch_replays_in_original_dossier(tmp_path,partial_batch):
    from caeval import citation_third_reader_batches as batch
    from tests_unit.test_citation_third_reader_batches import submissions
    design,pack,args=fixture(tmp_path)
    p=pack["payload"]["plan"]
    primary=pack["payload"]["submissions"]
    reference=pack["payload"]["report"]
    pin=args["plan_pin"]
    ref_pin=args["reference_pin"]
    proof=args["supplements"]["third_reader"]
    z=proof["design"]
    assemblies=[]
    for role in ("coverage","source"):
        m=batch.freeze(p,pin,z,z["sha256"],role,1,4096)
        params=(p,pin,z,z["sha256"],m,m["sha256"])
        items=submissions(params)
        if partial_batch and role=="source":
            items.pop()
        result=batch.assemble(*params,items)
        receipt,submission=result["receipt"],result["submission"]
        assemblies.append({"manifest":m,"manifest_sha256":m["sha256"],
                           "batch_submissions":items,"receipt":receipt,
                           "receipt_sha256":receipt["sha256"],"submission":submission,
                           "submission_sha256":None if submission is None else submission["sha256"]})
    replication=batch.replication(p,pin,z,z["sha256"],primary,reference,ref_pin,assemblies)
    receipt=replication["report"]
    args["supplements"]["third_reader"]={"design":z,"assemblies":assemblies,
                                        "receipt":receipt,"receipt_sha256":receipt["sha256"]}
    result=report(design,pack,args)
    component=result["components"]["third_reader"]
    assert component["status"]==("partial_replay" if partial_batch else "replayed")
    assert component["third_roles_supplied"]==(1 if partial_batch else 2)
    assert component["batch_assembly_details"][1]["complete_batch_roster"]==(not partial_batch)
    assert result["all_required_artifact_components_replayed"]==(not partial_batch)
    assert not result["clinical_validation"]
    assert not result["deployment_authorized"]
