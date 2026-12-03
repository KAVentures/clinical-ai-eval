"""Disposable offline acceptance of the complete signed federation custody lifecycle.

This executes the original local shadow journal, signed federation,
selective delivery, native buyer, account, committee, custody and backup
services, not mock result documents. Every clinical input is synthetic.
No model/API call, real patient data, clinical authority, hospital IT
approval, trusted timestamp or external identity verification is involved.

The temporary workspace and source directories are destroyed at exit.
Only an allowlisted software acceptance receipt is returned. The native
audit clock and randomized disposable passwords mean that an independent
execution is not a bytewise reproduction of a prior receipt.
"""
import argparse
from collections import Counter
import hashlib
from pathlib import Path
import secrets
import sys
import tempfile

from . import buyer_agent as buyer, buyer_plan, intake
from . import institution_access as access
from . import institution_backup as backup
from . import oversight_audit as audit
from . import oversight_change_identity as identity
from . import oversight_shadow_protocol as shadow
from . import oversight_shadow_ledger as ledger
from . import oversight_shadow_report as shadow_report
from . import oversight_shadow_store as local_store
from . import oversight_shadow_federation as federation
from . import oversight_shadow_federation_signatures as signing
from . import oversight_shadow_federation_signed_store as signed_store
from . import oversight_federation_replay_bridge as bridge
from . import oversight_federation_custody_review as review
from . import oversight_federation_custody_delivery as delivery
from . import oversight_native_federation_lock as locks
from . import oversight_native_custody_registry as registry
from . import oversight_native_federation_custody as custody
from . import oversight_institution_store as native
from . import oversight_institution_inventory as native_inventory
from . import oversight_institution_web as web
from . import oversight_committee_release as committee
from . import oversight_agent_metadata as agent
from . import oversight_replay_io as io

SCHEMA="protected-federation-custody-acceptance/1"
PRESETS=("complete","missing_and_revoked","source_discrepancy","missing_review")
SITE_NAMES=("site-a","site-b","site-c")
FROZEN="2026-01-01T12:00:00Z"
START="2026-01-02T00:00:00Z"
PREDICTED="2026-01-02T00:00:10Z"
EVENT_AT="2026-01-02T00:30:00Z"
OUTCOME_THROUGH="2026-01-02T01:00:00Z"
SOURCE_AT="2026-01-02T01:10:00Z"
REFERENCE_AT="2026-01-02T01:20:00Z"
FEED_AT="2026-01-03T00:00:00Z"
CUTOFF="2026-01-03T02:00:00Z"
REVIEW_AT="2026-01-03T03:00:00Z"
REVIEW_CUTOFF="2026-01-04T00:00:00Z"
SOURCE_ROLE,KEY_ROLE=review.ROLES

# Different source frames ensure the receipt pathway exercises released,
# suppressed and unreconciled outputs. These are deliberately arbitrary
# synthetic labels, not estimates of clinical event prevalence.
LABELS={
    "site-a":("event","event","non_event","non_event",None,None),
    "site-b":("event","non_event","non_event","non_event"),
    "site-c":("event","event","non_event","non_event"),
}
EXPECTED_RELEASE={
    "site-a":"released_registered_frame",
    "site-b":"suppressed_small_cells",
    "site-c":"withheld_unreconciled_frame",
}
CHECK_IDS=(
    "native-current-buyer-plan","native-protocol-registration-prior-to-attachment",
    "local-original-shadow-journals-replayed","fixed-site-roster-and-release-states",
    "terminal-coordinator-recovered","original-site-signatures-reverified",
    "invalid-original-signature-or-pin-rejected","buyer-package-exact-replay",
    "native-custodian-isolation","independent-administrator-acknowledgement",
    "committee-initial-explicit-publication","selective-delivery-proof",
    "selective-delivery-excludes-other-receipts","local-source-review-identical-to-full-replay",
    "missing-or-adverse-review-roster-retained","independent-native-report-admission",
    "duplicate-report-admission-rejected","unresolved-or-favorable-sharing-semantics",
    "native-current-supplementary-projection","agent-current-metadata-projection",
    "browser-restricted-review-status","no-clinical-requirement-promotion",
    "distinct-withdrawal-administrator-or-favorable-rejection",
    "terminal-or-preserved-native-association-state","original-research-history-unchanged",
    "durable-native-receipt-recovery-or-absence","native-custody-inventory-checkpoint",
    "native-workspace-backup-and-restore","restored-session-revocation",
    "restored-independent-inventory-equality","restored-native-view-equality",
    "restored-evidence-linked-receipt-or-absence","no-clinical-deployment-authority",
)


