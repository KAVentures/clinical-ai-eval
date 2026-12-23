"""Third-reader replication never overwrites the original reference."""
import copy
from itertools import product

import pytest

from caeval import citation_applicability as qual
from caeval import citation_third_reader as third
from tests_unit.test_citation_applicability import plan, spec, submit, all_submissions, rows_for, d


def design(p):
    return third.freeze(p,p["sha256"],{
        "protocol_sha256":d("third reader protocol"),
        "reference_basis_sha256":d("reference replication basis"),
        "coverage_reviewer":"c-three","source_reviewer":"s-three","research_only":True,
    })


def third_review(p,z,role,mutate=None):
    packet=third.packet(p,p["sha256"],z,z["sha256"],role)
    _,rows=rows_for(p,"c-one" if role=="coverage" else "s-one")
    if mutate:
        mutate(rows)
    receipt=third.submit(p,p["sha256"],z,z["sha256"],role,packet["payload"]["reviewer"],
                         packet["sha256"],rows)
    return {"submission":receipt,"submission_sha256":receipt["sha256"]}


def result(p,z,primary,extra):
    r=qual.report(p,p["sha256"],primary)
    receipt=third.report(p,p["sha256"],z,z["sha256"],primary,r,r["sha256"],extra)
    assert third.verify(p,p["sha256"],z,z["sha256"],primary,r,r["sha256"],extra,
                        receipt,receipt["sha256"])==receipt
    assert receipt["payload"]["unchanged_primary_report_sha256"]==r["sha256"]
    return receipt["payload"]


def test_full_roster_no_reference_leakage():
    p=plan()
    z=design(p)
    for role,original in (("coverage","c-one"),("source","s-one")):
        packet=third.packet(p,p["sha256"],z,z["sha256"],role)["payload"]
        old=qual.packet(p,p["sha256"],original)["payload"]
        assert packet["tasks"]==old["tasks"]
        assert packet["response_context"]==old["response_context"]
        assert "primary_submissions" not in packet
        assert "primary_report" not in packet
        assert packet["reviewer"]!=original
    q=result(p,z,all_submissions(p),[third_review(p,z,r) for r in ("coverage","source")])
    assert q["coverage_summary"]["pattern_counts"]["unanimous"]==3
    assert q["source_pairs_unanimous_on_all_dimensions"]==2
    for axis in ("semantic",*qual.AXES):
        assert q["source_dimension_summaries"][axis]["pattern_counts"]["unanimous"]==2
    for k in ("original_reference_changed","majority_vote_promotes_reference",
              "reader_independence_verified","reader_identity_authenticated",
              "clinical_reference_qualified","clinical_validation","decision_grade",
              "deployment_authorized"):
        assert not q[k]


@pytest.mark.parametrize("mask",range(64))
def test_all_missing_reader_patterns(mask):
    p=plan()
    z=design(p)
    primary=[submit(p,r) for i,r in enumerate(("c-one","c-two","s-one","s-two")) if mask&(1<<i)]
    extra=[third_review(p,z,r) for i,r in enumerate(("coverage","source"),4) if mask&(1<<i)]
    q=result(p,z,primary,extra)
    for summary,pair,extra_mask,n in (
        (q["coverage_summary"],3,16,3),
        (q["source_dimension_summaries"]["semantic"],12,32,2),
    ):
        status=("missing_primary" if mask&pair!=pair else
                "missing_third" if not mask&extra_mask else "unanimous")
        assert summary["pattern_counts"][status]==n
        assert sum(summary["pattern_counts"].values())==n
        assert summary["third_reader_review_count"]==(n if mask&extra_mask else 0)
    assert q["source_pairs_with_missing_reader"]==(0 if mask&44==44 else 2)


@pytest.mark.parametrize("axis",qual.AXES)
def test_third_reader_challenges_primary_consensus(axis):
    p=plan()
    z=design(p)
    extra=[third_review(p,z,"source",lambda rows:rows[0]["axes"][axis].update(verdict="inapplicable"))]
    q=result(p,z,all_submissions(p),extra)
    row=q["source"][0]["dimensions"][axis]
    assert row["first_primary"]==row["second_primary"]=="applicable"
    assert row["third_reader"]=="inapplicable"
    assert row["pattern"]=="primary_agreement_challenged"
    assert row["three_reader_agreement"] is None
    assert q["source_pairs_with_challenged_primary_agreement"]==1
    assert not q["original_reference_changed"]


