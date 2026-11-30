"""Native lineage diagnostics round-trip and adversarial metadata checks.

The synthetic occurrence roster is used only to build authentic native
projections. Detached checks never receive that roster. The fixture
intentionally contains shared identities without shared versions, reused
text across identities, multiple versions, divergent variants, missing
catalog references, empty arms, and both protected partitions.
"""
from collections import Counter
import copy
from itertools import product

import pytest

from caeval import citation_retained_detached_lineage_diagnostics as check
from caeval import citation_retained_source_lineage as native
from caeval import citation_retained_detached_supplements as supplement
from caeval import citation_retained_study_export as export
from tests_unit.test_citation_applicability import d
from tests_unit.test_citation_retained_study_export import fixture


def occurrence(unit, arm, ident, version, text, provenance="p", validity="v",
               currency="current_declared", citations=1, partition=None):
    return {
        "unit_id": unit, "arm_id": arm, "group_id": unit,
        "source_identity_sha256": d("identity:"+ident),
        "source_version_sha256": d("version:"+ident+":"+version),
        "text_sha256": d("text:"+text), "provenance_sha256": d("provenance:"+provenance),
        "validity_sha256": d("validity:"+validity), "retrieved_on": "2025-01-01",
        "currency_state": currency, "citation_pair_count": citations, "partition": partition,
    }


def cells(rows):
    by_cell = {}
    for row in rows:
        key = row["unit_id"], row["arm_id"]
        cell = by_cell.setdefault(key, {
            "unit_id":key[0],"arm_id":key[1],"group_id":row["group_id"],
            "partition":row["partition"],"response_plan_status":"response_plan_replayed",
            "catalog_occurrence_count":0,"citation_pair_count":0,
            "missing_catalog_citation_pair_count":0,
        })
        cell["catalog_occurrence_count"]+=1
        cell["citation_pair_count"]+=row["citation_pair_count"]
    return list(by_cell.values())


def view(rows,arms):
    return native._summary(rows,cells(rows),Counter(),arms)


def example():
    return [
        occurrence("u1","a","A","v1","x",citations=2),
        occurrence("u2","a","A","v1","y","q","w","expired",0),
        occurrence("u3","b","A","v1","z",citations=3),
        occurrence("u4","b","A","v2","x"),
        occurrence("u5","a","B","v1","x"),
        occurrence("u6","b","C","v1","x",citations=0),
        occurrence("u7","a","D","v1","s"),
        occurrence("u8","b","D","v2","t"),
        occurrence("u9","c","E","v1","z"),
    ]


def protected_example():
    q=[
        occurrence("q1","a","A","v1","x","p","v","current_declared",2,"qualification"),
        occurrence("q2","b","A","v1","y","q","w","expired",1,"qualification"),
        occurrence("q3","a","B","v1","x",partition="qualification"),
        occurrence("q4","b","D","v1","d",citations=0,partition="qualification"),
    ]
    e=[
        occurrence("e1","a","A","v1","y","q","w","expired",1,"external"),
        occurrence("e2","b","A","v1","z","r","w","expired",2,"external"),
        occurrence("e3","a","C","v1","x",partition="external"),
        occurrence("e4","b","D","v2","d",citations=0,partition="external"),
    ]
    return q,e


@pytest.fixture
def matched():
    return view(example(),["a","b","c","empty"])


@pytest.fixture
def protected():
    q,e=protected_example()
    arms=["a","b","empty"]
    labels=["external","qualification"]
    views={"qualification":view(q,arms),"external":view(e,arms)}
    payload={
        "cross_protected_partition_overlap":native._cross_views(q+e,labels,"partition"),
        "cross_protected_partition_shared_version_differences":native._cross_version_conflicts(q+e,labels,"partition"),
    }
    return payload,views


def issue(v,i):
    return v["lineage_issues"][i]


def detail(v,i):
    return issue(v,i)["details"][0]


