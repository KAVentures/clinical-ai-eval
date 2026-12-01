"""Retained cohort version monitor integration and impact diagnostics."""
import copy

import pytest

from caeval import citation_applicability as qual
from caeval import citation_evaluator_version_monitor as monitor
from caeval import citation_retained_cohort_handoff as handoff
from caeval import citation_retained_cohort_monitor as impact
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_cohort_handoff import fixture, protected_fixture


BASE = "2026-02-02"
NEXT = "2026-02-03"
LATER = "2026-02-04"


def spec(entries, age=2):
    return {"monitor_id":"cohort-monitor","protocol_sha256":d("monitor protocol"),
            "baseline_on":BASE,"research_only":True,
            "entries":[{
                "entry_id":entry["entry_id"],
                "declared_commitments":{name:d(entry["entry_id"]+name)
                                        for name in impact.DECLARED_FIELDS},
                "basis_sha256":d("basis "+entry["entry_id"]),"max_observation_age_days":age,
            } for entry in entries]}


def setup(scoped=False, collision=False, age=2, partition=None):
    if scoped:
        args=protected_fixture(collision=collision)
        receipt=handoff.protected_report(*args)
        partition=partition or "qualification"
        cd,cp,inv,ip,split,sp,ed,ep,pd,pp,rd,rp,design,dp=args[:14]
        roster=impact.protected_roster(cd,cp,split,sp,ed,ep,pd,pp,rd,rp,design,dp,partition)
    else:
        args=fixture()
        receipt=handoff.report(*args)
        cd,cp,inv,ip,ed,ep,rd,rp=args[:8]
        roster=impact.roster(cd,cp,ed,ep,rd,rp)
    settings=spec(roster,age)
    design=impact.freeze(args,receipt,receipt["sha256"],settings,partition=partition)
    return args,receipt,receipt["sha256"],design,design["sha256"]


def observation(common, arm, ident, day=NEXT, field=None, unavailable=False, basis=None):
    design=common[3]
    b=design["payload"]["original_monitor_baseline"]
    key=impact._entry_id(arm,ident)
    original=next(r for r in b["payload"]["entries"] if r["entry_id"]==key)
    values=copy.deepcopy(original["commitments"])
    if field is not None:
        values[field]=d("changed "+field)
    row={"entry_id":key,"observed_on":day,"state":"unavailable" if unavailable else "available",
         "commitments":None if unavailable else values,
         "basis_sha256":basis or d("observation "+key+day),
         "unavailable_reason":"timeout" if unavailable else None}
    result=monitor.observe(b,b["sha256"],row)
    return {"observation":result,"observation_sha256":result["sha256"]}


def all_observations(common,day=NEXT):
    return [observation(common,r["arm_id"],r["evaluator_id"],day)
            for r in common[3]["payload"]["entry_roster"]]


def run(common,observations,cutoff=NEXT):
    receipt=impact.report(*common,observations,cutoff)
    assert impact.verify(*common,observations,cutoff,receipt,receipt["sha256"])==receipt
    return receipt["payload"]


def arm(q,name):
    return next(row for row in q["by_target_arm"] if row["arm_id"]==name)


def evaluator(q,arm_id,ident):
    return next(row for row in arm(q,arm_id)["evaluators"] if row["evaluator_id"]==ident)


def policy(q,arm_id,ident):
    return next(row for row in arm(q,arm_id)["policies"] if row["policy_id"]==ident)