@pytest.mark.parametrize("label,expected",[
    ("applicable","primary_disagreement_third_matches_one"),
    ("inapplicable","primary_disagreement_third_matches_one"),
    ("indeterminate","three_distinct_labels"),
])
def test_two_of_three_not_an_adjudicated_reference(label,expected):
    p=plan()
    z=design(p)
    primary=all_submissions(p)
    primary[2]=submit(p,"s-one",lambda rows:rows[0]["axes"]["timing"].update(verdict="inapplicable"))
    extra=[third_review(p,z,"source",lambda rows:rows[0]["axes"]["timing"].update(verdict=label))]
    q=result(p,z,primary,extra)
    row=q["source"][0]["dimensions"]["timing"]
    assert row["pattern"]==expected
    assert row["three_reader_agreement"] is None
    assert not q["majority_vote_promotes_reference"]


def test_source_defects_not_hidden_in_third_reader_roster():
    s=spec()
    s["pack"]["sources"][0]["status"]="superseded"
    p=qual.freeze(s)
    z=design(p)
    q=result(p,z,all_submissions(p),[third_review(p,z,"source")])
    assert q["source_pair_count"]==1
    assert q["deterministically_noncurrent_or_missing_pair_count"]==1


@pytest.mark.parametrize("role,value",[
    ("coverage_reviewer","owner"),("source_reviewer","s-one"),
    ("source_reviewer","c-three"),("coverage_reviewer","c-two"),
])
def test_third_reader_must_be_separate(role,value):
    p=plan()
    z=design(p)
    s=copy.deepcopy(z["payload"]["spec"])
    s[role]=value
    with pytest.raises(ValueError):
        third.freeze(p,p["sha256"],s)


@pytest.mark.parametrize("mutate",[
    lambda rows:rows.pop(),
    lambda rows:rows.append(copy.deepcopy(rows[0])),
    lambda rows:rows[0].update(claim_id="missing"),
    lambda rows:rows[0].update(semantic="safe"),
    lambda rows:rows[0].update(quote_end=100000),
    lambda rows:rows[0]["axes"].pop("timing"),
])
def test_invalid_third_source_rows_rejected(mutate):
    p=plan()
    z=design(p)
    with pytest.raises(ValueError):
        third_review(p,z,"source",mutate)


def test_wrong_role_reviewer_or_packet_pin():
    p=plan()
    z=design(p)
    packet=third.packet(p,p["sha256"],z,z["sha256"],"source")
    _,rows=rows_for(p,"s-one")
    for role,reviewer,pin in (
        ("source","s-one",packet["sha256"]),
        ("source","s-three",d("wrong packet")),
        ("coverage","s-three",packet["sha256"]),
    ):
        with pytest.raises(ValueError):
            third.submit(p,p["sha256"],z,z["sha256"],role,reviewer,pin,rows)


def test_resealed_third_submission_cannot_change_identity():
    p=plan()
    z=design(p)
    extra=third_review(p,z,"source")
    payload=copy.deepcopy(extra["submission"]["payload"])
    payload["plan_sha256"]=d("different plan")
    changed=qual.seal(third.SUBMISSION,payload)
    with pytest.raises(ValueError):
        result(p,z,all_submissions(p),[{"submission":changed,"submission_sha256":changed["sha256"]}])


def test_duplicate_third_role_rejected():
    p=plan()
    z=design(p)
    extra=third_review(p,z,"source")
    with pytest.raises(ValueError):
        result(p,z,all_submissions(p),[extra,extra])


def test_exhaustive_pattern_partition():
    labels=(None,"a","b","c")
    for a,b,c in product(labels,repeat=3):
        q=third._dimension(a,b,c)
        assert q["pattern"] in third.PATTERNS
        assert q["three_reader_agreement"]==(a if a is not None and a==b==c else None)
        assert q["first_primary"]==a and q["second_primary"]==b and q["third_reader"]==c