def overlap(v,i=0):
    return v["target_arm_overlap"][i]


def diff(v,i=0):
    return v["target_arm_shared_version_differences"][i]


def field(v,i=0):
    return diff(v)["by_version_field"][i]


def test_actual_native_diagnostics_with_all_seven_issue_classes(matched):
    versions,details=check.check_view(matched,["a","b","c","empty"])
    assert len(versions)==matched["distinct_declared_source_version_count"]
    assert all(details[i] for i in range(len(native.ISSUES)))
    assert check._universe(matched)==(
        matched["distinct_declared_source_identity_count"],
        matched["distinct_declared_source_version_count"],
        matched["distinct_exact_source_text_digest_count"],
    )


@pytest.mark.parametrize("arms",[[],["empty"],["a","b"],["a","b","c","d","e"]])
def test_empty_roster_keeps_exact_zero_pair_denominators(arms):
    v=view([],arms)
    assert check.check_view(v,arms)[0]=={}


def test_shared_identity_without_shared_version_is_not_a_defect():
    rows=[occurrence("u1","a","A","v1","x"),occurrence("u2","b","A","v2","y")]
    v=view(rows,["a","b"])
    check.check_view(v,["a","b"])
    r=overlap(v)
    assert r["source_identity_overlap"]["catalog"]["shared_distinct_key_count"]==1
    assert r["source_version_overlap"]["catalog"]["shared_distinct_key_count"]==0


def test_exact_protected_version_and_identity_overlaps(protected):
    payload,views=protected
    check.check_protected(payload,views)
    v=payload["cross_protected_partition_overlap"][0]
    assert v["source_version_overlap"]["catalog"]["shared_distinct_key_count"]==1
    assert v["source_identity_overlap"]["catalog"]["shared_distinct_key_count"]==2
    assert v["source_version_overlap"]["cited_catalog"]["shared_distinct_key_count"]==1
    assert v["overlap_establishes_contamination"] is False


@pytest.mark.parametrize("i",range(7))
def test_exact_issue_classes_cannot_be_removed(matched,i):
    del matched["lineage_issues"][i]
    with pytest.raises(ValueError):
        check.check_view(matched,["a","b","c","empty"])


@pytest.mark.parametrize("mutate",[
    lambda v:v["lineage_issues"].reverse(),
    lambda v:issue(v,0).update(affected_key_count=True),
    lambda v:issue(v,0).update(affected_key_count=0),
    lambda v:issue(v,0)["details"].append(copy.deepcopy(detail(v,0))),
    lambda v:detail(v,0).update(issue=native.ISSUES[1]),
    lambda v:detail(v,0).update(key_sha256="bad"),
    lambda v:detail(v,0).update(distinct_value_count=1),
    lambda v:detail(v,0)["distinct_values"].append(detail(v,0)["distinct_values"][0]),
    lambda v:detail(v,0)["distinct_values"].reverse(),
    lambda v:detail(v,0)["distinct_values"].__setitem__(0,"invalid"),
    lambda v:detail(v,0).update(catalog_occurrence_count=999),
    lambda v:detail(v,0).update(cited_catalog_occurrence_count=True),
    lambda v:detail(v,0).update(distinct_response_cell_count=999),
    lambda v:detail(v,0)["catalog_currency_state_counts"].update(expired=999),
    lambda v:detail(v,0)["citation_currency_state_counts"].update(expired=999),
    lambda v:detail(v,3)["distinct_values"].__setitem__(0,"undocumented"),
    lambda v:detail(v,4)["distinct_values"].__setitem__(0,d("unrelated-version")),
    lambda v:detail(v,5)["distinct_values"].__setitem__(0,d("unrelated-identity")),
    lambda v:detail(v,6)["distinct_values"].__setitem__(0,d("unrelated-version")),
])
def test_disclosed_issue_integrity_refuses_mutation(matched,mutate):
    mutate(matched)
    with pytest.raises(ValueError):
        check.check_view(matched,["a","b","c","empty"])