def test_baseline_binds_exact_frozen_study_fields_and_external_declarations():
    common=setup()
    args,receipt,pin,design,dp=common
    cd,cp,inv,ip,ed,ep,rd,rp=args[:8]
    p=design["payload"]
    assert p["scope"]=="matched"
    assert p["partition"] is None
    assert p["handoff_sha256"]==pin
    assert p["original_monitor_baseline"]["payload"]["qualification_report_sha256"]==pin
    assert set(p["bound_fields"])==set(impact.BOUND_FIELDS)
    assert set(p["operator_declared_fields"])==set(impact.DECLARED_FIELDS)
    assert set(p["bound_fields"]).isdisjoint(p["operator_declared_fields"])
    assert set(p["bound_fields"])|set(p["operator_declared_fields"])==set(monitor.FIELDS)
    models={r["evaluator_id"]:r for r in ed["payload"]["evaluator_spec"]["evaluators"]}
    arms={r["arm_id"]:r for r in cd["payload"]["arms"]}
    actual={r["entry_id"]:r["commitments"] for r in p["original_monitor_baseline"]["payload"]["entries"]}
    assert len(actual)==4
    for row in p["entry_roster"]:
        entry=row["entry_id"]
        m=models[row["evaluator_id"]]
        a=arms[row["arm_id"]]
        fields=actual[entry]
        assert fields["evaluator_identity_sha256"]==m["identity_sha256"]
        assert fields["target_identity_sha256"]==a["target_identity_sha256"]
        assert fields["policy_sha256"]==m["policy_sha256"]
        assert fields["source_policy_sha256"]==cd["payload"]["source_policy_sha256"]
        assert fields["reference_protocol_sha256"]==ed["payload"]["evaluator_spec"]["reference_basis_sha256"]
        assert fields["scope_sha256"]==row["bound_commitments"]["scope_sha256"]
        assert row["configuration_basis_sha256"]==m["configuration_basis_sha256"]
        assert fields["configuration_sha256"]!=m["configuration_basis_sha256"]
        assert qual.digest(row["presentation_sha256"])==row["presentation_sha256"]
    assert len({r["bound_commitments"]["scope_sha256"] for r in p["entry_roster"]})==1


def test_clear_observations_do_not_extend_qualification_or_policy_authority():
    common=setup()
    q=run(common,all_observations(common))
    assert q["entry_status_counts"]==dict(zip(impact.STATES,(0,0,4)))
    assert q["no_detected_declared_change_or_gap"]
    assert q["entries_requiring_declared_dependency_review"]==0
    assert q["prior_handoff_required_components_replayed"]
    assert q["prior_declared_split_metadata_checks_clear"] is None
    assert all(not a["any_evaluator_dependency_review_required"] for a in q["by_target_arm"])
    assert all(not p["policy_itself_monitored"] for a in q["by_target_arm"] for p in a["policies"])
    for field in ("clinical_validation","decision_grade","deployment_authorized",
                  "qualification_extended","prior_evidence_superseded","actual_provider_identity_verified",
                  "behavioral_drift_excluded","observation_inventory_complete_verified"):
        assert not q[field]
    assert b"Synthetic action" not in qual.canonical(q)
    assert b"Synthetic evidence" not in qual.canonical(q)


def test_empty_observation_inventory_is_not_clear():
    common=setup()
    q=run(common,[])
    assert q["entry_status_counts"]==dict(zip(impact.STATES,(0,4,0)))
    assert q["entries_requiring_declared_dependency_review"]==4
    assert not q["no_detected_declared_change_or_gap"]
    for row in q["by_target_arm"]:
        assert all(r["current_observation_status"]=="not_observed" for r in row["evaluators"])
        assert all(r["review_required_for_evaluator_dependency"]==bool(r["dependent_evaluator_ids"])
                   for r in row["policies"])


@pytest.mark.parametrize("field",monitor.FIELDS)
def test_exact_change_only_affects_declared_dependencies_in_affected_arm(field):
    common=setup()
    observations=all_observations(common)
    key=impact._entry_id("a","one")
    observations=[o for o in observations if o["observation"]["payload"]["observation"]["entry_id"]!=key]
    observations.append(observation(common,"a","one",field=field))
    q=run(common,observations)
    assert q["entry_status_counts"]==dict(zip(impact.STATES,(1,0,3)))
    row=evaluator(q,"a","one")
    assert row["historical_changed_fields"]==[field]
    assert row["declared_change_detected"]
    assert row["prior_evaluator_metric_task_roster"]=={"coverage":9,"source":6}
    assert not row["prior_evaluator_metric_receipt_superseded"]
    assert not evaluator(q,"a","two")["declared_change_detected"]
    assert not evaluator(q,"b","one")["declared_change_detected"]
    for ident in ("single","any","disagreement","quorum"):
        p=policy(q,"a",ident)
        assert p["evaluator_dependencies_with_declared_changes"]==["one"]
        assert p["review_required_for_evaluator_dependency"]
        assert not p["policy_qualification_extended"]
        assert not policy(q,"b",ident)["review_required_for_evaluator_dependency"]
    assert not policy(q,"a","all")["review_required_for_evaluator_dependency"]
    assert not policy(q,"a","all")["policy_itself_monitored"]


def test_declared_change_remains_after_restoration():
    common=setup()
    obs=[observation(common,"a","one",BASE,field="prompt_sha256"),*all_observations(common)]
    q=run(common,obs)
    row=evaluator(q,"a","one")
    assert row["current_observation_status"]=="unchanged_declared"
    assert row["status"]==impact.STATES[0]
    assert row["historical_change_count"]==1
    assert policy(q,"a","single")["review_required_for_evaluator_dependency"]


