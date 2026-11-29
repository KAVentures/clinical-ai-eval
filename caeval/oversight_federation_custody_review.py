"""Independent, post-release custody review of a signed shadow federation.

The original terminal study is immutable. A distinct local replay auditor
and a distinct signing-key governance reviewer each provide separately
pinned signed statements for each received site. The reviewers use
prospectively pinned public keys, never share the original site's private
signing seed, and never export raw case or journal material.

A successful signed review is an attestation, not a certificate of
institutional identity, key noncompromise, trusted time, source truth,
clinical independence or clinical validity. Missing and adverse findings
remain visible; no automatic authorization or live operational control.
"""
from collections import Counter
from datetime import timedelta

from . import oversight_audit as audit
from . import oversight_change_identity as identity
from . import oversight_shadow_federation as fed
from . import oversight_shadow_federation_signatures as signing
from . import oversight_federation_replay_bridge as bridge

PLAN="protected-federation-custody-review-plan/1"
STATEMENT="protected-federation-custody-statement/1"
REPORT="protected-federation-custody-review-report/1"
DOMAIN=b"protected-federation-custody-review-statement/1\x00"
ROLES=("local_replay_auditor","site_key_governance_reviewer")
SOURCE_FINDINGS=("exact_local_replay_checked","local_replay_discrepancy",
                 "local_source_unavailable","independence_uncertain")
KEY_FINDINGS=("no_known_key_concern","key_status_unknown","suspected_key_compromise",
              "confirmed_key_compromise","key_revoked","key_ownership_disputed")
FINDINGS={ROLES[0]:SOURCE_FINDINGS,ROLES[1]:KEY_FINDINGS}
FAVORABLE={ROLES[0]:SOURCE_FINDINGS[0],ROLES[1]:KEY_FINDINGS[0]}
STATES=("site_receipt_not_received","review_missing","adverse_or_unresolved_review",
        "two_favorable_attestations")
MAX_BYTES=4*1024*1024
MAX_REVIEW_WINDOW_DAYS=366
AUTHORITY=("clinical_validation","decision_grade","deployment_authorized")
FALSE_CLAIMS=("trusted_timestamp_verified","reviewer_identity_independently_verified",
              "actual_reviewer_independence_verified","source_truth_independently_verified",
              "actual_key_noncompromise_verified",*AUTHORITY)


def _same(a,b,message):
    audit._require(audit._canonical(a)==audit._canonical(b),message)


def _bounded(value):
    audit._require(len(audit._canonical(value))<=MAX_BYTES,"custody review document exceeds limit")


def _role(role):
    audit._require(isinstance(role,str) and role in ROLES,"unknown independent custody review role")
    return role


def _find(role,finding):
    audit._require(isinstance(finding,str) and finding in FINDINGS[_role(role)],
                   "unknown custody review finding")
    return finding


def _roster(p):
    return {r["federation_site"]:r["reviewers"] for r in p["site_reviewers"]}