@pytest.mark.parametrize("i",range(5))
def test_internally_consistent_empty_issue_roster_cannot_hide_version_conflict(matched,i):
    issue(matched,i).update(affected_key_count=0,details=[])
    with pytest.raises(ValueError,match="issue roster"):
        check.check_view(matched,["a","b","c","empty"])


def test_same_text_identity_conflict_requires_matching_version_conflict(matched):
    issue(matched,6).update(affected_key_count=0,details=[])
    with pytest.raises(ValueError,match="lacks version conflict"):
        check.check_view(matched,["a","b","c","empty"])


def test_shared_text_identity_conflict_cannot_be_silently_removed(matched):
    issue(matched,5).update(affected_key_count=0,details=[])
    with pytest.raises(ValueError,match="identity roster differs"):
        check.check_view(matched,["a","b","c","empty"])


def test_cross_variant_text_key_must_belong_to_disclosed_version(matched):
    # The digest remains a valid digest and both conflict classes still
    # refer to the same version/identity sets, but a known version has
    # explicitly disclosed a different text-variant roster.
    key=detail(matched,5)["key_sha256"]
    row=next(row for row in issue(matched,6)["details"] if row["key_sha256"]==key)
    detail(matched,5)["key_sha256"]=row["key_sha256"]=d("unrelated-text")
    with pytest.raises(ValueError,match="not in disclosed version variants"):
        check.check_view(matched,["a","b","c","empty"])


@pytest.mark.parametrize("mutate",[
    lambda v:v["target_arm_overlap"].pop(),
    lambda v:v["target_arm_overlap"].reverse(),
    lambda v:overlap(v).update(first="unrelated"),
    lambda v:overlap(v).update(overlap_establishes_contamination=True),
    lambda v:overlap(v)["source_identity_overlap"]["catalog"].update(first_distinct_key_count=True),
    lambda v:overlap(v)["source_identity_overlap"]["catalog"].update(shared_distinct_key_count=999),
    lambda v:overlap(v)["source_identity_overlap"]["catalog"].update(first_only_key_count=999),
    lambda v:overlap(v)["source_identity_overlap"]["catalog"].update(second_only_key_count=999),
    lambda v:overlap(v)["source_identity_overlap"]["cited_catalog"].update(first_distinct_key_count=999),
    lambda v:overlap(v)["source_identity_overlap"].update(unexpected=True),
    lambda v:v["target_arm_shared_version_differences"].pop(),
    lambda v:diff(v).update(source_identity_authenticated=True),
    lambda v:diff(v).update(causal_attribution_established=True),
    lambda v:diff(v)["by_version_field"].pop(),
    lambda v:diff(v)["by_version_field"].reverse(),
    lambda v:field(v).update(shared_declared_version_count=999),
    lambda v:field(v)["relation_counts"].update(disjoint_value_sets=999),
    lambda v:field(v)["differing_versions"].pop(),
    lambda v:field(v)["differing_versions"][0].update(first_catalog_occurrence_count=0),
    lambda v:field(v)["differing_versions"][0].update(second_catalog_occurrence_count=999),
    lambda v:field(v)["differing_versions"][0].update(first_citation_pair_count=999),
    lambda v:field(v)["differing_versions"][0].update(relation="invented"),
    lambda v:field(v)["differing_versions"][0]["first_distinct_values"].clear(),
    lambda v:field(v)["differing_versions"][0]["second_distinct_values"].append("invalid"),
])
def test_overlap_and_shared_version_metadata_refuses_mutation(matched,mutate):
    mutate(matched)
    with pytest.raises(ValueError):
        check.check_view(matched,["a","b","c","empty"])


