"""Portable restricted citation qualification dossier and aggregate projection.

A restricted package contains source and response text and must remain in
approved custody. The aggregate projection contains only enumerated counts
and integrity commitments. It is not a de-identification certificate;
digests and rare counts can themselves be sensitive. No automatic transfer.
"""
from __future__ import annotations

from collections import Counter

from . import citation_applicability as qual
from . import citation_applicability_custody as custody

DOSSIER = "citation-applicability-restricted-dossier/1"
AGGREGATE = "citation-applicability-aggregate/1"
PUBLIC_CLAIM_STATES = ("reviewed_support_within_declared_scope", "adverse_source_evidence",
                       "uncited", "unresolved")
PUBLIC_COVERAGE_STATES = ("complete", "omitted_claim", "not_clinical", "indeterminate",
                          "unassessed", "contested")
PUBLIC_PAIR_STATES = ("missing", "superseded", "not_yet_effective", "expired",
                      "contradicted", "inapplicable", "unsupported", "unresolved",
                      "reviewed_support_and_applicability")


def _artifacts(plan, plan_pin, submissions, report, report_pin, events, head):
    qual._plan(plan, plan_pin)
    checkpoint = custody.verify_final(plan,plan_pin,events,head,submissions,report,report_pin)
    return {
        "plan_sha256":plan_pin, "event_head_sha256":head,
        "report_sha256":report_pin, "custody_checkpoint_sha256":checkpoint["sha256"],
        "submission_sha256s":sorted(e["sha256"] for e in submissions),
    },checkpoint


def build(plan,plan_pin,submissions,report,report_pin,events,head):
    """Build a reproducible restricted package from exactly replayed artifacts."""
    pins, checkpoint = _artifacts(plan,plan_pin,submissions,report,report_pin,events,head)
    ordered=sorted(submissions,key=lambda e:e["sha256"])
    return qual.seal(DOSSIER,{
        "pins":pins,"plan":plan,"submissions":ordered,"report":report,
        "events":events,"custody_checkpoint":checkpoint,
        "classification":"restricted_research_artifacts",
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False,
    })


def verify(package,expected,*,plan_pin,report_pin,head):
    """Independently verify expected package, plan, report and custody-head pins.

    A digest bundled inside the same file is not independent external custody.
    """
    p=qual.open_envelope(package,DOSSIER,expected)
    qual.fields(p,("pins","plan","submissions","report","events","custody_checkpoint",
                   "classification","clinical_validation","decision_grade","deployment_authorized"))
    rebuilt=build(p["plan"],plan_pin,p["submissions"],p["report"],report_pin,p["events"],head)
    qual.require(qual.canonical(rebuilt)==qual.canonical(package),"restricted dossier does not replay")
    return rebuilt


def _counts(rows,key,allowed):
    result={value:0 for value in allowed}
    for row in rows:
        state=row[key]
        qual.require(state in result,"unexpected projected state")
        result[state]+=1
    return result


def _aggregate_payload(package):
    p=package["payload"]
    r=p["report"]["payload"]
    checkpoint=p["custody_checkpoint"]["payload"]
    claims=_counts(r["claims"],"status",PUBLIC_CLAIM_STATES)
    coverage=_counts(r["coverage"],"coverage_status",PUBLIC_COVERAGE_STATES)
    pairs=_counts(r["source_reviews"],"status",PUBLIC_PAIR_STATES)
    return {
        "dossier_sha256":package["sha256"],
        "plan_sha256":p["pins"]["plan_sha256"],
        "historical_report_sha256":p["pins"]["report_sha256"],
        "current_report_sha256":checkpoint["current_final_report_sha256"],
        "custody_checkpoint_sha256":p["pins"]["custody_checkpoint_sha256"],
        "event_head_sha256":p["pins"]["event_head_sha256"],
        "invalidated":checkpoint["invalidated"],
        "claim_count":r["claim_count"],"segment_count":r["segment_count"],
        "citation_pair_count":r["citation_pair_count"],"source_count":r["source_count"],
        "claim_status_counts":claims,"coverage_status_counts":coverage,"source_pair_status_counts":pairs,
        "reviewer_roster_count":4,"missing_reviewer_count":len(r["missing_reviewers"]),
        "registered_review_count":checkpoint["registered_count"],
        "withdrawn_review_count":checkpoint["withdrawn_count"],
        "active_review_count":checkpoint["active_submission_count"],
        "historical_complete_coverage_and_reviewed_support":r["complete_declared_coverage_and_reviewed_support"],
        "current_complete_coverage_and_reviewed_support":not checkpoint["invalidated"]
            and r["complete_declared_coverage_and_reviewed_support"],
        "source_metadata_independently_verified":False,
        "reviewer_identity_authenticated":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False,
        "classification":"restricted_aggregate_metadata",
    }


