"""Supplementary citation research evidence handoff.

Reuses the original custody-backed dossier, exact source catalog, retained
evaluator decoding and independent third-reader replay. Missing components
are explicit; a complete package is an integrity/replay result, never
a clinical claim or a deployment decision. Raw material remains restricted.
"""
from __future__ import annotations

from . import citation_applicability as qual
from . import citation_applicability_dossier as dossier
from . import citation_source_catalog as catalog
from . import citation_third_reader as third
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_artifacts as artifacts
from . import citation_evaluator_batches as batches
from . import citation_evaluator_paired as paired
from . import citation_reviewer_agreement as agreement

DESIGN="citation-research-handoff-design/1"
REPORT="citation-research-handoff-report/1"
COMPONENTS=("source_catalog","third_reader","evaluator_artifacts")


def freeze(plan,plan_pin,spec):
    """Prespecify supplemental evidence requirements without clinical thresholds."""
    qual._plan(plan,plan_pin)
    qual.fields(spec,("handoff_id","protocol_sha256","required_components",
                       "expected_source_policy_sha256","third_design_sha256",
                       "evaluator_design_sha256","research_only"))
    qual.require(spec["research_only"] is True,"research-only handoff required")
    qual.token(spec["handoff_id"])
    qual.digest(spec["protocol_sha256"])
    required=qual.array(spec["required_components"],len(COMPONENTS))
    qual.require(all(x in COMPONENTS for x in required) and len(set(required))==len(required),
                 "unknown or duplicate required handoff component")
    for component,key in (
        ("source_catalog","expected_source_policy_sha256"),
        ("third_reader","third_design_sha256"),
        ("evaluator_artifacts","evaluator_design_sha256"),
    ):
        value=spec[key]
        if value is not None:
            qual.digest(value)
        qual.require(component not in required or value is not None,
                     "required component has no prespecified pin")
    return qual.seal(DESIGN,{"plan_sha256":plan_pin,"spec":spec})


def _design(plan,plan_pin,design,design_pin):
    p=qual.open_envelope(design,DESIGN,design_pin)
    qual.fields(p,("plan_sha256","spec"))
    rebuilt=freeze(plan,plan_pin,p["spec"])
    qual.require(qual.canonical(rebuilt)==qual.canonical(design),"handoff design does not replay")
    return p["spec"]


def _source(plan,plan_pin,spec,proof):
    expected=spec["expected_source_policy_sha256"]
    if proof is None:
        return {"status":"not_supplied","receipt_sha256":None,"all_cited_sources_present":None}
    qual.require(expected is not None,"source catalog not prespecified")
    qual.fields(proof,("catalog","catalog_sha256","documents","receipt","receipt_sha256"))
    r=catalog.verify(plan,plan_pin,proof["catalog"],proof["catalog_sha256"],proof["documents"],
                     expected,proof["receipt"],proof["receipt_sha256"])
    return {"status":"replayed","receipt_sha256":r["sha256"],
            "all_cited_sources_present":r["payload"]["all_cited_sources_present_in_plan"]}


def _third(plan,plan_pin,spec,primary,reference,reference_pin,proof):
    expected=spec["third_design_sha256"]
    if proof is None:
        return {"status":"not_supplied","receipt_sha256":None,"third_roles_supplied":None,
                "source_pairs_with_challenged_primary_agreement":None}
    qual.require(expected is not None,"third-reader design not prespecified")
    details=None
    if isinstance(proof,dict) and "assemblies" in proof:
        from . import citation_third_reader_batches as third_batches
        qual.fields(proof,("design","assemblies","receipt","receipt_sha256"))
        result=third_batches.replication(plan,plan_pin,proof["design"],expected,primary,
                                         reference,reference_pin,proof["assemblies"])
        submissions=result["submissions"]
        details=result["batch_details"]
    else:
        qual.fields(proof,("design","submissions","receipt","receipt_sha256"))
        submissions=proof["submissions"]
    r=third.verify(plan,plan_pin,proof["design"],expected,primary,reference,reference_pin,
                   submissions,proof["receipt"],proof["receipt_sha256"])
    p=r["payload"]
    result={"status":"replayed" if len(p["third_roles_supplied"])==2 else "partial_replay",
            "receipt_sha256":r["sha256"],"third_roles_supplied":len(p["third_roles_supplied"]),
            "source_pairs_with_challenged_primary_agreement":p["source_pairs_with_challenged_primary_agreement"]}
    if details is not None:
        result["batch_assembly_details"]=details
    return result


