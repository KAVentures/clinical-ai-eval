"""Prospective signed shadow-federation to native research replay bridge.

The canonical public-key-only coordinator remains the verifier of site
receipts and terminal history. This adapter does not invent a statistical
engine, interpret clinical outcomes, execute native test suites or authorize
clinical use. It binds the exact study and independently retained terminal
history to a prospectively declared native buyer scope and replay job.
"""
from . import oversight_audit as audit
from . import oversight_change_identity as identity
from . import oversight_study_replay_bridge as physician_bridge
from . import oversight_shadow_federation as fed
from . import oversight_shadow_federation_signatures as signing
from . import oversight_shadow_federation_signed_store as signed_store
from . import oversight_institution_handoff as handoff

METHOD="signed_shadow_federation"
LOCK="protected-shadow-federation-buyer-lock/1"
REPORT="protected-shadow-federation-buyer-replay/1"
REPORT_SCHEMA=REPORT
INDEX="protected-shadow-federation-buyer-index/1"
MAX_BYTES=16*1024*1024
AUTHORITY=("clinical_validation","decision_grade","deployment_authorized")
SPEC=("frozen_at","job_id","purpose_sha256","association_basis_sha256",
      "programme_protocol_sha256","runtime_basis_sha256","source_custody_basis_sha256",
      "related_suites","scope_relationship_basis_sha256")


def _same(a,b,message):
    audit._require(audit._canonical(a)==audit._canonical(b),message)