def freeze(lock,expected_lock,spec):
    """Freeze a review roster before the first local accrual.

    All keys must be distinct across reviewers, roles and original site
    signing keys. Key separation is only a technical requirement, not
    evidence of separate persons or organizational independence.
    """
    b=bridge.verify_lock(lock,expected_lock)
    p=fed.verify_plan(b["federation_plan"],b["federation_plan_sha256"])
    sp=signing.verify_plan(b["federation_plan"],b["federation_plan_sha256"],
                          b["signing_plan"],b["signing_plan_sha256"])
    audit._fields(spec,("frozen_at","review_as_of","review_governance_sha256",
                        "reviewer_roster"),"invalid independent custody review protocol")
    freeze_time=identity.timestamp(spec["frozen_at"])
    cutoff=identity.timestamp(spec["review_as_of"])
    original_cutoff=identity.timestamp(b["as_of"])
    audit._require(freeze_time>=identity.timestamp(b["frozen_at"]) and
        all(freeze_time<=identity.timestamp(row["enrolment"]["payload"]["start_at"])
            for row in p["sites"]),"custody review protocol must precede all accrual")
    audit._require(original_cutoff<cutoff<=original_cutoff+timedelta(days=MAX_REVIEW_WINDOW_DAYS),
                   "custody review cutoff outside locked review window")
    sites=fed._sites(p)
    audit._fields(spec["reviewer_roster"],sites,"complete prospective custody reviewer roster required")
    _,public,_,_=signing._backend()
    seen={r["key_id"] for r in sp["site_public_keys"]}
    rows=[]
    for site,reviewers in sorted(spec["reviewer_roster"].items()):
        audit._fields(reviewers,ROLES,"exactly two independent custody roles required per site")
        keys={}
        for role in ROLES:
            row=reviewers[role]
            audit._fields(row,("public_key_hex","role_basis_sha256"),"invalid custody reviewer key record")
            key=audit._digest(row["public_key_hex"])
            public.from_public_bytes(bytes.fromhex(key))
            kid=signing.key_id(key)
            audit._require(kid not in seen,"custody reviewer key reused across roles or original sites")
            seen.add(kid)
            keys[role]={"public_key_hex":key,"key_id":kid,
                        "role_basis_sha256":audit._digest(row["role_basis_sha256"])}
        rows.append({"federation_site":site,"reviewers":keys})
    result=audit._seal(PLAN,{"buyer_lock_sha256":expected_lock,
        "federation_plan_sha256":b["federation_plan_sha256"],
        "signing_plan_sha256":b["signing_plan_sha256"],"frozen_at":spec["frozen_at"],
        "original_study_as_of":b["as_of"],"review_as_of":spec["review_as_of"],
        "review_governance_sha256":audit._digest(spec["review_governance_sha256"]),
        "site_reviewers":rows,"algorithm":signing.ALGORITHM,
        "independent_keys_required":True,"public_release":False,
        **{k:False for k in FALSE_CLAIMS}})
    _bounded(result)
    return result


def verify_plan(lock,expected_lock,plan,expected_plan):
    _bounded(plan)
    p=audit._open(plan,PLAN,expected_plan)
    rows=audit._array(p["site_reviewers"],fed.MAX_SITES,2)
    roster={}
    for row in rows:
        audit._fields(row,("federation_site","reviewers"),"invalid custody roster row")
        site=audit._token(row["federation_site"])
        audit._require(site not in roster,"duplicate custody roster site")
        audit._fields(row["reviewers"],ROLES,"invalid custody review roles")
        roster[site]={role:{k:row["reviewers"][role][k] for k in
                           ("public_key_hex","role_basis_sha256")} for role in ROLES}
    rebuilt=freeze(lock,expected_lock,{"frozen_at":p["frozen_at"],"review_as_of":p["review_as_of"],
        "review_governance_sha256":p["review_governance_sha256"],"reviewer_roster":roster})
    _same(rebuilt,plan,"custody review plan does not reproduce")
    return p


def _terminal(lock,expected_lock,recovery,expected_recovery,expected_head,site_pins):
    return bridge._terminal(lock,expected_lock,recovery,expected_recovery,expected_head,site_pins)


def _context(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,expected_head,site_pins):
    p=verify_plan(lock,expected_lock,plan,expected_plan)
    b,state,signed_report,aggregate=_terminal(lock,expected_lock,recovery,expected_recovery,
                                             expected_head,site_pins)
    audit._require(set(_roster(p))==set(state.sites),"review roster differs from terminal study")
    return p,b,state,signed_report,aggregate


def _statement_body(p,expected_plan,b,state,report,expected_recovery,expected_head,
                    site,role,finding,observed_at,basis):
    role=_role(role)
    finding=_find(role,finding)
    site=audit._token(site)
    roster=_roster(p)
    audit._require(site in roster and site in state.receipts,"custody review requires an admitted site receipt")
    return _body_for_receipt(p,expected_plan,report["sha256"],expected_recovery,expected_head,
                             site,role,finding,observed_at,basis,state.receipts[site],state.pins[site])


