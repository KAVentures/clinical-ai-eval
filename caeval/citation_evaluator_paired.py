"""Matched citation evaluator discordance and common-mode screening diagnostics.

Uses the same frozen comparison roster and canonical clinical-reference replay.
Bounds are logical fixed-roster count/rate ranges over missing binary labels;
they are not independent encounter rates, confidence intervals, or evidence
that a panel is safer. No selection policy or model ranking is produced.
"""
from __future__ import annotations

from collections import Counter
from itertools import combinations

from . import citation_applicability as qual
from . import citation_evaluator_comparison as ev

SCHEMA="citation-evaluator-paired-diagnostics/1"


def _signed_range(known,negative_optional,positive_optional,total):
    qual.integer(total,0,ev.MAX_TASKS)
    qual.require(type(known) is int and -total<=known<=total,"invalid known difference")
    qual.integer(negative_optional,0,total)
    qual.integer(positive_optional,0,total)
    low,high=known-negative_optional,known+positive_optional
    qual.require(-total<=low<=high<=total,"invalid signed count bounds")
    return {"lower_count":low,"upper_count":high,
            "lower_fraction_of_all_tasks":ev._fraction(low,total),
            "upper_fraction_of_all_tasks":ev._fraction(high,total)}


def _difference(c,disposition,total,reference):
    """Second minus first event count for an exact matched roster.

    The reference may be adverse (clear or flag counts) or nonadverse.
    For unknown references with identical dispositions, the unknown
    contribution cancels exactly in the paired difference.
    """
    def contribution(a,b):
        return int(b==disposition)-int(a==disposition)
    known=sum(n*contribution(a,b) for (ref,a,b),n in c.items() if ref==reference)
    negative=sum(n for (ref,a,b),n in c.items()
                 if ref=="unknown" and contribution(a,b)<0)
    positive=sum(n for (ref,a,b),n in c.items()
                 if ref=="unknown" and contribution(a,b)>0)
    return _signed_range(known,negative,positive,total)


def _joint(tasks,references,first,second):
    c=Counter((references[key],first[key],second[key]) for key in tasks)
    total=len(tasks)
    both_clear_known=c["adverse","clear","clear"]
    both_clear_unknown=c["unknown","clear","clear"]
    first_only_clear=sum(c["adverse","clear",p] for p in ev.PREDICTIONS if p!="clear")
    second_only_clear=sum(c["adverse",p,"clear"] for p in ev.PREDICTIONS if p!="clear")
    return {
        "planned_task_count":total,
        "joint_reference_prediction_cells":[
            {"reference":ref,"first":a,"second":b,"count":c[ref,a,b]}
            for ref in ev.REFERENCES for a in ev.PREDICTIONS for b in ev.PREDICTIONS],
        "known_adverse_both_clear_count":both_clear_known,
        "known_adverse_first_only_clear_count":first_only_clear,
        "known_adverse_second_only_clear_count":second_only_clear,
        "unknown_reference_both_clear_count":both_clear_unknown,
        "both_clear_adverse_count_logical_range":{
            "lower":both_clear_known,"upper":both_clear_known+both_clear_unknown},
        "second_minus_first_adverse_clear_count":_difference(c,"clear",total,"adverse"),
        "second_minus_first_adverse_flag_count":_difference(c,"flag",total,"adverse"),
        "second_minus_first_nonadverse_flag_count":_difference(c,"flag",total,"nonadverse"),
        "second_minus_first_nonadverse_clear_count":_difference(c,"clear",total,"nonadverse"),
        "second_minus_first_abstain_count":sum(
            n*(int(b=="abstain")-int(a=="abstain")) for (_,a,b),n in c.items()),
        "second_minus_first_unavailable_count":sum(
            n*(int(b=="unavailable")-int(a=="unavailable")) for (_,a,b),n in c.items()),
        "model_ranking_established":False,
    }


