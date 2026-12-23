"""Canonical programme gap context remains supplementary and role-scoped."""
import copy
import json

import pytest

from caeval import institution_access as access
from caeval import oversight_audit as audit
from caeval import oversight_gap_context as context
from caeval import oversight_institution_store as store
from caeval import oversight_native_custody_holds as holds
from caeval import unified_assessment as unified
from caeval import unified_work as work
from caeval import unified_evidence_gaps_web as web
from caeval import institution_gap_handoff as handoff
from tests_unit.test_oversight_federation_replay_bridge import (
    completed, locked, native, workspace, signed_study, study, d,
)
from tests_unit.test_oversight_federation_custody_review import attach


def _programme(root,actors,plan_id,name):
    spec={"programme_id":name,"plans":[plan_id],
          "requirements":[{"id":"fhir-fixture","kind":"fhir","plan_id":plan_id,"family":None}]}
    preview=unified.preview(root,actors["admin"],spec)
    return unified.freeze(root,actors["admin"],spec,preview["digest"],confirmed=True)


def _capture(root,actor,programme):
    canonical,supplementary=work.gaps_with_protected(root,actor,programme)
    assert canonical==work.gaps(root,actor,programme)
    p=audit._open(supplementary,context.SCHEMA,supplementary["sha256"])
    assert p["canonical_gap_sha256"]==canonical["digest"]
    assert p["programme_digest"]==canonical["programme_digest"]
    assert p["canonical_gap_report_modified"] is False
    for key in ("canonical_requirements_satisfied","clinical_validation","decision_grade",
                "deployment_authorized","scientific_success_inferred","source_packages_replayed"):
        assert p[key] is False
    assert {r["suite"]:r["condition"] for r in canonical["canonical_suites"]}=={
        r["suite"]:r["canonical_condition"] for r in p["plans"][0]["suites"]}
    return canonical,supplementary,p["plans"][0]


def _total_jobs(plan):
    return sum(sum(row["current_job_reference_counts"].values()) for row in plan["suites"])


def test_native_programme_protected_metadata_follows_owner_ack_hold_and_withdrawal(completed):
    root,actors,plan_id,package,association=attach(completed)
    lock=completed[4][1]
    programme=_programme(root,actors,plan_id,"supplementary-lifecycle")
    baseline,_,pending=_capture(root,actors["owner"],programme)
    assert pending["visible_association_count"]==1
    assert pending["association_state_counts"]["awaiting_independent_acknowledgement"]==1
    assert _total_jobs(pending)==0
    assert _capture(root,actors["other"],programme)[2]["visible_association_count"]==0
    assert _capture(root,actors["admin"],programme)[2]==pending
    for actor in ("reader","observer","disabled"):
        with pytest.raises(access.AccessDenied):
            work.gaps_with_protected(root,actors[actor],programme)
    head=store.acknowledge(root,actors["admin"],association,store.ZERO,
        package,package["sha256"],d("independent gap context review"),confirmed=True)["event_head_sha256"]
    canonical,appendix,current=_capture(root,actors["owner"],programme)
    assert canonical==baseline
    assert current["current_shareable_acknowledged_associations"]==1
    assert current["sharing_blocked_associations"]==0
    assert _total_jobs(current)==1
    assert _capture(root,actors["other"],programme)[2]["visible_association_count"]==0
    assert _capture(root,actors["admin"],programme)[2]==current
    raw=json.dumps(appendix)
    assert association not in raw and package["sha256"] not in raw and lock not in raw
    assert "signature_hex" not in raw and "public_key_hex" not in raw
    page=web.render(root,actors["owner"],programme).decode("utf-8")
    assert "Supplementary protected research context" in page
    assert "cannot close any canonical requirement" in page
    assert association not in page and package["sha256"] not in page
    assert "1 currently shareable acknowledged associations" in page
    before=handoff.preview(root,actors["admin"],programme)
    assert "supplementary" not in before["report"]
    raised=holds.raise_hold(root,actors["owner"],association,head,holds.ZERO,
        lock,"source_unavailable",d("independent gap concern"),confirmed=True)
    pin=raised["payload"]["hold_head_sha256"]
    canonical,held_context,held=_capture(root,actors["owner"],programme)
    assert canonical==baseline
    assert held["current_shareable_acknowledged_associations"]==0
    assert held["sharing_blocked_associations"]==1 and _total_jobs(held)==0
    assert held_context["sha256"]!=appendix["sha256"]
    assert handoff.preview(root,actors["admin"],programme)==before
    assert "1 acknowledged associations with unresolved custody review or hold" in web.render(
        root,actors["admin"],programme).decode("utf-8")
    holds.dismiss_hold(root,actors["admin2"],association,head,pin,lock,pin,
                       d("independent gap dismissal"),confirmed=True)
    _,_,dismissed=_capture(root,actors["owner"],programme)
    assert dismissed==current
    store.withdraw(root,actors["admin"],association,head,"institutional_withdrawal",
                   d("withdraw gap evidence"),confirmed=True)
    canonical,_,withdrawn=_capture(root,actors["owner"],programme)
    assert canonical==baseline
    assert withdrawn["association_state_counts"]["withdrawn"]==1
    assert _total_jobs(withdrawn)==0
    assert handoff.preview(root,actors["admin"],programme)==before


