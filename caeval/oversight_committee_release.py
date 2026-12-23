"""Explicitly released, redacted protected research committee metadata.

The original restricted association and event history stay in the native
workspace. Committee snapshots never embed a replay package, study report,
source material, reviewer identities or private job identifiers.
"""
from collections import Counter
import sqlite3

from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_institution_handoff as handoff
from . import oversight_institution_store as store
from . import oversight_institution_inventory as original_inventory
from . import buyer_plan

RELEASE_SCHEMA = "protected-committee-release/1"
RETRACTION_SCHEMA = "protected-committee-retraction/1"
INVENTORY_SCHEMA = "protected-committee-release-inventory/1"
PROJECTION_SCHEMA = "protected-committee-projection/1"
RELEASE_ACTION = "protected-committee-metadata-released"
RETRACT_ACTION = "protected-committee-metadata-retracted"
LIMIT = store.MAX_ASSOCIATIONS
STATES = ("current", "retracted", "association_withdrawn", "native_scope_stale",
          "unavailable")
PROVENANCE = ("standalone_replay", "native_physician_study_replay", "signed_shadow_federation_replay")


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_committee_releases(
        digest TEXT PRIMARY KEY, association TEXT NOT NULL UNIQUE
        REFERENCES protected_replay_associations(digest), payload TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_committee_retractions(
        release TEXT PRIMARY KEY REFERENCES protected_committee_releases(digest),
        digest TEXT NOT NULL UNIQUE, payload TEXT NOT NULL)""")


def _tables(conn):
    return {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
        "('protected_committee_releases','protected_committee_retractions')")}


def _decode(raw):
    audit._require(isinstance(raw,str) and len(raw)<=handoff.MAX_METADATA_BYTES,
                   "invalid committee release size")
    return store._json(raw)


def _projection(plan, metadata):
    """Allowlist committee-visible fields only; counts are jobs, not patients."""
    audit._require(plan["plan_id"]==metadata["buyer_plan_id"],
                   "committee release plan mismatch")
    rows=metadata["job_associations"]
    counts=Counter(r["computation_status"] for r in rows)
    audit._require(dict(counts)==metadata["job_status_counts"] and
                   len(rows)==metadata["job_count"] and
                   set(counts)<=handoff.STATUSES,
                   "invalid protected computation inventory")
    result={"schema":PROJECTION_SCHEMA,"buyer_plan_id":plan["plan_id"],
            "vendor_id":plan["vendor_id"],"target_version":plan["plan"]["target"]["version"],
            "provenance":"native_physician_study_replay"
            if "native_study_replay_provenance" in metadata else
            "signed_shadow_federation_replay" if "signed_federation_replay_provenance" in metadata
            else "standalone_replay",
            "job_count":len(rows),
            "computation_counts":{k:counts[k] for k in sorted(handoff.STATUSES)},
            "canonical_requirement_satisfied":False,"clinical_validation":False,
            "decision_grade":False,"deployment_authorized":False}
    validate_projection(result)
    return result


def validate_projection(p):
    audit._fields(p,("schema","buyer_plan_id","vendor_id","target_version",
                     "provenance","job_count","computation_counts",
                     "canonical_requirement_satisfied","clinical_validation",
                     "decision_grade","deployment_authorized"),"invalid committee projection")
    audit._require(p["schema"]==PROJECTION_SCHEMA,"unknown committee projection schema")
    audit._digest(p["buyer_plan_id"])
    audit._token(p["vendor_id"])
    audit._require(isinstance(p["target_version"],str) and
                   0<len(p["target_version"])<=300,"invalid candidate version")
    audit._require(p["provenance"] in PROVENANCE,"invalid committee provenance")
    n=audit._integer(p["job_count"],1,handoff.MAX_JOBS)
    audit._fields(p["computation_counts"],handoff.STATUSES,"invalid committee counts")
    for value in p["computation_counts"].values():
        audit._integer(value,0,n)
    audit._require(sum(p["computation_counts"].values())==n,
                   "committee computation count mismatch")
    for k in ("canonical_requirement_satisfied","clinical_validation",
              "decision_grade","deployment_authorized"):
        audit._require(p[k] is False,"committee release cannot grant clinical authority")
    return p


def _release(association, head, actor, basis, projection):
    return audit._seal(RELEASE_SCHEMA,{
        "association_sha256":audit._digest(association),
        "acknowledged_head_sha256":audit._digest(head),
        "released_by":audit._token(actor),"sharing_basis_sha256":audit._digest(basis),
        "projection":validate_projection(projection),"public_release":False})


def _retraction(release, actor, basis):
    return audit._seal(RETRACTION_SCHEMA,{"release_sha256":audit._digest(release),
        "retracted_by":audit._token(actor),"retraction_basis_sha256":audit._digest(basis)})


def _logs(conn):
    rows=conn.execute("SELECT seq,actor,action,object_id FROM audit "
        "WHERE outcome='ok' AND action IN (?,?) ORDER BY seq LIMIT ?",
        (RELEASE_ACTION,RETRACT_ACTION,2*LIMIT+1)).fetchall()
    audit._require(len(rows)<=2*LIMIT,"committee release audit limit exceeded")
    indexed={}
    for row in rows:
        digest=audit._digest(row["object_id"])
        audit._require(digest not in indexed,"duplicate committee release audit event")
        indexed[digest]=row
    return indexed


def _checked(conn):
    """Verify persisted state and acknowledgement order without source replay."""
    tables=_tables(conn)
    log=_logs(conn)
    if not tables:
        audit._require(not log,"committee release tables unavailable")
        return []
    audit._require(len(tables)==2,"partial committee release tables")
    releases=conn.execute("SELECT * FROM protected_committee_releases ORDER BY digest LIMIT ?",
                          (LIMIT+1,)).fetchall()
    retracts=conn.execute("SELECT * FROM protected_committee_retractions ORDER BY release LIMIT ?",
                          (LIMIT+1,)).fetchall()
    audit._require(len(releases)<=LIMIT and len(retracts)<=LIMIT,
                   "committee release limit exceeded")
    if releases:
        original_inventory.inspect_connection(conn)
    by_release={r["release"]:r for r in retracts}
    seen=set()
    used=set()
    out=[]
    for row in releases:
        env=_decode(row["payload"])
        p=audit._open(env,RELEASE_SCHEMA,row["digest"])
        audit._require(env==_release(row["association"],p["acknowledged_head_sha256"],
            p["released_by"],p["sharing_basis_sha256"],p["projection"]),
            "committee release receipt mismatch")
        rec=store._stored(conn,row["association"])
        receipt,status,head,events=store._history(conn,rec)
        audit._require(events and events[0]["payload"]["kind"]=="acknowledge" and
                       events[0]["sha256"]==p["acknowledged_head_sha256"],
                       "committee release lacks exact acknowledgement")
        event=log.get(row["digest"])
        audit._require(event is not None and event["actor"]==p["released_by"] and
                       event["action"]==RELEASE_ACTION,"committee release audit mismatch")
        original=conn.execute("SELECT seq,action FROM audit WHERE outcome='ok' AND "
             "object_id=? AND action IN ('protected-replay-acknowledge','protected-replay-withdraw') "
             "ORDER BY seq",(row["association"],)).fetchall()
        audit._require(len(original)==len(events) and original[0]["action"]=="protected-replay-acknowledge"
                       and original[0]["seq"]<event["seq"] and
                       (len(original)==1 or event["seq"]<original[1]["seq"]),
                       "committee release chronology mismatch")
        metadata=receipt["payload"]["handoff"]["payload"]
        projection=p["projection"]
        # Reconstruct the computation-only part without trusting the stored summary.
        plan_stub={"plan_id":rec["buyer_plan_id"],"vendor_id":projection["vendor_id"],
                   "plan":{"target":{"version":projection["target_version"]}}}
        audit._require(_projection(plan_stub,metadata)==projection,
                       "committee projection differs from association")
        seen.add(row["digest"])
        retired=None
        if row["digest"] in by_release:
            r=by_release[row["digest"]]
            retired=_decode(r["payload"])
            q=audit._open(retired,RETRACTION_SCHEMA,r["digest"])
            audit._require(retired==_retraction(row["digest"],q["retracted_by"],
                           q["retraction_basis_sha256"]),"committee retraction receipt mismatch")
            action=log.get(r["digest"])
            audit._require(action is not None and action["action"]==RETRACT_ACTION and
                           action["actor"]==q["retracted_by"] and action["seq"]>event["seq"],
                           "committee retraction chronology mismatch")
            seen.add(r["digest"])
            used.add(row["digest"])
        out.append((env,retired,status,metadata,head))
    audit._require(seen==set(log) and used==set(by_release),
                   "orphan or missing committee release evidence")
    for table in sorted(tables):
        audit._require(not conn.execute("PRAGMA foreign_key_check("+table+")").fetchone(),
                       "committee release foreign key integrity failure")
    return out


def inspect_connection(conn):
    previous=conn.row_factory
    conn.row_factory=sqlite3.Row
    try:
        rows=_checked(conn)
        return audit._seal(INVENTORY_SCHEMA,{"release_count":len(rows),
            "retraction_count":sum(r[1] is not None for r in rows),
            "receipts":[{"release_sha256":r[0]["sha256"],
                         "retraction_sha256":r[1]["sha256"] if r[1] else None}
                        for r in rows],"eligible_for_automated_deletion":0,
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    except (sqlite3.Error,KeyError,TypeError,IndexError,AttributeError) as exc:
        raise audit.AuditError("committee release inventory unavailable") from exc
    finally:
        conn.row_factory=previous


def publish(directory,actor,plan_id,association,expected_head,basis,*,confirmed=False):
    """Explicit admin release of an already acknowledged exact association."""
    if confirmed is not True:
        raise access.AccessDenied("explicit committee metadata sharing approval required")
    with access.db(directory) as conn:
        store._actor(conn,actor,"admin")
        store._schema(conn)
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        store._actor(conn,actor,"admin")
        _checked(conn)
        row=store._stored(conn,association)
        receipt,status,head,events=store._history(conn,row)
        from . import oversight_native_custody_registry as custody_registry
        from . import oversight_native_custody_holds as holds
        audit._require(not holds.blocks_sharing(custody_registry.association_status(conn,receipt,events)),
                       "unresolved custody review or active hold prevents new committee sharing")
        audit._require(row["buyer_plan_id"]==audit._digest(plan_id) and
                       status=="acknowledged_metadata_only" and head==audit._digest(expected_head),
                       "current acknowledged association and exact head required")
        plan=store._plan(directory,plan_id)
        metadata=receipt["payload"]["handoff"]["payload"]
        bound=metadata["scope_binding"]
        audit._require(handoff.scope(plan,bound["payload"]["target_identity_sha256"])==bound,
                       "native buyer scope changed")
        audit._require(not conn.execute("SELECT 1 FROM protected_committee_releases WHERE association=?",
                                       (association,)).fetchone(),"association already released")
        result=_release(association,head,actor["user_id"],basis,_projection(plan,metadata))
        conn.execute("INSERT INTO protected_committee_releases VALUES(?,?,?)",
                     (result["sha256"],association,audit._canonical(result).decode("ascii")))
        access._audit(conn,actor["user_id"],RELEASE_ACTION,result["sha256"])
        _checked(conn)
    return {"release_sha256":result["sha256"],"decision_grade":False}


def retract(directory,actor,plan_id,release,basis,*,confirmed=False):
    """Append a terminal sharing retraction without rewriting prior snapshots."""
    if confirmed is not True:
        raise access.AccessDenied("explicit committee sharing retraction required")
    with access.db(directory) as conn:
        store._actor(conn,actor,"admin")
        conn.execute("BEGIN IMMEDIATE")
        store._actor(conn,actor,"admin")
        rows=_checked(conn)
        matches=[r for r in rows if r[0]["sha256"]==audit._digest(release)]
        audit._require(len(matches)==1,"unknown committee release")
        env,retired,_,_,_=matches[0]
        audit._require(retired is None and
                       env["payload"]["projection"]["buyer_plan_id"]==audit._digest(plan_id),
                       "committee release already retracted or wrong plan")
        result=_retraction(release,actor["user_id"],basis)
        conn.execute("INSERT INTO protected_committee_retractions VALUES(?,?,?)",
                     (release,result["sha256"],audit._canonical(result).decode("ascii")))
        access._audit(conn,actor["user_id"],RETRACT_ACTION,result["sha256"])
        _checked(conn)
    return {"retraction_sha256":result["sha256"],"decision_grade":False}


def admin_status(directory,actor,plan_id):
    """Private release lookup for the authenticated administrator's controls."""
    with access.db(directory) as conn:
        store._actor(conn,actor,"admin")
        rows=_checked(conn)
        return {r[0]["payload"]["association_sha256"]:
                {"release_sha256":r[0]["sha256"],"retracted":r[1] is not None}
                for r in rows if r[0]["payload"]["projection"]["buyer_plan_id"]==plan_id}


def committee_inventory(directory,conn,vendor_ids):
    """Actor-independent committee projection, only explicitly released rows.

    Caller already authenticated a committee role. A historical frozen
    snapshot remains historical; a fresh snapshot suppresses retracted,
    stale, unavailable and withdrawn computation counts.
    """
    try:
        rows=_checked(conn)
    except (ValueError,TypeError,KeyError,RuntimeError,AttributeError,IndexError,sqlite3.Error):
        return [{"release_sha256":None,"state":"unavailable","projection":None}]
    result=[]
    for env,retired,status,metadata,_ in rows:
        p=env["payload"]["projection"]
        state="current"
        if retired:
            state="retracted"
        elif status=="withdrawn":
            state="association_withdrawn"
        else:
            try:
                from . import oversight_native_custody_registry as custody_registry
                assoc=store._stored(conn,env["payload"]["association_sha256"])
                receipt,_,_,events=store._history(conn,assoc)
                from . import oversight_native_custody_holds as holds
                if holds.blocks_sharing(custody_registry.association_status(conn,receipt,events)):
                    result.append({"release_sha256":env["sha256"],"state":"unavailable","projection":None})
                    continue
                plan=buyer_plan.load(directory,p["buyer_plan_id"],include_freshness=False)
                audit._require(_projection(plan,metadata)==p,"committee candidate mismatch")
                current,native=store._current(directory,plan,p["buyer_plan_id"])
                if not current:
                    state="native_scope_stale"
                elif p["vendor_id"] not in vendor_ids:
                    state="native_scope_stale"
                else:
                    scope=metadata["scope_binding"]
                    audit._require(handoff.scope(native,scope["payload"]["target_identity_sha256"])==scope,
                                   "committee scope mismatch")
            except (ValueError,OSError,RuntimeError,KeyError,TypeError,AttributeError):
                state="unavailable"
        result.append({"release_sha256":env["sha256"],"state":state,
                       "projection":p if state=="current" else None})
    validate_inventory(result,vendor_ids)
    return result


def validate_inventory(rows,vendor_ids):
    """Portable committee snapshot strict allowlist, not external verification."""
    seen=set()
    for r in audit._array(rows,LIMIT):
        audit._fields(r,("release_sha256","state","projection"),"invalid committee research inventory")
        state=r["state"]
        audit._require(state in STATES,"unknown committee research state")
        digest=r["release_sha256"]
        if digest is None:
            audit._require(len(rows)==1 and state=="unavailable" and r["projection"] is None,
                           "invalid unavailable committee inventory")
            continue
        audit._digest(digest)
        audit._require(digest not in seen,"duplicate committee release")
        seen.add(digest)
        if state=="current":
            p=validate_projection(r["projection"])
            audit._require(p["vendor_id"] in vendor_ids,"committee release candidate absent")
        else:
            audit._require(r["projection"] is None,"inactive committee release contains metadata")
    return rows
