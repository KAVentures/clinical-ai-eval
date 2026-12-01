"""Matched error patterns retain unknown references and unavailable models."""
import copy
from itertools import product

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_comparison as ev
from caeval import citation_evaluator_paired as paired
from tests_unit.test_citation_applicability import plan, submit, all_submissions
from tests_unit.test_citation_evaluator_comparison import design, output


def result(p,z,outputs,reviews):
    r=qual.report(p,p["sha256"],reviews)
    receipt=paired.report(p,p["sha256"],z,z["sha256"],outputs,reviews,r,r["sha256"])
    assert paired.verify(p,p["sha256"],z,z["sha256"],outputs,reviews,r,r["sha256"],
                         receipt,receipt["sha256"])==receipt
    return receipt["payload"]


def adverse(p):
    reviews=all_submissions(p)
    def mutate(rows):
        rows[0]["axes"]["population"]["verdict"]="inapplicable"
    reviews[2]=submit(p,"s-one",mutate)
    reviews[3]=submit(p,"s-two",mutate)
    return reviews


def test_common_mode_known_adverse_clear():
    p=plan()
    z=design(p)
    q=result(p,z,[output(p,z,"one"),output(p,z,"two")],adverse(p))
    view=q["matched_pairs"][0]["domains"]["source"]
    assert view["known_adverse_both_clear_count"]==1
    assert view["both_clear_adverse_count_logical_range"]=={"lower":1,"upper":1}
    diff=view["second_minus_first_adverse_clear_count"]
    assert diff["lower_count"]==diff["upper_count"]==0
    assert q["whole_roster_diagnostics"]["source"]["known_adverse_all_clear_count"]==1
    assert q["declared_provider_family_count"]==2
    assert not q["provider_family_independence_verified"]
    assert not q["clinical_validation"]
    assert not q["deployment_authorized"]


def test_matched_contrast_not_independent_marginal_difference():
    p=plan()
    z=design(p)
    q=result(p,z,[output(p,z,"one"),output(p,z,"two",lambda _: "flag")],[])
    view=q["matched_pairs"][0]["domains"]["source"]
    assert view["second_minus_first_adverse_clear_count"]["lower_count"]==-2
    assert view["second_minus_first_adverse_clear_count"]["upper_count"]==0
    assert view["second_minus_first_adverse_flag_count"]["lower_count"]==0
    assert view["second_minus_first_adverse_flag_count"]["upper_count"]==2
    assert view["both_clear_adverse_count_logical_range"]=={"lower":0,"upper":0}
    assert sum(r["count"] for r in view["joint_reference_prediction_cells"])==2


def test_identical_dispositions_cancel_unknown_contrast():
    p=plan()
    z=design(p)
    q=result(p,z,[output(p,z,"one"),output(p,z,"two")],[])
    view=q["matched_pairs"][0]["domains"]["source"]
    assert view["both_clear_adverse_count_logical_range"]=={"lower":0,"upper":2}
    assert view["second_minus_first_adverse_clear_count"]["lower_count"]==0
    assert view["second_minus_first_adverse_clear_count"]["upper_count"]==0


def test_missing_evaluator_not_counted_as_clear():
    p=plan()
    z=design(p)
    q=result(p,z,[output(p,z,"one")],adverse(p))
    view=q["matched_pairs"][0]["domains"]["source"]
    assert view["known_adverse_first_only_clear_count"]==1
    assert view["known_adverse_both_clear_count"]==0
    assert view["second_minus_first_unavailable_count"]==2
    assert q["whole_roster_diagnostics"]["source"]["known_adverse_all_clear_count"]==0
    counts=q["whole_roster_diagnostics"]["source"]["reference_pattern_cells"]
    assert sum(r["count"] for r in counts
               if r["pattern"]=="no_flag_with_abstain_or_unavailable")==2


def test_declared_same_provider_is_not_independence():
    p=plan()
    z=design(p)
    spec=copy.deepcopy(z["payload"]["spec"])
    spec["evaluators"][1]["declared_provider_family"]=spec["evaluators"][0]["declared_provider_family"]
    z=ev.freeze(p,p["sha256"],spec)
    q=result(p,z,[output(p,z,"one"),output(p,z,"two")],adverse(p))
    assert q["declared_provider_family_count"]==1
    assert q["matched_pairs"][0]["same_declared_provider_family"]
    family=q["provider_family_diagnostics"][0]
    assert family["domains"]["source"]["known_adverse_all_clear_count"]==1
    assert not family["domains"]["source"]["independent_evaluators_established"]


def test_single_evaluator_has_no_pairwise_claim():
    p=plan()
    z=design(p)
    spec=copy.deepcopy(z["payload"]["spec"])
    spec["evaluators"].pop()
    z=ev.freeze(p,p["sha256"],spec)
    q=result(p,z,[output(p,z)],[])
    assert q["matched_pair_count"]==0
    assert q["matched_pairs"]==[]
    assert q["whole_roster_diagnostics"]["source"]["evaluator_count"]==1


def test_empty_domain_has_undefined_rate():
    out=paired._joint([],{}, {}, {})
    assert out["planned_task_count"]==0
    d=out["second_minus_first_adverse_clear_count"]
    assert d["lower_count"]==d["upper_count"]==0
    assert d["lower_fraction_of_all_tasks"] is None
    assert d["upper_fraction_of_all_tasks"] is None


def test_exhaustive_matched_missing_label_ranges():
    # Exhaust every ordered two-task roster over all 3 reference labels
    # and all 4 x 4 matched dispositions. Compare to direct completions.
    tasks=[0,1]
    cells=list(product(ev.REFERENCES,ev.PREDICTIONS,ev.PREDICTIONS))
    for roster in product(cells,repeat=2):
        refs,first,second=map(lambda x:dict(enumerate(x)),zip(*roster))
        q=paired._joint(tasks,refs,first,second)
        options=[("adverse","nonadverse") if r=="unknown" else (r,)
                 for r in refs.values()]
        for label,disp in product(("adverse","nonadverse"),("clear","flag")):
            key="second_minus_first_"+label+"_"+disp+"_count"
            values=[sum(int(second[i]==disp)-int(first[i]==disp)
                        for i,r in enumerate(labels) if r==label)
                    for labels in product(*options)]
            assert q[key]["lower_count"]==min(values)
            assert q[key]["upper_count"]==max(values)


def test_all_panel_dispositions_partition():
    tasks=[0]
    for predictions in product(ev.PREDICTIONS,repeat=3):
        q=paired._panel(tasks,{0:"adverse"},[{0:p} for p in predictions])
        assert sum(r["count"] for r in q["reference_pattern_cells"])==1
        assert q["known_adverse_all_clear_count"]==int(all(p=="clear" for p in predictions))


def test_resealed_pair_diagnostics_cannot_claim_validation():
    p=plan()
    z=design(p)
    reviews=all_submissions(p)
    r=qual.report(p,p["sha256"],reviews)
    outputs=[output(p,z)]
    result=paired.report(p,p["sha256"],z,z["sha256"],outputs,reviews,r,r["sha256"])
    payload=copy.deepcopy(result["payload"])
    payload["clinical_validation"]=True
    forged=qual.seal(paired.SCHEMA,payload)
    with pytest.raises(ValueError):
        paired.verify(p,p["sha256"],z,z["sha256"],outputs,reviews,r,r["sha256"],
                      forged,forged["sha256"])