def test_overlap_scope_counts_must_be_consistent_across_partners(matched):
    # Alter one internally consistent margin of the a/empty pair.
    row=next(r for r in matched["target_arm_overlap"] if r["first"]=="a" and r["second"]=="empty")
    r=row["source_identity_overlap"]["catalog"]
    r["first_distinct_key_count"]-=1
    r["first_only_key_count"]-=1
    # Keep cited counts bounded by the altered catalog count.
    c=row["source_identity_overlap"]["cited_catalog"]
    if c["first_distinct_key_count"]>r["first_distinct_key_count"]:
        c["first_distinct_key_count"]-=1
        c["first_only_key_count"]-=1
    with pytest.raises(ValueError,match="scope overlap margins"):
        check.check_view(matched,["a","b","c","empty"])


@pytest.mark.parametrize("which",["source_identity_overlap","source_version_overlap"])
def test_protected_overlap_must_match_exact_disclosed_version_membership(protected,which):
    payload,views=protected
    r=payload["cross_protected_partition_overlap"][0][which]["catalog"]
    r["shared_distinct_key_count"]-=1
    r["first_only_key_count"]+=1
    r["second_only_key_count"]+=1
    c=payload["cross_protected_partition_overlap"][0][which]["cited_catalog"]
    if c["shared_distinct_key_count"]>r["shared_distinct_key_count"]:
        c["shared_distinct_key_count"]-=1
        c["first_only_key_count"]+=1
        c["second_only_key_count"]+=1
    with pytest.raises(ValueError,match="protected catalog overlap"):
        check.check_protected(payload,views)


def test_protected_variant_difference_cannot_bind_unknown_version(protected):
    payload,views=protected
    row=payload["cross_protected_partition_shared_version_differences"][0]["by_version_field"][0]["differing_versions"][0]
    row["source_version_sha256"]=d("unrelated-version")
    with pytest.raises(ValueError,match="not shared"):
        check.check_protected(payload,views)


def test_protected_variant_set_must_match_disclosed_multivariant_version(protected):
    payload,views=protected
    row=payload["cross_protected_partition_shared_version_differences"][0]["by_version_field"][0]["differing_versions"][0]
    row["first_distinct_values"]=sorted([d("new-text"),row["first_distinct_values"][0]])
    row["relation"]="overlapping_unequal_value_sets" if set(row["first_distinct_values"]) & set(row["second_distinct_values"]) else "disjoint_value_sets"
    with pytest.raises(ValueError):
        check.check_protected(payload,views)


def test_protected_known_currency_difference_cannot_be_omitted(protected):
    payload,views=protected
    f=payload["cross_protected_partition_shared_version_differences"][0]["by_version_field"][3]
    assert f["differing_versions"]
    f["differing_versions"]=[]
    f["relation_counts"]={"identical_value_sets":f["shared_declared_version_count"],
                          "overlapping_unequal_value_sets":0,"disjoint_value_sets":0}
    with pytest.raises(ValueError,match="variant difference roster"):
        check.check_protected(payload,views)


@pytest.mark.parametrize("a_states,b_states",list(product(
    [("current_declared",),("expired",),("current_declared","expired")],repeat=2)))
def test_native_currency_variant_comparison_accepts_all_relation_shapes(a_states,b_states):
    q=[occurrence("q"+str(i),"a","A","v1","x",currency=s,partition="qualification") for i,s in enumerate(a_states)]
    e=[occurrence("e"+str(i),"a","A","v1","x",currency=s,partition="external") for i,s in enumerate(b_states)]
    labels=["external","qualification"]
    payload={"cross_protected_partition_overlap":native._cross_views(q+e,labels,"partition"),
             "cross_protected_partition_shared_version_differences":native._cross_version_conflicts(q+e,labels,"partition")}
    check.check_protected(payload,{"qualification":view(q,["a"]),"external":view(e,["a"])})


@pytest.fixture(scope="module",params=["matched","protected"])
def actual(request):
    _,package=fixture(request.param,selected=["source_lineage","group_routing","group_integrity"])
    return request.param,package


