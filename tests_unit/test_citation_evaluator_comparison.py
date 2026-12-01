"""Reference comparison with explicit abstention, unavailable and unknown cells."""
import copy
from fractions import Fraction
from itertools import product

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_comparison as ev
from tests_unit.test_citation_applicability import plan, spec, submit, all_submissions, d


def design(p):
    return ev.freeze(p, p["sha256"], {
        "comparison_id": "synthetic-comparison",
        "protocol_sha256": d("comparison protocol"),
        "reference_basis_sha256": d("independent reference basis"),
        "evaluators": [
            {"evaluator_id": e, "identity_sha256": d(e+" identity"),
             "policy_sha256": d(e+" policy"), "declared_provider_family": family,
             "configuration_basis_sha256": d(e+" configuration")}
            for e, family in (("one", "family-a"), ("two", "family-b"))
        ],
        "research_only": True,
    })


def rows(p, z, evaluator="one", predict=None):
    packet = ev.evaluator_packet(p, p["sha256"], z, z["sha256"], evaluator)
    result = []
    for task in packet["payload"]["tasks"]:
        prediction = predict(task) if predict else "clear"
        result.append({
            "task": task, "prediction": prediction,
            "output_sha256": None if prediction == "unavailable" else d(str(task)),
            "unavailable_reason": "not_returned" if prediction == "unavailable" else None,
        })
    return packet, result


def output(p, z, evaluator="one", predict=None, mutate=None):
    packet, result = rows(p,z,evaluator,predict)
    if mutate:
        mutate(result)
    envelope = ev.freeze_output(p,p["sha256"],z,z["sha256"],evaluator,packet["sha256"],result)
    return {"output": envelope, "output_sha256": envelope["sha256"]}


def comparison(p,z,outputs,reviews):
    r = qual.report(p,p["sha256"],reviews)
    result = ev.compare(p,p["sha256"],z,z["sha256"],outputs,reviews,r,r["sha256"])
    assert ev.verify(p,p["sha256"],z,z["sha256"],outputs,reviews,r,r["sha256"],
                     result,result["sha256"]) == result
    return result["payload"]


def f(value):
    return None if value is None else Fraction(value["numerator"],value["denominator"])


def test_matched_review_coverage_and_missing_evaluator():
    p=plan()
    z=design(p)
    q=comparison(p,z,[output(p,z)],all_submissions(p))
    assert q["planned_task_counts"]=={"coverage":3,"source":2}
    assert q["supplied_evaluator_output_count"]==1
    a,b=q["evaluator_results"]
    assert a["domains"]["source"]["prediction_counts"]["clear"]==2
    assert a["domains"]["source"]["known_nonadverse_count"]==2
    assert f(a["domains"]["source"]["known_reference_metrics"]["clear_rate_all_nonadverse"])==1
    assert not b["output_supplied"]
    assert b["domains"]["source"]["prediction_counts"]["unavailable"]==2
    assert f(b["domains"]["source"]["known_reference_metrics"]["clear_rate_all_nonadverse"])==0
    for field in ("reference_qualification_established","evaluator_identity_independently_verified",
                  "output_frozen_before_reference_access_verified","population_inference",
                  "independence_verified","clinical_validation","decision_grade","deployment_authorized"):
        assert not q[field]


def test_frozen_packet_has_no_reference_labels():
    p=plan()
    z=design(p)
    packet=ev.evaluator_packet(p,p["sha256"],z,z["sha256"],"one")
    assert len(packet["payload"]["tasks"])==5
    assert packet["payload"]["coverage_context"]==p["payload"]["response"]
    for row in packet["payload"]["source_tasks"]:
        assert "semantic" not in row and "axes" not in row
    assert "reviewer" not in packet["payload"]


@pytest.mark.parametrize("mask",range(16))
def test_reference_missingness_not_treated_as_negative(mask):
    p=plan()
    z=design(p)
    roster=("c-one","c-two","s-one","s-two")
    reviews=[submit(p,r) for i,r in enumerate(roster) if mask & (1<<i)]
    q=comparison(p,z,[output(p,z)],reviews)["evaluator_results"][0]["domains"]
    for domain,complete,n in (("coverage",mask&3==3,3),("source",mask&12==12,2)):
        view=q[domain]
        assert view["unknown_reference_count"]==(0 if complete else n)
        bounds=view["all_reference_completion_ranges"]["adverse_fraction_among_clear"]
        assert f(bounds["lower"])==0
        assert f(bounds["upper"])==(0 if complete else 1)
        if not complete:
            assert view["known_reference_metrics"]["adverse_fraction_among_clear"] is None


@pytest.mark.parametrize("prediction",ev.PREDICTIONS)
def test_adverse_source_detection_counts(prediction):
    p=plan()
    z=design(p)
    def adverse(rows):
        rows[0]["axes"]["population"]["verdict"]="inapplicable"
    reviews=all_submissions(p)
    reviews[2]=submit(p,"s-one",adverse)
    reviews[3]=submit(p,"s-two",adverse)
    view=comparison(p,z,[output(p,z,predict=lambda task:prediction)],reviews)[
        "evaluator_results"][0]["domains"]["source"]
    assert view["known_adverse_count"]==1
    assert view["known_nonadverse_count"]==1
    assert f(view["known_reference_metrics"]["flag_sensitivity_all_adverse"])==(1 if prediction=="flag" else 0)
    assert view["known_adverse_clear_count"]==(1 if prediction=="clear" else 0)
    assert view["known_adverse_abstain_count"]==(1 if prediction=="abstain" else 0)
    assert view["known_adverse_unavailable_count"]==(1 if prediction=="unavailable" else 0)


