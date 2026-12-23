"""Matched cohort evaluator research, using the existing citation cohort roster.

Each replayed response has a deterministic evaluator design bound to the
same predeclared evaluator roster and screening protocol. Response cells
without replayable plans have unknown task denominators; they are retained
in cell counts and never fabricated as zero-error tasks. The pooled task
counts are descriptive, not independent patients or clinical risk estimates.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_applicability_cohort as cohort
from . import citation_evaluator_comparison as ev

DESIGN="citation-cohort-evaluator-design/1"
REPORT="citation-cohort-evaluator-report/1"
MAX_POOLED_TASKS_PER_DOMAIN=ev.MAX_TASKS


def freeze(cohort_design,cohort_pin,evaluator_spec):
    cohort._open_design(cohort_design,cohort_pin)
    ev._spec(evaluator_spec)
    return qual.seal(DESIGN,{
        "cohort_design_sha256":cohort_pin,"evaluator_spec":evaluator_spec,
        "max_pooled_tasks_per_domain":MAX_POOLED_TASKS_PER_DOMAIN,
        "research_only":True,
    })


def _design(cohort_design,cohort_pin,design,design_pin):
    p=qual.open_envelope(design,DESIGN,design_pin)
    qual.fields(p,("cohort_design_sha256","evaluator_spec","max_pooled_tasks_per_domain",
                   "research_only"))
    rebuilt=freeze(cohort_design,cohort_pin,p["evaluator_spec"])
    qual.require(qual.canonical(rebuilt)==qual.canonical(design),"cohort evaluator design does not replay")
    return p["evaluator_spec"]


def child_design(cohort_design,cohort_pin,design,design_pin,inventory,inventory_pin,
                 unit_id,arm_id,plan):
    """Derive one exact child evaluator design from the retained matched scope."""
    evaluator_spec=_design(cohort_design,cohort_pin,design,design_pin)
    spec,arms,units,entries=cohort._open_inventory(cohort_design,cohort_pin,inventory,inventory_pin)
    key=(qual.token(unit_id),qual.token(arm_id))
    qual.require(key in entries and entries[key]["status"]=="available",
                 "child response unavailable or not in cohort")
    entry=entries[key]
    cohort._bind(spec,arms[key[1]],units[key[0]],plan,entry["plan_sha256"])
    return ev.freeze(plan,entry["plan_sha256"],evaluator_spec)


def _accumulator(models):
    return {ident:{domain:Counter() for domain in ev.DOMAINS} for ident in models}


def _add(target,report,models):
    p=report["payload"]
    qual.require({row["evaluator_id"] for row in p["evaluator_results"]}==set(models),
                 "child evaluator roster differs")
    for row in p["evaluator_results"]:
        ident=row["evaluator_id"]
        for domain in ev.DOMAINS:
            c=target[ident][domain]
            view=row["domains"][domain]
            for cell in view["reference_prediction_cells"]:
                c[cell["reference"],cell["prediction"]]+=cell["count"]
            qual.require(sum(c.values())<=MAX_POOLED_TASKS_PER_DOMAIN,
                         "pooled task limit exceeded; use prospectively separate cohorts")


def _aggregate(target,models):
    return [{
        "evaluator_id":ident,"identity_sha256":models[ident]["identity_sha256"],
        "domains":{domain:ev._metrics_counts(counts,sum(counts.values()))
                   for domain,counts in target[ident].items()},
    } for ident in sorted(models)]


def report(cohort_design,cohort_pin,inventory,inventory_pin,design,design_pin,evidence,outputs_by_cell):
    """Recompute original response cohort and every available screening comparison.

    For a replayable response whose evaluator output was not supplied, all
    expected evaluator tasks are unavailable. For a response without a
    replayable plan, even its task count is unknown. These two forms of
    missingness are distinguished in the output.
    """
    evaluator_spec=_design(cohort_design,cohort_pin,design,design_pin)
    models=ev._models(evaluator_spec["evaluators"])
    base=cohort.report(cohort_design,cohort_pin,inventory,inventory_pin,evidence)
    base_payload=base["payload"]
    _,arms,_,entries=cohort._open_inventory(cohort_design,cohort_pin,inventory,inventory_pin)
    proofs={cohort._key(row):row for row in evidence}
    output_map=cohort._index(outputs_by_cell,("unit_id","arm_id","outputs"),
                             cohort._key,cohort.MAX_UNITS*cohort.MAX_ARMS)
    qual.require(set(output_map)<=set(proofs),"evaluator output has no replayable child response")
    aggregate=_accumulator(models)
    by_arm={arm:_accumulator(models) for arm in arms}
    unavailable_cells=Counter()
    children=[]
    for base_cell in base_payload["cells"]:
        key=cohort._key(base_cell)
        proof=proofs.get(key)
        if proof is None:
            unavailable_cells[key[1]]+=1
            children.append({
                "unit_id":key[0],"arm_id":key[1],"group_id":base_cell["group_id"],
                "status":"child_task_roster_unknown","response_status":base_cell["status"],
                "unavailable_reason":base_cell["unavailable_reason"],
                "child_design_sha256":None,"child_comparison_sha256":None,
                "planned_task_counts":None,"supplied_evaluator_output_count":None,
            })
            continue
        entry=entries[key]
        pin=entry["plan_sha256"]
        plan=proof["plan"]
        child=ev.freeze(plan,pin,evaluator_spec)
        outputs=output_map[key]["outputs"] if key in output_map else []
        comparison=ev.compare(plan,pin,child,child["sha256"],outputs,
                              proof["submissions"],proof["report"],proof["report_sha256"])
        _add(aggregate,comparison,models)
        _add(by_arm[key[1]],comparison,models)
        n=comparison["payload"]["supplied_evaluator_output_count"]
        children.append({
            "unit_id":key[0],"arm_id":key[1],"group_id":base_cell["group_id"],
            "status":"child_comparison_replayed","response_status":base_cell["status"],
            "unavailable_reason":None,"child_design_sha256":child["sha256"],
            "child_comparison_sha256":comparison["sha256"],
            "planned_task_counts":comparison["payload"]["planned_task_counts"],
            "supplied_evaluator_output_count":n,
        })
    planned=len(children)
    replayed=sum(r["status"]=="child_comparison_replayed" for r in children)
    return qual.seal(REPORT,{
        "cohort_design_sha256":cohort_pin,"cohort_inventory_sha256":inventory_pin,
        "cohort_report_sha256":base["sha256"],"evaluator_design_sha256":design_pin,
        "planned_response_cell_count":planned,"replayed_response_cell_count":replayed,
        "unknown_task_roster_response_cell_count":planned-replayed,
        "declared_group_count":base_payload["declared_group_count"],
        "evaluator_count":len(models),"children":children,
        "pooled_evaluator_results_on_replayable_responses_only":_aggregate(aggregate,models),
        "by_target_arm":[{
            "arm_id":arm,"planned_response_cell_count":base_payload["by_arm"][arm]["planned_response_count"],
            "unknown_task_roster_response_cell_count":unavailable_cells[arm],
            "evaluator_results_on_replayable_responses_only":_aggregate(by_arm[arm],models),
        } for arm in sorted(arms)],
        "all_planned_response_task_denominators_known":planned==replayed,
        "actual_input_verified":False,"source_policy_execution_verified":False,
        "output_frozen_before_reference_access_verified":False,
        "reference_qualification_established":False,"independence_verified":False,
        "population_inference":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False,
        "limitations":[
            "Pooled task metrics condition on replayable response plans; missing response task counts are unknown.",
            "A replayable response with no screening output contributes unavailable predictions.",
            "Repeated segments, citations, cases and sources are not independent encounters.",
            "Logical missing-label ranges do not account for unknown task rosters in unavailable responses.",
            "No clinical validity, model ranking, or deployment authorization is established.",
        ],
    })


def verify(cohort_design,cohort_pin,inventory,inventory_pin,design,design_pin,evidence,outputs_by_cell,
           receipt,receipt_pin):
    qual.open_envelope(receipt,REPORT,receipt_pin)
    rebuilt=report(cohort_design,cohort_pin,inventory,inventory_pin,design,design_pin,evidence,outputs_by_cell)
    qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),"cohort evaluator report does not replay")
    return rebuilt