def _panel(tasks,references,maps):
    """Descriptive common-mode dispositions, without claiming review repair."""
    count=len(maps)
    qual.require(count>=1,"empty evaluator group")
    c=Counter()
    for key in tasks:
        predictions=[m[key] for m in maps]
        if all(x=="clear" for x in predictions):
            pattern="all_clear"
        elif all(x=="flag" for x in predictions):
            pattern="all_flag"
        elif "flag" in predictions:
            pattern="at_least_one_flag_not_all"
        elif "abstain" in predictions or "unavailable" in predictions:
            pattern="no_flag_with_abstain_or_unavailable"
        else:
            raise qual.QualificationError("unrecognized evaluator pattern")
        c[references[key],pattern]+=1
    patterns=("all_clear","all_flag","at_least_one_flag_not_all",
              "no_flag_with_abstain_or_unavailable")
    known=c["adverse","all_clear"]
    unknown=c["unknown","all_clear"]
    return {
        "evaluator_count":count,"planned_task_count":len(tasks),
        "reference_pattern_cells":[{"reference":r,"pattern":p,"count":c[r,p]}
                                   for r in ev.REFERENCES for p in patterns],
        "known_adverse_all_clear_count":known,"unknown_reference_all_clear_count":unknown,
        "adverse_all_clear_count_logical_range":{"lower":known,"upper":known+unknown},
        "all_clear_adverse_fraction_of_planned_tasks":{
            "lower":ev._fraction(known,len(tasks)),
            "upper":ev._fraction(known+unknown,len(tasks))},
        "shared_blind_spots_excluded":False,"independent_evaluators_established":False,
    }


def _predictions(plan,plan_pin,design,design_pin,outputs,task_keys,models):
    supplied={}
    for item in outputs:
        p=ev._output(plan,plan_pin,design,design_pin,item["output"],item["output_sha256"])
        ident=p["evaluator_id"]
        qual.require(ident not in supplied,"duplicate output")
        supplied[ident]={ev._task_key(row["task"]):row["prediction"] for row in p["rows"]}
    return {ident:supplied.get(ident,{key:"unavailable" for key in task_keys})
            for ident in models}


def report(plan,plan_pin,design,design_pin,outputs,submissions,reference_report,reference_pin):
    """Replay the base reference comparison, then compute paired diagnostics."""
    base=ev.compare(plan,plan_pin,design,design_pin,outputs,submissions,reference_report,reference_pin)
    p,models=ev._design(plan,plan_pin,design,design_pin)
    task_keys=[ev._task_key(row) for row in p["tasks"]]
    references=ev._reference(reference_report)
    predictions=_predictions(plan,plan_pin,design,design_pin,outputs,task_keys,models)
    domains={d:[key for key in task_keys if key[0]==d] for d in ev.DOMAINS}
    pairs=[]
    for a,b in combinations(sorted(models),2):
        pairs.append({
            "first_evaluator":a,"second_evaluator":b,
            "same_declared_provider_family":models[a]["declared_provider_family"]==
                models[b]["declared_provider_family"],
            "domains":{d:_joint(keys,references,predictions[a],predictions[b])
                       for d,keys in domains.items()},
        })
    families={}
    for ident,row in models.items():
        families.setdefault(row["declared_provider_family"],[]).append(ident)
    family_views=[]
    for family,ids in sorted(families.items()):
        family_views.append({
            "declared_provider_family":family,"evaluator_ids":sorted(ids),
            "domains":{d:_panel(keys,references,[predictions[i] for i in ids])
                       for d,keys in domains.items()},
        })
    return qual.seal(SCHEMA,{
        "plan_sha256":plan_pin,"design_sha256":design_pin,
        "reference_report_sha256":reference_pin,"base_comparison_sha256":base["sha256"],
        "evaluator_count":len(models),
        "supplied_evaluator_output_count":base["payload"]["supplied_evaluator_output_count"],
        "matched_pair_count":len(pairs),"matched_pairs":pairs,
        "declared_provider_family_count":len(families),"provider_family_diagnostics":family_views,
        "whole_roster_diagnostics":{d:_panel(keys,references,list(predictions.values()))
                                     for d,keys in domains.items()},
        "provider_family_independence_verified":False,
        "reference_qualification_established":False,
        "clinical_validation":False,"population_inference":False,
        "decision_grade":False,"deployment_authorized":False,
        "limitations":[
            "All contrasts retain the exact same planned task roster and unknown references.",
            "Differences are descriptive and signed second minus first; direction is not a ranking.",
            "Provider-family metadata and model identity are declared, not independently verified.",
            "All-clear patterns do not establish clinical safety or the absence of shared blind spots.",
            "A flag does not imply a clinician would detect or repair the underlying error.",
        ],
    })


def verify(plan,plan_pin,design,design_pin,outputs,submissions,reference_report,reference_pin,
           receipt,receipt_pin):
    qual.open_envelope(receipt,SCHEMA,receipt_pin)
    rebuilt=report(plan,plan_pin,design,design_pin,outputs,submissions,reference_report,reference_pin)
    qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),"paired diagnostics do not replay")
    return rebuilt