def _evaluator(plan,plan_pin,spec,primary,reference,reference_pin,proof):
    expected=spec["evaluator_design_sha256"]
    if proof is None:
        return {"status":"not_supplied","comparison_sha256":None,"paired_sha256":None,
                "expected_evaluator_count":None,"replayed_artifact_evaluator_count":None,
                "unavailable_task_count":None}
    qual.require(expected is not None,"evaluator design not prespecified")
    qual.fields(proof,("design","artifacts","comparison","comparison_sha256",
                       "paired","paired_sha256"))
    design=proof["design"]
    _,models=ev._design(plan,plan_pin,design,expected)
    outputs=[]
    seen=set()
    unavailable=0
    receipt_pins=[]
    batch_details=[]
    for row in qual.array(proof["artifacts"],ev.MAX_EVALUATORS):
        qual.require(isinstance(row,dict),"invalid evaluator artifact")
        common=("evaluator_id","output","output_sha256","receipt","receipt_sha256")
        if "manifest" in row:
            qual.fields(row,common+("manifest","manifest_sha256","batch_attempts"))
        else:
            qual.fields(row,common+("packet_sha256","attempts"))
        ident=qual.token(row["evaluator_id"])
        qual.require(ident in models and ident not in seen,"unexpected or duplicate evaluator artifact")
        seen.add(ident)
        if "manifest" in row:
            rebuilt=batches.verify(plan,plan_pin,design,expected,row["manifest"],row["manifest_sha256"],
                                   row["batch_attempts"],row["output"],row["output_sha256"],
                                   row["receipt"],row["receipt_sha256"])
            p=rebuilt["receipt"]["payload"]
            qual.require(p["evaluator_id"]==ident,"batch evaluator differs from artifact roster")
            batch_details.append({"evaluator_id":ident,"manifest_sha256":row["manifest_sha256"],
                                  "complete_batch_attempt_roster":p["complete_batch_attempt_roster"],
                                  "missing_batch_indices":p["missing_batch_indices"],
                                  "missing_batch_task_count":p["parse_state_counts"]["batch_not_supplied"]})
        else:
            rebuilt=artifacts.verify(plan,plan_pin,design,expected,ident,row["packet_sha256"],
                                     row["attempts"],row["output"],row["output_sha256"],
                                     row["receipt"],row["receipt_sha256"])
        outputs.append({"output":rebuilt["output"],"output_sha256":row["output_sha256"]})
        receipt_pins.append(row["receipt_sha256"])
        unavailable+=sum(r["prediction"]=="unavailable" for r in rebuilt["output"]["payload"]["rows"])
    comparison=ev.verify(plan,plan_pin,design,expected,outputs,primary,reference,reference_pin,
                         proof["comparison"],proof["comparison_sha256"])
    pairs=paired.verify(plan,plan_pin,design,expected,outputs,primary,reference,reference_pin,
                        proof["paired"],proof["paired_sha256"])
    # Entire omitted evaluator artifacts are counted as unavailable across
    # their frozen task roster; a missing artifact is never a clean run.
    unavailable+=(len(models)-len(seen))*sum(comparison["payload"]["planned_task_counts"].values())
    complete=len(seen)==len(models) and all(row["complete_batch_attempt_roster"] for row in batch_details)
    result={"status":"replayed" if complete else "partial_replay",
            "comparison_sha256":comparison["sha256"],"paired_sha256":pairs["sha256"],
            "expected_evaluator_count":len(models),"replayed_artifact_evaluator_count":len(seen),
            "unavailable_task_count":unavailable,"artifact_receipt_sha256s":sorted(receipt_pins)}
    if batch_details:
        result["batch_artifact_details"]=sorted(batch_details,key=lambda row:row["evaluator_id"])
    return result


def report(design,design_pin,package,package_pin,*,plan_pin,reference_pin,head,supplements):
    """Replay the original restricted dossier and its supplemental requirements."""
    verified=dossier.verify(package,package_pin,plan_pin=plan_pin,report_pin=reference_pin,head=head)
    p=verified["payload"]
    plan,primary,reference=p["plan"],p["submissions"],p["report"]
    spec=_design(plan,plan_pin,design,design_pin)
    qual.fields(supplements,COMPONENTS)
    components={
        "source_catalog":_source(plan,plan_pin,spec,supplements["source_catalog"]),
        "third_reader":_third(plan,plan_pin,spec,primary,reference,reference_pin,
                              supplements["third_reader"]),
        "evaluator_artifacts":_evaluator(plan,plan_pin,spec,primary,reference,reference_pin,
                                         supplements["evaluator_artifacts"]),
    }
    missing=sorted(name for name in spec["required_components"]
                   if components[name]["status"]!="replayed")
    checkpoint=p["custody_checkpoint"]["payload"]
    review=agreement.report(plan,plan_pin,primary)
    return qual.seal(REPORT,{
        "design_sha256":design_pin,"dossier_sha256":package_pin,"plan_sha256":plan_pin,
        "historical_reference_sha256":reference_pin,
        "current_reference_sha256":checkpoint["current_final_report_sha256"],
        "custody_head_sha256":head,"custody_invalidated":checkpoint["invalidated"],
        "agreement_report_sha256":review["sha256"],
        "required_components":list(spec["required_components"]),
        "components":components,"required_components_not_fully_replayed":missing,
        "all_required_artifact_components_replayed":not missing,
        "current_required_artifact_replay_complete":not missing and not checkpoint["invalidated"],
        "artifact_replay_is_not_clinical_qualification":True,
        "publisher_authenticity_verified":False,"reviewer_identity_authenticated":False,
        "provider_execution_independently_verified":False,"independence_verified":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False,
        "classification":"restricted_research_metadata",
        "limitations":[
            "Required component replay checks integrity and roster completeness, not favorable findings.",
            "A replayed evaluator artifact can be malformed or unavailable.",
            "Source and reviewer disagreements remain visible in their independently pinned reports.",
            "No original clinical reference is promoted or replaced by supplemental evidence.",
        ],
    })


def verify(design,design_pin,package,package_pin,receipt,receipt_pin,*,plan_pin,reference_pin,head,supplements):
    qual.open_envelope(receipt,REPORT,receipt_pin)
    rebuilt=report(design,design_pin,package,package_pin,plan_pin=plan_pin,
                   reference_pin=reference_pin,head=head,supplements=supplements)
    qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),"supplementary handoff does not replay")
    return rebuilt
