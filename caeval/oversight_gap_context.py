"""Supplementary protected research context for the canonical programme gap view.

This adapter reads existing native metadata within the caller's programme
transaction. It never changes canonical coverage, selects a clinical
claim, executes a replay package, publishes to the committee or modifies
the original version-one portable gap report. Counts are administrative
references, not independent studies, patient denominators or safety rates.
"""
from collections import Counter
import sqlite3

from . import oversight_audit as audit
from . import oversight_institution_store as store
from . import oversight_institution_handoff as handoff
from . import oversight_institution_inventory as inventory
from . import oversight_native_custody_registry as custody
from . import oversight_native_custody_holds as holds
from . import oversight_agent_metadata as agent

SCHEMA="protected-programme-gap-context/1"
ERRORS=(ValueError,RuntimeError,OSError,KeyError,TypeError,AttributeError,
        sqlite3.Error,IndexError,RecursionError)
PLAN_STATES=("verified_visible_metadata","partial_visible_metadata",
             "metadata_unavailable","stale_programme")


def _counts(counter,states,maximum):
    audit._require(set(counter)<=set(states),"unknown protected metadata state")
    return {key:audit._integer(counter.get(key,0),0,maximum) for key in states}


def _unavailable(plan_id,state,suites):
    return {"plan_id":plan_id,"state":state,"visible_association_count":None,
            "association_state_counts":None,"sharing_blocked_associations":None,
            "current_shareable_acknowledged_associations":None,
            "suites":[{"suite":row["suite"],"current_job_reference_counts":None,
                       "canonical_condition":row["condition"],"canonical_requirements_satisfied":False}
                      for row in suites]}


def summarize(plan_id,suites,associations,projected):
    """Combine canonical suite projection and restricted association status.

    All inputs are server-derived. The canonical handoff projection owns
    eligibility; this function does not implement a second selection
    algorithm. Its explicit checks reject inconsistent projections.
    """
    audit._digest(plan_id)
    suite_map={row["suite"]:row for row in suites}
    audit._require(len(suite_map)==len(suites) and
                   all(row["plan_id"]==plan_id and row["canonical_requirements_satisfied"] is False
                       for row in suites),"canonical gap suite scope differs")
    rows={row["suite"]:row for row in projected}
    audit._require(len(rows)==len(projected) and set(rows)==set(suite_map),
                   "protected and canonical suite rosters differ")
    audit._require(len(associations)<=store.MAX_ASSOCIATIONS,"protected association limit")
    states=Counter()
    eligible={}
    blocked=0
    seen=set()
    for item in associations:
        aid=audit._digest(item["association_sha256"])
        state=item["association_status"]
        audit._require(aid not in seen and state in agent.ASSOCIATION_STATES,
                       "invalid protected association projection")
        seen.add(aid)
        states[state]+=1
        if state=="acknowledged_metadata_only":
            if holds.blocks_sharing(item.get("federation_custody_reviews",[])):
                blocked+=1
            else:
                eligible[aid]=item
    result=[]
    for suite in sorted(rows):
        row=rows[suite]
        canonical=suite_map[suite]
        audit._require(row["canonical_requirement_satisfied"] is False and
                       row["clinical_validation"] is False,"unsupported supplementary authority")
        jobs=row["supplementary_research_jobs"]
        audit._require(isinstance(jobs,list) and len(jobs)<=store.MAX_ASSOCIATIONS*handoff.MAX_JOBS,
                       "protected job reference limit")
        counted=Counter()
        observed=set()
        for job in jobs:
            key=(audit._digest(job["association_sha256"]),audit._token(job["job_id"]))
            audit._require(key[0] in eligible and key not in observed and
                           job["canonical_requirement_satisfied"] is False,
                           "ineligible or duplicated supplementary reference")
            observed.add(key)
            counted[job["computation_status"]]+=1
        result.append({"suite":suite,
                       "current_job_reference_counts":_counts(counted,agent.COMPUTATION_STATES,
                                                               store.MAX_ASSOCIATIONS*handoff.MAX_JOBS),
                       "canonical_condition":canonical["condition"],
                       "canonical_requirements_satisfied":False})
    return {"plan_id":plan_id,"state":"partial_visible_metadata" if states["metadata_unavailable"] else
            "verified_visible_metadata","visible_association_count":len(associations),
            "association_state_counts":_counts(states,agent.ASSOCIATION_STATES,store.MAX_ASSOCIATIONS),
            "sharing_blocked_associations":blocked,
            "current_shareable_acknowledged_associations":len(eligible),"suites":result}