def test_missing_observation_and_actual_declared_change_are_separate():
    common=setup()
    obs=[observation(common,"a","one",BASE,unavailable=True),*all_observations(common)]
    q=run(common,obs)
    row=evaluator(q,"a","one")
    assert row["status"]==impact.STATES[1]
    assert not row["declared_change_detected"]
    assert row["historical_unavailable_count"]==1
    p=policy(q,"a","single")
    assert p["evaluator_dependencies_with_observation_gaps"]==["one"]
    assert p["evaluator_dependencies_with_declared_changes"]==[]


def test_stale_observation_does_not_establish_actual_drift():
    common=setup(age=0)
    q=run(common,all_observations(common),LATER)
    assert q["entries_requiring_declared_dependency_review"]==4
    assert all(r["current_observation_status"]=="stale" for a in q["by_target_arm"] for r in a["evaluators"])
    assert all(not r["declared_change_detected"] for a in q["by_target_arm"] for r in a["evaluators"])
    assert not q["behavioral_drift_excluded"]


@pytest.mark.parametrize("mutation",[
    lambda s:s["entries"].pop(),
    lambda s:s["entries"].append(copy.deepcopy(s["entries"][0])),
    lambda s:s["entries"][0].update(entry_id="unknown"),
    lambda s:s["entries"][0]["declared_commitments"].update(target_identity_sha256=d("fake")),
    lambda s:s["entries"][0]["declared_commitments"].pop(impact.DECLARED_FIELDS[0]),
    lambda s:s["entries"][0]["declared_commitments"].update(prompt_sha256="bad"),
    lambda s:s.update(baseline_on="2025-01-01"),
    lambda s:s.update(research_only=False),
    lambda s:s["entries"][0].update(max_observation_age_days=True),
])
def test_malformed_or_incomplete_declaration_roster_refused(mutation):
    args,receipt,pin,design,_=setup()
    settings=copy.deepcopy(design["payload"]["spec"])
    mutation(settings)
    with pytest.raises(ValueError):
        impact.freeze(args,receipt,pin,settings)


def test_resealed_baseline_cannot_substitute_frozen_target_commitment():
    common=list(setup())
    p=copy.deepcopy(common[3]["payload"])
    original=p["original_monitor_baseline"]["payload"]
    original["entries"][0]["commitments"]["target_identity_sha256"]=d("other target")
    p["original_monitor_baseline"]=qual.seal(monitor.BASELINE,original)
    modified=qual.seal(impact.DESIGN,p)
    common[3:]=[modified,modified["sha256"]]
    with pytest.raises(ValueError,match="design does not replay"):
        impact.report(*common,[],NEXT)


def test_resealed_handoff_or_wrong_independent_pin_cannot_be_monitored():
    args,receipt,pin,design,_=setup()
    p=copy.deepcopy(receipt["payload"])
    p["clinical_validation"]=True
    changed=qual.seal(handoff.REPORT,p)
    with pytest.raises(ValueError):
        impact.freeze(args,changed,changed["sha256"],design["payload"]["spec"])
    with pytest.raises(ValueError):
        impact.freeze(args,receipt,d("other handoff"),design["payload"]["spec"])


def test_monitor_receipt_cannot_be_resealed_with_authority():
    common=setup()
    observations=all_observations(common)
    report=impact.report(*common,observations,NEXT)
    p=copy.deepcopy(report["payload"])
    p["qualification_extended"]=True
    forged=qual.seal(impact.REPORT,p)
    with pytest.raises(ValueError,match="does not replay"):
        impact.verify(*common,observations,NEXT,forged,forged["sha256"])


@pytest.mark.parametrize("collision",[False,True])
def test_protected_monitor_is_partition_scoped_and_replays_separation(collision):
    common=setup(scoped=True,collision=collision)
    q=run(common,all_observations(common))
    assert q["scope"]=="protected"
    assert q["partition"]=="qualification"
    assert q["prior_declared_split_metadata_checks_clear"]==(not collision)
    assert q["entry_status_counts"]==dict(zip(impact.STATES,(0,0,4)))
    assert sum(a["prior_planned_response_count"] for a in q["by_target_arm"])==2
    assert sum(a["prior_known_task_roster_response_count"] for a in q["by_target_arm"])==1
    assert not q["qualification_extended"]


