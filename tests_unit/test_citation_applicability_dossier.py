"""Restricted evidence replay and aggregate metadata privacy checks."""
import copy
import itertools

import pytest

from caeval import citation_applicability as qual
from caeval import citation_applicability_custody as custody
from caeval import citation_applicability_dossier as dossier
from tests_unit.test_citation_applicability import plan, submit, d
from tests_unit.test_citation_applicability_custody import AT, head


def package(tmp_path, reviewers=("c-one","c-two","s-one","s-two"), invalidated=False):
    tmp_path.chmod(0o700)
    path=tmp_path/"dossier.sqlite3"
    p=plan()
    pin=p["sha256"]
    custody.create(path,p,pin)
    current=custody.ZERO
    submissions=[]
    for reviewer in reviewers:
        current=head(custody.issue(path,p,pin,current,"owner",reviewer,AT))
        review=submit(p,reviewer)
        current=head(custody.register(path,p,pin,current,reviewer,AT,review))
        submissions.append(review)
    final=custody.finalize(path,p,pin,current,"owner",AT,submissions)
    report=final["report"]
    current=head(final)
    if invalidated:
        current=head(custody.invalidate(path,p,pin,current,"owner",AT,"scope_changed",d("basis")))
    events=custody.export(path,p,pin,current)["events"]
    pack=dossier.build(p,pin,submissions,report,report["sha256"],events,current)
    return pack,{"plan_pin":pin,"report_pin":report["sha256"],"head":current}


def project(pack,pins):
    return dossier.project(pack,pack["sha256"],**pins)


def test_full_replay_and_strict_aggregate(tmp_path):
    pack,pins=package(tmp_path)
    assert dossier.verify(pack,pack["sha256"],**pins)==pack
    agg=project(pack,pins)
    p=agg["payload"]
    assert p["claim_count"]==2
    assert p["segment_count"]==3
    assert p["citation_pair_count"]==2
    assert p["active_review_count"]==4
    assert p["missing_reviewer_count"]==0
    assert p["current_complete_coverage_and_reviewed_support"]
    assert p["historical_complete_coverage_and_reviewed_support"]
    assert p["current_report_sha256"]==pins["report_pin"]
    assert not p["clinical_validation"]
    assert not p["decision_grade"]
    assert not p["deployment_authorized"]
    raw=qual.canonical(agg)
    for forbidden in (b"Synthetic action",b"Synthetic evidence",b"s-one",b"ref-a",
                      b"fixture",b"semantic_basis_sha256",b"scope_basis_sha256"):
        assert forbidden not in raw
    assert not dossier.inspect_projection(agg,agg["sha256"])["original_evidence_replayed"]
    assert dossier.verify_projection(agg,agg["sha256"],pack,pack["sha256"],**pins)[
        "original_evidence_replayed"]


@pytest.mark.parametrize("reviewers",[
    (),("c-one",),("s-one","s-two"),("c-one","c-two","s-one"),
    ("c-one","c-two","s-one","s-two"),
])
@pytest.mark.parametrize("invalidated",[False,True])
def test_incomplete_or_invalidated_dossier_never_appears_current(tmp_path,reviewers,invalidated):
    pack,pins=package(tmp_path,reviewers,invalidated)
    agg=project(pack,pins)
    p=agg["payload"]
    complete=len(reviewers)==4
    assert p["missing_reviewer_count"]==4-len(reviewers)
    assert p["invalidated"]==invalidated
    assert p["historical_complete_coverage_and_reviewed_support"]==complete
    assert p["current_complete_coverage_and_reviewed_support"]==(complete and not invalidated)
    assert p["current_report_sha256"]==(None if invalidated else pins["report_pin"])
    assert dossier.inspect_projection(agg,agg["sha256"])["structure_valid"]


@pytest.mark.parametrize("field",["plan_pin","report_pin","head"])
def test_independent_pins_required(tmp_path,field):
    pack,pins=package(tmp_path)
    pins[field]=d("wrong "+field)
    with pytest.raises(ValueError):
        dossier.verify(pack,pack["sha256"],**pins)


@pytest.mark.parametrize("mutate",[
    lambda p:p.update(deployment_authorized=True),
    lambda p:p.update(classification="public"),
    lambda p:p["pins"].update(report_sha256=d("fake")),
    lambda p:p["submissions"].pop(),
    lambda p:p["events"].pop(),
    lambda p:p["report"]["payload"].update(clinical_validation=True),
    lambda p:p["custody_checkpoint"]["payload"].update(invalidated=True),
])
def test_resealed_restricted_artifacts_rejected(tmp_path,mutate):
    pack,pins=package(tmp_path)
    p=copy.deepcopy(pack["payload"])
    mutate(p)
    forged=qual.seal(dossier.DOSSIER,p)
    with pytest.raises(ValueError):
        dossier.verify(forged,forged["sha256"],**pins)


@pytest.mark.parametrize("mutate",[
    lambda p:p.update(raw_response="private"),
    lambda p:p.update(deployment_authorized=True),
    lambda p:p.update(decision_grade=True),
    lambda p:p.update(clinical_validation=True),
    lambda p:p.update(reviewer_identity_authenticated=True),
    lambda p:p.update(source_metadata_independently_verified=True),
    lambda p:p.update(claim_count=99),
    lambda p:p.update(segment_count=True),
    lambda p:p.update(citation_pair_count=-1),
    lambda p:p.update(source_count=qual.MAX_SOURCES+1),
    lambda p:p["claim_status_counts"].update(unknown=0),
    lambda p:p["source_pair_status_counts"].update(missing=999),
    lambda p:p.update(active_review_count=3),
    lambda p:p.update(registered_review_count=1),
    lambda p:p.update(missing_reviewer_count=1),
    lambda p:p.update(invalidated=True),
    lambda p:p.update(current_report_sha256=None),
    lambda p:p.update(historical_complete_coverage_and_reviewed_support=False),
    lambda p:p.update(current_complete_coverage_and_reviewed_support=False),
])
def test_malformed_aggregate_even_resealed_refused(tmp_path,mutate):
    pack,pins=package(tmp_path)
    agg=project(pack,pins)
    p=copy.deepcopy(agg["payload"])
    mutate(p)
    forged=qual.seal(dossier.AGGREGATE,p)
    with pytest.raises(ValueError):
        dossier.inspect_projection(forged,forged["sha256"])


def test_plausible_but_false_projection_requires_original_replay(tmp_path):
    pack,pins=package(tmp_path)
    agg=project(pack,pins)
    p=copy.deepcopy(agg["payload"])
    # Source count alone is structurally plausible but not original evidence.
    p["source_count"]+=1
    forged=qual.seal(dossier.AGGREGATE,p)
    assert dossier.inspect_projection(forged,forged["sha256"])["structure_valid"]
    with pytest.raises(ValueError,match="differs from replayed"):
        dossier.verify_projection(forged,forged["sha256"],pack,pack["sha256"],**pins)
