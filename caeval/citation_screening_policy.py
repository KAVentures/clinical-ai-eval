"""Prespecified screening-policy replay for fixed citation reference rosters.

A routing decision is not a clinical intervention. A reference label is
not an independently verified patient outcome. This module compares
declared routing policies on the existing evaluator/reference task roster;
it never infers that reviewed tasks would be repaired or that unreviewed
tasks are safe. No data-dependent policy selection or deployment is offered.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_evaluator_comparison as ev
from . import citation_evaluator_paired as paired

DESIGN = "citation-screening-policy-design/1"
REPORT = "citation-screening-policy-report/1"
MAX_POLICIES = 16
ROUTES = ("review", "defer", "no_review")
RULES = ("review_all", "single_evaluator", "any_flag",
         "disagreement", "quorum_flag")
# Explicitly distinguish unavailable prediction from an actual abstention.
MISSING = ("abstain", "unavailable")


def _policies(rows, models):
    out = {}
    for row in qual.array(rows, MAX_POLICIES, 1):
        qual.fields(row, ("policy_id", "rule", "evaluators", "flag_quorum",
                          "missing_route", "basis_sha256"))
        ident = qual.token(row["policy_id"])
        qual.require(ident not in out, "duplicate screening policy")
        rule = row["rule"]
        qual.require(rule in RULES, "unsupported screening rule")
        ids = qual.array(row["evaluators"], ev.MAX_EVALUATORS)
        for value in ids:
            qual.token(value)
        qual.require(len(set(ids)) == len(ids) and set(ids) <= set(models),
                     "unknown or duplicate evaluator in policy")
        qual.digest(row["basis_sha256"])
        qual.require(row["missing_route"] in ("review", "defer"),
                     "missing outputs must not bypass review")
        if rule == "review_all":
            qual.require(not ids, "review-all policy must not depend on evaluators")
        elif rule == "single_evaluator":
            qual.require(len(ids) == 1, "single evaluator policy requires exactly one")
        else:
            qual.require(len(ids) >= 2, "panel policy requires at least two evaluators")
        if rule == "quorum_flag":
            qual.integer(row["flag_quorum"], 1, len(ids))
        else:
            qual.require(row["flag_quorum"] is None, "unexpected policy quorum")
        out[ident] = row
    return out


def _spec(spec, models):
    qual.fields(spec, ("study_id", "protocol_sha256", "policy_lock_basis_sha256",
                       "policies", "research_only"))
    qual.require(spec["research_only"] is True, "research-only policy study required")
    qual.token(spec["study_id"])
    qual.digest(spec["protocol_sha256"])
    qual.digest(spec["policy_lock_basis_sha256"])
    return _policies(spec["policies"], models)


def freeze(plan, plan_pin, comparison, comparison_pin, spec):
    _, models = ev._design(plan, plan_pin, comparison, comparison_pin)
    _spec(spec, models)
    return qual.seal(DESIGN, {
        "plan_sha256": plan_pin, "comparison_design_sha256": comparison_pin, "spec": spec,
    })


def _open(plan, plan_pin, comparison, comparison_pin, design, design_pin):
    p = qual.open_envelope(design, DESIGN, design_pin)
    qual.fields(p, ("plan_sha256", "comparison_design_sha256", "spec"))
    rebuilt = freeze(plan, plan_pin, comparison, comparison_pin, p["spec"])
    qual.require(qual.canonical(rebuilt) == qual.canonical(design), "policy design does not replay")
    _, models = ev._design(plan, plan_pin, comparison, comparison_pin)
    return _spec(p["spec"], models)


def _route(policy, predictions):
    rule = policy["rule"]
    if rule == "review_all":
        return "review"
    qual.require(len(predictions) == len(policy["evaluators"]) and
                 all(x in ev.PREDICTIONS for x in predictions), "policy prediction roster differs")
    # Any explicitly available flag is honored under any_flag, even if another evaluator did not return.
    if rule == "any_flag" and "flag" in predictions:
        return "review"
    if any(x in MISSING for x in predictions):
        return policy["missing_route"]
    if rule == "single_evaluator":
        return "review" if predictions[0] == "flag" else "no_review"
    if rule == "any_flag":
        return "no_review"
    if rule == "disagreement":
        return "review" if len(set(predictions)) > 1 else "no_review"
    if rule == "quorum_flag":
        return "review" if predictions.count("flag") >= policy["flag_quorum"] else "no_review"
    raise qual.QualificationError("unrecognized policy rule")


def _metric(tasks, references, routes):
    c = Counter((references[key], routes[key]) for key in tasks)
    return _metric_counts(c, len(tasks))


def _metric_counts(c, n):
    qual.integer(n, 0, ev.MAX_TASKS)
    qual.require(all(r in ev.REFERENCES and route in ROUTES and type(v) is int and v >= 0
                     for (r, route), v in c.items()), "invalid reference/route cell counts")
    adverse = sum(c["adverse", route] for route in ROUTES)
    nonadverse = sum(c["nonadverse", route] for route in ROUTES)
    unknown = sum(c["unknown", route] for route in ROUTES)
    routed = {route: sum(c[ref, route] for ref in ev.REFERENCES) for route in ROUTES}
    qual.require(sum(routed.values()) == n == adverse+nonadverse+unknown,
                 "routing denominator mismatch")
    # Count missed opportunities for review, not actual clinical harm.
    review_bounds = ev._conditional_range(c["adverse", "review"], adverse,
                                          c["unknown", "review"], unknown-c["unknown", "review"])
    bypass_bounds = ev._fixed_range(c["adverse", "no_review"], routed["no_review"],
                                    c["unknown", "no_review"])
    return {
        "planned_task_count": n,
        "reference_route_cells": [{"reference": ref, "route": route, "count": c[ref, route]}
                                  for ref in ev.REFERENCES for route in ROUTES],
        "route_counts": routed,
        "reference_counts": {"adverse": adverse, "nonadverse": nonadverse, "unknown": unknown},
        "review_task_fraction": ev._fraction(routed["review"], n),
        "deferred_task_fraction": ev._fraction(routed["defer"], n),
        "no_review_task_fraction": ev._fraction(routed["no_review"], n),
        "known_adverse_routed_review_count": c["adverse", "review"],
        "known_adverse_deferred_count": c["adverse", "defer"],
        "known_adverse_no_review_count": c["adverse", "no_review"],
        "unknown_reference_no_review_count": c["unknown", "no_review"],
        "adverse_no_review_count_logical_range": {
            "lower": c["adverse", "no_review"],
            "upper": c["adverse", "no_review"]+c["unknown", "no_review"],
        },
        "adverse_routed_review_fraction_logical_range": review_bounds,
        "adverse_fraction_among_no_review_logical_range": bypass_bounds,
        "known_nonadverse_review_count": c["nonadverse", "review"],
        "review_effectiveness_measured": False, "actual_clinician_time_measured": False,
    }


def _comparison(tasks, references, first, second):
    c = Counter((references[key], first[key], second[key]) for key in tasks)
    total = len(tasks)
    def contrast(route, ref):
        def difference(a,b):
            return int(b==route)-int(a==route)
        known = sum(count*difference(a,b) for (r,a,b),count in c.items() if r==ref)
        negative = sum(count for (r,a,b),count in c.items()
                       if r=="unknown" and difference(a,b)<0)
        positive = sum(count for (r,a,b),count in c.items()
                       if r=="unknown" and difference(a,b)>0)
        return paired._signed_range(known,negative,positive,total)
    return {
        "planned_task_count": total,
        "second_minus_first_review_task_count": sum(
            count*(int(b=="review")-int(a=="review")) for (_,a,b),count in c.items()),
        "second_minus_first_deferred_task_count": sum(
            count*(int(b=="defer")-int(a=="defer")) for (_,a,b),count in c.items()),
        "second_minus_first_adverse_no_review": contrast("no_review","adverse"),
        "second_minus_first_adverse_defer": contrast("defer","adverse"),
        "second_minus_first_nonadverse_review": contrast("review","nonadverse"),
    }


def report(plan, plan_pin, comparison, comparison_pin, design, design_pin,
           outputs, submissions, reference_report, reference_pin):
    """Replay the locked routing candidates without selecting a winner."""
    policies = _open(plan,plan_pin,comparison,comparison_pin,design,design_pin)
    base = ev.compare(plan,plan_pin,comparison,comparison_pin,outputs,submissions,
                      reference_report,reference_pin)
    value,models = ev._design(plan,plan_pin,comparison,comparison_pin)
    tasks = [ev._task_key(row) for row in value["tasks"]]
    references = ev._reference(reference_report)
    predictions = paired._predictions(plan,plan_pin,comparison,comparison_pin,outputs,tasks,models)
    domains = {domain:[key for key in tasks if key[0]==domain] for domain in ev.DOMAINS}
    routes = {}
    views = []
    for ident,policy in sorted(policies.items()):
        selected = {key:_route(policy,[predictions[e][key] for e in policy["evaluators"]])
                    for key in tasks}
        routes[ident] = selected
        views.append({"policy_id":ident,"rule":policy["rule"],
                      "domains":{d:_metric(keys,references,selected) for d,keys in domains.items()}})
    contrasts = []
    order = sorted(policies)
    for i,first in enumerate(order):
        for second in order[i+1:]:
            contrasts.append({
                "first_policy":first,"second_policy":second,
                "domains":{d:_comparison(keys,references,routes[first],routes[second])
                           for d,keys in domains.items()},
            })
    return qual.seal(REPORT,{
        "plan_sha256":plan_pin,"comparison_design_sha256":comparison_pin,
        "policy_design_sha256":design_pin,"reference_report_sha256":reference_pin,
        "base_comparison_sha256":base["sha256"],
        "policy_count":len(policies),"policy_results":views,"matched_policy_contrasts":contrasts,
        "deterministically_noncurrent_or_missing_source_counts":
            base["payload"]["deterministically_noncurrent_or_missing_source_counts"],
        "policy_selected":False,"calibration_independently_verified":False,
        "policy_locked_before_outcomes_verified":False,"review_effectiveness_measured":False,
        "actual_clinician_time_measured":False,"clinical_validation":False,
        "population_inference":False,"decision_grade":False,"deployment_authorized":False,
        "limitations":[
            "No-review is a simulated routing disposition, never clinical permission to act.",
            "Routed review does not imply recognition or repair of an adverse reference.",
            "Reference labels and task counts do not measure clinical harm or reviewer minutes.",
            "Missing reference ranges are logical fixed-roster bounds, not population confidence intervals.",
            "All candidates are replayed; no policy is selected from these results.",
        ],
    })


def verify(plan,plan_pin,comparison,comparison_pin,design,design_pin,outputs,submissions,
           reference_report,reference_pin,receipt,receipt_pin):
    qual.open_envelope(receipt,REPORT,receipt_pin)
    rebuilt=report(plan,plan_pin,comparison,comparison_pin,design,design_pin,outputs,
                   submissions,reference_report,reference_pin)
    qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),"policy report does not replay")
    return rebuilt