def project(package,expected,*,plan_pin,report_pin,head):
    """Project only fixed-schema aggregate metadata after full original replay."""
    verified=verify(package,expected,plan_pin=plan_pin,report_pin=report_pin,head=head)
    return qual.seal(AGGREGATE,_aggregate_payload(verified))


def _validate_count_map(mapping,allowed,total):
    qual.fields(mapping,allowed)
    for count in mapping.values():
        qual.integer(count,0,total)
    qual.require(sum(mapping.values())==total,"aggregate count denominator mismatch")


def inspect_projection(receipt,expected):
    """Strict structural inspection only; cannot establish truth without replay."""
    p=qual.open_envelope(receipt,AGGREGATE,expected)
    qual.fields(p,(
        "dossier_sha256","plan_sha256","historical_report_sha256","current_report_sha256",
        "custody_checkpoint_sha256","event_head_sha256","invalidated",
        "claim_count","segment_count","citation_pair_count","source_count","claim_status_counts",
        "coverage_status_counts","source_pair_status_counts","reviewer_roster_count",
        "missing_reviewer_count","registered_review_count","withdrawn_review_count","active_review_count",
        "historical_complete_coverage_and_reviewed_support","current_complete_coverage_and_reviewed_support",
        "source_metadata_independently_verified","reviewer_identity_authenticated",
        "clinical_validation","decision_grade","deployment_authorized","classification",
    ))
    for k in ("dossier_sha256","plan_sha256","historical_report_sha256",
              "custody_checkpoint_sha256","event_head_sha256"):
        qual.digest(p[k])
    for key,limit in (("claim_count",qual.MAX_CLAIMS),("segment_count",qual.MAX_SEGMENTS),
                      ("citation_pair_count",qual.MAX_PAIRS),("source_count",qual.MAX_SOURCES)):
        qual.integer(p[key],0,limit)
    _validate_count_map(p["claim_status_counts"],PUBLIC_CLAIM_STATES,p["claim_count"])
    _validate_count_map(p["coverage_status_counts"],PUBLIC_COVERAGE_STATES,p["segment_count"])
    _validate_count_map(p["source_pair_status_counts"],PUBLIC_PAIR_STATES,p["citation_pair_count"])
    qual.integer(p["reviewer_roster_count"],4,4)
    for key in ("missing_reviewer_count","registered_review_count","withdrawn_review_count","active_review_count"):
        qual.integer(p[key],0,4)
    qual.require(p["active_review_count"]<=p["registered_review_count"],"active review count mismatch")
    qual.require(p["active_review_count"]+p["missing_reviewer_count"]==4,"review roster mismatch")
    qual.require(p["registered_review_count"]-p["active_review_count"]<=p["withdrawn_review_count"],
                 "withdrawal count mismatch")
    for key in ("invalidated","historical_complete_coverage_and_reviewed_support",
                "current_complete_coverage_and_reviewed_support"):
        qual.require(type(p[key]) is bool,"invalid aggregate Boolean")
    qual.require(p["current_report_sha256"]==(None if p["invalidated"] else p["historical_report_sha256"]),
                 "current report inconsistent with invalidation")
    expected_complete=(p["claim_count"]>0 and p["missing_reviewer_count"]==0
        and p["claim_status_counts"]["reviewed_support_within_declared_scope"]==p["claim_count"]
        and p["coverage_status_counts"]["complete"]+p["coverage_status_counts"]["not_clinical"]==p["segment_count"])
    qual.require(p["historical_complete_coverage_and_reviewed_support"]==expected_complete,
                 "historical completeness count mismatch")
    qual.require(p["current_complete_coverage_and_reviewed_support"]==
                 (expected_complete and not p["invalidated"]),"current completeness mismatch")
    for key in ("source_metadata_independently_verified","reviewer_identity_authenticated",
                "clinical_validation","decision_grade","deployment_authorized"):
        qual.require(p[key] is False,"unsupported aggregate authority")
    qual.require(p["classification"]=="restricted_aggregate_metadata","unexpected classification")
    return {"projection_sha256":expected,"structure_valid":True,"original_evidence_replayed":False,
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False}


def verify_projection(receipt,expected,package,package_pin,*,plan_pin,report_pin,head):
    inspect_projection(receipt,expected)
    rebuilt=project(package,package_pin,plan_pin=plan_pin,report_pin=report_pin,head=head)
    qual.require(qual.canonical(rebuilt)==qual.canonical(receipt),"aggregate differs from replayed dossier")
    return {"projection_sha256":expected,"structure_valid":True,"original_evidence_replayed":True,
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False}
