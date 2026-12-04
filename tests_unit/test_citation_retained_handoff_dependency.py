"""Reference-dependent handoff replay and unchanged source-lineage commitments."""
import copy
from itertools import product

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_cohort_retained as retained
from caeval import citation_protected_retained_cohort as protected
from caeval import citation_retained_cohort_handoff as handoff
from caeval import citation_retained_handoff_dependency as dependency
from caeval import citation_retained_group_routing as routing
from caeval import citation_retained_group_integrity as integrity
from caeval import citation_retained_source_lineage as lineage
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_cohort_handoff import spec, proof
from tests_unit.test_citation_retained_reference_revision import fixture, changed_evidence
from tests_unit.test_citation_protected_retained_cohort import setup as protected_setup


def snapshot(common, hd, evidence, *, scoped=False, audit=(), supplied=None):
    base=(protected.report(*common,evidence,*audit) if scoped else retained.report(*common,evidence))
    args=(*common,evidence,*audit,base,base["sha256"])
    if scoped:
        r, i, s = routing.protected_report, integrity.protected_report, lineage.protected_report
        build=handoff.protected_report
    else:
        r, i, s = routing.report, integrity.report, lineage.report
        build=handoff.report
    sources={"group_routing":lambda:proof(r(*args)),
             "group_integrity":lambda:proof(i(*args)),
             "source_lineage":lambda:proof(s(*common))}
    names=handoff.COMPONENTS if supplied is None else supplied
    supplements={name:sources[name]() for name in names}
    receipt=build(*args,hd,hd["sha256"],supplements)
    return {"evidence":evidence,"base_report":base,"base_report_sha256":base["sha256"],
            "supplements":supplements,"handoff":receipt,"handoff_sha256":receipt["sha256"]}


def setup(scoped=False, collision=False):
    if scoped:
        common,plans,attempts,evidence,audit=protected_setup(collision=collision)
        lock=protected.lock(*common,plans,attempts)
        cd,cp,inv,ip,split,sp,ed,ep,pd,pp,rd,rp,design,dp=common
        hd=handoff.freeze_protected(cd,cp,split,sp,ed,ep,pd,pp,rd,rp,design,dp,spec())
        common=(*common,plans,attempts,lock,lock["sha256"])
    else:
        common,evidence=fixture()
        cd,cp,inv,ip,ed,ep,rd,rp=common[:8]
        hd=handoff.freeze(cd,cp,ed,ep,rd,rp,spec())
        audit=()
    return common,hd,evidence,audit


def run(common,hd,old,new,*,audit=None):
    if audit is None:
        args=(common,hd,hd["sha256"],old,new)
        build,verify=dependency.report,dependency.verify
    else:
        args=(common,audit,hd,hd["sha256"],old,new)
        build,verify=dependency.protected_report,dependency.verify_protected
    r=build(*args)
    assert verify(*args,r,r["sha256"])==r
    return r["payload"]


def component(q,name):
    return next(row for row in q["component_dependencies"] if row["component"]==name)


def test_reference_attachment_requires_new_reference_dependent_receipts_only():
    common,hd,evidence,_=setup()
    old=snapshot(common,hd,[])
    new=snapshot(common,hd,evidence)
    q=run(common,hd,old,new)
    assert q["base_reference_report_changed"]
    assert q["handoff_changed"]
    for name in dependency.REFERENCE_DEPENDENT:
        row=component(q,name)
        assert row["receipt_change"]=="changed"
        assert not row["earlier_receipt_reusable_for_current_base"]
        assert row["earlier_receipt_still_replays_for_earlier_evidence"]
        assert row["reference_revision_requires_new_component_replay"]
        assert row["current_component_independently_replayed"]
    row=component(q,"source_lineage")
    assert row["receipt_change"]=="unchanged"
    assert row["earlier_receipt_reusable_for_current_base"]
    assert not row["reference_revision_requires_new_component_replay"]
    view=q["views"][0]
    assert view["planned_response_count"]==6
    assert view["known_task_roster_response_count"]==5
    assert view["responses_with_changed_reference_evidence"]==5
    assert view["binary_label_change_counts"]=={"coverage":15,"source":10}
    assert view["determinate_label_reversal_counts"]=={"coverage":0,"source":0}
    assert view["previous_reference_status_counts"]["reference_not_supplied"]==5
    assert view["current_reference_status_counts"]["reference_full_roster"]==5
    for name in ("prior_handoff_superseded","reference_selected_as_truth","monitor_baseline_automatically_rebound",
                 "institutional_claims_invalidated","clinical_validation","decision_grade","deployment_authorized"):
        assert not q[name]