def _d(*parts):
    return hashlib.sha256(("synthetic-federation-acceptance/1:"+
                           ":".join(parts)).encode("ascii")).hexdigest()


def _check(checks,key,condition):
    audit._require(key in CHECK_IDS and key not in checks,"invalid synthetic acceptance check")
    audit._require(condition is True,"synthetic federation acceptance failed: "+key)
    checks.append(key)


def _rejected(call):
    try:
        call()
    except (ValueError,RuntimeError,FileExistsError):
        return True
    return False


def _head(events):
    return events[-1]["sha256"] if events else ledger.GENESIS


def _raw(site,kind,role,recorded,data):
    return {"site_id":site,"kind":kind,"actor_id":site+"-"+role,
            "recorded_at":recorded,"data":data}


def _site_plan(site):
    """Prepare complete locked local protocols before any synthetic accrual."""
    native_site="native-"+site
    scope=_d(site,"scope")
    snapshot=identity.freeze({"snapshot_id":"fixture-"+site,"scope_sha256":scope,
        "observed_at":"2026-01-01T00:00:00Z","observer_id":"fixture-observer",
        "components":[{"role":role,"state":"observed",
            "content_sha256":_d(site,"component",role),"source_sha256":_d(site,"source",role)}
            for role in sorted(identity.ROLES)]})
    locked=shadow.freeze(snapshot,snapshot["sha256"],{
        "study_id":"fixture-"+site,"mode":"synthetic_rehearsal","scope_sha256":scope,
        "endpoint_id":"synthetic-harm","endpoint_definition_sha256":_d("endpoint"),
        "reference_protocol_sha256":_d("reference-protocol"),
        "governance_sha256":_d(site,"governance"),"noninterference_protocol_sha256":_d("noninterference"),
        "linkage_protocol_sha256":_d("linkage"),"independent_unit_protocol_sha256":_d("unit"),
        "start_at":START,"window_days":1,"windows":1,"outcome_horizon_seconds":3600,
        "outcome_grace_seconds":3600,"prediction_deadline_seconds":60,"feed_grace_seconds":3600,
        "prediction_projection_mode":"binary_screen","prediction_projection_protocol_sha256":_d("projection"),
        "sites":[{"site_id":native_site,"site_scope_sha256":_d(site,"site-scope"),
            "population_sha256":_d(site,"population"),"governance_sha256":_d(site,"site-governance"),
            "roster_protocol_sha256":_d(site,"roster"),"feed_protocol_sha256":_d(site,"feed"),
            "actors":{role:native_site+"-"+role for role in shadow.SITE_ROLES},
            "window_expected_exposures":[len(LABELS[site])]}],
        "shadow_no_influence_attested":True})
    ctx=(snapshot,snapshot["sha256"],locked,locked["sha256"])
    # These deterministic values are strictly synthetic test keys. They
    # MUST NOT be reused for a real institution or real review.
    mac=_d(site,"mac-key")
    seed=_d(site,"site-signing-seed")
    enrolment=federation.enrol(*ctx,site,federation.key_commitment(mac),_d(site,"scope-basis"))
    return {"site":site,"native_site":native_site,"context":ctx,"mac":mac,"seed":seed,
            "enrolment":enrolment}


def _units(site):
    return [_d(site,"episode",str(i)) for i in range(len(LABELS[site]))]


