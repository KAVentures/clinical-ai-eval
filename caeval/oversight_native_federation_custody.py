"""Authorized native action on independently reviewed federation evidence.

The original native association and terminal withdrawal event remain the
authoritative persisted state. No second clinical claim or approval engine,
no automated decision or live deployment control is introduced. An
administrator can withdraw the exact supplementary association after
replaying the restricted signed custody report. The original report and
source evidence must be separately retained under approved custody.
"""
from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_institution_store as store
from . import oversight_native_federation_lock as registration
from . import oversight_federation_custody_review as review
from . import oversight_native_custody_registry as registry

SCHEMA="protected-native-federation-custody-withdrawal/1"
BASIS="protected-native-federation-custody-withdrawal-basis/1"
REASON="source_custody_uncertain"


def _match(receipt,p):
    metadata=receipt["payload"]["handoff"]["payload"]
    audit._require(metadata["buyer_plan_id"]==p["buyer_plan_id"] and
                   metadata["scope_binding"]["sha256"]==p["buyer_scope_sha256"],
                   "custody review buyer scope differs from native association")
    rows=[r for r in registration._federations(metadata)
          if r["lock_sha256"]==p["buyer_lock_sha256"]]
    audit._require(len(rows)==1,"custody review does not identify a unique native federation")
    r=rows[0]
    pairs=(("federation_plan_sha256","federation_plan_sha256"),
           ("signing_plan_sha256","signing_plan_sha256"),
           ("recovery_sha256","terminal_recovery_sha256"),
           ("final_head_sha256","terminal_head_sha256"),
           ("terminal_signed_report_sha256","terminal_signed_report_sha256"),
           ("as_of","original_study_as_of"),
           ("planned_sites","planned_sites"),("received_sites","received_sites"))
    for left,right in pairs:
        audit._require(r[left]==p[right],"custody review differs from exact native terminal evidence")
    return r


def _basis(receipt,expected_head,actor,report,expected_report,decision_basis):
    p=audit._open(report,review.REPORT,expected_report)
    _match(receipt,p)
    audit._require(p["requires_governance_review"] is True,
                   "custody report has no unresolved review status")
    summary=review.restricted_summary(report,expected_report)
    return audit._seal(BASIS,{
        "association_sha256":receipt["sha256"],"previous_event_head_sha256":expected_head,
        "administrator_id":audit._token(actor["user_id"]),"reason":REASON,
        "report_sha256":expected_report,"summary_sha256":summary["sha256"],
        "buyer_lock_sha256":p["buyer_lock_sha256"],"review_plan_sha256":p["review_plan_sha256"],
        "terminal_signed_report_sha256":p["terminal_signed_report_sha256"],
        "external_decision_basis_sha256":audit._digest(decision_basis),
        "clinical_control_changed":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False})