def freeze(scope,expected_scope,plan,expected_plan,roster,expected_roster,spec):
    """Lock a single prospective research association, not clinical equivalence.

    The native target identity is separately governed; site component
    inventories can differ. The exact local scopes and version commitments
    remain in the federation protocol. This adapter does not claim that a
    site is clinically representative of the buyer's intended use.
    """
    s=physician_bridge._scope(scope,expected_scope)
    p=fed.verify_plan(plan,expected_plan)
    sp=signing.verify_plan(plan,expected_plan,roster,expected_roster)
    audit._fields(spec,SPEC,"invalid federation buyer protocol")
    at=identity.timestamp(spec["frozen_at"])
    audit._require(at>=identity.timestamp(sp["frozen_at"]) and
                   all(at<=identity.timestamp(row["enrolment"]["payload"]["start_at"])
                       for row in p["sites"]),
                   "federation buyer protocol must be frozen before all site accrual")
    allowed={r["suite"] for r in s["native_required_suites"]}
    suites=sorted(audit._token(x) for x in audit._array(spec["related_suites"],handoff.MAX_SUITES))
    audit._require(len(suites)==len(set(suites)) and set(suites)<=allowed,
                   "invalid prospective federation suite associations")
    fields={k:audit._digest(spec[k]) for k in SPEC if k.endswith("_sha256")}
    result=audit._seal(LOCK,{
        "scope":scope,"scope_sha256":expected_scope,
        "federation_plan":plan,"federation_plan_sha256":expected_plan,
        "signing_plan":roster,"signing_plan_sha256":expected_roster,
        "frozen_at":spec["frozen_at"],"job_id":audit._token(spec["job_id"]),
        "related_suites":suites,**fields,
        "source_mode":p["common_declared_contract"]["mode"],
        "as_of":p["as_of"],"planned_sites":len(p["sites"]),
        "trusted_preregistration_time_verified":False,
        "site_scope_equivalence_verified":False,
        "target_runtime_identity_verified":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    audit._require(len(audit._canonical(result))<=MAX_BYTES,"federation buyer lock exceeds size limit")
    return result


def verify_lock(lock,expected_lock):
    audit._require(len(audit._canonical(lock))<=MAX_BYTES,"federation buyer lock exceeds size limit")
    p=audit._open(lock,LOCK,expected_lock)
    rebuilt=freeze(p["scope"],p["scope_sha256"],p["federation_plan"],p["federation_plan_sha256"],
        p["signing_plan"],p["signing_plan_sha256"],{k:p[k] for k in SPEC})
    _same(rebuilt,lock,"federation buyer lock does not reproduce")
    return p


def mapping(lock,expected_lock):
    p=verify_lock(lock,expected_lock)
    return [{"job_id":p["job_id"],"related_suites":p["related_suites"],
             "association_basis_sha256":p["association_basis_sha256"]}]


def job(lock,expected_lock):
    p=verify_lock(lock,expected_lock)
    return {"job_id":p["job_id"],"method_id":METHOD,"purpose_sha256":p["purpose_sha256"],
            "scope_basis_sha256":p["scope_sha256"],"depends_on":[]}


def freeze_batch(lock,expected_lock):
    """Create the canonical replay batch with this exact prospective job."""
    from . import oversight_replay_batch as batch
    p=verify_lock(lock,expected_lock)
    return batch.freeze({"batch_id":p["job_id"],
        "programme_protocol_sha256":p["programme_protocol_sha256"],
        "runtime_basis_sha256":p["runtime_basis_sha256"],
        "source_custody_basis_sha256":p["source_custody_basis_sha256"],
        "jobs":[job(lock,expected_lock)],"research_only":True})


def _terminal(lock,expected_lock,recovery,expected_recovery,expected_head,independent_pins):
    p=verify_lock(lock,expected_lock)
    audit._require(len(audit._canonical(recovery))<=signed_store.shared.MAX_JOURNAL_BYTES,
                   "federation recovery exceeds byte limit")
    # The canonical verifier replays all events, signatures, independent pins,
    # and final report. No original site MAC keys or private signing seeds.
    state=signed_store.verify_backup(
        p["federation_plan"],p["federation_plan_sha256"],p["signing_plan"],
        p["signing_plan_sha256"],expected_head,independent_pins,recovery,expected_recovery)
    signed_report=state.final["report"]
    original=signed_report["payload"]["aggregate"]["payload"]
    audit._require(original["asymmetric_site_signatures_verified"] is True and
                   original["received_receipt_macs_verified"] is False,
                   "signed federation authentication provenance differs")
    audit._require(original["planned_sites"]==p["planned_sites"] and original["as_of"]==p["as_of"],
                   "terminal federation report differs from frozen roster or cutoff")
    return p,state,signed_report,original


def analyze(lock,expected_lock,recovery,expected_recovery,expected_head,independent_pins):
    """Recompute a terminal signed federation and retain only metadata.

    Site-specific counts and logical outcome bounds remain in restricted
    original recovery material. The result retains exact report commitments
    and the partition of site release states, including missing sites.
    These are SITE counts, not patient counts or measures of safety.
    """
    p,state,original,aggregate=_terminal(lock,expected_lock,recovery,expected_recovery,
                                         expected_head,independent_pins)
    s=p["scope"]["payload"]
    return audit._seal(REPORT,{
        "lock_sha256":expected_lock,"buyer_scope_sha256":p["scope_sha256"],
        "buyer_plan_id":s["buyer_plan_id"],"target_identity_sha256":s["target_identity_sha256"],
        "job_id":p["job_id"],"purpose_sha256":p["purpose_sha256"],
        "association_basis_sha256":p["association_basis_sha256"],
        "programme_protocol_sha256":p["programme_protocol_sha256"],
        "runtime_basis_sha256":p["runtime_basis_sha256"],
        "source_custody_basis_sha256":p["source_custody_basis_sha256"],
        "scope_relationship_basis_sha256":p["scope_relationship_basis_sha256"],
        "related_suites":p["related_suites"],
        "federation_plan_sha256":p["federation_plan_sha256"],
        "signing_plan_sha256":p["signing_plan_sha256"],
        "recovery_sha256":expected_recovery,"final_head_sha256":expected_head,
        "terminal_signed_report_sha256":original["sha256"],
        "terminal_checkpoint_sha256":state.checkpoint()["sha256"],
        "as_of":p["as_of"],"source_mode":p["source_mode"],
        "planned_sites":aggregate["planned_sites"],"received_sites":aggregate["received_sites"],
        "site_state_counts":aggregate["site_state_counts"],
        "terminal_history_recomputed":True,"received_site_signatures_reverified":True,
        "original_local_site_data_independently_replayed":False,
        "site_key_ownership_independently_verified":False,
        "clinical_scope_equivalence_verified":False,
        "trusted_preregistration_time_verified":False,
        "site_outcome_counts_included":False,"site_identities_included":False,
        "pooled_patient_or_episode_denominator":None,"pooled_risk_estimate":None,
        "canonical_requirement_satisfied":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False})


def verify_report(lock,expected_lock,recovery,expected_recovery,expected_head,independent_pins,
                  report,expected_report):
    audit._open(report,REPORT,expected_report)
    _same(analyze(lock,expected_lock,recovery,expected_recovery,expected_head,independent_pins),
          report,"federation buyer replay report does not reproduce")
    return True


def build(lock,expected_lock,recovery,expected_recovery,expected_head,independent_pins):
    """Create a native-compatible restricted research replay package.

    No native user or browser is asked to reenter any report or site count.
    The original terminal report is reconstructed by the canonical analyzer.
    """
    from . import oversight_replay_batch as batch
    from . import oversight_replay_package as replay
    p=verify_lock(lock,expected_lock)
    args={"lock":lock,"expected_lock":expected_lock,"recovery":recovery,
          "expected_recovery":expected_recovery,"expected_head":expected_head,
          "independent_pins":independent_pins}
    expected=analyze(**args)
    plan=freeze_batch(lock,expected_lock)
    inputs=batch.prepare_inputs(plan,plan["sha256"],[
        {"job_id":p["job_id"],"arguments":args,"pending_reason_sha256":None}])
    package=replay.build(plan,plan["sha256"],inputs,inputs["sha256"])
    result=package["payload"]["report"]["payload"]["job_results"]
    audit._require(len(result)==1 and result[0]["status"]=="recomputed",
                   "federation replay did not produce its exact terminal result")
    _same(result[0]["result"],expected,"federation result differs from original terminal replay")
    return package


def _validate_metadata(p):
    """Validate only the narrow manager-facing administrative count projection."""
    n=audit._integer(p["planned_sites"],2,fed.MAX_SITES)
    received=audit._integer(p["received_sites"],0,n)
    counts=audit._fields(p["site_state_counts"],("not_received",*fed.RELEASE_STATES),
                         "unexpected federation release state")
    for value in counts.values():
        audit._integer(value,0,n)
    audit._require(sum(counts.values())==n and counts["not_received"]==n-received,
                   "federation site state inventory does not reconcile")
    audit._require(p["source_mode"] in ("synthetic_rehearsal","approved_shadow_research"),
                   "invalid federation source mode")
    identity.timestamp(p["as_of"])
    for k in ("terminal_history_recomputed","received_site_signatures_reverified"):
        audit._require(p[k] is True,"terminal signature replay required")
    for k in (*AUTHORITY,"canonical_requirement_satisfied","site_outcome_counts_included",
              "site_identities_included","original_local_site_data_independently_replayed",
              "site_key_ownership_independently_verified","clinical_scope_equivalence_verified",
              "trusted_preregistration_time_verified"):
        audit._require(p[k] is False,"unsupported federation evidence authority")
    audit._require(p["pooled_patient_or_episode_denominator"] is None and p["pooled_risk_estimate"] is None,
                   "federation cannot supply pooled risk evidence")
    return p


def native_index(package,binding,rows,custody_basis_sha256):
    """Attach metadata only from an already exactly replayed native package.

    This helper is called after the canonical package verifier has run.
    Incomplete or invalid signed-federation jobs remain explicit in the
    offline batch, but cannot be attached as verified federation provenance.
    Reverification rebuilds this index from the exact same package pin.
    """
    p=package["payload"]
    plan=p["plan"]["payload"]
    jobs={r["job_id"]:r for r in p["report"]["payload"]["job_results"]}
    selected=[r for r in rows if r["method_id"]==METHOD]
    if not selected:
        return None
    indexes=[]
    for row in selected:
        result=jobs[row["job_id"]]
        audit._require(result["status"]=="recomputed" and result["result"] is not None,
                       "verified terminal federation required for native attachment")
        payload=_validate_metadata(audit._open(result["result"],REPORT,result["result_sha256"]))
        audit._require(payload["buyer_scope_sha256"]==binding["sha256"] and
                       payload["buyer_plan_id"]==binding["payload"]["buyer_plan_id"] and
                       payload["target_identity_sha256"]==binding["payload"]["target_identity_sha256"],
                       "federation report differs from prospectively locked native scope")
        for key in ("job_id","purpose_sha256","association_basis_sha256","related_suites"):
            _same(payload[key],row[key],"federation report differs from prospectively locked job mapping")
        for key in ("programme_protocol_sha256","runtime_basis_sha256","source_custody_basis_sha256"):
            audit._require(payload[key]==plan[key],"federation report differs from prospective batch basis")
        audit._require(payload["source_custody_basis_sha256"]==custody_basis_sha256,
                       "federation native custody differs from prospective basis")
        keys=("job_id","lock_sha256","federation_plan_sha256","signing_plan_sha256",
              "recovery_sha256","final_head_sha256","terminal_signed_report_sha256",
              "terminal_checkpoint_sha256","as_of","source_mode","planned_sites",
              "received_sites","site_state_counts","scope_relationship_basis_sha256")
        indexes.append({k:payload[k] for k in keys})
    return audit._seal(INDEX,{
        "buyer_scope_sha256":binding["sha256"],"package_sha256":package["sha256"],
        "federations":sorted(indexes,key=lambda r:r["job_id"]),
        "terminal_signatures_replayed_on_attachment":True,
        "site_outcome_counts_stored":False,"site_identities_stored":False,
        "clinical_scope_equivalence_verified":False,"canonical_requirement_satisfied":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