def test_conflicting_reference_stays_unknown():
    p=plan()
    z=design(p)
    reviews=all_submissions(p)
    reviews[2]=submit(p,"s-one",lambda rows:rows[0]["axes"]["timing"].update(verdict="inapplicable"))
    view=comparison(p,z,[output(p,z)],reviews)["evaluator_results"][0]["domains"]["source"]
    assert view["unknown_reference_count"]==1
    assert f(view["all_reference_completion_ranges"]["adverse_fraction_among_clear"]["upper"])==Fraction(1,2)


def test_deterministic_source_defects_not_semantic_reference_tasks():
    s=spec()
    s["pack"]["sources"][0]["status"]="superseded"
    s["pack"]["claims"][1]["cited_source_ids"].append("missing")
    p=qual.freeze(s)
    z=design(p)
    q=comparison(p,z,[output(p,z)],all_submissions(p))
    assert q["planned_task_counts"]["source"]==1
    assert q["deterministically_noncurrent_or_missing_source_counts"]=={"missing":1,"superseded":1}


@pytest.mark.parametrize("mutate",[
    lambda rows:rows.pop(),
    lambda rows:rows.append(copy.deepcopy(rows[0])),
    lambda rows:rows[0].update(prediction="safe"),
    lambda rows:rows[0].update(output_sha256=None),
    lambda rows:rows[0].update(unavailable_reason="timeout"),
    lambda rows:rows[0].update(prediction="unavailable"),
    lambda rows:rows[0]["task"].update(segment_id="not-planned"),
    lambda rows:rows[0]["task"].update(source_id="unexpected"),
])
def test_malformed_evaluator_output_refused(mutate):
    p=plan()
    z=design(p)
    with pytest.raises(ValueError):
        output(p,z,mutate=mutate)


def test_design_and_output_identity_binding():
    p=plan()
    z=design(p)
    packet, result=rows(p,z)
    with pytest.raises(ValueError):
        ev.freeze_output(p,p["sha256"],z,z["sha256"],"two",packet["sha256"],result)
    a=output(p,z)
    with pytest.raises(ValueError):
        comparison(p,z,[a,a],all_submissions(p))
    changed=copy.deepcopy(a)
    changed["output"]["payload"]["evaluator_identity_sha256"]=d("different")
    changed["output"]=qual.seal(ev.OUTPUT,changed["output"]["payload"])
    changed["output_sha256"]=changed["output"]["sha256"]
    with pytest.raises(ValueError):
        comparison(p,z,[changed],all_submissions(p))


def test_false_reference_report_rejected_even_resealed():
    p=plan()
    z=design(p)
    reviews=all_submissions(p)
    r=qual.report(p,p["sha256"],reviews)
    q=copy.deepcopy(r["payload"])
    q["source_reviews"][0]["status"]="contradicted"
    r=qual.seal(qual.REPORT,q)
    with pytest.raises(ValueError):
        ev.compare(p,p["sha256"],z,z["sha256"],[output(p,z)],reviews,r,r["sha256"])


@pytest.mark.parametrize("n,d,g,b",[(n,d,g,b) for d in range(5) for n in range(d+1)
                                      for g in range(4) for b in range(4)])
def test_exact_conditional_completion_ranges(n,d,g,b):
    actual=ev._conditional_range(n,d,g,b)
    possible=[Fraction(n+i,d+i+j) for i in range(g+1) for j in range(b+1) if d+i+j]
    assert f(actual["lower"])==(min(possible) if possible else None)
    assert f(actual["upper"])==(max(possible) if possible else None)
    assert actual["undefined_completion_possible"]==(d==0)


def test_all_metrics_bound_exhaustive_small_roster():
    tasks=list(range(3))
    for raw in product(ev.REFERENCES,repeat=3):
        references=dict(zip(tasks,raw))
        for preds in product(ev.PREDICTIONS,repeat=3):
            predictions=dict(zip(tasks,preds))
            q=ev._metrics(tasks,references,predictions)["all_reference_completion_ranges"]
            possible={k:[] for k in q}
            choices=[("adverse","nonadverse") if r=="unknown" else (r,) for r in raw]
            for labels in product(*choices):
                positives=sum(r=="adverse" for r in labels)
                negatives=len(tasks)-positives
                flags=preds.count("flag")
                clears=preds.count("clear")
                tp=sum(r=="adverse" and p=="flag" for r,p in zip(labels,preds))
                tn=sum(r=="nonadverse" and p=="clear" for r,p in zip(labels,preds))
                fn=sum(r=="adverse" and p=="clear" for r,p in zip(labels,preds))
                for k,n,dn in (
                    ("flag_sensitivity_all_adverse",tp,positives),
                    ("clear_rate_all_nonadverse",tn,negatives),
                    ("flag_precision",tp,flags),("adverse_fraction_among_clear",fn,clears),
                    ("adverse_fraction_all_tasks",positives,len(tasks)),
                ):
                    possible[k].append(Fraction(n,dn) if dn else None)
            for k,values in possible.items():
                valid=[v for v in values if v is not None]
                assert f(q[k]["lower"])==(min(valid) if valid else None)
                assert f(q[k]["upper"])==(max(valid) if valid else None)
                assert q[k]["undefined_completion_possible"]==(None in values)