def _event_prefix(item):
    site=item["site"]
    local=item["native_site"]
    ctx=item["context"]
    units=_units(site)
    events=[]

    def append(kind,role,when,data):
        event=ledger.append(*ctx,events,_head(events),_raw(local,kind,role,when,data))
        events.append(event)
        return event["sha256"]

    for i,unit in enumerate(units):
        append("exposure","exposure_custodian",START,{"episode_key":unit,
            "patient_group_key":_d(site,"patient",str(i)),"exposure_source_sha256":_d(unit,"exposure"),
            "exposed_at":START,"eligibility_sha256":_d(unit,"eligibility"),
            "observed_snapshot_sha256":ctx[1]})
    for i,unit in enumerate(units):
        append("prediction","prediction_custodian",PREDICTED,{"episode_key":unit,
            "status":"available","predicted_at":PREDICTED,"output_sha256":_d(unit,"prediction"),
            "provenance_sha256":_d(unit,"provenance"),"observed_snapshot_sha256":ctx[1],
            "screen_category":"flag" if i%2==0 else "clear","risk_score_bp":8000 if i%2==0 else 1000,
            "not_delivered_to_care_team_attested":True})
    sources={}
    for unit in units:
        sources[unit]=append("outcome_source","outcome_custodian",SOURCE_AT,{
            "episode_key":unit,"status":"complete_horizon","linkage":"verified_by_custodian",
            "source_sha256":_d(unit,"outcome"),"linkage_basis_sha256":_d(unit,"linkage"),
            "observed_through":OUTCOME_THROUGH,"source_available_at":SOURCE_AT,
            "prior_source_event_sha256":None})
    for unit,label in zip(units,LABELS[site]):
        if label is None:
            continue
        for role in ("primary_a","primary_b"):
            append("primary",role,REFERENCE_AT,{"episode_key":unit,
                "outcome_source_event_sha256":sources[unit],"label":label,
                "reference_basis_sha256":_d(unit,role),"endpoint_event_at":EVENT_AT if label=="event" else None,
                "blinded_attested":True})
    reported=units if site!="site-c" else [*units[:-1],_d(site,"mismatched-feed-unit")]
    append("feed_reconciliation","feed_reconciler",FEED_AT,{"window_index":0,"state":"complete_attested",
        "source_expected_exposures":len(units),"source_sha256":_d(site,"feed-evidence"),
        "prior_reconciliation_sha256":None,"roster_basis_sha256":
            shadow_report.roster_commitment(ctx[3],local,0,reported)})
    return events


def _write_site(directory,item):
    """Run the actual transactional source journal and verify its exact prefix."""
    ctx=item["context"]
    events=_event_prefix(item)
    path=directory/(item["site"]+".sqlite")
    genesis=local_store.initialize(path,*ctx)
    raw=[{k:e["payload"][k] for k in ("kind","site_id","actor_id","recorded_at","data")}
         for e in events]
    committed=local_store.append_batch(path,*ctx,genesis["payload"]["head_sha256"],raw)
    head=committed["payload"]["head_sha256"]
    audit._require(head==_head(events),"synthetic local committed head differs from canonical prefix")
    package=local_store.export(path,*ctx,head)
    return {**item,"head":head,"package":package}


def _native_workspace(directory):
    buyer.init(directory,"Synthetic federation acceptance","Decision support","ED","SE")
    buyer.add_vendor(directory,"fixture","Synthetic vendor")
    actors={}
    passwords={}
    tokens={}
    for name,role in (("operator","operator"),("other","operator"),("admin","admin"),
                      ("admin2","admin"),("reader","reviewer")):
        passwords[name]=secrets.token_urlsafe(32)
        access.provision(directory,name,role,passwords[name])
        tokens[name]=access.login(directory,name,passwords[name])
        actors[name]=access.session(directory,tokens[name])
    plan=buyer_plan.preview(directory,{"vendor_id":"fixture","target_name":"Synthetic target",
        "target_version":"fixture-1","profiles":["clinician_decision_support"],
        "answers":{q:"Synthetic approved scope fixture for "+q for q in intake.INTAKE_QUESTIONS}})
    return actors,passwords,tokens,plan["plan_id"]


def _protocols(scope,sites):
    plan=federation.freeze({"federation_id":"synthetic-federation","frozen_at":FROZEN,
        "as_of":CUTOFF,"governance_basis_sha256":_d("federation-governance"),
        "release_basis_sha256":_d("release"),"minimum_cell_count":2,
        "sites":[{"enrolment":s["enrolment"],"enrolment_sha256":s["enrolment"]["sha256"]}
                 for s in sites.values()]})
    roster=signing.freeze(plan,plan["sha256"],{"frozen_at":FROZEN,
        "key_governance_sha256":_d("key-governance"),
        "site_public_keys":{site:signing.public_key(item["seed"]) for site,item in sites.items()}})
    lock=bridge.freeze(scope,scope["sha256"],plan,plan["sha256"],roster,roster["sha256"],{
        "frozen_at":FROZEN,"job_id":"federation-acceptance","purpose_sha256":_d("purpose"),
        "association_basis_sha256":_d("association"),"programme_protocol_sha256":_d("programme"),
        "runtime_basis_sha256":_d("runtime"),"source_custody_basis_sha256":_d("custody"),
        "scope_relationship_basis_sha256":_d("scope-relationship"),
        "related_suites":[scope["payload"]["native_required_suites"][0]["suite"]]})
    reviewer_seeds={site:{role:_d(site,"reviewer",role) for role in review.ROLES}
                    for site in SITE_NAMES}
    review_plan=review.freeze(lock,lock["sha256"],{"frozen_at":FROZEN,"review_as_of":REVIEW_CUTOFF,
        "review_governance_sha256":_d("review-governance"),
        "reviewer_roster":{site:{role:{"public_key_hex":signing.public_key(seed),
            "role_basis_sha256":_d(site,role,"basis")} for role,seed in roles.items()}
            for site,roles in reviewer_seeds.items()}})
    return plan,roster,lock,review_plan,reviewer_seeds