def withdraw(directory,actor,association,expected_association_head,
             lock,expected_lock,plan,expected_plan,recovery,expected_recovery,
             expected_terminal_head,site_pins,statements,review_pins,
             report,expected_report,decision_basis,*,confirmed=False):
    """Explicit, independent administrator withdrawal using original review evidence.

    The report can contain either adverse findings or missing reviews. An
    administrator must decide that withdrawal is appropriate and retain
    their external decision basis. Only this supplementary association
    changes; prior committee snapshots and original studies remain immutable.
    The original scope may be stale; withdrawal must still remain possible.
    """
    if confirmed is not True:
        raise access.AccessDenied("explicit custody evidence withdrawal required")
    with access.db(directory) as conn:
        store._actor(conn,actor,"admin")
        row=store._stored(conn,association)
        receipt,status,head,events=store._history(conn,row)
        audit._require(actor["user_id"]!=row["owner"],"distinct administrator withdrawal required")
        audit._require(head==audit._digest(expected_association_head) and status!="withdrawn",
                       "current nonwithdrawn association head required")
        admission=registry.require_report(conn,receipt,events,expected_lock,expected_report,actor)
    # Full expensive replay outside the mutation transaction.
    review.verify_report(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,
        expected_terminal_head,site_pins,statements,review_pins,report,expected_report)
    basis=_basis(receipt,expected_association_head,actor,report,expected_report,decision_basis)
    with access.db(directory) as conn:
        conn.execute("BEGIN IMMEDIATE")
        store._actor(conn,actor,"admin")
        row=store._stored(conn,association)
        latest,latest_status,latest_head,latest_events=store._history(conn,row)
        audit._require(latest==receipt and latest_status==status and latest_head==head and
                       actor["user_id"]!=row["owner"],"native association changed during custody replay")
        audit._require(registry.require_report(conn,latest,latest_events,expected_lock,expected_report,actor)
                       ==admission,"native custody admission changed during replay")
        result=store._append(conn,actor,row,head,"withdraw",REASON,basis["sha256"])
        envelope=audit._seal(SCHEMA,{
            "native_result":result,"withdrawal_basis":basis,"withdrawal_basis_sha256":basis["sha256"],
            "custody_report_recomputed":True,"clinical_control_changed":False,
            "historical_study_changed":False,"historical_committee_snapshots_changed":False,
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
        updated=store._stored(conn,association)
        _,_,_,events=store._history(conn,updated)
        registry.record_withdrawal(conn,receipt,events,envelope,expected_lock,actor)
    return envelope


def verify_withdrawal(directory,actor,association,expected_head,withdrawal,expected_withdrawal,
                      lock,expected_lock,plan,expected_plan,recovery,expected_recovery,
                      expected_terminal_head,site_pins,statements,review_pins,report,expected_report):
    """Reconstruct exact native withdrawal provenance without changing state."""
    with access.db(directory) as conn:
        store._actor(conn,actor,"admin","operator")
        row=store._stored(conn,association)
        store._owner_or_admin(conn,actor,row)
        receipt,state,head,events=store._history(conn,row)
        audit._require(state=="withdrawn" and head==audit._digest(expected_head),
                       "terminal withdrawal head required")
        record=conn.execute("SELECT * FROM protected_custody_review_withdrawals WHERE association=?",
                            (association,)).fetchone() if registry._tables(conn)==set(registry.TABLES) else None
        audit._require(record is not None,"durable custody withdrawal receipt unavailable")
        audit._require(registry._withdrawal(conn,record,receipt,events)==withdrawal,
                       "withdrawal differs from durable native record")
    review.verify_report(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,
        expected_terminal_head,site_pins,statements,review_pins,report,expected_report)
    p=audit._open(withdrawal,SCHEMA,expected_withdrawal)
    basis=audit._open(p["withdrawal_basis"],BASIS,p["withdrawal_basis_sha256"])
    terminal=events[-1]["payload"]
    audit._require(terminal["kind"]=="withdraw" and terminal["reason"]==REASON and
                   terminal["basis_sha256"]==p["withdrawal_basis_sha256"],
                   "native withdrawal differs from custody basis")
    rebuilt=_basis(receipt,terminal["previous_event_sha256"],{"user_id":terminal["actor_id"]},
                   report,expected_report,basis["external_decision_basis_sha256"])
    audit._require(audit._canonical(rebuilt)==audit._canonical(p["withdrawal_basis"]),
                   "native custody withdrawal basis does not reproduce")
    audit._require(terminal["actor_id"]!=receipt["payload"]["owner"],
                   "custody withdrawal was not recorded by a distinct administrator")
    expected=audit._seal(SCHEMA,{
        "native_result":{"association_sha256":association,"event_head_sha256":expected_head,
                         "association_status":"withdrawn","decision_grade":False,
                         "deployment_authorized":False},
        "withdrawal_basis":rebuilt,"withdrawal_basis_sha256":rebuilt["sha256"],
        "custody_report_recomputed":True,"clinical_control_changed":False,
        "historical_study_changed":False,"historical_committee_snapshots_changed":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    audit._require(audit._canonical(expected)==audit._canonical(withdrawal),
                   "native custody withdrawal receipt does not reproduce")
    with access.db(directory) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row=store._stored(conn,association)
        store._owner_or_admin(conn,actor,row)
        current,current_state,current_head,_=store._history(conn,row)
        audit._require(current==receipt and current_state==state and current_head==head,
                       "native withdrawal changed during custody reverification")
        access._audit(conn,actor["user_id"],"protected-federation-custody-withdrawal-reverified",association)
    return audit._seal("protected-native-federation-custody-withdrawal-verification/1",{
        "association_sha256":association,"event_head_sha256":expected_head,
        "withdrawal_sha256":expected_withdrawal,"report_sha256":expected_report,
        "exact_withdrawal_reproduced":True,"association_state_changed":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