def test_empty_protected_partition_not_a_monitorable_research_population():
    with pytest.raises(ValueError,match="empty research partition"):
        setup(scoped=True,partition="external")


def test_partition_specific_scope_commitments_differ_even_when_empty():
    common=setup(scoped=True)
    args=common[0]
    cd,cp,_,_,split,sp,ed,ep,pd,pp,rd,rp,design,dp=args[:14]
    a=impact.protected_roster(cd,cp,split,sp,ed,ep,pd,pp,rd,rp,design,dp,"qualification")
    b=impact.protected_roster(cd,cp,split,sp,ed,ep,pd,pp,rd,rp,design,dp,"external")
    assert {r["entry_id"] for r in a}=={r["entry_id"] for r in b}
    assert a[0]["bound_commitments"]["scope_sha256"]!=b[0]["bound_commitments"]["scope_sha256"]
    with pytest.raises(ValueError):
        impact.protected_roster(cd,cp,split,sp,ed,ep,pd,pp,rd,rp,design,dp,"development")


def test_policy_dependency_impact_matches_independent_set_oracle():
    from itertools import combinations, product
    ids=["one","two","three","four"]
    states=list(product((False,True),repeat=2))
    for assignment in product(states,repeat=4):
        entries=[{"evaluator_id":ident,"declared_change_detected":change,
                  "unresolved_observation_gap":gap} for ident,(change,gap) in zip(ids,assignment)]
        for n in range(5):
            for dependencies in combinations(ids,n):
                actual=impact._policy_view({"p":{"evaluators":list(dependencies)}},entries)[0]
                changed={ident for ident,(change,gap) in zip(ids,assignment)
                         if change and ident in dependencies}
                gaps={ident for ident,(change,gap) in zip(ids,assignment)
                      if gap and ident in dependencies}
                assert set(actual["evaluator_dependencies_with_declared_changes"])==changed
                assert set(actual["evaluator_dependencies_with_observation_gaps"])==gaps
                assert actual["review_required_for_evaluator_dependency"]==bool(changed|gaps)
                assert actual["evaluator_dependency_change_detected"]==bool(changed)
                assert actual["evaluator_dependency_gap_detected"]==bool(gaps)
                assert not actual["policy_qualification_extended"]


def test_monitor_policy_dependency_not_in_original_roster_is_refused():
    with pytest.raises(ValueError,match="dependency roster"):
        impact._policy_view({"p":{"evaluators":["unknown"]}},[
            {"evaluator_id":"one","declared_change_detected":False,"unresolved_observation_gap":False}])


def test_declared_change_and_gap_both_visible_even_when_status_prioritizes_change():
    common=setup()
    obs=[observation(common,"a","one",BASE,unavailable=True),
         observation(common,"a","one",NEXT,field="decoder_sha256")]
    q=run(common,obs)
    row=evaluator(q,"a","one")
    assert row["status"]==impact.STATES[0]
    assert row["declared_change_detected"]
    assert row["unresolved_observation_gap"]
    p=policy(q,"a","single")
    assert p["evaluator_dependencies_with_declared_changes"]==["one"]
    assert p["evaluator_dependencies_with_observation_gaps"]==["one"]
    assert p["review_required_for_evaluator_dependency"]


def test_handoff_with_missing_optional_components_does_not_promote_monitor_evidence():
    args=list(fixture())
    args[-1]={}
    receipt=handoff.report(*args)
    assert not receipt["payload"]["all_required_components_replayed"]
    cd,cp,inv,ip,ed,ep,rd,rp=args[:8]
    roster=impact.roster(cd,cp,ed,ep,rd,rp)
    design=impact.freeze(tuple(args),receipt,receipt["sha256"],spec(roster))
    common=(tuple(args),receipt,receipt["sha256"],design,design["sha256"])
    q=run(common,all_observations(common))
    assert q["no_detected_declared_change_or_gap"]
    assert not q["prior_handoff_required_components_replayed"]
    assert not q["qualification_extended"]


def test_revised_handoff_cannot_rebind_original_monitor_design():
    common=setup()
    args,receipt,pin,design,dp=common
    alternate=list(args)
    alternate[-1]={}
    revised=handoff.report(*alternate)
    assert revised["sha256"]!=pin
    with pytest.raises(ValueError,match="design does not replay"):
        impact.report(tuple(alternate),revised,revised["sha256"],design,dp,[],NEXT)


def test_monitor_baseline_independently_pinned_to_exact_original_handoff():
    common=list(setup())
    common[-1]=d("wrong monitor design")
    with pytest.raises(ValueError):
        impact.report(*common,[],NEXT)


