"""Native monitor preflight uses disclosed metadata, not original study IO."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_monitor_preflight as check
from caeval import citation_retained_bundle_lifecycle as lifecycle
from caeval import citation_retained_bundle_lifecycle_cli as cli
from caeval import citation_retained_study_bundle_cli as files
from caeval import citation_retained_cohort_monitor as impact
from caeval import citation_retained_monitor_history as history
from tests_unit.test_citation_retained_bundle_lifecycle import prepared, args
from tests_unit.test_citation_retained_cohort_monitor import (
    BASE, NEXT, LATER, observation, all_observations,
)
from tests_unit.test_citation_retained_study_bundle_cli import Workspace
from tests_unit.test_citation_retained_wrapped_preflight import reseal, arguments
from tests_unit.test_citation_applicability import d


@pytest.fixture(scope="module")
def native(prepared):
    scope, common, refs, pin, snap, part, roster, design = prepared
    ctx = check.context(snap, design, design["sha256"])
    return common, snap, design, ctx


def inputs(native):
    common,snap,design,ctx = native
    return ctx,common[2],common[4],snap,design["sha256"]


def obs(native, day=NEXT):
    return all_observations((None,None,None,native[2]),day)


def one_observation(native, day=NEXT, field=None, unavailable=False, basis=None):
    design = native[2]
    first = design["payload"]["entry_roster"][0]
    return observation((None,None,None,design),first["arm_id"],first["evaluator_id"],
                       day,field,unavailable,basis)


def wrapped(native, observations, day):
    ctx,mp,sp,snap,dp = inputs(native)
    result = impact._report_from_context(ctx,ctx[1]["sha256"],dp,observations,day)
    return lifecycle._wrap_monitor(mp,sp,snap,dp,day,result)


def checkpoint(native, observations, day):
    receipt = wrapped(native,observations,day)
    return {"observations":observations,"as_of":day,"receipt":receipt,
            "receipt_sha256":receipt["sha256"]}


def history_wrapper(native, rows, expected_prior=None):
    ctx,mp,sp,snap,dp = inputs(native)
    snapshots = []
    for row in rows:
        child=row["receipt"]["payload"]["native_monitor_report"]
        snapshots.append({"observations":row["observations"],"as_of":row["as_of"],
                          "receipt":child,"receipt_sha256":child["sha256"]})
    receipt=history._assemble_history(ctx,ctx[1]["sha256"],dp,snapshots,expected_prior=expected_prior)
    return lifecycle._wrap_history(mp,sp,snap,dp,receipt)


def changed_design(native, mutation):
    return reseal(native[2],mutation)


def assert_bad_design(native, mutation, message=None):
    changed=changed_design(native,mutation)
    with pytest.raises(ValueError,match=message):
        check.context(native[1],changed,changed["sha256"])


def test_disclosed_native_monitor_context_matches_full_original_replay(native,prepared):
    observations=obs(native)
    exact=lifecycle.report(*args(prepared),observations,NEXT)
    assert wrapped(native,observations,NEXT)==exact
    assert check.check_report(*inputs(native),observations,NEXT,exact) is None


def test_disclosed_history_context_matches_original_append_only_replay(native,prepared):
    rows=[checkpoint(native,[],NEXT),checkpoint(native,obs(native,LATER),LATER)]
    first=lifecycle.history_report(*args(prepared),rows[:1])
    pin=first["payload"]["latest_checkpoint_sha256"]
    exact=lifecycle.history_report(*args(prepared),rows,expected_prior=pin)
    assert history_wrapper(native,rows,pin)==exact
    assert check.check_history(*inputs(native),rows,expected_prior=pin,prior=exact) is None


def test_context_does_not_require_original_monitor_replay(native,monkeypatch):
    common,snap,design,ctx=native
    monkeypatch.setattr(impact,"_open",lambda *a:pytest.fail("unexpected full study replay"))
    assert check.context(snap,design,design["sha256"])==ctx
    assert check.check_report(*inputs(native),[],NEXT) is None


def test_independent_monitor_design_pin_required(native):
    with pytest.raises(ValueError):
        check.context(native[1],native[2],"0"*64)


@pytest.mark.parametrize("mutate",[
    lambda p:p.update(scope="unrecognized"),
    lambda p:p.update(handoff_sha256=d("different handoff")),
    lambda p:p.update(research_only=False),
    lambda p:p["bound_fields"].pop(),
    lambda p:p["operator_declared_fields"].reverse(),
    lambda p:p.update(extra=True),
    lambda p:p["entry_roster"].pop(),
    lambda p:p["entry_roster"].reverse(),
    lambda p:p["entry_roster"].append(copy.deepcopy(p["entry_roster"][0])),
    lambda p:p["entry_roster"][0].update(entry_id=d("wrong entry")),
    lambda p:p["entry_roster"][0].update(arm_id="different"),
    lambda p:p["entry_roster"][0].update(evaluator_id="different"),
    lambda p:p["entry_roster"][0].update(presentation_sha256=None),
    lambda p:p["entry_roster"][0].update(configuration_basis_sha256="bad"),
    lambda p:p["entry_roster"][0]["bound_commitments"].pop("scope_sha256"),
    lambda p:p["entry_roster"][0]["bound_commitments"].update(evaluator_identity_sha256=d("other evaluator")),
    lambda p:p["entry_roster"][0]["bound_commitments"].update(policy_sha256=d("changed policy")),
    lambda p:p["entry_roster"][0]["bound_commitments"].update(target_identity_sha256=d("other target")),
    lambda p:p["entry_roster"][0]["bound_commitments"].update(source_policy_sha256=d("other source")),
    lambda p:p["entry_roster"][0]["bound_commitments"].update(reference_protocol_sha256=d("other reference")),
    lambda p:p["entry_roster"][0]["bound_commitments"].update(scope_sha256=d("other scope")),
    lambda p:p["entry_roster"][0].update(dependent_policy_ids=["unrecognized"]),
    lambda p:p["spec"].update(baseline_on="not-a-date"),
    lambda p:p["spec"]["entries"].pop(),
])
def test_native_monitor_design_metadata_drift_refused(native,mutate):
    assert_bad_design(native,mutate)


def test_monitor_policy_dependencies_must_be_fixed_across_arms(native):
    def mutate(p):
        row=next(r for r in p["entry_roster"] if r["dependent_policy_ids"])
        row["dependent_policy_ids"].pop()
    assert_bad_design(native,mutate,"dependencies differ across arms")


def test_monitor_baseline_cannot_be_substituted_after_resealing(native):
    def mutate(p):
        baseline=p["original_monitor_baseline"]
        p["original_monitor_baseline"]=reseal(baseline,lambda b:b.update(baseline_on=LATER))
    assert_bad_design(native,mutate,"baseline does not replay")


def test_monitor_baseline_operator_declarations_must_match_native_receipt(native):
    def mutate(p):
        row=p["spec"]["entries"][0]
        field=next(iter(row["declared_commitments"]))
        row["declared_commitments"][field]=d("another declaration")
    assert_bad_design(native,mutate,"baseline does not replay")


@pytest.mark.parametrize("day,rows",[(NEXT,"none"),(NEXT,"complete"),(LATER,"complete")])
def test_declared_report_accepts_native_missing_or_complete_observation_inventory(native,day,rows):
    observations=[] if rows=="none" else obs(native,day)
    expected=wrapped(native,observations,day)
    assert check.check_report(*inputs(native),observations,day,expected) is None
    assert not expected["payload"]["qualification_extended"]


def test_duplicate_observation_refused_before_any_original_inputs(native):
    row=one_observation(native)
    with pytest.raises(ValueError,match="duplicate observation"):
        check.check_report(*inputs(native),[row,row],NEXT)


def test_observation_after_assessment_cutoff_refused(native):
    row=one_observation(native,LATER)
    with pytest.raises(ValueError,match="after assessment cutoff"):
        check.check_report(*inputs(native),[row],NEXT)


def test_cutoff_before_baseline_refused(native):
    with pytest.raises(ValueError,match="cutoff precedes baseline"):
        check.check_report(*inputs(native),[],"2020-01-01")


def test_wrong_observation_pin_refused(native):
    row=one_observation(native)
    row["observation_sha256"]="0"*64
    with pytest.raises(ValueError):
        check.check_report(*inputs(native),[row],NEXT)


def test_resealed_prior_report_cannot_claim_no_gap_with_no_observations(native):
    original=wrapped(native,[],NEXT)
    changed=reseal(original,lambda p:p.update(no_detected_declared_change_or_gap=True))
    with pytest.raises(ValueError,match="disclosed impact does not replay"):
        check.check_report(*inputs(native),[],NEXT,changed)


def test_resealed_native_monitor_report_cannot_erase_change(native):
    row=one_observation(native,field=impact.monitor.FIELDS[0])
    original=wrapped(native,[row],NEXT)
    native_report=original["payload"]["native_monitor_report"]
    changed=reseal(native_report,lambda p:p.update(entries_requiring_declared_dependency_review=0))
    outer=reseal(original,lambda p:p.update(native_monitor_report=changed))
    with pytest.raises(ValueError,match="disclosed impact does not replay"):
        check.check_report(*inputs(native),[row],NEXT,outer)


def test_append_only_history_refuses_omitted_observation(native):
    observations=[one_observation(native)]
    rows=[checkpoint(native,observations,NEXT),checkpoint(native,[],LATER)]
    with pytest.raises(ValueError,match="previous monitor observation omitted"):
        check.check_history(*inputs(native),rows)


def test_append_only_history_refuses_substituted_observation(native):
    a=one_observation(native,basis=d("first basis"))
    b=one_observation(native,basis=d("second basis"))
    rows=[checkpoint(native,[a],NEXT),checkpoint(native,[b],LATER)]
    with pytest.raises(ValueError,match="previous monitor observation substituted"):
        check.check_history(*inputs(native),rows)


def test_append_only_history_refuses_retroactive_observation(native):
    row=one_observation(native,NEXT)
    rows=[checkpoint(native,[],NEXT),checkpoint(native,[row],LATER)]
    with pytest.raises(ValueError,match="requires separate correction review"):
        check.check_history(*inputs(native),rows)


def test_append_only_history_refuses_backward_cutoff(native):
    rows=[checkpoint(native,[],LATER),checkpoint(native,[],NEXT)]
    with pytest.raises(ValueError,match="cutoff moved backwards"):
        check.check_history(*inputs(native),rows)


def test_prior_anchor_must_be_the_actual_preceding_checkpoint(native):
    rows=[checkpoint(native,[],NEXT),checkpoint(native,[],LATER)]
    first=history_wrapper(native,rows[:1])
    pin=first["payload"]["latest_checkpoint_sha256"]
    assert check.check_history(*inputs(native),rows,expected_prior=pin) is None
    with pytest.raises(ValueError,match="independently retained prior checkpoint"):
        check.check_history(*inputs(native),rows,expected_prior=d("other anchor"))


def test_checkpoint_wrapper_cannot_claim_qualification_extension(native):
    row=checkpoint(native,[],NEXT)
    changed=reseal(row["receipt"],lambda p:p.update(qualification_extended=True))
    row.update(receipt=changed,receipt_sha256=changed["sha256"])
    with pytest.raises(ValueError,match="checkpoint wrapper differs"):
        check.check_history(*inputs(native),[row])


def test_checkpoint_native_impact_must_match_its_observations(native):
    row=checkpoint(native,[],NEXT)
    row["observations"]=[one_observation(native)]
    with pytest.raises(ValueError,match="historical monitor impact does not replay"):
        check.check_history(*inputs(native),[row])


def test_historical_change_remains_after_restored_declaration(native):
    changed=one_observation(native,field=impact.monitor.FIELDS[0])
    restored=one_observation(native,LATER)
    rows=[checkpoint(native,[changed],NEXT),checkpoint(native,[changed,restored],LATER)]
    result=history_wrapper(native,rows)
    assert check.check_history(*inputs(native),rows,prior=result) is None
    assert result["payload"]["native_history"]["payload"]["entries_with_declared_change_at_any_checkpoint"]


def cli_args(ws,native):
    common,snap,design,ctx=native
    base,flags,result=arguments(ws,(common[1],common[3],snap["attachment"],snap["result"]))
    return [*base,*flags,*result,"--design",ws.put("design",design),"--design-pin",design["sha256"]]


def test_cli_history_anchor_refused_before_study_input_access(native,tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    params=cli_args(ws,native)
    rows=[checkpoint(native,[],NEXT),checkpoint(native,[],LATER)]
    params.extend(("--checkpoints",ws.put("checkpoints",rows),"--expected-prior",d("incorrect anchor")))
    monkeypatch.setattr(files,"_pre_inputs",lambda *a,**k:pytest.fail("unexpected original study read"))
    monkeypatch.setattr(files,"_reference_inputs",lambda *a,**k:pytest.fail("unexpected reference read"))
    out=tmp_path/"refused.json"
    assert cli.main(["history",*params,"--out",str(out)])==2
    assert not out.exists()


def test_cli_invalid_observation_refused_before_study_input_access(native,tmp_path,monkeypatch):
    ws=Workspace(tmp_path)
    params=cli_args(ws,native)
    row=one_observation(native,LATER)
    params.extend(("--observations",ws.put("observations",[row]),"--as-of",NEXT))
    monkeypatch.setattr(files,"_pre_inputs",lambda *a,**k:pytest.fail("unexpected original study read"))
    monkeypatch.setattr(files,"_reference_inputs",lambda *a,**k:pytest.fail("unexpected reference read"))
    out=tmp_path/"refused.json"
    assert cli.main(["report",*params,"--out",str(out)])==2
    assert not out.exists()
