"""Prospective native registration of a protected study-to-replay lock.

This small extension records the exact portable protocol/lock pin before
screening or seed reveal in the existing native account/audit database.
No change is made to the original scientific ledger event format. Once
registered, screening identities outside the frozen roster are rejected.
Absent registered evaluators remain explicitly pending in portable
replay. Existing native studies without this optional registration
retain their original behavior. The local access log is not a trusted
external timestamp or a signed proof of preregistration.
"""
import sqlite3

from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_study_ledger as ledger

SCHEMA = "protected-native-study-replay-registration/1"
INVENTORY_SCHEMA = "protected-native-study-replay-registration-inventory/1"
TABLE = "protected_native_study_replay_locks"
ACTION = "protected-native-study-replay-registered"
PIN_ACTION = "protected-native-study-replay-registration-pin"
MAX_METADATA_BYTES = 512 * 1024


def _exists(conn):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                        (TABLE,)).fetchone() is not None


def _schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_native_study_replay_locks(
        study TEXT PRIMARY KEY REFERENCES protected_native_audit_studies(id),
        digest TEXT NOT NULL UNIQUE, lock_digest TEXT NOT NULL UNIQUE,
        payload BLOB NOT NULL)""")


def _events(conn, action, object_id):
    return conn.execute("SELECT seq,actor FROM audit WHERE action=? AND object_id=? "
                        "AND outcome='ok' ORDER BY seq LIMIT 2",(action,object_id)).fetchall()


def _body(row,binding,state,locked_payload,lock_digest,protocol_digest):
    protocol = locked_payload["protocol"]["payload"]
    return audit._seal(SCHEMA,{
        "native_study_id":row["id"],"custodian_id":row["owner"],
        "native_binding_sha256":binding["sha256"],
        "source_roster_sha256":binding["payload"]["source_delivery_basis_sha256"],
        "original_plan_sha256":state.plan["sha256"],
        "protocol_sha256":audit._digest(protocol_digest),
        "lock_sha256":audit._digest(lock_digest),
        "buyer_plan_id":protocol["scope"]["payload"]["buyer_plan_id"],
        "buyer_scope_sha256":protocol["scope_sha256"],
        "target_identity_sha256":protocol["scope"]["payload"]["target_identity_sha256"],
        "batch_plan_sha256":locked_payload["batch_plan"]["sha256"],
        "prespecified_evaluators":sorted(r["evaluator_sha256"] for r in protocol["evaluators"]),
        "registered_before_native_screening_and_draw":True,
        "external_preregistration_verified":False,"trusted_timestamp_verified":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def read(conn,row,binding,state,events):
    """Read immutable metadata and reconcile its native audit ordering.

    Called by original native ledger load, including read-only backup.
    It does not create tables, load the private portable lock or read
    external source text. Missing table/row after recorded registration
    is a failure, not an ordinary unregistered study.
    """
    raw = None
    if _exists(conn):
        raw = conn.execute("SELECT * FROM "+TABLE+" WHERE study=?",(row["id"],)).fetchone()
    log = _events(conn,ACTION,row["id"])
    if raw is None:
        audit._require(not log,"native study replay registration missing")
        return None
    audit._require(len(log)==1 and log[0]["actor"]==row["owner"],
                   "native study replay registration audit mismatch")
    value = raw["payload"]
    audit._require(isinstance(value,bytes) and len(value)<=MAX_METADATA_BYTES,
                   "invalid native replay registration bytes")
    envelope = ledger._load(value)
    p = audit._open(envelope,SCHEMA,raw["digest"])
    audit._fields(p,("native_study_id","custodian_id","native_binding_sha256",
        "source_roster_sha256","original_plan_sha256","protocol_sha256","lock_sha256",
        "buyer_plan_id","buyer_scope_sha256","target_identity_sha256","batch_plan_sha256",
        "prespecified_evaluators","registered_before_native_screening_and_draw",
        "external_preregistration_verified","trusted_timestamp_verified",
        "clinical_validation","decision_grade","deployment_authorized"),
        "invalid native study replay registration fields")
    audit._require(p["native_study_id"]==row["id"] and p["custodian_id"]==row["owner"] and
                   p["native_binding_sha256"]==binding["sha256"] and
                   p["source_roster_sha256"]==binding["payload"]["source_delivery_basis_sha256"] and
                   p["original_plan_sha256"]==state.plan["sha256"] and
                   p["lock_sha256"]==raw["lock_digest"] and
                   binding["payload"].get("source_delivery_mode")=="native_verified_projection",
                   "native study replay registration differs from original study")
    for field in ("protocol_sha256","lock_sha256","buyer_plan_id","buyer_scope_sha256",
                  "target_identity_sha256","batch_plan_sha256","source_roster_sha256"):
        audit._digest(p[field])
    allowed=[audit._digest(x) for x in audit._array(p["prespecified_evaluators"],ledger.MAX_EVALUATORS)]
    audit._require(allowed==sorted(set(allowed)) and set(state.predictions)<=set(allowed),
                   "native study screening differs from prospective evaluator roster")
    audit._require(p["registered_before_native_screening_and_draw"] is True,
                   "invalid native study registration timing field")
    for field in ("external_preregistration_verified","trusted_timestamp_verified",
                  "clinical_validation","decision_grade","deployment_authorized"):
        audit._require(p[field] is False,"native study registration claims unsupported authority")
    pin=_events(conn,PIN_ACTION,raw["digest"])
    audit._require(len(pin)==1 and pin[0]["actor"]==row["owner"] and
                   log[0]["seq"]<pin[0]["seq"],"native study replay registration pin audit mismatch")
    from . import oversight_native_audit as native
    actions=tuple(native.AUDIT_PREFIX+k for k in native.KINDS)
    marks=",".join("?" for _ in actions)
    mutation=conn.execute("SELECT seq FROM audit WHERE object_id=? AND outcome='ok' AND "
        "action IN ("+marks+") ORDER BY seq LIMIT ?",
        (row["id"],*actions,ledger.MAX_EVENTS+1)).fetchall()
    audit._require(len(mutation)==len(events) and
                   mutation[0]["seq"]<log[0]["seq"] and
                   (len(mutation)==1 or pin[0]["seq"]<mutation[1]["seq"]),
                   "native study replay registration was not before screening and draw")
    return envelope


def register(directory,actor,identifier,expected_head,locked,expected_lock,
             expected_protocol,*,confirmed=False):
    """Register before any screening/draw; no rewrite, takeover or new claim."""
    if confirmed is not True:
        raise access.AccessDenied("explicit prospective native study registration required")
    from . import oversight_native_audit as native
    from . import oversight_study_replay_bridge as bridge
    from . import oversight_institution_handoff as handoff
    from . import research_buyer_coverage as coverage
    # Check authorization before processing a restricted supplied document.
    with access.db(directory) as conn:
        native._manager(conn,actor,native._row(conn,identifier),mutate=True)
    p=bridge.verify_lock(locked,expected_lock,expected_protocol)
    protocol=p["protocol"]["payload"]
    buyer_id=protocol["scope"]["payload"]["buyer_plan_id"]
    target=protocol["scope"]["payload"]["target_identity_sha256"]
    with access.db(directory) as conn:
        native._schema(conn)
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row=native._row(conn,identifier)
        native._manager(conn,actor,row,mutate=True)
        binding,state,events=native._load(conn,row)
        audit._require(state.head==audit._digest(expected_head) and
                       state.phase=="frozen" and state.event_count==1 and not state.predictions,
                       "native replay registration requires unchanged freeze before screening/draw")
        audit._require(read(conn,row,binding,state,events) is None,
                       "native study replay lock already registered")
        audit._require(p["native_study_id"]==identifier and p["native_binding"]==binding and
                       p["holdout_binding"]["payload"]["audit_plan"]==state.plan,
                       "portable replay lock differs from native study")
        audit._require(handoff.scope(coverage._buyer_plan(directory,buyer_id),target)==protocol["scope"],
                       "prospective native buyer scope is no longer current")
        result=_body(row,binding,state,p,expected_lock,expected_protocol)
        content=audit._canonical(result)
        audit._require(len(content)<=MAX_METADATA_BYTES,"native registration metadata exceeds limit")
        conn.execute("INSERT INTO "+TABLE+" VALUES(?,?,?,?)",
                     (identifier,result["sha256"],expected_lock,content))
        access._audit(conn,actor["user_id"],ACTION,identifier)
        access._audit(conn,actor["user_id"],PIN_ACTION,result["sha256"])
        audit._require(read(conn,row,binding,state,events)==result,
                       "native prospective registration did not reconcile")
        return result


def require_screening(conn,row,evaluator_sha256):
    """Guard the original screening mutation after native ledger load."""
    if not _exists(conn):
        return
    raw=conn.execute("SELECT payload FROM "+TABLE+" WHERE study=?",(row["id"],)).fetchone()
    if raw is None:
        return
    p=ledger._load(raw["payload"])["payload"]
    audit._require(audit._digest(evaluator_sha256) in p["prespecified_evaluators"],
                   "evaluator outside prospectively registered native study roster")


def status(directory,actor,identifier):
    """Restricted manager view; no raw source or reviewer verdicts."""
    from . import oversight_native_audit as native
    with access.db(directory) as conn:
        native._schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row=native._row(conn,identifier)
        native._manager(conn,actor,row)
        binding,state,events=native._load(conn,row)
        result=read(conn,row,binding,state,events)
        audit._require(result is not None,"native study replay lock not registered")
        access._audit(conn,actor["user_id"],"protected-native-study-replay-registration-viewed",identifier)
        return result


def inspect_connection(conn):
    """Reconcile complete registration inventory including missing/orphan rows."""
    from . import oversight_native_audit as native
    previous=conn.row_factory
    conn.row_factory=sqlite3.Row
    try:
        log=conn.execute("SELECT object_id FROM audit WHERE action=? AND outcome='ok' "
                         "ORDER BY seq LIMIT ?",(ACTION,native.MAX_STUDIES+1)).fetchall()
        pins=conn.execute("SELECT object_id FROM audit WHERE action=? AND outcome='ok' "
                          "ORDER BY seq LIMIT ?",(PIN_ACTION,native.MAX_STUDIES+1)).fetchall()
        rows=[] if not _exists(conn) else conn.execute(
            "SELECT study,digest FROM "+TABLE+" ORDER BY study LIMIT ?",(native.MAX_STUDIES+1,)).fetchall()
        audit._require(len(rows)<=native.MAX_STUDIES and
                       len(rows)==len(log)==len(pins) and
                       {r["study"] for r in rows}=={r[0] for r in log} and
                       {r["digest"] for r in rows}=={r[0] for r in pins},
                       "native prospective registration inventory differs from access audit")
        heads=[]
        for item in rows:
            row=native._row(conn,item["study"])
            binding,state,events=native._load(conn,row)
            receipt=read(conn,row,binding,state,events)
            audit._require(receipt is not None and receipt["sha256"]==item["digest"],
                           "native prospective registration receipt unavailable")
            heads.append({"native_study_id":row["id"],"registration_sha256":receipt["sha256"],
                          "lock_sha256":receipt["payload"]["lock_sha256"]})
        if _exists(conn):
            audit._require(not conn.execute("PRAGMA foreign_key_check("+TABLE+")").fetchone(),
                           "native prospective registration foreign key integrity failure")
        return audit._seal(INVENTORY_SCHEMA,{
            "registration_count":len(heads),"registrations":heads,
            "eligible_for_automated_deletion":0,"portable_locks_included":False,
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    except (sqlite3.Error,TypeError,KeyError,IndexError,AttributeError) as exc:
        raise audit.AuditError("native prospective registration inventory unavailable") from exc
    finally:
        conn.row_factory=previous


def check_checkpoint(conn,previous,expected_previous):
    audit._open(previous,INVENTORY_SCHEMA,expected_previous)
    current=inspect_connection(conn)
    audit._require(current==previous,"native prospective registration inventory differs from independent pin")
    return current


def check_local_origin(conn,bridge_bundle,independent_pins):
    """If the portable study exists locally, require exact local registration.

    The caller has already independently replayed the bridge under the
    supplied pins. This check is an additional native transaction guard,
    not an alternative to portable verification. An external study can
    be imported as portable provenance only; there is no assertion of
    trusted external time or historical native identity. A missing
    local study with an existing freeze audit record is never external.
    """
    if bridge_bundle is None:
        return
    from . import oversight_native_audit as native
    from . import oversight_study_replay_bridge as bridge
    expected=bridge.pins(independent_pins)
    identifier=expected["native_study_id"]
    tables=conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND "
                        "name='protected_native_audit_studies'").fetchone()
    row=None if tables is None else conn.execute(
        "SELECT * FROM protected_native_audit_studies WHERE id=?",(identifier,)).fetchone()
    if row is None:
        audit._require(not _events(conn,native.AUDIT_PREFIX+"freeze",identifier) and
                       not _events(conn,ACTION,identifier),
                       "locally recorded native study unavailable")
        return
    binding,state,events=native._load(conn,row)
    receipt=read(conn,row,binding,state,events)
    audit._require(receipt is not None,"local native study has no prospective replay registration")
    p=receipt["payload"]
    audit._require(p["lock_sha256"]==expected["lock_sha256"] and
                   p["protocol_sha256"]==expected["protocol_sha256"] and
                   p["native_binding_sha256"]==expected["native_binding_sha256"] and
                   p["source_roster_sha256"]==expected["source_roster_sha256"] and
                   state.head==expected["ledger_head_sha256"] and state.phase=="finalized",
                   "local native study differs from prospectively registered final evidence")

    # A portable dossier with an otherwise valid alternative delivery
    # chronology is not the local native dossier. Match every original
    # scientific event and first-release audit row to the actual DB.
    from . import oversight_native_source as source
    from . import oversight_native_source_dossier as source_dossier
    indexed=source.roster_for(conn,row,state,binding)
    audit._require(indexed is not None,"local native source roster unavailable")
    mutations,deliveries=source._timeline_rows(conn,row,indexed,events)
    original=source_dossier._native_dossier(state,events)
    material=bridge_bundle["payload"]["source_dossier"]["payload"]
    audit._require(original["sha256"]==expected["ledger_dossier_sha256"] and
                   original==material["canonical_ledger_dossier"] and
                   mutations==material["native_mutation_audit_index"] and
                   deliveries==material["first_release_audit_index"],
                   "portable source delivery history differs from local native source history")