def _signed_terminal(directory,sites,plan,roster,preset,checks):
    ctx=(plan,plan["sha256"],roster,roster["sha256"])
    received=[s for s in SITE_NAMES if not (preset=="missing_and_revoked" and s=="site-b")]
    pins=dict.fromkeys(SITE_NAMES)
    original={}
    journal=directory/"coordinator.sqlite"
    head=signed_store.initialize(journal,*ctx)["payload"]["head_sha256"]
    for site in received:
        s=sites[site]
        signed=signing.prepare(*ctx,site,*s["context"],s["package"],s["package"]["sha256"],
            s["head"],s["mac"],s["seed"],confirmed=True)
        pin={"signed_sha256":signed["sha256"],
            "receipt_sha256":signed["payload"]["statement"]["site_receipt_sha256"]}
        pins[site]=pin
        original[site]=signed
        audit._require(signing.verify_local(*ctx,site,*s["context"],s["package"],s["package"]["sha256"],
            s["head"],s["mac"],signed,pin["signed_sha256"],pin["receipt_sha256"]),
            "synthetic local exact replay failed")
        head=signed_store.admit(journal,*ctx,head,site,signed,pin["signed_sha256"],pin["receipt_sha256"],
                               confirmed=True)["payload"]["head_sha256"]
    _check(checks,"local-original-shadow-journals-replayed",True)
    terminal=signed_store.finalize(journal,*ctx,head,pins,confirmed=True)
    head=terminal["payload"]["checkpoint"]["payload"]["head_sha256"]
    report=terminal["payload"]["report"]
    aggregate=report["payload"]["aggregate"]["payload"]
    expected={s:EXPECTED_RELEASE[s] if s in received else "not_received" for s in SITE_NAMES}
    _check(checks,"fixed-site-roster-and-release-states",
        {r["federation_site"]:r["release_state"] for r in aggregate["site_results"]}==expected and
        aggregate["pooled_risk_estimate"] is None and aggregate["pooled_patient_or_episode_denominator"] is None)
    recovery=signed_store.backup(journal,*ctx,head,pins)
    restored=signed_store.restore_new(directory/"coordinator-restored.sqlite",*ctx,head,pins,
                                      recovery,recovery["sha256"])
    _check(checks,"terminal-coordinator-recovered",restored==terminal)
    _check(checks,"original-site-signatures-reverified",
        signing.verify_report(*ctx,original,pins,report,report["sha256"]) and
        report["payload"]["received_site_signatures_verified"] is True)
    changed={s:dict(p) if p is not None else None for s,p in pins.items()}
    changed["site-a"]["signed_sha256"]=_d("invalid-pin")
    _check(checks,"invalid-original-signature-or-pin-rejected",
           _rejected(lambda:signing.aggregate(*ctx,original,changed)))
    return recovery,head,pins,terminal