def _body_for_receipt(p,expected_plan,terminal_report_sha256,expected_recovery,expected_head,
                      site,role,finding,observed_at,basis,signed_receipt,pin):
    """Common statement contract for full and selective delivery workflows."""
    role=_role(role)
    finding=_find(role,finding)
    site=audit._token(site)
    roster=_roster(p)
    audit._require(site in roster,"unknown independent custody reviewer site")
    audit._fields(pin,("signed_sha256","receipt_sha256"),"original receipt pin pair required")
    reviewer=roster[site][role]
    original=signed_receipt["payload"]["statement"]
    audit._require(original["federation_site"]==site and
                   signed_receipt["sha256"]==audit._digest(pin["signed_sha256"]) and
                   original["site_receipt_sha256"]==audit._digest(pin["receipt_sha256"]),
                   "custody review statement differs from original signed receipt")
    at=identity.timestamp(observed_at)
    audit._require(identity.timestamp(p["original_study_as_of"])<=at<=identity.timestamp(p["review_as_of"]),
                   "custody review observation outside locked review window")
    local_check=role==ROLES[0] and finding==FAVORABLE[ROLES[0]]
    return {"review_plan_sha256":expected_plan,"buyer_lock_sha256":p["buyer_lock_sha256"],
        "federation_plan_sha256":p["federation_plan_sha256"],
        "signing_plan_sha256":p["signing_plan_sha256"],
        "terminal_recovery_sha256":audit._digest(expected_recovery),
        "terminal_head_sha256":audit._digest(expected_head),"terminal_signed_report_sha256":audit._digest(terminal_report_sha256),
        "federation_site":site,"review_role":role,"reviewer_key_id":reviewer["key_id"],
        "reviewer_role_basis_sha256":reviewer["role_basis_sha256"],
        "original_site_signing_key_id":original["key_id"],
        "signed_site_receipt_sha256":pin["signed_sha256"],"site_receipt_sha256":pin["receipt_sha256"],
        "observed_at":observed_at,"finding":finding,"external_review_basis_sha256":audit._digest(basis),
        "local_replay_attested":local_check,"algorithm":signing.ALGORITHM,"public_release":False,
        **{k:False for k in FALSE_CLAIMS}}


def _sign(body,seed,p):
    role=body["review_role"]
    site=body["federation_site"]
    audit._require(signing.public_key(seed)==_roster(p)[site][role]["public_key_hex"],
                   "reviewer seed differs from frozen independent public key")
    private,_,_,_=signing._backend()
    key=private.from_private_bytes(bytes.fromhex(audit._digest(seed)))
    return audit._seal(STATEMENT,{"body":body,
        "signature_hex":key.sign(DOMAIN+audit._canonical(body)).hex()})


def prepare_local_replay(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,
                         expected_head,site_pins,site,observed_at,basis,
                         snapshot,expected_snapshot,protocol,expected_protocol,
                         local_package,expected_local_package,expected_local_head,
                         local_mac_key,reviewer_seed,*,confirmed=False):
    """Positive source-review statement requires exact independent local replay.

    Run ONLY at the approved site with original private source access.
    The local replay verifier checks the original journal against all
    independent source pins and the exact admitted signed site receipt.
    The resulting statement contains neither source material nor keys.
    """
    audit._require(confirmed is True,"explicit independent local replay attestation required")
    p,b,state,report,_=_context(lock,expected_lock,plan,expected_plan,recovery,
                              expected_recovery,expected_head,site_pins)
    body=_statement_body(p,expected_plan,b,state,report,expected_recovery,expected_head,
                        site,ROLES[0],FAVORABLE[ROLES[0]],observed_at,basis)
    audit._require(audit._digest(local_mac_key)!=audit._digest(reviewer_seed),
                   "independent reviewer seed must differ from local MAC key")
    pins=state.pins[site]
    signing.verify_local(b["federation_plan"],b["federation_plan_sha256"],
        b["signing_plan"],b["signing_plan_sha256"],site,
        snapshot,expected_snapshot,protocol,expected_protocol,local_package,
        expected_local_package,expected_local_head,local_mac_key,
        state.receipts[site],pins["signed_sha256"],pins["receipt_sha256"])
    return _sign(body,reviewer_seed,p)