def test_unchanged_reference_receipt_can_replay_same_components():
    common,hd,evidence,_=setup()
    same=snapshot(common,hd,evidence)
    q=run(common,hd,same,same)
    assert not q["base_reference_report_changed"]
    assert not q["handoff_changed"]
    assert all(r["receipt_change"]=="unchanged" for r in q["component_dependencies"])
    assert all(r["earlier_receipt_reusable_for_current_base"] for r in q["component_dependencies"])
    assert not any(r["reference_revision_requires_new_component_replay"] for r in q["component_dependencies"])
    assert q["views"][0]["responses_with_changed_reference_evidence"]==0


def test_changed_review_basis_triggers_replay_even_when_binary_labels_unchanged():
    common,hd,evidence,_=setup()
    changed=changed_evidence(evidence,lambda rows:rows[0].update(semantic_basis_sha256=d("new basis")))
    q=run(common,hd,snapshot(common,hd,evidence),snapshot(common,hd,changed))
    assert q["base_reference_report_changed"]
    view=q["views"][0]
    assert view["responses_with_changed_reference_evidence"]==1
    assert view["binary_label_change_counts"]=={"coverage":0,"source":0}
    assert all(component(q,name)["reference_revision_requires_new_component_replay"]
               for name in dependency.REFERENCE_DEPENDENT)
    assert component(q,"source_lineage")["receipt_change"]=="unchanged"


def test_reversed_label_and_withdrawn_evidence_are_distinct():
    common,hd,evidence,_=setup()
    changed=changed_evidence(evidence,lambda rows:rows[0].update(semantic="contradicts"))
    q=run(common,hd,snapshot(common,hd,evidence),snapshot(common,hd,changed))
    assert q["views"][0]["determinate_label_reversal_counts"]=={"coverage":0,"source":1}
    q=run(common,hd,snapshot(common,hd,evidence),snapshot(common,hd,[]))
    assert q["views"][0]["responses_with_changed_reference_evidence"]==5
    assert q["views"][0]["determinate_label_reversal_counts"]=={"coverage":0,"source":0}
    assert q["views"][0]["current_reference_status_counts"]["reference_not_supplied"]==5


def test_missing_current_diagnostic_not_treated_as_unchanged_or_zero_defects():
    common,hd,evidence,_=setup()
    old=snapshot(common,hd,[])
    new=snapshot(common,hd,evidence,supplied=["source_lineage"])
    q=run(common,hd,old,new)
    assert q["previous_required_components_replayed"]
    assert not q["current_required_components_replayed"]
    for name in dependency.REFERENCE_DEPENDENT:
        row=component(q,name)
        assert row["receipt_change"]=="no_longer_supplied"
        assert row["replay_missing_for_current_handoff"]
        assert row["reference_revision_requires_new_component_replay"]
        assert not row["current_component_independently_replayed"]
    assert component(q,"source_lineage")["receipt_change"]=="unchanged"


def test_new_supplement_does_not_change_base_reference():
    common,hd,evidence,_=setup()
    old=snapshot(common,hd,evidence,supplied=[])
    new=snapshot(common,hd,evidence)
    q=run(common,hd,old,new)
    assert not q["base_reference_report_changed"]
    assert q["handoff_changed"]
    assert all(r["receipt_change"]=="newly_supplied" for r in q["component_dependencies"])
    assert all(r["earlier_receipt_reusable_for_current_base"] is None for r in q["component_dependencies"])
    assert not any(r["reference_revision_requires_new_component_replay"] for r in q["component_dependencies"])