def _review_statements(ctx,sites,seeds,preset,checks):
    """Selective delivery at each site, full reaggregation centrally."""
    lock,lock_pin,plan,plan_pin,recovery,recovery_pin,head,site_pins=ctx
    anchor=delivery.anchor(*ctx)
    audit._require(delivery.verify_anchor(*ctx,anchor,anchor["sha256"]),"synthetic anchor replay failed")
    statements={site:dict.fromkeys(review.ROLES) for site in SITE_NAMES}
    proof_ok=True
    isolated=True
    source_equal=True
    for site in SITE_NAMES:
        if site_pins[site] is None:
            continue
        item=sites[site]
        packet=delivery.prepare_delivery(*ctx,anchor,anchor["sha256"],site,confirmed=True)
        local=(*ctx[:4],anchor,anchor["sha256"],packet,packet["sha256"],site)
        verification=delivery.verify_delivery(*local)["payload"]
        proof_ok=proof_ok and verification["merkle_inclusion_verified_under_pinned_anchor"] and \
            verification["original_site_signature_verified"] and not verification["full_terminal_history_replayed_locally"]
        text=audit._canonical(packet)
        isolated=isolated and all(pin["signed_sha256"].encode("ascii") not in text and
            pin["receipt_sha256"].encode("ascii") not in text for other,pin in site_pins.items()
            if other!=site and pin is not None)
        isolated=isolated and not packet["payload"]["other_site_receipts_included"] and \
            not packet["payload"]["full_recovery_included"]
        source_finding="local_replay_discrepancy" if preset=="source_discrepancy" and site=="site-c" else None
        if source_finding:
            statements[site][SOURCE_ROLE]=delivery.prepare_finding(*local,SOURCE_ROLE,source_finding,
                REVIEW_AT,_d(site,"source-discrepancy"),seeds[site][SOURCE_ROLE],confirmed=True)
        elif not (preset=="missing_and_revoked" and site=="site-c"):
            material=(*item["context"],item["package"],item["package"]["sha256"],
                      item["head"],item["mac"],seeds[site][SOURCE_ROLE])
            source=delivery.prepare_local_replay(*local,REVIEW_AT,_d(site,"source-review"),*material,
                                                confirmed=True)
            full=review.prepare_local_replay(*ctx,site,REVIEW_AT,_d(site,"source-review"),*material,
                                             confirmed=True)
            source_equal=source_equal and source==full
            statements[site][SOURCE_ROLE]=source
        if preset=="missing_review" and site=="site-c":
            continue
        finding="key_revoked" if preset=="missing_and_revoked" and site=="site-c" else "no_known_key_concern"
        statements[site][KEY_ROLE]=delivery.prepare_finding(*local,KEY_ROLE,finding,
            REVIEW_AT,_d(site,"key-review"),seeds[site][KEY_ROLE],confirmed=True)
    _check(checks,"selective-delivery-proof",proof_ok)
    _check(checks,"selective-delivery-excludes-other-receipts",isolated)
    _check(checks,"local-source-review-identical-to-full-replay",source_equal)
    pins={site:{role:statement["sha256"] if statement else None for role,statement in rows.items()}
          for site,rows in statements.items()}
    result=review.analyze(*ctx,statements,pins)
    audit._require(review.verify_report(*ctx,statements,pins,result,result["sha256"]),
                   "synthetic exact custody review verification failed")
    expected={k:0 for k in review.STATES}
    expected[review.STATES[3]]=3
    if preset=="missing_and_revoked":
        expected={review.STATES[0]:1,review.STATES[1]:0,review.STATES[2]:1,review.STATES[3]:1}
    elif preset=="source_discrepancy":
        expected={review.STATES[0]:0,review.STATES[1]:0,review.STATES[2]:1,review.STATES[3]:2}
    elif preset=="missing_review":
        expected={review.STATES[0]:0,review.STATES[1]:1,review.STATES[2]:0,review.STATES[3]:2}
    _check(checks,"missing-or-adverse-review-roster-retained",
        result["payload"]["site_review_state_counts"]==expected and
        result["payload"]["requires_governance_review"] is (preset!="complete"))
    return statements,pins,result


def _committee_row(directory,pin):
    with access.db(directory) as conn:
        return next(r for r in committee.committee_inventory(directory,conn,{"fixture"})
                    if r["release_sha256"]==pin)


def _inventory(directory):
    with access.db(directory) as conn:
        return {"custody":registry.inspect_connection(conn),
                "associations":native_inventory.inspect_connection(conn),
                "federation":locks.inspect_connection(conn),
                "committee":committee.inspect_connection(conn)}


def _native_view(directory,actors,plan_id):
    return native.overview(directory,actors["operator"],plan_id)["payload"]


