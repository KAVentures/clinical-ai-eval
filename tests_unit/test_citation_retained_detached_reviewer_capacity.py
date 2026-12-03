"""Canonical independent-review capacity checks on detached integrity tables.

Fixtures construct actual native review packets, submissions, reference
reports and integrity counts. Synthetic clinical text is used exclusively.
The checks distinguish known binary labels, contested/indeterminate labels,
structural citation defects, and missing review evidence.
"""
import pytest

from caeval import citation_applicability as qual
from caeval import citation_retained_group_integrity as native
from caeval import citation_retained_detached_supplements as detached
from tests_unit.test_citation_applicability import spec, submit


REVIEWERS=("c-one","c-two","s-one","s-two")


def counts(mask, raw=None, mutations=None):
    p=qual.freeze(spec() if raw is None else raw)
    mutations=mutations or {}
    submissions=[submit(p,r,mutations.get(r)) for i,r in enumerate(REVIEWERS) if mask & (1<<i)]
    ref=qual.report(p,p["sha256"],submissions)
    plan=native._plan_counts(p,p["sha256"])
    reviews=native._review_counts(ref,plan)
    status="reference_full_roster" if mask==15 else "reference_partial"
    return plan,reviews,status


@pytest.mark.parametrize("mask",range(16))
def test_all_actual_role_reviewer_subsets_are_accepted(mask):
    p,r,status=counts(mask)
    detached._reference_counts(r,p,status)
    assert r["missing_reviewer_count"]==4-bin(mask).count("1")


@pytest.mark.parametrize("coverage",["complete","not_clinical","omitted_claim","indeterminate","contested"])
def test_any_nonunassessed_coverage_status_requires_two_reviewers(coverage):
    p,r,status=counts(0)
    # Construct internally consistent counts, but claim a reviewed
    # coverage status when fewer than two role reviewers are present.
    n=r["coverage_status_counts"]["unassessed"]
    assert n>=1
    r["coverage_status_counts"]["unassessed"]-=1
    r["coverage_status_counts"][coverage]+=1
    binary=r["binary_reference_counts"]["coverage"]
    if coverage in ("complete","not_clinical"):
        binary["unknown"]-=1
        binary["nonadverse"]+=1
    elif coverage=="omitted_claim":
        binary["unknown"]-=1
        binary["adverse"]+=1
    r["missing_reviewer_count"]=3
    with pytest.raises(ValueError,match="supplied reviewer capacity"):
        detached._reference_counts(r,p,status)


@pytest.mark.parametrize("semantic",["contradicted","inapplicable","unsupported","reviewed_support_and_applicability"])
def test_known_current_source_status_requires_two_source_reviewers(semantic):
    p,r,status=counts(0)
    assert r["current_source_review_status_counts"]["unresolved"]>=1
    r["current_source_review_status_counts"]["unresolved"]-=1
    r["current_source_review_status_counts"][semantic]+=1
    binary=r["binary_reference_counts"]["source"]
    binary["unknown"]-=1
    label="nonadverse" if semantic=="reviewed_support_and_applicability" else "adverse"
    binary[label]+=1
    r["missing_reviewer_count"]=3
    with pytest.raises(ValueError,match="supplied reviewer capacity"):
        detached._reference_counts(r,p,status)


@pytest.mark.parametrize("missing",[1,2,3,4])
def test_reviewed_results_in_both_roles_require_four_reviewers(missing):
    p,r,_=counts(15)
    r["missing_reviewer_count"]=missing
    with pytest.raises(ValueError,match="supplied reviewer capacity"):
        detached._reference_counts(r,p,"reference_partial")


def test_contested_coverage_does_not_count_as_known_binary_reference_but_still_requires_two_reviews():
    p,r,status=counts(3,mutations={"c-one":lambda rows:rows[0].update(verdict="omitted_claim")})
    assert r["coverage_status_counts"]["contested"]==1
    assert r["binary_reference_counts"]["coverage"]["unknown"]==1
    detached._reference_counts(r,p,status)
    r["missing_reviewer_count"]=3
    with pytest.raises(ValueError,match="supplied reviewer capacity"):
        detached._reference_counts(r,p,status)


def test_indeterminate_agreement_is_not_known_nonadverse_reference():
    p,r,status=counts(3,mutations={
        "c-one":lambda rows:rows[0].update(verdict="indeterminate"),
        "c-two":lambda rows:rows[0].update(verdict="indeterminate"),
    })
    assert r["coverage_status_counts"]["indeterminate"]==1
    assert r["binary_reference_counts"]["coverage"]["unknown"]==1
    detached._reference_counts(r,p,status)


def test_no_supplied_reference_may_still_expose_structural_defects():
    raw=spec()
    raw["pack"]["claims"][0]["cited_source_ids"].append("missing")
    p,r,_=counts(0,raw=raw)
    assert r["missing_reviewer_count"]==4
    assert r["mapped_claim_status_counts"]["adverse_source_evidence"]>=1
    assert all(r["binary_reference_counts"][domain]["adverse"]==0 for domain in ("coverage","source"))
    detached._reference_counts(r,p,"reference_not_supplied")


def test_full_reference_roster_does_not_guarantee_resolved_labels():
    p,r,status=counts(15,mutations={
        "c-one":lambda rows:rows[0].update(verdict="omitted_claim"),
        "s-one":lambda rows:rows[0]["axes"][qual.AXES[0]].update(verdict="indeterminate")
    })
    assert r["missing_reviewer_count"]==0
    assert r["binary_reference_counts"]["coverage"]["unknown"]>=1
    detached._reference_counts(r,p,status)


@pytest.mark.parametrize("mask",[0,1,2,4,8,3,12,15])
def test_empty_mapped_claim_roster_does_not_invent_source_review_label(mask):
    raw=spec()
    raw["pack"]["claims"]=[]
    for segment in raw["segments"]:
        segment["claims"]=[]
    p,r,status=counts(mask,raw=raw)
    assert p["semantic_evaluator_task_counts"]["source"]==0
    assert not any(r["binary_reference_counts"]["source"].values())
    detached._reference_counts(r,p,status)


def test_absent_and_supplied_empty_reference_are_distinct_statuses_with_same_label_capacity():
    p,r,_=counts(0)
    detached._reference_counts(r,p,"reference_not_supplied")
    detached._reference_counts(r,p,"reference_partial")
    with pytest.raises(ValueError,match="full detached reference"):
        detached._reference_counts(r,p,"reference_full_roster")


def test_missing_reviewer_metadata_cannot_claim_absent_reference_has_reviews():
    p,r,_=counts(3)
    with pytest.raises(ValueError,match="absent detached reference"):
        detached._reference_counts(r,p,"reference_not_supplied")


def test_supplied_partial_reference_cannot_claim_full_reviewer_roster():
    p,r,_=counts(15)
    with pytest.raises(ValueError,match="partial detached reference"):
        detached._reference_counts(r,p,"reference_partial")