def prepare_finding(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,
                    expected_head,site_pins,site,role,finding,observed_at,basis,
                    reviewer_seed,*,confirmed=False):
    """Sign an external governance finding or adverse/unavailable source finding.

    A favorable source replay statement cannot use this generic path.
    Key-governance findings are explicitly human attestations about
    external evidence; no claim of automatic certificate or revocation
    checking is made.
    """
    audit._require(confirmed is True,"explicit independent custody finding required")
    audit._require(not (role==ROLES[0] and finding==FAVORABLE[ROLES[0]]),
                   "favorable source finding requires exact local replay")
    p,b,state,report,_=_context(lock,expected_lock,plan,expected_plan,recovery,
                              expected_recovery,expected_head,site_pins)
    body=_statement_body(p,expected_plan,b,state,report,expected_recovery,expected_head,
                        site,role,finding,observed_at,basis)
    return _sign(body,reviewer_seed,p)


def _verify_statement(p,expected_plan,b,state,report,expected_recovery,expected_head,
                      site,role,value,pin):
    envelope=audit._open(value,STATEMENT,audit._digest(pin))
    audit._fields(envelope,("body","signature_hex"),"invalid signed custody statement")
    sig=envelope["signature_hex"]
    audit._require(isinstance(sig,str) and signing.SIGNATURE.fullmatch(sig),
                   "invalid custody statement signature encoding")
    body=envelope["body"]
    expected=_statement_body(p,expected_plan,b,state,report,expected_recovery,expected_head,
        site,role,body["finding"],body["observed_at"],body["external_review_basis_sha256"])
    _same(expected,body,"custody statement differs from exact terminal study or reviewer role")
    _,public,_,invalid=signing._backend()
    key=public.from_public_bytes(bytes.fromhex(_roster(p)[site][role]["public_key_hex"]))
    try:
        key.verify(bytes.fromhex(sig),DOMAIN+audit._canonical(body))
    except invalid as exc:
        raise audit.AuditError("invalid independent custody reviewer signature") from exc
    return body


def _review_rows(p,b,state,terminal,expected_plan,expected_recovery,expected_head,statements,pins):
    roster=_roster(p)
    audit._fields(pins,roster,"complete independent custody pin roster required")
    audit._fields(statements,roster,"complete custody statement roster required")
    _bounded(statements)
    rows=[]
    for site in sorted(roster):
        audit._fields(pins[site],ROLES,"complete independent review role pins required")
        audit._fields(statements[site],ROLES,"complete independent review roles required")
        received=site in state.receipts
        role_rows=[]
        for role in ROLES:
            pin=pins[site][role]
            value=statements[site][role]
            audit._require((pin is None)==(value is None),"custody statement differs from independent pin roster")
            audit._require(received or pin is None,"cannot review a nonreceived site receipt")
            if pin is None:
                role_rows.append({"role":role,"statement_sha256":None,"finding":None,
                                  "observed_at":None,"external_review_basis_sha256":None})
                continue
            body=_verify_statement(p,expected_plan,b,state,terminal,expected_recovery,expected_head,
                                   site,role,value,pin)
            role_rows.append({"role":role,"statement_sha256":pin,"finding":body["finding"],
                "observed_at":body["observed_at"],"external_review_basis_sha256":body["external_review_basis_sha256"]})
        # Adverse evidence takes precedence over missingness. Missing and
        # adverse role findings are still individually visible.
        if not received:
            status=STATES[0]
        elif any(r["finding"] is not None and r["finding"]!=FAVORABLE[r["role"]] for r in role_rows):
            status=STATES[2]
        elif any(r["finding"] is None for r in role_rows):
            status=STATES[1]
        else:
            status=STATES[3]
        rows.append({"federation_site":site,"review_state":status,
                     "received_site_receipt":received,"roles":role_rows})
    return rows