def _exercise(tmp,preset,checks):
    directory=tmp/"workspace"
    source=tmp/"synthetic-source"
    source.mkdir(mode=0o700)
    actors,passwords,tokens,plan_id=_native_workspace(directory)
    target=_d("native-target")
    scope=native.scope(directory,actors["operator"],plan_id,target)
    initial=_native_view(directory,actors,plan_id)
    _check(checks,"native-current-buyer-plan",initial["native_plan_current"] and initial["associations"]==[])
    sites={site:_site_plan(site) for site in SITE_NAMES}
    plan,roster,lock,review_plan,reviewer_seeds=_protocols(scope,sites)
    buyer_reg=locks.register(directory,actors["operator"],lock,lock["sha256"],
                             _d("buyer-registration"),confirmed=True)
    registered=registry.register(directory,actors["admin"],lock,lock["sha256"],review_plan,
                                 review_plan["sha256"],_d("review-registration"),confirmed=True)
    _check(checks,"native-protocol-registration-prior-to-attachment",
        registered["payload"]["buyer_registration_sha256"]==buyer_reg["sha256"] and
        registered["payload"]["registered_before_native_attachment"] is True and
        registered["payload"]["external_preregistration_verified"] is False)
    sites={site:_write_site(source,item) for site,item in sites.items()}
    recovery,terminal_head,site_pins,terminal=_signed_terminal(source,sites,plan,roster,preset,checks)
    args=(lock,lock["sha256"],recovery,recovery["sha256"],terminal_head,site_pins)
    package=bridge.build(*args)
    result=bridge.analyze(*args)
    _check(checks,"buyer-package-exact-replay",
        package["payload"]["report"]["payload"]["job_results"][0]["result"]==result and
        result["payload"]["terminal_signed_report_sha256"]==terminal["payload"]["report"]["sha256"])
    attached=native.attach(directory,actors["operator"],plan_id,target,package,package["sha256"],
                           bridge.mapping(lock,lock["sha256"]),_d("custody"),confirmed=True)
    association=attached["association_sha256"]
    _check(checks,"native-custodian-isolation",
        native.overview(directory,actors["other"],plan_id)["payload"]["associations"]==[] and
        _rejected(lambda:native.history(directory,actors["other"],association,native.ZERO)))
    ack=native.acknowledge(directory,actors["admin"],association,native.ZERO,package,
                           package["sha256"],_d("acknowledgement"),confirmed=True)
    head=ack["event_head_sha256"]
    current=_native_view(directory,actors,plan_id)
    _check(checks,"independent-administrator-acknowledgement",
        current["associations"][0]["association_status"]=="acknowledged_metadata_only" and
        current["associations"][0]["federation_custody_reviews"][0]["state"]=="report_not_admitted")
    release=committee.publish(directory,actors["admin"],plan_id,association,head,_d("committee"),confirmed=True)
    release_pin=release["release_sha256"]
    _check(checks,"committee-initial-explicit-publication",_committee_row(directory,release_pin)["state"]=="current")
    ctx=(lock,lock["sha256"],review_plan,review_plan["sha256"],recovery,recovery["sha256"],
         terminal_head,site_pins)
    statements,review_pins,report=_review_statements(ctx,sites,reviewer_seeds,preset,checks)
    material=(*ctx,statements,review_pins,report,report["sha256"])
    admission=registry.admit(directory,actors["admin"],association,head,*material,
                             _d("admission"),confirmed=True)
    _check(checks,"independent-native-report-admission",
        admission["payload"]["report_sha256"]==report["sha256"] and
        admission["payload"]["review_registration_sha256"]==registered["sha256"] and
        registry.get_report(directory,actors["operator"],association,head,lock["sha256"])==admission)
    _check(checks,"duplicate-report-admission-rejected",
        _rejected(lambda:registry.admit(directory,actors["admin2"],association,head,*material,
                                        _d("duplicate"),confirmed=True)))
    unresolved=preset!="complete"
    post=_native_view(directory,actors,plan_id)
    projected=_committee_row(directory,release_pin)
    _check(checks,"unresolved-or-favorable-sharing-semantics",
        projected["state"]==("unavailable" if unresolved else "current") and
        (projected["projection"] is None)==unresolved)
    _check(checks,"native-current-supplementary-projection",
        any(r["supplementary_research_jobs"] for r in post["native_suites"]) is (not unresolved))
    _check(checks,"agent-current-metadata-projection",
        agent.aggregate(directory,"operator")["current_acknowledged_jobs"]==(0 if unresolved else 1))
    rendered=web.render(directory,actors["operator"],plan_id).decode("utf-8")
    expected_state="unresolved custody review" if unresolved else "review attestations recorded"
    _check(checks,"browser-restricted-review-status",
        expected_state in rendered and "signature_hex" not in rendered and "registered_episodes" not in rendered and
        "patient_group_key" not in rendered and "public_key_hex" not in rendered)
    _check(checks,"no-clinical-requirement-promotion",
        post["native_required_but_not_run"]==initial["native_required_but_not_run"] and
        all(r["canonical_requirement_satisfied"] is False for r in post["native_suites"]))
    if unresolved:
        _check(checks,"distinct-withdrawal-administrator-or-favorable-rejection",
            _rejected(lambda:custody.withdraw(directory,actors["admin"],association,head,*material,
                                             _d("invalid-withdraw"),confirmed=True)))
        withdrawn=custody.withdraw(directory,actors["admin2"],association,head,*material,
                                   _d("decision"),confirmed=True)
        head=withdrawn["payload"]["native_result"]["event_head_sha256"]
        audit._require(custody.verify_withdrawal(directory,actors["operator"],association,head,
            withdrawn,withdrawn["sha256"],*material)["payload"]["exact_withdrawal_reproduced"],
            "synthetic exact withdrawal verification failed")
        recovered=registry.recover(directory,actors["operator"],association,head)
        _check(checks,"durable-native-receipt-recovery-or-absence",recovered==withdrawn)
    else:
        _check(checks,"distinct-withdrawal-administrator-or-favorable-rejection",
            _rejected(lambda:custody.withdraw(directory,actors["admin2"],association,head,*material,
                                             _d("invalid-favorable-withdraw"),confirmed=True)))
        withdrawn=None
        _check(checks,"durable-native-receipt-recovery-or-absence",
            _rejected(lambda:registry.recover(directory,actors["operator"],association,head)))
    final_view=_native_view(directory,actors,plan_id)
    expected_status="withdrawn" if unresolved else "acknowledged_metadata_only"
    _check(checks,"terminal-or-preserved-native-association-state",
        final_view["associations"][0]["association_status"]==expected_status and
        _committee_row(directory,release_pin)["state"]==("association_withdrawn" if unresolved else "current"))
    _check(checks,"original-research-history-unchanged",
        bridge.analyze(*args)==result and review.analyze(*ctx,statements,review_pins)==report and
        native.history(directory,actors["operator"],association,head)["payload"]["association"]["payload"][
            "package_sha256"]==package["sha256"])
    before=_inventory(directory)
    _check(checks,"native-custody-inventory-checkpoint",
        before["custody"]["payload"]["registration_count"]==1 and
        before["custody"]["payload"]["report_count"]==1 and
        before["custody"]["payload"]["withdrawal_count"]==int(unresolved))
    # No live worker or server is running. Deliberately retain one
    # disposable, valid session credential in the stopped-workspace
    # backup to exercise restoration's actual session revocation.
    for name,token in tokens.items():
        if name!="operator":
            access.logout(directory,token)
    old_token=tokens["operator"]
    audit._require(access.session(directory,old_token)["user_id"]=="operator",
                   "synthetic pre-backup session unexpectedly invalid")
    backup_path=tmp/"backup"
    manifest=backup.create(directory,backup_path,services_stopped=True)
    restored=tmp/"restored"
    restoration=backup.restore(backup_path,restored,services_stopped=True)
    _check(checks,"native-workspace-backup-and-restore",
        restoration["restored"] is True and restoration["backup_id"]==manifest["backup_id"])
    _check(checks,"restored-session-revocation",
        restoration["sessions_revoked"] is True and _rejected(lambda:access.session(restored,old_token)) and
        access.session(directory,old_token)["user_id"]=="operator")
    access.logout(directory,old_token)
    after=_inventory(restored)
    _check(checks,"restored-independent-inventory-equality",after==before)
    with access.db(restored) as conn:
        audit._require(registry.check_checkpoint(conn,before["custody"],before["custody"]["sha256"])==
                       after["custody"],"synthetic restored custody checkpoint mismatch")
    new_token=access.login(restored,"operator",passwords["operator"])
    actor=access.session(restored,new_token)
    restored_view=native.overview(restored,actor,plan_id)["payload"]
    _check(checks,"restored-native-view-equality",
        restored_view["associations"]==final_view["associations"] and
        restored_view["native_suites"]==final_view["native_suites"])
    if unresolved:
        restored_result=registry.recover(restored,actor,association,head)
        matched=restored_result==withdrawn
    else:
        matched=_rejected(lambda:registry.recover(restored,actor,association,head))
    _check(checks,"restored-evidence-linked-receipt-or-absence",matched)
    access.logout(restored,new_token)
    _check(checks,"no-clinical-deployment-authority",
        all(p["clinical_validation"] is False and p["deployment_authorized"] is False
            for p in (result["payload"],report["payload"],admission["payload"],final_view,
                      before["custody"]["payload"])))
    return {"site_release_counts":dict(sorted(Counter(
        r["release_state"] for r in terminal["payload"]["report"]["payload"]["aggregate"]["payload"]["site_results"]).items())),
        "custody_review_state_counts":report["payload"]["site_review_state_counts"],
        "native_final_association_state":expected_status,"native_withdrawal_performed":unresolved,
        "native_registrations":before["custody"]["payload"]["registration_count"],
        "native_report_admissions":before["custody"]["payload"]["report_count"],
        "native_withdrawals":before["custody"]["payload"]["withdrawal_count"]}


