"""Protected-partition cohort screening study with declared separation audit.

The canonical response cohort and evaluator design determine every child
roster. Development/calibration cells never enter protected-partition
metrics. Unknown response task rosters remain unknown; no clinical
qualification, policy selection, or population inference is performed.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_cohort as evaluator_cohort
from . import citation_research_separation as separation
from . import citation_screening_policy as routing

DESIGN="citation-protected-policy-cohort-design/1"
REPORT="citation-protected-policy-cohort-report/1"
MAX_POOLED_TASKS=ev.MAX_TASKS


def freeze(cohort_design,cohort_pin,split,split_pin,evaluator_design,evaluator_pin,policy_spec):
    separation._open(cohort_design,cohort_pin,split,split_pin)
    evaluator_spec=evaluator_cohort._design(cohort_design,cohort_pin,evaluator_design,evaluator_pin)
    routing._spec(policy_spec,ev._models(evaluator_spec["evaluators"]))
    return qual.seal(DESIGN,{
        "cohort_design_sha256":cohort_pin,"split_design_sha256":split_pin,
        "evaluator_design_sha256":evaluator_pin,"policy_spec":policy_spec,
        "max_pooled_tasks_per_domain":MAX_POOLED_TASKS,"research_only":True,
    })


def _open(cohort_design,cohort_pin,split,split_pin,evaluator_design,evaluator_pin,design,design_pin):
    p=qual.open_envelope(design,DESIGN,design_pin)
    qual.fields(p,("cohort_design_sha256","split_design_sha256","evaluator_design_sha256",
                   "policy_spec","max_pooled_tasks_per_domain","research_only"))
    rebuilt=freeze(cohort_design,cohort_pin,split,split_pin,evaluator_design,evaluator_pin,p["policy_spec"])
    qual.require(qual.canonical(rebuilt)==qual.canonical(design),"protected policy design does not replay")
    return p["policy_spec"]


def child_design(cohort_design,cohort_pin,split,split_pin,evaluator_design,evaluator_pin,
                 design,design_pin,inventory,inventory_pin,unit_id,arm_id,plan):
    policy_spec=_open(cohort_design,cohort_pin,split,split_pin,evaluator_design,evaluator_pin,design,design_pin)
    _,_,units,_=separation._open(cohort_design,cohort_pin,split,split_pin)
    unit=units.get(qual.token(unit_id))
    qual.require(unit is not None and unit["partition"] in separation.PROTECTED,
                 "unit is not in a protected partition")
    comparison=evaluator_cohort.child_design(cohort_design,cohort_pin,evaluator_design,evaluator_pin,
                                            inventory,inventory_pin,unit_id,arm_id,plan)
    plan_pin=qual.digest(comparison["payload"]["plan_sha256"])
    return {"comparison":comparison,
            "policy":routing.freeze(plan,plan_pin,comparison,comparison["sha256"],policy_spec)}


def _accumulator(policies):
    return {ident:{domain:Counter() for domain in ev.DOMAINS} for ident in policies}


def _add(target,receipt,policies):
    rows=receipt["payload"]["policy_results"]
    qual.require({row["policy_id"] for row in rows}==set(policies),"child policy roster differs")
    for row in rows:
        ident=row["policy_id"]
        for domain in ev.DOMAINS:
            c=target[ident][domain]
            for cell in row["domains"][domain]["reference_route_cells"]:
                c[cell["reference"],cell["route"]]+=cell["count"]
            qual.require(sum(c.values())<=MAX_POOLED_TASKS,
                         "protected-partition task limit exceeded")


def _aggregate(target,policies):
    return [{"policy_id":ident,"rule":policies[ident]["rule"],
             "domains":{d:routing._metric_counts(counts,sum(counts.values()))
                        for d,counts in target[ident].items()}}
            for ident in sorted(policies)]


def report(cohort_design,cohort_pin,inventory,inventory_pin,split,split_pin,
           evaluator_design,evaluator_pin,design,design_pin,evidence,outputs_by_cell,
           access,attestations,as_of,separation_receipt,separation_receipt_pin):
    """Replay exact protected child policy studies without selecting any policy.

    If the declared separation checks are not clear, the report is still
    useful diagnostically but is explicitly marked as such. Missing or
    contaminated metadata cannot promote the underlying evidence.
    """
    policy_spec=_open(cohort_design,cohort_pin,split,split_pin,evaluator_design,evaluator_pin,design,design_pin)
    split_report=separation.verify(cohort_design,cohort_pin,split,split_pin,access,attestations,
                                   as_of,separation_receipt,separation_receipt_pin)
    _,_,units,_=separation._open(cohort_design,cohort_pin,split,split_pin)
    evaluator_spec=evaluator_cohort._design(cohort_design,cohort_pin,evaluator_design,evaluator_pin)
    policies=routing._spec(policy_spec,ev._models(evaluator_spec["evaluators"]))
    base=cohort.report(cohort_design,cohort_pin,inventory,inventory_pin,evidence)
    _,arms,_,entries=cohort._open_inventory(cohort_design,cohort_pin,inventory,inventory_pin)
    proofs={cohort._key(row):row for row in evidence}
    output_map=cohort._index(outputs_by_cell,("unit_id","arm_id","outputs"),
                             cohort._key,cohort.MAX_UNITS*cohort.MAX_ARMS)
    qual.require(set(output_map)<=set(proofs),"output has no replayable child response")
    qual.require(all(units[key[0]]["partition"] in separation.PROTECTED for key in output_map),
                 "protected policy study cannot consume nonprotected outputs")
    aggregates={(partition,arm):_accumulator(policies)
                for partition in sorted(separation.PROTECTED) for arm in sorted(arms)}
    counts=Counter()
    excluded=Counter()
    children=[]
    for base_cell in base["payload"]["cells"]:
        key=cohort._key(base_cell)
        partition=units[key[0]]["partition"]
        if partition not in separation.PROTECTED:
            excluded[partition]+=1
            continue
        arm=key[1]
        counts[partition,arm,"planned"]+=1
        proof=proofs.get(key)
        child={"unit_id":key[0],"arm_id":arm,"group_id":base_cell["group_id"],
               "partition":partition,"response_status":base_cell["status"],
               "child_policy_report_sha256":None,"planned_task_counts":None,
               "unavailable_reason":base_cell["unavailable_reason"]}
        if proof is None:
            counts[partition,arm,"unknown_task_roster"]+=1
        else:
            plan=proof["plan"]
            pin=entries[key]["plan_sha256"]
            comparison=ev.freeze(plan,pin,evaluator_spec)
            policy=routing.freeze(plan,pin,comparison,comparison["sha256"],policy_spec)
            outputs=output_map[key]["outputs"] if key in output_map else []
            receipt=routing.report(plan,pin,comparison,comparison["sha256"],policy,
                                   policy["sha256"],outputs,proof["submissions"],
                                   proof["report"],proof["report_sha256"])
            _add(aggregates[partition,arm],receipt,policies)
            counts[partition,arm,"replayed"]+=1
            child["child_policy_report_sha256"]=receipt["sha256"]
            first=receipt["payload"]["policy_results"][0]["domains"]
            child["planned_task_counts"]={d:first[d]["planned_task_count"] for d in ev.DOMAINS}
        children.append(child)
    views=[]
    for (partition,arm),acc in sorted(aggregates.items()):
        planned=counts[partition,arm,"planned"]
        unknown=counts[partition,arm,"unknown_task_roster"]
        replayed=counts[partition,arm,"replayed"]
        qual.require(planned==unknown+replayed,"protected cell denominator mismatch")
        views.append({
            "partition":partition,"arm_id":arm,"planned_response_cell_count":planned,
            "replayed_response_cell_count":replayed,"unknown_task_roster_response_cell_count":unknown,
            "policy_results_on_replayable_responses_only":_aggregate(acc,policies),
        })
    metadata_clear=split_report["payload"]["declared_metadata_checks_clear"]
    return qual.seal(REPORT,{
        "cohort_design_sha256":cohort_pin,"cohort_inventory_sha256":inventory_pin,
        "cohort_report_sha256":base["sha256"],"split_design_sha256":split_pin,
        "separation_report_sha256":separation_receipt_pin,
        "evaluator_design_sha256":evaluator_pin,"policy_design_sha256":design_pin,
        "declared_split_metadata_checks_clear":metadata_clear,
        "diagnostic_only_due_to_detected_or_unknown_split_metadata":not metadata_clear,
        "nonprotected_response_cells_excluded":dict(sorted(excluded.items())),
        "protected_planned_response_cell_count":len(children),
        "protected_replayed_response_cell_count":sum(v["replayed_response_cell_count"] for v in views),
        "protected_unknown_task_roster_response_cell_count":sum(
            v["unknown_task_roster_response_cell_count"] for v in views),
        "children":children,"by_partition_and_target_arm":views,
        "policy_selected":False,"actual_review_effectiveness_measured":False,
        "actual_clinician_time_measured":False,"provider_training_contamination_excluded":False,
        "reviewer_blinding_verified":False,"population_inference":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False,
        "limitations":[
            "Development, construction and calibration cells are excluded from protected metrics.",
            "Qualification and external partitions remain separate; no joint qualification score is produced.",
            "Unknown task rosters are counted as response gaps, not fabricated task denominators.",
            "Declared separation checks do not establish true independence or absence of contamination.",
            "Routing outputs do not establish clinical repair, reviewer minutes, or permission to act.",
        ],
    })


def verify(cohort_design,cohort_pin,inventory,inventory_pin,split,split_pin,
           evaluator_design,evaluator_pin,design,design_pin,evidence,outputs_by_cell,
           access,attestations,as_of,separation_receipt,separation_receipt_pin,receipt,receipt_pin):
    qual.open_envelope(receipt,REPORT,receipt_pin)
    rebuilt=report(cohort_design,cohort_pin,inventory,inventory_pin,split,split_pin,
                   evaluator_design,evaluator_pin,design,design_pin,evidence,outputs_by_cell,
                   access,attestations,as_of,separation_receipt,separation_receipt_pin)
    qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),"protected policy study does not replay")
    return rebuilt