def analyze(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,expected_head,
            site_pins,statements,independent_review_pins):
    """Verify all review statements and retain every missing or adverse finding.

    Review has its own fixed as-of, independent of the original outcome
    analysis cutoff. Neither earlier study results nor the evidence
    journal are rewritten. The report never republishes site outcome
    counts, estimates risk, or authorizes a clinical action.
    """
    p,b,state,terminal,aggregate=_context(lock,expected_lock,plan,expected_plan,recovery,
                                         expected_recovery,expected_head,site_pins)
    rows=_review_rows(p,b,state,terminal,expected_plan,expected_recovery,expected_head,
                     statements,independent_review_pins)
    counts=Counter(r["review_state"] for r in rows)
    received=aggregate["received_sites"]
    n=len(rows)
    favorable=counts[STATES[3]]
    concerns=counts[STATES[2]]
    missing=counts[STATES[1]]
    audit._require(received==favorable+concerns+missing and n-received==counts[STATES[0]],
                   "custody review state partition mismatch")
    signed_count=sum(r["statement_sha256"] is not None for row in rows for r in row["roles"])
    result=audit._seal(REPORT,{
        "buyer_lock_sha256":expected_lock,"buyer_scope_sha256":b["scope_sha256"],
        "buyer_plan_id":b["scope"]["payload"]["buyer_plan_id"],
        "review_plan_sha256":expected_plan,"federation_plan_sha256":b["federation_plan_sha256"],
        "signing_plan_sha256":b["signing_plan_sha256"],"terminal_recovery_sha256":expected_recovery,
        "terminal_head_sha256":expected_head,"terminal_signed_report_sha256":terminal["sha256"],
        "original_study_as_of":b["as_of"],"review_as_of":p["review_as_of"],
        "planned_sites":n,"received_sites":received,"signed_statement_count":signed_count,
        "site_review_state_counts":{k:counts[k] for k in STATES},
        "site_reviews":rows,"received_review_signatures_verified":True,
        "all_planned_sites_have_two_favorable_attestations":favorable==n,
        "requires_governance_review":favorable!=n,
        "original_study_rewritten":False,"site_outcome_counts_included":False,
        "pooled_risk_estimate":None,"public_release":False,
        **{k:False for k in FALSE_CLAIMS}})
    _bounded(result)
    return result


def verify_report(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,expected_head,
                  site_pins,statements,independent_review_pins,report,expected_report):
    _bounded(report)
    audit._open(report,REPORT,expected_report)
    _same(analyze(lock,expected_lock,plan,expected_plan,recovery,expected_recovery,expected_head,
                  site_pins,statements,independent_review_pins),
          report,"custody review report does not reproduce")
    return True


def restricted_summary(report,expected_report):
    """Administrative count projection only, after independently verifying report.

    This helper is not a report verifier. The caller must first reproduce
    the original terminal and review evidence using verify_report.
    """
    _bounded(report)
    p=audit._open(report,REPORT,expected_report)
    counts=audit._fields(p["site_review_state_counts"],STATES,"invalid custody site state roster")
    n=audit._integer(p["planned_sites"],2,fed.MAX_SITES)
    received=audit._integer(p["received_sites"],0,n)
    for count in counts.values():
        audit._integer(count,0,n)
    audit._require(sum(counts.values())==n and counts[STATES[0]]==n-received,
                   "custody review counts do not reconcile")
    audit._require(p["requires_governance_review"] is (counts[STATES[3]]!=n),
                   "custody governance status does not reconcile")
    for key in FALSE_CLAIMS:
        audit._require(p[key] is False,"unsupported custody review authority")
    return audit._seal("protected-federation-custody-summary/1",{
        "report_sha256":expected_report,"buyer_lock_sha256":p["buyer_lock_sha256"],
        "terminal_signed_report_sha256":p["terminal_signed_report_sha256"],
        "review_as_of":p["review_as_of"],"planned_sites":n,"received_sites":received,
        "site_review_state_counts":counts,"requires_governance_review":p["requires_governance_review"],
        "site_identities_included":False,"site_outcome_counts_included":False,
        "public_release":False,"clinical_validation":False,"decision_grade":False,
        "deployment_authorized":False})