def _scoped_rows(conn,actor,plan_id,initialized):
    if not initialized:
        return []
    if actor["role"]=="admin":
        sql="SELECT * FROM protected_replay_associations WHERE buyer_plan_id=? ORDER BY digest LIMIT ?"
        args=(plan_id,store.MAX_ASSOCIATIONS+1)
    else:
        sql=("SELECT * FROM protected_replay_associations WHERE buyer_plan_id=? AND owner=? "
             "ORDER BY digest LIMIT ?")
        args=(plan_id,actor["user_id"],store.MAX_ASSOCIATIONS+1)
    rows=conn.execute(sql,args).fetchall()
    audit._require(len(rows)<=store.MAX_ASSOCIATIONS,"protected association limit")
    return rows


def _plan_context(directory,conn,actor,plan,suites,initialized):
    from . import unified_assessment as unified
    pid=plan["plan_id"]
    native=store._plan(directory,pid)
    audit._require(unified._plan(native)==plan,"current protected plan differs from programme")
    rows=[]
    for stored in _scoped_rows(conn,actor,pid,initialized):
        try:
            rows.append(store._view_row(conn,stored,native,True))
        except ERRORS:
            rows.append({"association_sha256":stored["digest"],"association_status":"metadata_unavailable"})
    return summarize(pid,suites,rows,handoff.suite_projection(native,rows))


def capture(directory,conn,actor,status,canonical):
    """Read the exact frozen programme roster and current authorized metadata.

    A global ledger integrity error means counts are unavailable, not zero.
    A stale programme has no current protected context even if an individual
    old plan still exists. Canonical gaps remain unchanged in both cases.
    """
    from . import unified_evidence_gaps as gaps
    store._actor(conn,actor,"admin","operator")
    audit._require(canonical["schema"]=="unified-evidence-gaps/1" and
                   canonical["programme_id"]==status["programme"]["programme_id"] and
                   canonical["programme_digest"]==status["programme"]["digest"] and
                   canonical["programme_state"]==status["state"] and
                   canonical["canonical_requirements_satisfied"] is False and
                   canonical["decision_grade"] is False and canonical["deployment_authorized"] is False and
                   gaps._seal({k:v for k,v in canonical.items() if k!="digest"})==canonical,
                   "canonical gap report mismatch")
    plans=status["programme"]["plans"]
    by={audit._digest(p["plan_id"]):p for p in plans}
    audit._require(len(by)==len(plans) and status["state"] in ("current","stale_plan"),
                   "invalid programme scope")
    grouped={pid:[] for pid in by}
    for row in canonical["canonical_suites"]:
        audit._require(row["plan_id"] in by,"unexpected canonical suite plan")
        grouped[row["plan_id"]].append(row)
    for pid,suites in grouped.items():
        expected=by[pid]["required_suites"]
        audit._require(len(suites)==len(expected) and
                       {r["suite"] for r in suites}==set(expected),
                       "canonical programme suite roster differs")
    initialized=False
    global_state="available"
    if status["state"]=="stale_plan":
        global_state="stale_programme"
    else:
        try:
            inventory.inspect_connection(conn)
            custody.inspect_connection(conn)
            initialized=bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' "
                                          "AND name='protected_replay_associations'").fetchone())
        except ERRORS:
            global_state="metadata_unavailable"
    result=[]
    for pid in sorted(by):
        suites=sorted(grouped[pid],key=lambda row:row["suite"])
        if global_state!="available":
            result.append(_unavailable(pid,global_state,suites))
            continue
        try:
            result.append(_plan_context(directory,conn,actor,by[pid],suites,initialized))
        except ERRORS:
            result.append(_unavailable(pid,"metadata_unavailable",suites))
    return audit._seal(SCHEMA,{"programme_id":canonical["programme_id"],
        "programme_digest":canonical["programme_digest"],"canonical_gap_sha256":canonical["digest"],
        "programme_state":status["state"],"visibility":"workspace_associations" if actor["role"]=="admin" else "own_associations",
        "plans":result,"source_packages_replayed":False,"scientific_success_inferred":False,
        "canonical_gap_report_modified":False,"canonical_requirements_satisfied":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