def test_protected_monitor_scope_includes_only_its_declared_partition():
    from tests_unit.test_citation_retained_source_lineage import protected_two_partitions
    from caeval import citation_protected_retained_cohort as protected
    from caeval import citation_retained_group_routing as routing
    from caeval import citation_retained_group_integrity as integrity
    from caeval import citation_retained_source_lineage as lineage
    from tests_unit.test_citation_retained_cohort_handoff import spec as handoff_spec, proof
    locked,evidence,audit=protected_two_partitions()
    cd,cp,inv,ip,split,sp,ed,ep,pd,pp,rd,rp,design,dp=locked[:14]
    base=protected.report(*locked,evidence,*audit)
    refs=(*locked,evidence,*audit,base,base["sha256"])
    hd=handoff.freeze_protected(cd,cp,split,sp,ed,ep,pd,pp,rd,rp,design,dp,handoff_spec())
    supplements={"group_routing":proof(routing.protected_report(*refs)),
                 "group_integrity":proof(integrity.protected_report(*refs)),
                 "source_lineage":proof(lineage.protected_report(*locked))}
    args=(*refs,hd,hd["sha256"],supplements)
    receipt=handoff.protected_report(*args)
    designs={}
    for partition,planned,known in (("qualification",2,1),("external",4,4)):
        rows=impact.protected_roster(cd,cp,split,sp,ed,ep,pd,pp,rd,rp,design,dp,partition)
        frozen=impact.freeze(args,receipt,receipt["sha256"],spec(rows),partition=partition)
        designs[partition]=frozen
        common=(args,receipt,receipt["sha256"],frozen,frozen["sha256"])
        q=run(common,all_observations(common))
        assert q["partition"]==partition
        assert sum(a["prior_planned_response_count"] for a in q["by_target_arm"])==planned
        assert sum(a["prior_known_task_roster_response_count"] for a in q["by_target_arm"])==known
        assert not q["qualification_extended"]
    assert designs["qualification"]["sha256"]!=designs["external"]["sha256"]
    q=designs["qualification"]["payload"]["entry_roster"]
    e=designs["external"]["payload"]["entry_roster"]
    assert q[0]["bound_commitments"]["scope_sha256"]!=e[0]["bound_commitments"]["scope_sha256"]


def test_observation_receipt_from_another_monitor_scope_cannot_be_substituted():
    ordinary=setup()
    scoped=setup(scoped=True)
    obs=observation(ordinary,"a","one")
    with pytest.raises(ValueError):
        impact.report(*scoped,[obs],NEXT)


def test_scope_commitment_is_order_independent_but_bound_to_cutoff_and_group():
    units={"a":{"group_id":"g","scope":{"scope_id":"s","axes":{"population":"one"}}},
           "b":{"group_id":"h","scope":{"scope_id":"t","axes":{"population":"two"}}}}
    original=impact._scope_commitment({"as_of":BASE},units,None)
    assert impact._scope_commitment({"as_of":BASE},dict(reversed(list(units.items()))),None)==original
    assert impact._scope_commitment({"as_of":NEXT},units,None)!=original
    assert impact._scope_commitment({"as_of":BASE},units,"qualification")!=original
    changed=copy.deepcopy(units)
    changed["a"]["group_id"]="h"
    assert impact._scope_commitment({"as_of":BASE},changed,None)!=original
    changed=copy.deepcopy(units)
    changed["a"]["scope"]["axes"]["population"]="different"
    assert impact._scope_commitment({"as_of":BASE},changed,None)!=original
    assert impact._scope_commitment({"as_of":BASE},{"a":units["a"]},None)!=original


@pytest.mark.parametrize("changed,gap",[(False,False),(False,True),(True,False),(True,True)])
def test_state_projection_keeps_change_precedence(changed,gap):
    actual=impact._state({"requalification_required_by_declared_change":changed,
                          "unresolved_observation_gap":gap})
    expected=impact.STATES[0] if changed else impact.STATES[1] if gap else impact.STATES[2]
    assert actual==expected


def test_monitor_entry_identity_is_unambiguous_across_arm_and_evaluator():
    assert impact._entry_id("arm-a","b")!=impact._entry_id("arm","a-b")
    assert impact._entry_id("a","b")!=impact._entry_id("b","a")
    assert len(impact._entry_id("a","b"))==64
    with pytest.raises(ValueError):
        impact._entry_id("","b")
