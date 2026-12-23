"""Native immutable custody review protocol, report and withdrawal inventory.

This registry stores only restricted administrative metadata. Original
clinical material, review statements, site keys and terminal recovery
stay in independently approved external custody. The native audit order
is not a trusted external clock or proof of pre-accrual registration.

One review plan per registered buyer federation, one exact report per
plan, and one optional evidence-linked terminal withdrawal per native
association. Ordinary emergency metadata withdrawal remains available.
No automated clinical decision, certificate revocation or live control.
"""
import sqlite3
from datetime import timedelta

from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_change_identity as identity
from . import oversight_institution_store as store
from . import oversight_native_federation_lock as locks
from . import oversight_federation_custody_review as review
from . import oversight_federation_replay_bridge as bridge

REG="protected-native-custody-review-registration/1"
ADMISSION="protected-native-custody-review-admission/1"
INVENTORY="protected-native-custody-review-inventory/1"
REGISTER_ACTION="protected-custody-review-plan-registered"
ADMIT_ACTION="protected-custody-review-report-admitted"
WITHDRAW_ACTION="protected-custody-review-withdrawal-recorded"
REGISTER_PIN="protected-custody-review-registration-pinned"
ADMIT_PIN="protected-custody-review-admission-pinned"
WITHDRAW_PIN="protected-custody-review-withdrawal-pinned"
TABLES=("protected_custody_review_plans","protected_custody_review_reports",
        "protected_custody_review_withdrawals")
MAX_RECORDS=store.MAX_ASSOCIATIONS
MAX_BYTES=65536
FALSE_FIELDS=("external_preregistration_verified","trusted_timestamp_verified",
              "clinical_validation","decision_grade","deployment_authorized")
SUMMARY="protected-federation-custody-summary/1"


def _same(a,b,message):
    audit._require(audit._canonical(a)==audit._canonical(b),message)


def _encode(value):
    raw=audit._canonical(value)
    audit._require(len(raw)<=MAX_BYTES,"native custody metadata exceeds byte limit")
    return raw.decode("ascii")


def _decode(raw):
    audit._require(isinstance(raw,str) and len(raw)<=MAX_BYTES,"invalid native custody metadata")
    return store._json(raw)