def test_reference_free_receipt_can_be_reused_but_missing_is_still_missing():
    common,hd,evidence,_=setup()
    old=snapshot(common,hd,[])
    new=snapshot(common,hd,evidence,supplied=dependency.REFERENCE_DEPENDENT)
    q=run(common,hd,old,new)
    row=component(q,"source_lineage")
    assert row["receipt_change"]=="no_longer_supplied"
    assert row["earlier_receipt_reusable_for_current_base"]
    assert row["replay_missing_for_current_handoff"]
    assert not q["current_required_components_replayed"]


def test_unknown_response_has_no_fabricated_revision_count():
    common,hd,evidence,_=setup()
    q=run(common,hd,snapshot(common,hd,[]),snapshot(common,hd,evidence))
    missing=next(r for r in q["views"][0]["cells"] if r["previous_reference_status"]=="task_roster_unknown")
    assert missing["current_reference_status"]=="task_roster_unknown"
    assert missing["binary_label_change_counts"] is None
    assert missing["determinate_label_reversal_counts"] is None
    assert not missing["reference_evidence_changed"]


@pytest.mark.parametrize("collision",[False,True])
def test_protected_dependency_reconciliation_preserves_separation(collision):
    common,hd,evidence,audit=setup(scoped=True,collision=collision)
    old=snapshot(common,hd,[],scoped=True,audit=audit)
    new=snapshot(common,hd,evidence,scoped=True,audit=audit)
    q=run(common,hd,old,new,audit=audit)
    assert q["scope"]=="protected"
    assert q["declared_split_metadata_checks_clear"]==(not collision)
    assert q["nonprotected_cells_excluded"]=={"development":4}
    parts={v["partition"]:v for v in q["views"]}
    assert parts["external"]["planned_response_count"]==0
    assert parts["qualification"]["planned_response_count"]==2
    assert parts["qualification"]["responses_with_changed_reference_evidence"]==1
    assert not q["qualification_and_external_pooled"]


def test_stale_reference_dependent_supplement_refused_not_silently_marked_missing():
    common,hd,evidence,_=setup()
    old=snapshot(common,hd,[])
    new=snapshot(common,hd,evidence)
    new["supplements"]["group_integrity"]=old["supplements"]["group_integrity"]
    with pytest.raises(ValueError):
        dependency.report(common,hd,hd["sha256"],old,new)


def test_forged_current_report_pin_refused():
    common,hd,evidence,_=setup()
    old=snapshot(common,hd,[])
    new=snapshot(common,hd,evidence)
    new["handoff_sha256"]=old["handoff_sha256"]
    with pytest.raises(ValueError):
        dependency.report(common,hd,hd["sha256"],old,new)


def test_resealed_dependency_report_cannot_invalidate_institutional_claims():
    common,hd,evidence,_=setup()
    old=snapshot(common,hd,[])
    new=snapshot(common,hd,evidence)
    args=(common,hd,hd["sha256"],old,new)
    receipt=dependency.report(*args)
    p=copy.deepcopy(receipt["payload"])
    p["institutional_claims_invalidated"]=True
    changed=qual.seal(dependency.REPORT,p)
    with pytest.raises(ValueError,match="does not replay"):
        dependency.verify(*args,changed,changed["sha256"])


def test_all_component_presence_states_and_exact_pin_change_classification():
    for a,b in product((None,d("one"),d("two")),repeat=2):
        actual=dependency._changed(a,b)
        assert actual in dependency.CHANGES
        assert (actual=="neither_supplied")==(a is None and b is None)
        assert (actual=="newly_supplied")==(a is None and b is not None)
        assert (actual=="no_longer_supplied")==(a is not None and b is None)
        assert (actual=="unchanged")==(a is not None and a==b)
        assert (actual=="changed")==(a is not None and b is not None and a!=b)