def test_native_unavailable_counts_are_not_zero_and_canonical_gaps_preserved(completed):
    root,actors,plan_id,package,association=attach(completed)
    programme=_programme(root,actors,plan_id,"supplementary-integrity")
    before=work.gaps(root,actors["admin"],programme)
    # Tamper within the disposable fixture, then roll back; a missing
    # audit entry must not be presented as a verified empty inventory.
    with access.db(root) as conn:
        conn.execute("SAVEPOINT broken")
        try:
            conn.execute("DELETE FROM audit WHERE action='protected-replay-associated' AND object_id=?",
                         (association,))
            status=unified._status(root,conn,actors["admin"],programme)
            result=context.capture(root,conn,actors["admin"],status,before)["payload"]["plans"][0]
            assert result["state"]=="metadata_unavailable"
            assert result["visible_association_count"] is None
            assert result["association_state_counts"] is None
            assert all(row["current_job_reference_counts"] is None for row in result["suites"])
        finally:
            conn.execute("ROLLBACK TO broken")
            conn.execute("RELEASE broken")
    assert work.gaps(root,actors["admin"],programme)==before


def test_stale_programme_suppresses_current_counts(native):
    root,actors,plan_id=native
    programme=_programme(root,actors,plan_id,"supplementary-stale")
    canonical=work.gaps(root,actors["admin"],programme)
    with access.db(root) as conn:
        status=unified._status(root,conn,actors["admin"],programme)
    # Exercise the actual projector with a synthetic stale status,
    # leaving the frozen programme record untouched.
    from caeval import unified_evidence_gaps as gaps
    status=copy.deepcopy(status)
    status["state"]="stale_plan"
    p={k:copy.deepcopy(v) for k,v in canonical.items() if k!="digest"}
    p["programme_state"]="stale_plan"
    with access.db(root) as conn:
        result=context.capture(root,conn,actors["admin"],status,gaps._seal(p))
    plan=result["payload"]["plans"][0]
    assert plan["state"]=="stale_programme"
    assert plan["visible_association_count"] is None
    assert all(r["current_job_reference_counts"] is None for r in plan["suites"])
    assert "Current counts unavailable; not zero" in web._protected_context(result)


def _fixture():
    pid=d("plan")
    suites=[{"plan_id":pid,"suite":"family-a","condition":"canonical_evidence_gap",
             "canonical_requirements_satisfied":False}]
    aid=d("association")
    rows=[{"association_sha256":aid,"association_status":"acknowledged_metadata_only"}]
    projection=[{"suite":"family-a","canonical_requirement_satisfied":False,"clinical_validation":False,
                 "supplementary_research_jobs":[{"association_sha256":aid,"job_id":"job",
                     "computation_status":"recomputed","canonical_requirement_satisfied":False}]}]
    return pid,suites,rows,projection


def test_pure_context_projection_has_no_identifiers_or_clinical_promotion():
    pid,suites,rows,projection=_fixture()
    result=context.summarize(pid,suites,rows,projection)
    assert result["current_shareable_acknowledged_associations"]==1
    assert result["suites"][0]["current_job_reference_counts"]["recomputed"]==1
    assert not result["suites"][0]["canonical_requirements_satisfied"]
    assert d("association") not in json.dumps(result)
    rows.append({"association_sha256":d("unavailable"),"association_status":"metadata_unavailable"})
    assert context.summarize(pid,suites,rows,projection)["state"]=="partial_visible_metadata"


@pytest.mark.parametrize("mutation",[
    "wrong_plan","unknown_suite","duplicate_suite","canonical_pass","unknown_state",
    "duplicate_association","held","unresolved","withdrawn","unknown_association",
    "duplicate_job","unknown_computation","job_pass","projection_pass",
])
def test_pure_context_rejects_inconsistent_native_inputs(mutation):
    pid,suites,rows,projection=_fixture()
    job=projection[0]["supplementary_research_jobs"][0]
    if mutation=="wrong_plan":
        suites[0]["plan_id"]=d("different plan")
    elif mutation=="unknown_suite":
        projection[0]["suite"]="other"
    elif mutation=="duplicate_suite":
        projection.append(copy.deepcopy(projection[0]))
    elif mutation=="canonical_pass":
        suites[0]["canonical_requirements_satisfied"]=True
    elif mutation=="unknown_state":
        rows[0]["association_status"]="invented"
    elif mutation=="duplicate_association":
        rows.append(copy.deepcopy(rows[0]))
    elif mutation=="held":
        rows[0]["federation_custody_reviews"]=[{"state":"report_admitted","active_hold_count":1}]
    elif mutation=="unresolved":
        rows[0]["federation_custody_reviews"]=[{"state":"unresolved_custody_review"}]
    elif mutation=="withdrawn":
        rows[0]["association_status"]="withdrawn"
    elif mutation=="unknown_association":
        job["association_sha256"]=d("unrelated")
    elif mutation=="duplicate_job":
        projection[0]["supplementary_research_jobs"].append(copy.deepcopy(job))
    elif mutation=="unknown_computation":
        job["computation_status"]="invented"
    elif mutation=="job_pass":
        job["canonical_requirement_satisfied"]=True
    else:
        projection[0]["clinical_validation"]=True
    with pytest.raises(audit.AuditError):
        context.summarize(pid,suites,rows,projection)