def run(preset="missing_and_revoked"):
    """Execute every check in a private disposable synthetic workspace."""
    audit._require(isinstance(preset,str) and preset in PRESETS,"unsupported federation acceptance preset")
    checks=[]
    with tempfile.TemporaryDirectory(prefix="protected-federation-acceptance-") as directory:
        summary=_exercise(Path(directory),preset,checks)
    audit._require(set(checks)==set(CHECK_IDS) and len(checks)==len(CHECK_IDS),
                   "synthetic federation acceptance check inventory differs")
    result=audit._seal(SCHEMA,{"preset":preset,"fixture_kind":"synthetic_disposable_native_workspace",
        "checks":[{"check_id":key,"passed":True} for key in CHECK_IDS],
        "all_checks_passed":True,**summary,"native_accounts_and_database_exercised":True,
        "native_router_mounted_and_http_tested":False,"actual_hospital_it_acceptance":False,
        "trusted_external_time_verified":False,"real_clinical_data_used":False,
        "network_model_execution_performed":False,"bytewise_deterministic_replay_claimed":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    validate_receipt(result,result["sha256"])
    return result


def validate_receipt(receipt,expected_receipt):
    """Verify only the restricted receipt structure and digest, not a fresh run."""
    p=audit._open(receipt,SCHEMA,expected_receipt)
    audit._fields(p,("preset","fixture_kind","checks","all_checks_passed","site_release_counts",
        "custody_review_state_counts","native_final_association_state","native_withdrawal_performed",
        "native_registrations","native_report_admissions","native_withdrawals",
        "native_accounts_and_database_exercised","native_router_mounted_and_http_tested",
        "actual_hospital_it_acceptance","trusted_external_time_verified","real_clinical_data_used",
        "network_model_execution_performed","bytewise_deterministic_replay_claimed",
        "clinical_validation","decision_grade","deployment_authorized"),"invalid synthetic acceptance receipt")
    audit._require(p["preset"] in PRESETS and p["fixture_kind"]=="synthetic_disposable_native_workspace",
                   "invalid synthetic acceptance scope")
    _expected=[{"check_id":key,"passed":True} for key in CHECK_IDS]
    audit._require(audit._canonical(p["checks"])==audit._canonical(_expected) and
                   p["all_checks_passed"] is True and p["native_accounts_and_database_exercised"] is True,
                   "incomplete synthetic acceptance check inventory")
    for key in ("native_router_mounted_and_http_tested","actual_hospital_it_acceptance",
                "trusted_external_time_verified","real_clinical_data_used","network_model_execution_performed",
                "bytewise_deterministic_replay_claimed","clinical_validation","decision_grade","deployment_authorized"):
        audit._require(p[key] is False,"unsupported synthetic acceptance authority")
    release=p["site_release_counts"]
    counts=audit._fields(p["custody_review_state_counts"],review.STATES,"invalid synthetic review states")
    for count in counts.values():
        audit._integer(count,0,3)
    expected_release=dict(Counter(EXPECTED_RELEASE.values()))
    if p["preset"]=="missing_and_revoked":
        del expected_release[EXPECTED_RELEASE["site-b"]]
        expected_release["not_received"]=1
    expected_counts={key:0 for key in review.STATES}
    expected_counts[review.STATES[3]]=3
    if p["preset"]=="missing_and_revoked":
        expected_counts={review.STATES[0]:1,review.STATES[1]:0,review.STATES[2]:1,review.STATES[3]:1}
    elif p["preset"]=="source_discrepancy":
        expected_counts={review.STATES[0]:0,review.STATES[1]:0,review.STATES[2]:1,review.STATES[3]:2}
    elif p["preset"]=="missing_review":
        expected_counts={review.STATES[0]:0,review.STATES[1]:1,review.STATES[2]:0,review.STATES[3]:2}
    audit._require(isinstance(release,dict) and
        all(type(v) is int and 1<=v<=3 for v in release.values()) and release==expected_release and
        counts==expected_counts,"synthetic site count inventory differs")
    unresolved=p["preset"]!="complete"
    audit._require(p["native_withdrawal_performed"] is unresolved and
                   p["native_final_association_state"]==("withdrawn" if unresolved else "acknowledged_metadata_only") and
                   audit._integer(p["native_registrations"],1,1)==1 and
                   audit._integer(p["native_report_admissions"],1,1)==1 and
                   audit._integer(p["native_withdrawals"],0,1)==int(unresolved) and
                   (counts[review.STATES[3]]!=3) is unresolved,"invalid synthetic native state")
    return p


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preset",choices=PRESETS,default="missing_and_revoked")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        audit._require(not args.output.exists() and not args.output.is_symlink(),
                       "new acceptance output required")
        result=run(args.preset)
        io.write(args.output,result)
        print(result["sha256"])
        return 0
    except (ValueError,RuntimeError,OSError,TypeError,KeyError,AttributeError,ArithmeticError,RecursionError):
        print("Synthetic federation acceptance failed. Inspect local test logs; no clinical conclusion.",file=sys.stderr)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