def test_real_transport_dispatches_all_selected_supplements(actual,monkeypatch):
    scope,package=actual
    files=package["files"]
    routing_calls=[]
    lineage_calls=[]
    actual_routing=supplement.routing.check
    actual_lineage=check.check_view
    def track_routing(*a,**kw):
        routing_calls.append(1)
        return actual_routing(*a,**kw)
    def track_lineage(*a,**kw):
        lineage_calls.append(1)
        return actual_lineage(*a,**kw)
    monkeypatch.setattr(supplement.routing,"check",track_routing)
    monkeypatch.setattr(check,"check_view",track_lineage)
    value=export.inspect(package["index"],package["index"]["sha256"],files)
    assert value["detached_integrity_verified"]
    assert not value["original_bundle_independently_replayed"]
    expected=1 if scope=="matched" else 2
    assert len(routing_calls)==len(lineage_calls)==expected


def test_real_transport_missing_supplement_never_dispatches_it(actual,monkeypatch):
    scope,package=actual
    files=package["files"]
    monkeypatch.setattr(supplement.routing,"check",lambda *a,**kw:pytest.fail("unselected routing dispatched"))
    supplement.check(scope,files["pre_reference_lock"]["payload"],
                     files["original_report"]["payload"],{"source_lineage":files["source_lineage"]})


@pytest.mark.parametrize("selected",[
    (),("source_lineage",),("group_integrity",),("group_routing",),
    ("source_lineage","group_integrity"),("source_lineage","group_routing"),
    ("group_integrity","group_routing"),("source_lineage","group_integrity","group_routing"),
])
def test_exact_selected_supplement_dispatch_matrix(actual,monkeypatch,selected):
    scope,package=actual
    files=package["files"]
    calls=Counter()
    def record(name):
        def track(*args,**kwargs):
            calls[name]+=1
        return track
    # Isolate dispatch from native arithmetic. The independent native
    # round-trip tests above still call the real validators.
    monkeypatch.setattr(supplement,"check_integrity",record("integrity"))
    monkeypatch.setattr(supplement,"check_lineage",record("lineage"))
    monkeypatch.setattr(check,"check_view",record("lineage-diagnostics"))
    monkeypatch.setattr(check,"check_protected",record("protected-lineage"))
    monkeypatch.setattr(supplement.routing,"check",record("routing"))
    monkeypatch.setattr(supplement,"_cross_check",record("cross"))
    supplement.check(scope,files["pre_reference_lock"]["payload"],
                     files["original_report"]["payload"],{role:files[role] for role in selected})
    n=1 if scope=="matched" else 2
    expected=Counter()
    if "group_integrity" in selected:
        expected["integrity"]=n
    if "source_lineage" in selected:
        expected["lineage"]=n
        expected["lineage-diagnostics"]=n
        if scope=="protected":
            expected["protected-lineage"]=1
    if "group_routing" in selected:
        expected["routing"]=n
    if {"group_integrity","source_lineage"} <= set(selected):
        expected["cross"]=n
    assert calls==expected


@pytest.mark.parametrize("role",["source_lineage","group_integrity","group_routing"])
def test_protected_supplement_partition_roster_checked_before_any_projection(actual,monkeypatch,role):
    scope,package=actual
    if scope!="protected":
        pytest.skip("protected partition roster only")
    files=package["files"]
    value=copy.deepcopy(files[role])
    value["payload"]["by_partition"].pop()
    for module,name in ((supplement,"check_integrity"),(supplement,"check_lineage"),
                        (supplement.routing,"check"),(check,"check_view")):
        monkeypatch.setattr(module,name,lambda *a,**kw:pytest.fail("unexpected projection"))
    with pytest.raises(ValueError):
        supplement.check(scope,files["pre_reference_lock"]["payload"],
                         files["original_report"]["payload"],{role:value})
