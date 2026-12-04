"""Historical monitor snapshots cannot silently remove or rewrite observations."""
import copy
from datetime import date
from itertools import product

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_cohort_monitor as impact
from caeval import citation_retained_monitor_history as history
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_cohort_monitor import (
    BASE, NEXT, LATER, setup, observation, all_observations, evaluator, policy,
)


def snapshot(common, observations, cutoff=NEXT):
    receipt=impact.report(*common,observations,cutoff)
    return {"as_of":cutoff,"observations":observations,"receipt":receipt,
            "receipt_sha256":receipt["sha256"]}


def run(common, snapshots, prior=None):
    receipt=history.report(*common,snapshots,expected_prior=prior)
    assert history.verify(*common,snapshots,receipt,receipt["sha256"],expected_prior=prior)==receipt
    return receipt["payload"]


def test_single_checkpoint_binds_exact_original_snapshot():
    common=setup()
    snap=snapshot(common,all_observations(common))
    q=run(common,[snap])
    assert q["checkpoint_count"]==1
    assert q["final_observation_count"]==4
    assert q["checkpoints"][0]["new_observation_count"]==4
    p=q["checkpoints"][0]["checkpoint"]["payload"]
    assert p["previous_checkpoint_sha256"] is None
    assert p["monitor_impact_report_sha256"]==snap["receipt_sha256"]
    assert p["monitor_design_sha256"]==common[-1]
    assert p["handoff_sha256"]==common[2]
    assert q["latest_checkpoint_sha256"]==q["checkpoint_sha256s"][0]
    assert q["expected_prior_checkpoint_sha256"] is None
    assert not q["prior_checkpoint_pin_matched"]
    assert q["historical_observations_preserved"]
    assert not q["independently_verified_observation_inventory_complete"]
    assert not q["chronological_order_independently_verified"]


def test_later_checkpoint_requires_exact_independently_retained_prefix():
    common=setup()
    obs=all_observations(common)
    first=snapshot(common,obs)
    initial=run(common,[first])
    anchor=initial["latest_checkpoint_sha256"]
    second=snapshot(common,[*obs,*all_observations(common,LATER)],LATER)
    q=run(common,[first,second],anchor)
    assert q["checkpoint_count"]==2
    assert q["prior_checkpoint_pin_matched"]
    assert q["checkpoint_sha256s"][0]==anchor
    assert q["checkpoints"][1]["checkpoint"]["payload"]["previous_checkpoint_sha256"]==anchor
    assert q["final_observation_count"]==8
    assert q["checkpoints"][1]["new_observation_count"]==4
    assert q["entries_with_declared_change_at_any_checkpoint"]==[]
    with pytest.raises(ValueError,match="independently retained prior checkpoint"):
        run(common,[first,second],d("wrong prior"))
    with pytest.raises(ValueError,match="independently retained prior checkpoint"):
        run(common,[second],anchor)


def test_historical_change_cannot_disappear_when_original_values_return():
    common=setup()
    changed=observation(common,"a","one",BASE,field="prompt_sha256")
    old=snapshot(common,[changed,*all_observations(common)],NEXT)
    new=snapshot(common,[changed,*all_observations(common),*all_observations(common,LATER)],LATER)
    q=run(common,[old,new])
    ident=impact._entry_id("a","one")
    assert q["entries_with_declared_change_at_any_checkpoint"]==[ident]
    row=next(r for r in q["checkpoints"][1]["changes_from_previous"]["entries"] if r["entry_id"]==ident)
    assert row["previous_status"]==impact.STATES[0]
    assert row["current_status"]==impact.STATES[0]
    assert row["previous_change_retained"]
    assert not row["new_declared_change_detected"]
    assert not q["prior_research_evidence_superseded"]
    assert not q["qualification_extended"]


def test_removing_prior_changed_observation_refused_even_when_current_report_replays():
    common=setup()
    changed=observation(common,"a","one",BASE,field="prompt_sha256")
    obs=all_observations(common)
    old=snapshot(common,[changed,*obs])
    new=snapshot(common,[*obs,*all_observations(common,LATER)],LATER)
    assert new["receipt"]["payload"]["no_detected_declared_change_or_gap"]
    with pytest.raises(ValueError,match="observation omitted"):
        run(common,[old,new])


def test_substituting_observation_at_same_entry_date_refused():
    common=setup()
    original=observation(common,"a","one")
    first=snapshot(common,[original])
    altered=observation(common,"a","one",basis=d("different declaration basis"))
    second=snapshot(common,[altered],LATER)
    with pytest.raises(ValueError,match="observation substituted"):
        run(common,[first,second])


def test_late_arrival_cannot_rewrite_closed_cutoff():
    common=setup()
    first=snapshot(common,[],NEXT)
    second=snapshot(common,[observation(common,"a","one",BASE)],LATER)
    with pytest.raises(ValueError,match="at or before previous cutoff"):
        run(common,[first,second])


def test_late_arrival_at_exact_cutoff_refused():
    common=setup()
    first=snapshot(common,[],NEXT)
    second=snapshot(common,[observation(common,"a","one",NEXT)],LATER)
    with pytest.raises(ValueError,match="at or before previous cutoff"):
        run(common,[first,second])


