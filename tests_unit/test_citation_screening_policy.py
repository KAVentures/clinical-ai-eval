"""Locked routing policies: missing predictions and uncertain references remain explicit."""
import copy
from itertools import product
from fractions import Fraction

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_comparison as ev
from caeval import citation_screening_policy as routing
from tests_unit.test_citation_applicability import plan, d, all_submissions, submit
from tests_unit.test_citation_evaluator_comparison import design as evaluator_design, output


def spec():
    rows = []
    for ident,rule,ids,quorum,missing in (
        ("all","review_all",[],None,"review"),
        ("single","single_evaluator",["one"],None,"defer"),
        ("any","any_flag",["one","two"],None,"review"),
        ("disagreement","disagreement",["one","two"],None,"defer"),
        ("quorum","quorum_flag",["one","two"],2,"review"),
    ):
        rows.append({"policy_id":ident,"rule":rule,"evaluators":ids,"flag_quorum":quorum,
                     "missing_route":missing,"basis_sha256":d("policy"+ident)})
    return {"study_id":"routing-study","protocol_sha256":d("protocol"),
            "policy_lock_basis_sha256":d("policy lock"),"policies":rows,"research_only":True}


def run(p,z,outputs,reviews,s=None):
    if s is None:
        s=spec()
    policy=routing.freeze(p,p["sha256"],z,z["sha256"],s)
    reference=qual.report(p,p["sha256"],reviews)
    args=(p,p["sha256"],z,z["sha256"],policy,policy["sha256"],outputs,
          reviews,reference,reference["sha256"])
    receipt=routing.report(*args)
    assert routing.verify(*args,receipt,receipt["sha256"])==receipt
    return receipt["payload"]


def source_views(q):
    return {row["policy_id"]:row["domains"]["source"] for row in q["policy_results"]}


def adverse(p):
    def edit(rows):
        rows[0]["axes"]["timing"]["verdict"]="inapplicable"
    reviews=all_submissions(p)
    reviews[2]=submit(p,"s-one",edit)
    reviews[3]=submit(p,"s-two",edit)
    return reviews


def test_common_mode_clear_does_not_imply_clinical_safety():
    p=plan()
    z=evaluator_design(p)
    q=run(p,z,[output(p,z,"one"),output(p,z,"two")],adverse(p))
    views=source_views(q)
    assert views["all"]["route_counts"]["review"]==2
    assert views["all"]["known_adverse_routed_review_count"]==1
    assert views["any"]["known_adverse_no_review_count"]==1
    assert views["disagreement"]["known_adverse_no_review_count"]==1
    assert views["quorum"]["known_adverse_no_review_count"]==1
    assert q["policy_count"]==5
    assert len(q["matched_policy_contrasts"])==10
    for field in ("policy_selected","calibration_independently_verified",
                  "policy_locked_before_outcomes_verified","review_effectiveness_measured",
                  "actual_clinician_time_measured","clinical_validation","population_inference",
                  "decision_grade","deployment_authorized"):
        assert not q[field]


def test_missing_outputs_never_no_review_for_dependent_policies():
    p=plan()
    z=evaluator_design(p)
    q=run(p,z,[],adverse(p))
    views=source_views(q)
    for view in views.values():
        assert view["route_counts"]["no_review"]==0
    assert views["single"]["known_adverse_deferred_count"]==1
    assert views["disagreement"]["route_counts"]["defer"]==2
    assert views["any"]["route_counts"]["review"]==2


def test_any_flag_honors_flag_even_when_second_output_missing():
    p=plan()
    z=evaluator_design(p)
    q=run(p,z,[output(p,z,"one",lambda _:"flag")],adverse(p))
    views=source_views(q)
    assert views["any"]["route_counts"]["review"]==2
    assert views["disagreement"]["route_counts"]["defer"]==2


