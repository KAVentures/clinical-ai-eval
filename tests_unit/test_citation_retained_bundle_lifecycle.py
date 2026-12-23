"""Bundle lifecycle integration: preserve native monitor and dependency receipts."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_bundle_lifecycle as lifecycle
from caeval import citation_retained_cohort_monitor as impact
from caeval import citation_retained_monitor_history as history
from caeval import citation_retained_handoff_dependency as dependency
from tests_unit.test_citation_retained_study_bundle import prepare, snapshot
from tests_unit.test_citation_retained_cohort_monitor import spec, all_observations, observation, NEXT, LATER
from tests_unit.test_citation_applicability import d


@pytest.fixture(scope="module",params=["matched","protected"])
def prepared(request):
    scope=request.param
    common,refs,pin,_=prepare(scope,selected=["source_lineage"])
    snap=snapshot(common,refs,pin)
    part="qualification" if scope=="protected" else None
    roster=lifecycle.roster(*common,partition=part)
    design=lifecycle.freeze(*common,snap,spec(roster),partition=part)
    return scope,common,refs,pin,snap,part,roster,design


def args(prepared):
    scope,common,refs,pin,snap,part,roster,design=prepared
    return (*common,snap,design,design["sha256"])


def native_args(prepared):
    scope,common,refs,pin,snap,part,roster,design=prepared
    context=lifecycle._context(*common,snap)
    native=context[5]["handoff"]
    return context[-1],native,native["sha256"],design,design["sha256"]


def test_native_roster_and_baseline_parity(prepared):
    scope,common,refs,pin,snap,part,roster,design=prepared
    native=native_args(prepared)
    inputs=common[0]
    pins={role:inputs[role]["sha256"] for role in inputs if role not in ("plans","attempt_sets")}
    if scope=="matched":
        expected=impact.roster(inputs["cohort_design"],pins["cohort_design"],
                               inputs["evaluator_design"],pins["evaluator_design"],
                               inputs["design"],pins["design"])
    else:
        names=("cohort_design","split","evaluator_design","policy_design","retained_design","design")
        expected=impact.protected_roster(*(v for name in names for v in (inputs[name],pins[name])),part)
    assert roster==expected
    assert design==impact.freeze(*native[:3],spec(roster),partition=part)
    assert design["payload"]["handoff_sha256"]==snap["result"]["payload"]["handoff"]["sha256"]


def test_missing_observations_remain_native_dependency_gaps(prepared):
    common=args(prepared)
    receipt=lifecycle.report(*common,[],NEXT)
    assert lifecycle.verify(*common,[],NEXT,receipt,receipt["sha256"])==receipt
    expected=impact.report(*native_args(prepared),[],NEXT)
    p=receipt["payload"]
    assert p["native_monitor_report"]==expected
    assert p["entries_requiring_declared_dependency_review"]==len(prepared[6])
    assert not p["no_detected_declared_change_or_gap"]
    assert not p["qualification_extended"]
    assert not p["actual_provider_identity_verified"]
    assert not p["clinical_validation"]
    assert not p["deployment_authorized"]


def test_clear_observations_still_do_not_qualify_model(prepared):
    obs=all_observations(native_args(prepared))
    receipt=lifecycle.report(*args(prepared),obs,NEXT)
    p=receipt["payload"]
    assert p["no_detected_declared_change_or_gap"]
    assert p["entries_requiring_declared_dependency_review"]==0
    assert not p["qualification_extended"]
    assert not p["prior_evidence_superseded"]


def test_monitor_history_matches_native_checkpoints_and_retained_anchor(prepared):
    common=args(prepared)
    native=native_args(prepared)
    observations=all_observations(native)
    checkpoints=[]
    original=[]
    for day,rows in ((NEXT,[]),(LATER,all_observations(native,LATER))):
        receipt=lifecycle.report(*common,rows,day)
        checkpoints.append({"observations":rows,"as_of":day,"receipt":receipt,
                            "receipt_sha256":receipt["sha256"]})
        raw=receipt["payload"]["native_monitor_report"]
        original.append({"observations":rows,"as_of":day,"receipt":raw,"receipt_sha256":raw["sha256"]})
    first=lifecycle.history_report(*common,checkpoints[:1])
    pin=first["payload"]["latest_checkpoint_sha256"]
    result=lifecycle.history_report(*common,checkpoints,expected_prior=pin)
    expected=history.report(*native,original,expected_prior=pin)
    assert result["payload"]["native_history"]==expected
    assert result["payload"]["prior_checkpoint_pin_matched"]
    assert lifecycle.verify_history(*common,checkpoints,result,result["sha256"],expected_prior=pin)==result
    assert not result["payload"]["chronological_order_independently_verified"]
    with pytest.raises(ValueError):
        lifecycle.history_report(*common,checkpoints,expected_prior=d("wrong checkpoint"))


def test_monitor_rejects_replaced_checkpoint_receipt(prepared):
    common=args(prepared)
    receipt=lifecycle.report(*common,[],NEXT)
    changed=copy.deepcopy(receipt["payload"])
    changed["qualification_extended"]=True
    forged=qual.seal(lifecycle.MONITOR,changed)
    checkpoint={"as_of":NEXT,"observations":[],"receipt":forged,"receipt_sha256":forged["sha256"]}
    with pytest.raises(ValueError,match="does not replay"):
        lifecycle.history_report(*common,[checkpoint])


def test_monitor_partition_is_explicit(prepared):
    scope,common,refs,pin,snap,part,roster,design=prepared
    wrong=None if scope=="protected" else "qualification"
    with pytest.raises(ValueError):
        lifecycle.freeze(*common,snap,spec(roster),partition=wrong)
    if scope=="protected":
        empty=lifecycle.roster(*common,partition="external")
        with pytest.raises(ValueError,match="empty research partition"):
            lifecycle.freeze(*common,snap,spec(empty),partition="external")


def test_reference_dependency_comparison_matches_native(prepared):
    scope,common,refs,pin,snap,part,roster,design=prepared
    prior=snapshot(common,dict(refs,evidence=[]),pin)
    result=lifecycle.compare_dependencies(*common,prior,snap)
    a=lifecycle._context(*common,prior)
    b=lifecycle._context(*common,snap)
    x=lifecycle._dependency_snapshot(a[4],a[5])
    y=lifecycle._dependency_snapshot(b[4],b[5])
    if scope=="protected":
        expected=dependency.protected_report(a[1],a[2],a[3],a[3]["sha256"],x,y)
    else:
        expected=dependency.report(a[1],a[3],a[3]["sha256"],x,y)
    p=result["payload"]
    assert p["native_dependency_report"]==expected
    assert lifecycle.verify_dependencies(*common,prior,snap,result,result["sha256"])==result
    assert p["previous_result_sha256"]==prior["result_sha256"]
    assert p["current_result_sha256"]==snap["result_sha256"]
    for field in ("monitor_baseline_automatically_rebound","prior_handoff_superseded",
                  "institutional_claims_invalidated","clinical_validation","deployment_authorized"):
        assert not p[field]
    # The reference-free source-lineage component has the exact same pin
    # across both reference attachments to the same frozen study.
    rows=expected["payload"]["component_dependencies"]
    source=next(row for row in rows if row["component"]=="source_lineage")
    assert a[5]["supplements"]["source_lineage"]==b[5]["supplements"]["source_lineage"]


def test_monitor_baseline_cannot_be_automatically_rebound_to_new_reference(prepared):
    scope,common,refs,pin,snap,part,roster,design=prepared
    prior=snapshot(common,dict(refs,evidence=[]),pin)
    assert prior["result"]["payload"]["handoff"]["sha256"]!=snap["result"]["payload"]["handoff"]["sha256"]
    with pytest.raises(ValueError):
        lifecycle.report(*common,prior,design,design["sha256"],[],NEXT)


def test_wrong_prepared_pin_refuses_reference_free_roster(prepared):
    scope,common,refs,pin,snap,part,roster,design=prepared
    with pytest.raises(ValueError):
        lifecycle.roster(*common[:-1],d("wrong preparation"),partition=part)


def test_history_replays_bundle_once_per_operation_not_once_per_checkpoint(prepared,monkeypatch):
    common=args(prepared)
    checkpoints=[]
    for day in (NEXT,LATER):
        receipt=lifecycle.report(*common,[],day)
        checkpoints.append({"observations":[],"as_of":day,"receipt":receipt,
                            "receipt_sha256":receipt["sha256"]})
    expected=lifecycle.history_report(*common,checkpoints)
    original=lifecycle.adapter._context
    calls=[]
    def count(*a,**kw):
        calls.append(1)
        return original(*a,**kw)
    monkeypatch.setattr(lifecycle.adapter,"_context",count)
    assert lifecycle.history_report(*common,checkpoints)==expected
    assert calls==[1]
    assert lifecycle.verify_history(*common,checkpoints,expected,expected["sha256"])==expected
    assert calls==[1,1]


def test_optimized_history_refuses_wrong_checkpoint_pin(prepared):
    common=args(prepared)
    receipt=lifecycle.report(*common,[],NEXT)
    rows=[{"observations":[],"as_of":NEXT,"receipt":receipt,"receipt_sha256":d("wrong checkpoint")}]
    with pytest.raises(ValueError):
        lifecycle.history_report(*common,rows)


def test_optimized_history_refuses_checkpoint_from_other_reference(prepared):
    scope,common,refs,pin,snap,part,roster,design=prepared
    old=snapshot(common,dict(refs,evidence=[]),pin)
    old_design=lifecycle.freeze(*common,old,spec(roster),partition=part)
    receipt=lifecycle.report(*common,old,old_design,old_design["sha256"],[],NEXT)
    rows=[{"observations":[],"as_of":NEXT,"receipt":receipt,"receipt_sha256":receipt["sha256"]}]
    with pytest.raises(ValueError):
        lifecycle.history_report(*args(prepared),rows)


def test_optimized_history_retains_checkpoint_observation_validation(prepared):
    common=args(prepared)
    native=native_args(prepared)
    obs=all_observations(native)
    a=lifecycle.report(*common,obs,NEXT)
    b=lifecycle.report(*common,[],LATER)
    rows=[{"observations":obs,"as_of":NEXT,"receipt":a,"receipt_sha256":a["sha256"]},
          {"observations":[],"as_of":LATER,"receipt":b,"receipt_sha256":b["sha256"]}]
    with pytest.raises(ValueError,match="observation omitted"):
        lifecycle.history_report(*common,rows)