def _tables(conn):
    return {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name IN (?,?,?)",TABLES)}


def _schema(conn):
    # The canonical buyer-lock tables must already exist. Never create an
    # alternate registration or association by initializing this registry.
    audit._require(locks._tables(conn)==set(locks.TABLES),"native federation buyer lock required")
    present=_tables(conn)
    audit._require(not present or present==set(TABLES),"partial native custody review schema")
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_custody_review_plans(
        lock_digest TEXT PRIMARY KEY REFERENCES protected_federation_buyer_locks(lock_digest),
        digest TEXT NOT NULL UNIQUE, plan_digest TEXT NOT NULL UNIQUE,
        administrator TEXT NOT NULL REFERENCES users(id), payload TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_custody_review_reports(
        lock_digest TEXT PRIMARY KEY REFERENCES protected_custody_review_plans(lock_digest),
        association TEXT NOT NULL REFERENCES protected_replay_associations(digest),
        digest TEXT NOT NULL UNIQUE, report_digest TEXT NOT NULL UNIQUE,
        administrator TEXT NOT NULL REFERENCES users(id), payload TEXT NOT NULL)""")
    conn.execute("""CREATE INDEX IF NOT EXISTS protected_custody_reports_association
        ON protected_custody_review_reports(association)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS protected_custody_review_withdrawals(
        association TEXT PRIMARY KEY REFERENCES protected_replay_associations(digest),
        lock_digest TEXT NOT NULL REFERENCES protected_custody_review_reports(lock_digest),
        digest TEXT NOT NULL UNIQUE, administrator TEXT NOT NULL REFERENCES users(id),
        payload TEXT NOT NULL)""")


def _log(conn,action,object_id):
    rows=locks._logs(conn,action,object_id)
    audit._require(len(rows)==1,"native custody record audit unavailable")
    return rows[0]


def _pinned_log(conn,action,index,pin_action,digest,actor):
    first=_log(conn,action,index)
    second=_log(conn,pin_action,digest)
    audit._require(first["actor"]==second["actor"]==actor and first["seq"]<second["seq"],
                   "native custody audit digest pin mismatch")
    return second


def _audit_ids(conn,action):
    return locks._audit_inventory(conn,action)


def _registration_body(lock,expected_lock,plan,expected_plan,reg,actor,basis):
    q=reg["payload"]
    b=bridge.verify_lock(lock,expected_lock)
    p=review.verify_plan(lock,expected_lock,plan,expected_plan)
    audit._require(q["lock_sha256"]==expected_lock and q["buyer_scope_sha256"]==b["scope_sha256"] and
                   q["federation_plan_sha256"]==p["federation_plan_sha256"] and
                   q["signing_plan_sha256"]==p["signing_plan_sha256"],
                   "custody review plan differs from registered buyer lock")
    administrator=audit._token(actor["user_id"])
    audit._require(administrator!=q["custodian_id"],"distinct administrator review registration required")
    return {"buyer_lock_sha256":expected_lock,"buyer_registration_sha256":reg["sha256"],
        "buyer_scope_sha256":q["buyer_scope_sha256"],"buyer_plan_id":q["buyer_plan_id"],
        "federation_plan_sha256":p["federation_plan_sha256"],
        "signing_plan_sha256":p["signing_plan_sha256"],"review_plan_sha256":expected_plan,
        "original_study_as_of":p["original_study_as_of"],"review_as_of":p["review_as_of"],
        "declared_frozen_at":p["frozen_at"],"review_governance_sha256":p["review_governance_sha256"],
        "planned_sites":q["planned_sites"],"administrator_id":administrator,
        "external_registration_basis_sha256":audit._digest(basis),
        "reviewer_roster_stored":False,"registered_before_native_attachment":True,
        **{k:False for k in FALSE_FIELDS}}


def _registration(conn,row):
    env=_decode(row["payload"])
    p=audit._open(env,REG,row["digest"])
    names=("buyer_lock_sha256","buyer_registration_sha256","buyer_scope_sha256","buyer_plan_id",
           "federation_plan_sha256","signing_plan_sha256","review_plan_sha256",
           "original_study_as_of","review_as_of","declared_frozen_at","review_governance_sha256",
           "planned_sites","administrator_id","external_registration_basis_sha256",
           "reviewer_roster_stored","registered_before_native_attachment",*FALSE_FIELDS)
    audit._fields(p,names,"invalid native custody review registration")
    for k in names:
        if k.endswith("_sha256") or k=="buyer_plan_id":
            audit._digest(p[k])
    audit._require(p["buyer_lock_sha256"]==row["lock_digest"] and
                   p["review_plan_sha256"]==row["plan_digest"] and
                   p["administrator_id"]==row["administrator"],"custody review registration index mismatch")
    audit._token(p["administrator_id"])
    audit._require(p["reviewer_roster_stored"] is False and
                   p["registered_before_native_attachment"] is True and
                   all(p[k] is False for k in FALSE_FIELDS),"unsupported custody registration authority")
    reg,seq=locks._registered(conn,p["buyer_lock_sha256"])
    q=reg["payload"]
    audit._require(p["buyer_registration_sha256"]==reg["sha256"] and
                   p["administrator_id"]!=q["custodian_id"],"custody review registration owner or pin mismatch")
    for k in ("buyer_lock_sha256","buyer_scope_sha256","buyer_plan_id",
              "federation_plan_sha256","signing_plan_sha256","original_study_as_of","planned_sites"):
        source={"buyer_lock_sha256":"lock_sha256","original_study_as_of":"as_of"}.get(k,k)
        audit._require(p[k]==q[source],"custody review registration differs from original buyer lock")
    audit._integer(p["planned_sites"],2,bridge.fed.MAX_SITES)
    frozen=identity.timestamp(p["declared_frozen_at"])
    cutoff=identity.timestamp(p["original_study_as_of"])
    asof=identity.timestamp(p["review_as_of"])
    audit._require(identity.timestamp(q["declared_frozen_at"])<=frozen<cutoff<asof and
                   asof-cutoff<=timedelta(days=review.MAX_REVIEW_WINDOW_DAYS),
                   "invalid declared custody review chronology")
    log=_pinned_log(conn,REGISTER_ACTION,p["buyer_lock_sha256"],REGISTER_PIN,row["digest"],row["administrator"])
    audit._require(log["actor"]==row["administrator"] and seq<log["seq"],
                   "custody registration audit chronology mismatch")
    link=conn.execute("SELECT association FROM protected_federation_buyer_links WHERE lock_digest=?",
                      (row["lock_digest"],)).fetchone()
    if link:
        attach=_log(conn,"protected-replay-associated",link["association"])
        audit._require(log["seq"]<attach["seq"],"custody review registered after native attachment")
    return env,log["seq"]


def _registered(conn,lock_digest):
    if _tables(conn)!=set(TABLES):
        raise audit.AuditError("native custody review registration unavailable")
    row=conn.execute("SELECT * FROM protected_custody_review_plans WHERE lock_digest=?",
                     (audit._digest(lock_digest),)).fetchone()
    audit._require(row is not None,"independent custody review plan registration required")
    return _registration(conn,row)


def register(directory,actor,lock,expected_lock,plan,expected_plan,basis,*,confirmed=False):
    """Register an exact external review plan before native evidence attachment."""
    if confirmed is not True:
        raise access.AccessDenied("explicit custody review registration required")
    with access.db(directory) as conn:
        store._actor(conn,actor,"admin")
        reg,_=locks._registered(conn,expected_lock)
    body=_registration_body(lock,expected_lock,plan,expected_plan,reg,actor,basis)
    env=audit._seal(REG,body)
    encoded=_encode(env)
    with access.db(directory) as conn:
        store._actor(conn,actor,"admin")
        _schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        store._actor(conn,actor,"admin")
        inspect_connection(conn)
        current,_=locks._registered(conn,expected_lock)
        _same(current,reg,"buyer lock registration changed")
        audit._require(not conn.execute("SELECT 1 FROM protected_federation_buyer_links WHERE lock_digest=?",
                                       (expected_lock,)).fetchone(),"review plan must precede native attachment")
        audit._require(conn.execute("SELECT count(*) FROM protected_custody_review_plans").fetchone()[0]<
                       MAX_RECORDS,"custody review registry limit reached")
        audit._require(not conn.execute("SELECT 1 FROM protected_custody_review_plans "
                                       "WHERE lock_digest=? OR plan_digest=?",(expected_lock,expected_plan)).fetchone(),
                       "custody review plan already registered")
        conn.execute("INSERT INTO protected_custody_review_plans VALUES(?,?,?,?,?)",
                     (expected_lock,env["sha256"],expected_plan,actor["user_id"],encoded))
        access._audit(conn,actor["user_id"],REGISTER_ACTION,expected_lock)
        access._audit(conn,actor["user_id"],REGISTER_PIN,env["sha256"])
        _same(_registered(conn,expected_lock)[0],env,"custody review registration failed verification")
    return env


def _match_report(receipt,p):
    from . import oversight_native_federation_custody as native
    return native._match(receipt,p)


def _validate_summary(summary):
    p=audit._open(summary,SUMMARY,summary["sha256"])
    names=("report_sha256","buyer_lock_sha256","terminal_signed_report_sha256","review_as_of",
           "planned_sites","received_sites","site_review_state_counts","requires_governance_review",
           "site_identities_included","site_outcome_counts_included","public_release",
           "clinical_validation","decision_grade","deployment_authorized")
    audit._fields(p,names,"invalid custody review summary")
    for k in ("report_sha256","buyer_lock_sha256","terminal_signed_report_sha256"):
        audit._digest(p[k])
    identity.timestamp(p["review_as_of"])
    n=audit._integer(p["planned_sites"],2,bridge.fed.MAX_SITES)
    received=audit._integer(p["received_sites"],0,n)
    counts=audit._fields(p["site_review_state_counts"],review.STATES,"invalid custody review summary states")
    for count in counts.values():
        audit._integer(count,0,n)
    audit._require(sum(counts.values())==n and counts[review.STATES[0]]==n-received and
                   p["requires_governance_review"] is (counts[review.STATES[3]]!=n),
                   "native custody review summary counts do not reconcile")
    for k in ("site_identities_included","site_outcome_counts_included","public_release",
              "clinical_validation","decision_grade","deployment_authorized"):
        audit._require(p[k] is False,"unsupported custody review summary authority")
    return p


def _admission_body(receipt,reg,actor,report,expected_report,basis,expected_head):
    p=audit._open(report,review.REPORT,expected_report)
    _match_report(receipt,p)
    q=reg["payload"]
    for k in ("buyer_lock_sha256","review_plan_sha256","buyer_scope_sha256","buyer_plan_id",
              "federation_plan_sha256","signing_plan_sha256","original_study_as_of","review_as_of",
              "planned_sites"):
        audit._require(p[k]==q[k],"custody report differs from independently registered review plan")
    summary=review.restricted_summary(report,expected_report)
    _validate_summary(summary)
    administrator=audit._token(actor["user_id"])
    audit._require(administrator!=receipt["payload"]["owner"],"distinct custody report administrator required")
    return {"association_sha256":receipt["sha256"],"review_registration_sha256":reg["sha256"],
        "buyer_lock_sha256":q["buyer_lock_sha256"],"review_plan_sha256":q["review_plan_sha256"],
        "admitted_at_association_head_sha256":audit._digest(expected_head),
        "administrator_id":administrator,"report_sha256":expected_report,"summary":summary,
        "external_admission_basis_sha256":audit._digest(basis),
        "original_report_recomputed_at_admission":True,"external_report_stored":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False}


def _admission(conn,row,receipt,events):
    env=_decode(row["payload"])
    p=audit._open(env,ADMISSION,row["digest"])
    audit._fields(p,("association_sha256","review_registration_sha256","buyer_lock_sha256",
        "review_plan_sha256","admitted_at_association_head_sha256","administrator_id",
        "report_sha256","summary","external_admission_basis_sha256",
        "original_report_recomputed_at_admission","external_report_stored",
        "clinical_validation","decision_grade","deployment_authorized"),"invalid custody report admission")
    for k in ("association_sha256","review_registration_sha256","buyer_lock_sha256",
              "review_plan_sha256","admitted_at_association_head_sha256","report_sha256",
              "external_admission_basis_sha256"):
        audit._digest(p[k])
    audit._require(p["association_sha256"]==row["association"]==receipt["sha256"] and
                   p["buyer_lock_sha256"]==row["lock_digest"] and p["report_sha256"]==row["report_digest"] and
                   p["administrator_id"]==row["administrator"]!=receipt["payload"]["owner"],
                   "native custody admission index mismatch")
    audit._token(p["administrator_id"])
    audit._require(p["original_report_recomputed_at_admission"] is True and
                   p["external_report_stored"] is False and
                   all(p[k] is False for k in ("clinical_validation","decision_grade","deployment_authorized")),
                   "unsupported custody admission authority")
    reg,registered=_registered(conn,row["lock_digest"])
    q=reg["payload"]
    summary=_validate_summary(p["summary"])
    audit._require(p["review_registration_sha256"]==reg["sha256"] and
                   p["review_plan_sha256"]==q["review_plan_sha256"] and
                   summary["report_sha256"]==p["report_sha256"] and
                   summary["buyer_lock_sha256"]==row["lock_digest"] and
                   summary["review_as_of"]==q["review_as_of"] and summary["planned_sites"]==q["planned_sites"],
                   "custody admission differs from registered plan")
    evidence=locks._federations(receipt["payload"]["handoff"]["payload"])
    rows=[r for r in evidence if r["lock_sha256"]==row["lock_digest"]]
    audit._require(len(rows)==1 and rows[0]["terminal_signed_report_sha256"]==
                   summary["terminal_signed_report_sha256"] and rows[0]["received_sites"]==summary["received_sites"],
                   "custody admission differs from native terminal study")
    log=_pinned_log(conn,ADMIT_ACTION,row["lock_digest"],ADMIT_PIN,row["digest"],row["administrator"])
    attached=_log(conn,"protected-replay-associated",receipt["sha256"])
    audit._require(log["actor"]==row["administrator"] and registered<attached["seq"]<log["seq"],
                   "custody admission audit chronology mismatch")
    before=store.ZERO
    for event in events:
        e=event["payload"]
        event_log=_log(conn,"protected-replay-"+e["kind"],receipt["sha256"])
        if event_log["seq"]<log["seq"]:
            audit._require(e["kind"]!="withdraw","custody report admitted after withdrawal")
            before=event["sha256"]
    audit._require(before==p["admitted_at_association_head_sha256"],"custody admission head chronology mismatch")
    return env,log["seq"]


def admit(directory,actor,association,expected_association_head,
          lock,expected_lock,plan,expected_plan,recovery,expected_recovery,
          terminal_head,site_pins,statements,review_pins,report,expected_report,basis,*,confirmed=False):
    """Independently replay and store a minimal immutable report admission."""
    if confirmed is not True:
        raise access.AccessDenied("explicit custody review report admission required")
    with access.db(directory) as conn:
        store._actor(conn,actor,"admin")
        row=store._stored(conn,association)
        receipt,status,head,_=store._history(conn,row)
        reg,_=_registered(conn,expected_lock)
        audit._require(head==audit._digest(expected_association_head) and status!="withdrawn" and
                       reg["payload"]["review_plan_sha256"]==expected_plan,
                       "current association and independently registered review plan required")
    review.verify_report(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,
                         terminal_head,site_pins,statements,review_pins,report,expected_report)
    result=audit._seal(ADMISSION,_admission_body(receipt,reg,actor,report,expected_report,basis,head))
    encoded=_encode(result)
    with access.db(directory) as conn:
        conn.execute("BEGIN IMMEDIATE")
        store._actor(conn,actor,"admin")
        row=store._stored(conn,association)
        now,state,nowhead,events=store._history(conn,row)
        _same(now,receipt,"native association changed during custody report replay")
        audit._require(nowhead==head and state==status,"association head changed during report replay")
        _same(_registered(conn,expected_lock)[0],reg,"custody review registration changed")
        audit._require(not conn.execute("SELECT 1 FROM protected_custody_review_reports WHERE lock_digest=?",
                                       (expected_lock,)).fetchone(),"custody review report already admitted")
        conn.execute("INSERT INTO protected_custody_review_reports VALUES(?,?,?,?,?,?)",
                     (expected_lock,association,result["sha256"],expected_report,actor["user_id"],encoded))
        access._audit(conn,actor["user_id"],ADMIT_ACTION,expected_lock)
        access._audit(conn,actor["user_id"],ADMIT_PIN,result["sha256"])
        r=conn.execute("SELECT * FROM protected_custody_review_reports WHERE lock_digest=?",(expected_lock,)).fetchone()
        _same(_admission(conn,r,receipt,events)[0],result,"custody admission failed verification")
    return result


def _report_for(conn,receipt,events,lock_digest):
    _registered(conn,lock_digest)
    row=conn.execute("SELECT * FROM protected_custody_review_reports WHERE lock_digest=?",
                     (lock_digest,)).fetchone()
    audit._require(row is not None,"independently admitted custody report required")
    return _admission(conn,row,receipt,events)


def require_report(conn,receipt,events,lock_digest,expected_report,actor):
    env,_=_report_for(conn,receipt,events,lock_digest)
    p=env["payload"]
    audit._require(p["report_sha256"]==expected_report and
                   p["summary"]["payload"]["requires_governance_review"] is True,
                   "withdrawal requires exact admitted unresolved custody report")
    audit._require(actor["user_id"]!=receipt["payload"]["owner"] and
                   actor["user_id"]!=p["administrator_id"],
                   "withdrawal requires administrator distinct from owner and report admitter")
    return env


def _withdrawal(conn,row,receipt,events):
    from . import oversight_native_federation_custody as native
    env=_decode(row["payload"])
    p=audit._open(env,native.SCHEMA,row["digest"])
    audit._fields(p,("native_result","withdrawal_basis","withdrawal_basis_sha256",
        "custody_report_recomputed","clinical_control_changed","historical_study_changed",
        "historical_committee_snapshots_changed","clinical_validation","decision_grade",
        "deployment_authorized"),"invalid stored native custody withdrawal")
    basis=audit._open(p["withdrawal_basis"],native.BASIS,p["withdrawal_basis_sha256"])
    audit._fields(basis,("association_sha256","previous_event_head_sha256","administrator_id","reason",
        "report_sha256","summary_sha256","buyer_lock_sha256","review_plan_sha256","terminal_signed_report_sha256",
        "external_decision_basis_sha256","clinical_control_changed","clinical_validation","decision_grade",
        "deployment_authorized"),"invalid stored native custody withdrawal basis")
    for k in ("association_sha256","previous_event_head_sha256","report_sha256","summary_sha256",
              "buyer_lock_sha256","review_plan_sha256","terminal_signed_report_sha256","external_decision_basis_sha256"):
        audit._digest(basis[k])
    audit._require(basis["reason"]==native.REASON and all(basis[k] is False for k in
        ("clinical_control_changed","clinical_validation","decision_grade","deployment_authorized")),
        "unsupported custody withdrawal basis authority")
    result=p["native_result"]
    audit._fields(result,("association_sha256","event_head_sha256","association_status",
                         "decision_grade","deployment_authorized"),"invalid native custody withdrawal result")
    audit._require(result["association_sha256"]==receipt["sha256"]==row["association"] and
                   basis["association_sha256"]==receipt["sha256"] and
                   basis["buyer_lock_sha256"]==row["lock_digest"] and
                   basis["administrator_id"]==row["administrator"] and
                   result["association_status"]=="withdrawn","custody withdrawal index mismatch")
    audit._require(p["custody_report_recomputed"] is True and
                   all(p[k] is False for k in ("clinical_control_changed","historical_study_changed",
                       "historical_committee_snapshots_changed","clinical_validation","decision_grade",
                       "deployment_authorized")) and result["decision_grade"] is False and
                   result["deployment_authorized"] is False,"unsupported custody withdrawal authority")
    audit._require(bool(events),"native custody withdrawal event missing")
    terminal=events[-1]
    e=terminal["payload"]
    audit._require(e["kind"]=="withdraw" and e["reason"]==native.REASON and
                   e["actor_id"]==row["administrator"] and e["basis_sha256"]==p["withdrawal_basis_sha256"] and
                   e["previous_event_sha256"]==basis["previous_event_head_sha256"] and
                   terminal["sha256"]==result["event_head_sha256"],"native custody withdrawal event mismatch")
    admitted,admitted_seq=_report_for(conn,receipt,events,row["lock_digest"])
    a=admitted["payload"]
    audit._require(a["report_sha256"]==basis["report_sha256"] and a["summary"]["sha256"]==basis["summary_sha256"] and
                   a["review_plan_sha256"]==basis["review_plan_sha256"] and
                   a["summary"]["payload"]["terminal_signed_report_sha256"]==basis["terminal_signed_report_sha256"] and
                   a["summary"]["payload"]["requires_governance_review"] is True and
                   row["administrator"] not in (a["administrator_id"],receipt["payload"]["owner"]),
                   "native custody withdrawal differs from exact independently admitted report")
    log=_pinned_log(conn,WITHDRAW_ACTION,row["association"],WITHDRAW_PIN,row["digest"],row["administrator"])
    withdrawn=_log(conn,"protected-replay-withdraw",row["association"])
    audit._require(log["actor"]==withdrawn["actor"]==row["administrator"] and
                   admitted_seq<withdrawn["seq"]<log["seq"],"custody withdrawal audit chronology mismatch")
    return env


def record_withdrawal(conn,receipt,events,result,lock_digest,actor):
    """Called inside the canonical native withdrawal transaction after append."""
    conn.execute("INSERT INTO protected_custody_review_withdrawals VALUES(?,?,?,?,?)",
        (receipt["sha256"],lock_digest,result["sha256"],actor["user_id"],_encode(result)))
    access._audit(conn,actor["user_id"],WITHDRAW_ACTION,receipt["sha256"])
    access._audit(conn,actor["user_id"],WITHDRAW_PIN,result["sha256"])
    row=conn.execute("SELECT * FROM protected_custody_review_withdrawals WHERE association=?",
                     (receipt["sha256"],)).fetchone()
    _same(_withdrawal(conn,row,receipt,events),result,"native custody withdrawal failed persistence verification")


def association_status(conn,receipt,events):
    """Verify native metadata and return only administrative review statuses."""
    from . import oversight_native_custody_holds as holds
    evidence=locks._federations(receipt["payload"]["handoff"]["payload"])
    tables=_tables(conn)
    action_logs=locks._logs(conn,WITHDRAW_ACTION,receipt["sha256"])
    audit._require(len(action_logs)<=1,"duplicate native custody withdrawal audit")
    if not tables:
        audit._require(not action_logs,"native custody withdrawal audit exists without tables")
        for r in evidence:
            audit._require(not locks._logs(conn,REGISTER_ACTION,r["lock_sha256"]) and
                           not locks._logs(conn,ADMIT_ACTION,r["lock_sha256"]),
                           "native custody audit exists without tables")
        return holds.overlay(conn,receipt,events,[
            {"buyer_lock_sha256":r["lock_sha256"],"state":"review_not_registered",
             "summary":None,"review_registration_sha256":None,"report_admission_sha256":None}
            for r in evidence])
    audit._require(tables==set(TABLES),"partial native custody review schema")
    rows=[]
    actual_reports=conn.execute("SELECT * FROM protected_custody_review_reports WHERE association=? "
        "ORDER BY lock_digest LIMIT ?",(receipt["sha256"],MAX_RECORDS+1)).fetchall()
    by_lock={r["lock_digest"]:r for r in actual_reports}
    expected={r["lock_sha256"] for r in evidence}
    audit._require(len(actual_reports)<=MAX_RECORDS and set(by_lock)<=expected,
                   "native custody report association roster mismatch")
    for r in evidence:
        lock=r["lock_sha256"]
        reg=conn.execute("SELECT * FROM protected_custody_review_plans WHERE lock_digest=?",(lock,)).fetchone()
        record=by_lock.get(lock)
        registered=locks._logs(conn,REGISTER_ACTION,lock)
        admitted=locks._logs(conn,ADMIT_ACTION,lock)
        audit._require(bool(reg)==bool(registered) and bool(record)==bool(admitted) and
                       (record is None or reg is not None),"native custody review record missing or unindexed")
        if reg is None:
            rows.append({"buyer_lock_sha256":lock,"state":"review_not_registered",
                         "summary":None,"review_registration_sha256":None,"report_admission_sha256":None})
        else:
            reg_env,_=_registration(conn,reg)
            if record is None:
                rows.append({"buyer_lock_sha256":lock,"state":"report_not_admitted","summary":None,
                    "review_registration_sha256":reg_env["sha256"],"report_admission_sha256":None})
            else:
                env,_=_admission(conn,record,receipt,events)
                summary=env["payload"]["summary"]
                rows.append({"buyer_lock_sha256":lock,
                    "state":"unresolved_custody_review" if summary["payload"]["requires_governance_review"]
                        else "review_attestations_recorded",
                    "summary":summary,"review_registration_sha256":reg_env["sha256"],
                    "report_admission_sha256":env["sha256"]})
    withdrawal=conn.execute("SELECT * FROM protected_custody_review_withdrawals WHERE association=?",
                            (receipt["sha256"],)).fetchone()
    audit._require(bool(withdrawal)==bool(action_logs),"native custody withdrawal record missing or unindexed")
    if withdrawal:
        _withdrawal(conn,withdrawal,receipt,events)
    return holds.overlay(conn,receipt,events,rows)


def recover(directory,actor,association,expected_head):
    """Recover the exact durable withdrawal receipt after output interruption."""
    with access.db(directory) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row=store._stored(conn,association)
        store._owner_or_admin(conn,actor,row)
        receipt,status,head,events=store._history(conn,row)
        audit._require(status=="withdrawn" and head==audit._digest(expected_head),
                       "terminal custody withdrawal head required")
        audit._require(_tables(conn)==set(TABLES),"native custody withdrawal registry unavailable")
        result=conn.execute("SELECT * FROM protected_custody_review_withdrawals WHERE association=?",
                            (association,)).fetchone()
        audit._require(result is not None,"no durable evidence-linked custody withdrawal")
        env=_withdrawal(conn,result,receipt,events)
        access._audit(conn,actor["user_id"],"protected-custody-review-withdrawal-recovered",association)
        return env


def get_registration(directory,actor,lock_digest):
    with access.db(directory) as conn:
        conn.execute("BEGIN IMMEDIATE")
        store._actor(conn,actor,"admin","operator")
        reg,_=locks._registered(conn,lock_digest)
        if actor["role"]!="admin" and actor["user_id"]!=reg["payload"]["custodian_id"]:
            raise access.AccessDenied("native custody review registration unavailable")
        env,_=_registered(conn,lock_digest)
        access._audit(conn,actor["user_id"],"protected-custody-review-registration-viewed",lock_digest)
        return env


def get_report(directory,actor,association,expected_head,lock_digest):
    with access.db(directory) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row=store._stored(conn,association)
        store._owner_or_admin(conn,actor,row)
        receipt,_,head,events=store._history(conn,row)
        audit._require(head==audit._digest(expected_head),"current custody report association head required")
        env,_=_report_for(conn,receipt,events,lock_digest)
        access._audit(conn,actor["user_id"],"protected-custody-review-admission-viewed",lock_digest)
        return env


def inspect_connection(conn):
    """Complete read-only integrity inventory for backup and maintenance."""
    previous=conn.row_factory
    conn.row_factory=sqlite3.Row
    try:
        registers=_audit_ids(conn,REGISTER_ACTION)
        reports=_audit_ids(conn,ADMIT_ACTION)
        withdrawals=_audit_ids(conn,WITHDRAW_ACTION)
        reg_pins=_audit_ids(conn,REGISTER_PIN)
        report_pins=_audit_ids(conn,ADMIT_PIN)
        withdraw_pins=_audit_ids(conn,WITHDRAW_PIN)
        tables=_tables(conn)
        if not tables:
            audit._require(not any((registers,reports,withdrawals,reg_pins,report_pins,withdraw_pins)),
                           "native custody review audit exists without tables")
            rows=[]
            admitted=[]
            retired=[]
        else:
            audit._require(tables==set(TABLES),"partial native custody review schema")
            rows=conn.execute("SELECT * FROM protected_custody_review_plans ORDER BY lock_digest "
                              "LIMIT ?",(MAX_RECORDS+1,)).fetchall()
            admitted=conn.execute("SELECT * FROM protected_custody_review_reports ORDER BY lock_digest "
                                  "LIMIT ?",(MAX_RECORDS+1,)).fetchall()
            retired=conn.execute("SELECT * FROM protected_custody_review_withdrawals ORDER BY association "
                                 "LIMIT ?",(MAX_RECORDS+1,)).fetchall()
            audit._require(all(len(x)<=MAX_RECORDS for x in (rows,admitted,retired)) and
                           {r["lock_digest"] for r in rows}==registers and
                           {r["lock_digest"] for r in admitted}==reports and
                           {r["association"] for r in retired}==withdrawals and
                           {r["digest"] for r in rows}==reg_pins and
                           {r["digest"] for r in admitted}==report_pins and
                           {r["digest"] for r in retired}==withdraw_pins,
                           "custody review registry differs from audit inventory")
            for table in TABLES:
                audit._require(not conn.execute("PRAGMA foreign_key_check("+table+")").fetchone(),
                               "native custody review foreign key integrity failure")
        for row in rows:
            _registration(conn,row)
        if tables:
            associations=conn.execute("SELECT * FROM protected_replay_associations ORDER BY digest "
                                      "LIMIT ?",(MAX_RECORDS+1,)).fetchall()
            audit._require(len(associations)<=MAX_RECORDS,"native custody association inventory limit")
            for row in associations:
                store._history(conn,row)  # includes the per-association custody check
        from . import oversight_native_custody_holds as holds
        hold_inventory=holds.inspect_connection(conn)
        return audit._seal(INVENTORY,{"registration_count":len(rows),"report_count":len(admitted),
            **({"hold_inventory":hold_inventory} if hold_inventory["payload"]["event_count"] else {}),
            "withdrawal_count":len(retired),
            "registrations":[{"buyer_lock_sha256":r["lock_digest"],"registration_sha256":r["digest"]} for r in rows],
            "reports":[{"buyer_lock_sha256":r["lock_digest"],"association_sha256":r["association"],
                        "admission_sha256":r["digest"]} for r in admitted],
            "withdrawals":[{"association_sha256":r["association"],"withdrawal_sha256":r["digest"]} for r in retired],
            "eligible_for_automated_deletion":0,"external_source_packages_included":False,
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    except (sqlite3.Error,KeyError,TypeError,IndexError,AttributeError) as exc:
        raise audit.AuditError("native custody review registry unavailable") from exc
    finally:
        conn.row_factory=previous


def check_checkpoint(conn,previous,expected_previous):
    audit._open(previous,INVENTORY,expected_previous)
    current=inspect_connection(conn)
    _same(current,previous,"native custody review inventory differs from independent checkpoint")
    return current