def test_new_observation_after_cutoff_is_accepted():
    common=setup()
    first=snapshot(common,[],BASE)
    second=snapshot(common,all_observations(common),NEXT)
    q=run(common,[first,second])
    assert q["final_observation_count"]==4
    assert len(q["entries_with_observation_gap_at_any_checkpoint"])==4
    assert q["checkpoints"][0]["entry_status_counts"][impact.STATES[1]]==4
    assert q["checkpoints"][1]["entry_status_counts"][impact.STATES[2]]==4
    changes=q["checkpoints"][1]["changes_from_previous"]
    assert all(r["historical_gap_at_previous_checkpoint"] for r in changes["entries"])
    assert all(not r["current_observation_gap"] for r in changes["entries"])


def test_nonmonotonic_cutoff_refused_without_observation_changes():
    common=setup()
    with pytest.raises(ValueError,match="cutoff moved backwards"):
        run(common,[snapshot(common,[],NEXT),snapshot(common,[],BASE)])


def test_same_cutoff_can_retain_same_observations_but_not_add_them():
    common=setup()
    first=snapshot(common,[],NEXT)
    q=run(common,[first,first])
    assert q["checkpoint_count"]==2
    assert q["checkpoint_sha256s"][0]!=q["checkpoint_sha256s"][1]
    assert q["final_observation_count"]==0
    with pytest.raises(ValueError,match="at or before previous cutoff"):
        run(common,[first,snapshot(common,all_observations(common),NEXT)])


def test_current_change_and_policy_dependency_transitions_visible():
    common=setup()
    obs=all_observations(common)
    first=snapshot(common,obs)
    key=impact._entry_id("a","two")
    newer=[r for r in all_observations(common,LATER)
           if r["observation"]["payload"]["observation"]["entry_id"]!=key]
    newer.append(observation(common,"a","two",LATER,field="decoder_sha256"))
    second=snapshot(common,[*obs,*newer],LATER)
    q=run(common,[first,second])
    changes=q["checkpoints"][1]["changes_from_previous"]
    row=next(r for r in changes["entries"] if r["entry_id"]==key)
    assert row["new_declared_change_detected"]
    assert row["new_changed_fields"]==["decoder_sha256"]
    assert row["previous_status"]==impact.STATES[2]
    assert row["current_status"]==impact.STATES[0]
    policies={r["policy_id"]:r for r in changes["policy_dependency_transitions"] if r["arm_id"]=="a"}
    assert policies["any"]["new_changed_evaluator_dependencies"]==["two"]
    assert policies["any"]["current_evaluator_dependency_review_required"]
    assert not policies["single"]["current_evaluator_dependency_review_required"]
    assert not policies["all"]["current_evaluator_dependency_review_required"]


def test_resealed_checkpoint_or_historical_report_refused():
    common=setup()
    first=snapshot(common,all_observations(common))
    receipt=history.report(*common,[first])
    p=copy.deepcopy(receipt["payload"])
    p["checkpoints"][0]["checkpoint"]["payload"]["observation_count"]=0
    forged=qual.seal(history.REPORT,p)
    with pytest.raises(ValueError,match="history does not replay"):
        history.verify(*common,[first],forged,forged["sha256"])
    first["receipt_sha256"]=d("other impact")
    with pytest.raises(ValueError):
        history.report(*common,[first])


def test_history_inventory_limit_refuses_instead_of_truncating(monkeypatch):
    common=setup()
    first=snapshot(common,[])
    monkeypatch.setattr(history,"MAX_CHECKPOINTS",1)
    assert run(common,[first])["checkpoint_count"]==1
    with pytest.raises(ValueError):
        run(common,[first,first])
    with pytest.raises(ValueError):
        run(common,[])


def test_observation_extension_matches_independent_set_predicate():
    keys=[("entry1",BASE),("entry1",NEXT),("entry2",NEXT),("entry2",LATER)]
    values=[None,d("one"),d("two")]
    cutoff=date.fromisoformat(NEXT)
    later=date.fromisoformat(LATER)
    # Previous inventory only contains observations at/before cutoff.
    for old_values in product(values,repeat=3):
        old={key:pin for key,pin in zip(keys,old_values) if pin is not None}
        for new_values in product(values,repeat=4):
            new={key:pin for key,pin in zip(keys,new_values) if pin is not None}
            expected=(all(new.get(key)==pin for key,pin in old.items()) and
                      all(date.fromisoformat(key[1])>cutoff for key in new if key not in old))
            if expected:
                assert history._extension(cutoff,old,later,new)==sorted(set(new)-set(old))
            else:
                with pytest.raises(ValueError):
                    history._extension(cutoff,old,later,new)


@pytest.mark.parametrize("collision",[False,True])
def test_protected_history_replays_scope_and_keeps_sticky_change(collision):
    common=setup(scoped=True,collision=collision)
    obs=all_observations(common)
    first=snapshot(common,obs)
    newer=[observation(common,"a","one",LATER,field="source_snapshot_sha256")]
    second=snapshot(common,[*obs,*newer],LATER)
    q=run(common,[first,second])
    assert q["scope"]=="protected"
    assert q["partition"]=="qualification"
    assert q["entries_with_declared_change_at_any_checkpoint"]==[impact._entry_id("a","one")]
    assert not q["clinical_validation"]
    assert not q["deployment_authorized"]