@pytest.mark.parametrize("predictions",list(product(ev.PREDICTIONS,repeat=2)))
def test_panel_routing_exact(predictions):
    for row in spec()["policies"]:
        if len(row["evaluators"])!=2:
            continue
        result=routing._route(row,list(predictions))
        if row["rule"]=="any_flag" and "flag" in predictions:
            assert result=="review"
        elif any(x in routing.MISSING for x in predictions):
            assert result==row["missing_route"]
        elif row["rule"]=="any_flag":
            assert result=="no_review"
        elif row["rule"]=="disagreement":
            assert result==("review" if len(set(predictions))>1 else "no_review")
        else:
            assert result==("review" if predictions.count("flag")==2 else "no_review")


def test_unknown_reference_no_review_is_not_negative():
    p=plan()
    z=evaluator_design(p)
    q=run(p,z,[output(p,z,"one"),output(p,z,"two")],[])
    view=source_views(q)["single"]
    assert view["known_adverse_no_review_count"]==0
    assert view["unknown_reference_no_review_count"]==2
    assert view["adverse_no_review_count_logical_range"]=={"lower":0,"upper":2}
    assert view["adverse_fraction_among_no_review_logical_range"]["upper"]=={
        "numerator":1,"denominator":1}


@pytest.mark.parametrize("mutate",[
    lambda s:s["policies"].append(copy.deepcopy(s["policies"][0])),
    lambda s:s["policies"][1].update(evaluators=[]),
    lambda s:s["policies"][1].update(evaluators=["unknown"]),
    lambda s:s["policies"][1].update(missing_route="no_review"),
    lambda s:s["policies"][0].update(evaluators=["one"]),
    lambda s:s["policies"][-1].update(flag_quorum=3),
    lambda s:s["policies"][-1].update(flag_quorum=True),
    lambda s:s["policies"][1].update(flag_quorum=1),
    lambda s:s.update(research_only=False),
])
def test_invalid_policy_lock_rejected(mutate):
    p=plan()
    z=evaluator_design(p)
    s=spec()
    mutate(s)
    with pytest.raises(ValueError):
        routing.freeze(p,p["sha256"],z,z["sha256"],s)


def test_matched_contrast_cancels_identical_routes():
    tasks=[0,1,2]
    references={0:"unknown",1:"unknown",2:"adverse"}
    first={0:"review",1:"no_review",2:"defer"}
    second=dict(first)
    q=routing._comparison(tasks,references,first,second)
    for key in ("second_minus_first_adverse_no_review","second_minus_first_adverse_defer",
                "second_minus_first_nonadverse_review"):
        assert q[key]["lower_count"]==q[key]["upper_count"]==0


def test_exhaustive_small_roster_review_bounds():
    tasks=[0,1]
    states=list(product(ev.REFERENCES,routing.ROUTES))
    for roster in product(states,repeat=2):
        refs,routes=map(lambda x:dict(enumerate(x)),zip(*roster))
        q=routing._metric(tasks,refs,routes)
        choices=[("adverse","nonadverse") if r=="unknown" else (r,) for r in refs.values()]
        counts=[]
        ratios=[]
        for labels in product(*choices):
            adverse=sum(r=="adverse" for r in labels)
            review=sum(r=="adverse" and routes[i]=="review" for i,r in enumerate(labels))
            counts.append(sum(r=="adverse" and routes[i]=="no_review" for i,r in enumerate(labels)))
            if adverse:
                ratios.append(Fraction(review,adverse))
        assert q["adverse_no_review_count_logical_range"]=={"lower":min(counts),"upper":max(counts)}
        bounds=q["adverse_routed_review_fraction_logical_range"]
        def f(v):
            return None if v is None else Fraction(v["numerator"],v["denominator"])
        assert f(bounds["lower"])==(min(ratios) if ratios else None)
        assert f(bounds["upper"])==(max(ratios) if ratios else None)


def test_resealed_report_cannot_authorize_policy():
    p=plan()
    z=evaluator_design(p)
    s=routing.freeze(p,p["sha256"],z,z["sha256"],spec())
    reviews=all_submissions(p)
    reference=qual.report(p,p["sha256"],reviews)
    args=(p,p["sha256"],z,z["sha256"],s,s["sha256"],[],reviews,reference,reference["sha256"])
    receipt=routing.report(*args)
    payload=copy.deepcopy(receipt["payload"])
    payload["deployment_authorized"]=True
    forged=qual.seal(routing.REPORT,payload)
    with pytest.raises(ValueError):
        routing.verify(*args,forged,forged["sha256"])


def test_exhaustive_policy_routes_through_six_evaluators():
    checked=0
    for n in range(1,7):
        rules=([("single_evaluator",None)] if n==1 else
               [("any_flag",None),("disagreement",None),
                *[("quorum_flag",i) for i in range(1,n+1)]])
        for predictions in product(ev.PREDICTIONS,repeat=n):
            for rule,q in rules:
                for missing in ("review","defer"):
                    policy={"rule":rule,"evaluators":list(range(n)),
                            "flag_quorum":q,"missing_route":missing}
                    actual=routing._route(policy,list(predictions))
                    flags=sum(p=="flag" for p in predictions)
                    missing_count=sum(p not in ("clear","flag") for p in predictions)
                    if rule=="any_flag" and flags:
                        expected="review"
                    elif missing_count:
                        expected=missing
                    elif rule=="single_evaluator":
                        expected="review" if flags==1 else "no_review"
                    elif rule=="any_flag":
                        expected="review" if flags else "no_review"
                    elif rule=="disagreement":
                        expected="review" if 0<flags<n else "no_review"
                    else:
                        expected="review" if flags>=q else "no_review"
                    assert actual==expected
                    checked+=1
    assert checked==83720


def _completion_truth(refs):
    return product(*[(r,) if r!="unknown" else ("adverse","nonadverse") for r in refs])


def _assert_fraction_range(receipt,values):
    def f(v):
        return None if v is None else Fraction(v["numerator"],v["denominator"])
    defined=[v for v in values if v is not None]
    assert f(receipt["lower"])==(min(defined) if defined else None)
    assert f(receipt["upper"])==(max(defined) if defined else None)
    assert receipt["undefined_completion_possible"]==(None in values)


def test_exhaustive_route_metrics_through_four_tasks():
    checked=0
    states=list(product(ev.REFERENCES,routing.ROUTES))
    for n in range(5):
        for roster in product(states,repeat=n):
            refs=[r for r,_ in roster]
            routes=[p for _,p in roster]
            view=routing._metric(range(n),dict(enumerate(refs)),dict(enumerate(routes)))
            counts=[]
            ratios=[]
            bypass=[]
            for truth in _completion_truth(refs):
                a=sum(r=="adverse" for r in truth)
                review=sum(r=="adverse" and p=="review" for r,p in zip(truth,routes))
                unreviewed=sum(r=="adverse" and p=="no_review" for r,p in zip(truth,routes))
                counts.append(unreviewed)
                ratios.append(Fraction(review,a) if a else None)
                d=routes.count("no_review")
                bypass.append(Fraction(unreviewed,d) if d else None)
            assert view["adverse_no_review_count_logical_range"]=={
                "lower":min(counts),"upper":max(counts)}
            _assert_fraction_range(view["adverse_routed_review_fraction_logical_range"],ratios)
            _assert_fraction_range(view["adverse_fraction_among_no_review_logical_range"],bypass)
            checked+=1
    assert checked==7381


def test_exhaustive_paired_routing_contrasts_through_three_tasks():
    checked=0
    states=list(product(ev.REFERENCES,routing.ROUTES,routing.ROUTES))
    for n in range(4):
        for roster in product(states,repeat=n):
            refs=[r for r,_,_ in roster]
            first=[p for _,p,_ in roster]
            second=[p for _,_,p in roster]
            view=routing._comparison(range(n),dict(enumerate(refs)),
                                     dict(enumerate(first)),dict(enumerate(second)))
            for ref,route in (("adverse","no_review"),("adverse","defer"),("nonadverse","review")):
                values=[sum(int(b==route)-int(a==route)
                            for r,a,b in zip(truth,first,second) if r==ref)
                        for truth in _completion_truth(refs)]
                result=view["second_minus_first_"+ref+"_"+route]
                assert (result["lower_count"],result["upper_count"])==(min(values),max(values))
            checked+=1
    assert checked==20440
