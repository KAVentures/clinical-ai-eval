"""Aggregate-only coordination of independent local shadow journals.

No patient identifiers, episode rows, private actor rosters, source bytes,
local paths or clinical outputs cross this interface. The local custodian
replays the original shadow journal at the one frozen cutoff and releases
a restricted aggregate receipt. The coordinator verifies shared-key MACs,
independently retained pins, the fixed roster and the disclosure contract.
It cannot verify source bytes, local computation, true site independence,
trusted chronology or actual noninterference without separate evidence.

This is not differential privacy: even a threshold-suppressed receipt
can disclose information through its status, fixed site roster and other
external knowledge. No public release, repeated-look inference, pooled
patient denominator, population risk estimate or causal claim is made.
"""
from collections import Counter
from fractions import Fraction
import hashlib
import hmac
from datetime import timedelta

from . import oversight_audit as audit
from . import oversight_change_identity as identity
from . import oversight_shadow_protocol as shadow
from . import oversight_shadow_report as report
from . import oversight_shadow_store as store

ENROLMENT = "protected-shadow-federation-enrolment/1"
PLAN = "protected-shadow-federation-plan/1"
RECEIPT = "protected-shadow-federation-site-receipt/1"
REPORT = "protected-shadow-federation-report/1"
MAX_SITES = 30
MAX_BYTES = 2 * 1024 * 1024
MAX_SUPPRESSION_THRESHOLD = 1000
COMMON = ("mode", "endpoint_id", "endpoint_definition_sha256",
          "reference_protocol_sha256", "independent_unit_protocol_sha256",
          "outcome_horizon_seconds")
RELEASE_STATES = ("released_registered_frame", "suppressed_small_cells",
                  "withheld_unreconciled_frame")
COUNT_FIELDS = ("registered_episodes", "known_reference_events",
                "known_reference_non_events", "unknown_reference_labels")
NO_AUTHORITY = ("clinical_validation", "decision_grade", "deployment_authorized")


def _key(value):
    return bytes.fromhex(audit._digest(value))


def key_commitment(key_hex):
    return hashlib.sha256(b"protected-shadow-federation-key/1\x00"+_key(key_hex)).hexdigest()


def _mac(key_hex, body):
    return hmac.new(_key(key_hex),
                    b"protected-shadow-federation-site-receipt/1\x00"+audit._canonical(body),
                    hashlib.sha256).hexdigest()


def enrol(snapshot, expected_snapshot, locked, expected_protocol,
          federation_site, key_sha256, site_scope_basis_sha256):
    """Prepare a metadata-only descriptor; retain original inputs at the site.

    A single native site is required. The opaque federation site identifier
    is distinct from the private native site identifier and actor names.
    The site must govern any information disclosed by the commitment itself.
    No key, observed component values or native role identities are included.
    """
    s = shadow.verify(snapshot, expected_snapshot, locked, expected_protocol)
    audit._require(len(s["sites"])==1,"one independent local site protocol required")
    base = identity.verify(snapshot, expected_snapshot)
    deadline = shadow.window_deadlines(s,s["windows"]-1)
    final_cutoff = max(deadline["feed_due"],deadline["all_outcomes_grace_end"])
    return audit._seal(ENROLMENT,{
        "federation_site":audit._token(federation_site),
        "snapshot_sha256":audit._digest(expected_snapshot),
        "protocol_sha256":audit._digest(expected_protocol),
        "site_scope_basis_sha256":audit._digest(site_scope_basis_sha256),
        "key_commitment_sha256":audit._digest(key_sha256),
        "component_content_inventory_sha256":base["component_content_inventory_sha256"],
        "scope_sha256":s["scope_sha256"],
        **{k:s[k] for k in COMMON},
        "snapshot_observed_at":base["observed_at"],
        "start_at":s["start_at"],
        "accrual_end_exclusive":s["end_at_exclusive"],
        "earliest_final_cutoff":shadow.format_time(final_cutoff),
        "window_count":s["windows"],
        "external_governance_verified":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def _enrolment(value, expected):
    p=audit._open(value,ENROLMENT,expected)
    fields=("federation_site","snapshot_sha256","protocol_sha256",
            "site_scope_basis_sha256","key_commitment_sha256",
            "component_content_inventory_sha256","scope_sha256",*COMMON,
            "snapshot_observed_at","start_at","accrual_end_exclusive","earliest_final_cutoff",
            "window_count","external_governance_verified",*NO_AUTHORITY)
    audit._fields(p,fields,"invalid federation site enrolment")
    for field in ("snapshot_sha256","protocol_sha256","site_scope_basis_sha256",
                  "key_commitment_sha256","component_content_inventory_sha256","scope_sha256",
                  "endpoint_definition_sha256","reference_protocol_sha256",
                  "independent_unit_protocol_sha256"):
        audit._digest(p[field])
    audit._token(p["federation_site"])
    audit._token(p["endpoint_id"])
    audit._require(p["mode"] in shadow.MODES,"invalid federation study mode")
    audit._integer(p["window_count"],1,shadow.MAX_WINDOWS)
    audit._integer(p["outcome_horizon_seconds"],1,shadow.MAX_HORIZON_SECONDS)
    start=identity.timestamp(p["start_at"])
    end=identity.timestamp(p["accrual_end_exclusive"])
    cutoff=identity.timestamp(p["earliest_final_cutoff"])
    observed=identity.timestamp(p["snapshot_observed_at"])
    audit._require(observed<=start<end and cutoff>=end+timedelta(seconds=p["outcome_horizon_seconds"]),
                   "invalid enrolment chronology")
    for k in ("external_governance_verified",*NO_AUTHORITY):
        audit._require(p[k] is False,"unsupported enrolment authority")
    return p


def freeze(spec):
    """Freeze a single prospective release look and complete site roster.

    All local protocols must be prepared before the declared freeze time,
    and their accrual must not have started by that time. The coordinator
    cannot establish that the declared time is a trusted timestamp.
    Site-specific scope and component inventories may differ; equality of
    endpoint commitments does not establish clinical comparability.
    """
    audit._fields(spec,("federation_id","frozen_at","as_of","governance_basis_sha256",
                        "release_basis_sha256","minimum_cell_count","sites"),
                  "invalid shadow federation protocol")
    frozen=identity.timestamp(spec["frozen_at"])
    cutoff=identity.timestamp(spec["as_of"])
    audit._require(frozen<cutoff,"invalid federation release chronology")
    k=audit._integer(spec["minimum_cell_count"],2,MAX_SUPPRESSION_THRESHOLD)
    rows=[]
    for row in audit._array(spec["sites"],MAX_SITES,2):
        audit._fields(row,("enrolment","enrolment_sha256"),"independent enrolment pin required")
        p=_enrolment(row["enrolment"],row["enrolment_sha256"])
        audit._require(identity.timestamp(p["snapshot_observed_at"])<=frozen<=identity.timestamp(p["start_at"]) and
                       cutoff>=identity.timestamp(p["earliest_final_cutoff"]),
                       "federation lock or cutoff conflicts with local study chronology")
        rows.append((p,row))
    rows.sort(key=lambda t:t[0]["federation_site"])
    for field in ("federation_site","snapshot_sha256","protocol_sha256","key_commitment_sha256"):
        audit._require(len({p[field] for p,_ in rows})==len(rows),
                       "duplicate federation site, protocol, snapshot or key commitment")
    common={k:rows[0][0][k] for k in COMMON}
    audit._require(all({k:p[k] for k in COMMON}==common for p,_ in rows),
                   "site endpoint, horizon, unit or reference definition differs")
    plan=audit._seal(PLAN,{
        "federation_id":audit._token(spec["federation_id"]),
        "frozen_at":spec["frozen_at"],"as_of":spec["as_of"],
        "governance_basis_sha256":audit._digest(spec["governance_basis_sha256"]),
        "release_basis_sha256":audit._digest(spec["release_basis_sha256"]),
        "minimum_cell_count":k,
        "sites":[r for _,r in rows],"common_declared_contract":common,
        "actual_clinical_comparability_verified":False,
        "cross_site_patient_independence_verified":False,
        "trusted_preregistration_time_verified":False,
        "public_release":False,"differential_privacy":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    audit._require(len(audit._canonical(plan))<=MAX_BYTES,"federation plan exceeds byte limit")
    return plan


def verify_plan(plan, expected):
    audit._require(len(audit._canonical(plan))<=MAX_BYTES,"federation plan exceeds byte limit")
    p=audit._open(plan,PLAN,expected)
    keys=("federation_id","frozen_at","as_of","governance_basis_sha256",
          "release_basis_sha256","minimum_cell_count","sites")
    audit._require(audit._canonical(freeze({k:p[k] for k in keys}))==audit._canonical(plan),
                   "federation plan does not reproduce")
    return p


def _sites(p):
    return {r["enrolment"]["payload"]["federation_site"]:r for r in p["sites"]}


def _counts(value):
    audit._fields(value,COUNT_FIELDS,"invalid released registered frame")
    c={k:audit._integer(value[k],0,shadow.MAX_EPISODES) for k in COUNT_FIELDS}
    audit._require(c["registered_episodes"]==sum(c[k] for k in COUNT_FIELDS[1:]),
                   "released counts do not conserve registered denominator")
    return c


def _disclosable(c,k):
    # All three outcome categories form a disjoint partition. Do not send
    # a complementary total when a positive cell has been suppressed.
    # This rule is NOT a privacy proof; zeros and external knowledge
    # can still reveal information, including homogeneous cohorts.
    positive=[c[x] for x in COUNT_FIELDS[1:] if c[x]>0]
    return len(positive)>=2 and all(n>=k for n in positive)


def _ratio(c):
    n=c["registered_episodes"]
    if not n:
        return None
    e=c["known_reference_events"]
    u=c["unknown_reference_labels"]
    return audit._fraction([Fraction(e,n),Fraction(e+u,n)])


def _project(p,k):
    """Restricted one-look aggregate derived from the canonical report only."""
    windows=p["site_window_inventory"]
    audit._require(p["all_study_windows_closed"] is True and
                   all(w["all_outcome_grace_periods_elapsed"] for w in windows),
                   "federation receipt requires final outcome grace and closed accrual")
    # Concerns, feed mismatches, and prediction/reference integrity gaps
    # may remain useful locally but must not be hidden by a numeric release.
    complete=bool(windows) and all(
        w["complete_feed_attestation_matches_count_and_roster"] is True and
        not w["administrative_gap_codes"] for w in windows)
    frame=_counts({name:p["registered_frame"][name] for name in COUNT_FIELDS})
    mature=_counts({name:p["mature_registered_frame"][name] for name in COUNT_FIELDS})
    audit._require(frame==mature,"federated final registered frame has immature episodes")
    if not complete or p["concern_event_count"]:
        status="withheld_unreconciled_frame"
    elif not _disclosable(frame,k):
        status="suppressed_small_cells"
    else:
        status="released_registered_frame"
    return {"release_state":status,"registered_frame":frame if status==RELEASE_STATES[0] else None,
            "logical_registered_event_rate_range":_ratio(frame) if status==RELEASE_STATES[0] else None}


def _receipt_body(expected,site,row,as_of,head,package_sha,report_sha,projection):
    return {"plan_sha256":expected,"federation_site":site,
            "enrolment_sha256":row["enrolment_sha256"],"as_of":as_of,
            "local_head_sha256":audit._digest(head),
            "local_export_sha256":audit._digest(package_sha),
            "local_report_sha256":audit._digest(report_sha),
            **projection,"local_replay_declared":True,
            "source_records_independently_verified":False,
            "actual_noninterference_verified":False,
            "public_release":False,"differential_privacy":False,
            "clinical_validation":False,"decision_grade":False,"deployment_authorized":False}


def prepare(plan,expected_plan,site,snapshot,expected_snapshot,locked,expected_protocol,
            package,expected_package,expected_head,key_hex,*,confirmed=False):
    """Local only: replay the exact protected journal and emit no episode data.

    The caller must separately authenticate the site custodian, approve
    sharing, retain the exact journal/head/export and confirm the locked
    cutoff. The one-look protocol cannot prevent a dishonest site from
    constructing multiple versions or disclosing data outside this API.
    """
    audit._require(confirmed is True,"explicit restricted aggregate release required")
    p=verify_plan(plan,expected_plan)
    sites=_sites(p)
    audit._require(audit._token(site) in sites,"unknown federation site")
    row=sites[site]
    declared=row["enrolment"]["payload"]
    audit._require(key_commitment(key_hex)==declared["key_commitment_sha256"],
                   "site key differs from prospectively frozen commitment")
    original=enrol(snapshot,expected_snapshot,locked,expected_protocol,site,
                   declared["key_commitment_sha256"],declared["site_scope_basis_sha256"])
    audit._require(audit._canonical(original)==audit._canonical(row["enrolment"]),
                   "local protocol differs from federation enrolment")
    store.verify_export(snapshot,expected_snapshot,locked,expected_protocol,
                        expected_head,package,expected_package)
    result=report.analyze(snapshot,expected_snapshot,locked,expected_protocol,
                         package["payload"]["events"],expected_head,p["as_of"])
    projection=_project(result["payload"],p["minimum_cell_count"])
    body=_receipt_body(expected_plan,site,row,p["as_of"],expected_head,expected_package,
                       result["sha256"],projection)
    return audit._seal(RECEIPT,{"body":body,"site_mac_sha256":_mac(key_hex,body)})


def verify_local(plan,expected_plan,site,snapshot,expected_snapshot,locked,expected_protocol,
                 package,expected_package,expected_head,key_hex,receipt,expected_receipt):
    audit._open(receipt,RECEIPT,expected_receipt)
    rebuilt=prepare(plan,expected_plan,site,snapshot,expected_snapshot,locked,expected_protocol,
                    package,expected_package,expected_head,key_hex,confirmed=True)
    audit._require(audit._canonical(rebuilt)==audit._canonical(receipt),
                   "site receipt differs from exact local journal replay")
    return True


def validate_receipt_body(p,expected,site,outer):
    """Structural validation only; does not authenticate shared-key MAC."""
    row=_sites(p)[site]
    audit._fields(outer,("body","site_mac_sha256"),"invalid site receipt envelope")
    audit._digest(outer["site_mac_sha256"])
    body=outer["body"]
    status=body["release_state"]
    audit._require(status in RELEASE_STATES,"unknown site receipt release state")
    frame=body["registered_frame"]
    if status==RELEASE_STATES[0]:
        frame=_counts(frame)
        audit._require(_disclosable(frame,p["minimum_cell_count"]),
                       "site receipt violates locked count release rule")
        rate=_ratio(frame)
    else:
        audit._require(frame is None,"withheld or suppressed receipt contains counts")
        rate=None
    projection={"release_state":status,"registered_frame":frame,
                "logical_registered_event_rate_range":rate}
    rebuilt=_receipt_body(expected,site,row,p["as_of"],body["local_head_sha256"],
                          body["local_export_sha256"],body["local_report_sha256"],projection)
    audit._require(audit._canonical(rebuilt)==audit._canonical(body),
                   "site receipt differs from exact scope or disclosure contract")
    return body


def _verify_receipt(p,expected,site,receipt,pin,key_hex):
    row=_sites(p)[site]
    e=row["enrolment"]["payload"]
    audit._require(key_commitment(key_hex)==e["key_commitment_sha256"],
                   "coordinator site key differs from enrolment")
    outer=audit._open(receipt,RECEIPT,audit._digest(pin))
    audit._fields(outer,("body","site_mac_sha256"),"invalid site receipt envelope")
    body=outer["body"]
    audit._require(hmac.compare_digest(_mac(key_hex,body),audit._digest(outer["site_mac_sha256"])),
                   "invalid site receipt shared-key MAC")
    return validate_receipt_body(p,expected,site,outer)


def aggregate(plan,expected_plan,receipts,independent_pins,keys):
    """Verify all provided receipts; absent sites stay explicit and uncounted.

    A complete roster of independent receipt pins is NOT inferred from the
    receipts. Every planned site must have a separate status: expected
    receipt digest or null (not received). Provided receipt and key rosters
    must match the non-null pins exactly. Invalid data fails closed rather
    than disappearing from the site inventory.
    """
    p=verify_plan(plan,expected_plan)
    sites=_sites(p)
    audit._fields(independent_pins,sites,"one independent receipt pin or null per planned site")
    expected={s for s,pin in independent_pins.items() if pin is not None}
    audit._require(len(audit._canonical(receipts))<=MAX_BYTES,"federation receipt inventory exceeds byte limit")
    audit._fields(receipts,expected,"receipt roster differs from independently retained pins")
    audit._fields(keys,expected,"exact received-site key roster required")
    verified={site:_verify_receipt(p,expected_plan,site,receipts[site],independent_pins[site],keys[site])
              for site in sorted(expected)}
    return _project_verified(p,expected_plan,verified,independent_pins)


def _project_verified(p,expected_plan,verified,independent_pins,*,authentication="shared_key"):
    audit._require(authentication in ("shared_key","signature"),"unknown federation authentication mode")
    """Internal deterministic projection; caller must authenticate receipts separately."""
    sites=_sites(p)
    results=[]
    for site in sorted(sites):
        e=sites[site]["enrolment"]["payload"]
        base={"federation_site":site,"enrolment_sha256":sites[site]["enrolment_sha256"],
              "scope_sha256":e["scope_sha256"],
              "component_content_inventory_sha256":e["component_content_inventory_sha256"]}
        if site not in verified:
            results.append({**base,"release_state":"not_received","receipt_sha256":None,
                            "registered_frame":None,"logical_registered_event_rate_range":None})
        else:
            body=verified[site]
            results.append({**base,"receipt_sha256":independent_pins[site],
                            **{k:body[k] for k in ("release_state","registered_frame",
                                                  "logical_registered_event_rate_range")}})
    counts=Counter(r["release_state"] for r in results)
    out=audit._seal(REPORT,{
        "plan_sha256":expected_plan,"as_of":p["as_of"],
        "common_declared_contract":p["common_declared_contract"],
        "planned_sites":len(sites),"received_sites":len(verified),
        "site_state_counts":{k:counts[k] for k in ("not_received",*RELEASE_STATES)},
        "site_results":results,"all_sites_received":len(verified)==len(sites),
        "all_sites_released_counts":counts[RELEASE_STATES[0]]==len(sites),
        "received_receipt_macs_verified":authentication=="shared_key",
        "asymmetric_site_signatures_verified":authentication=="signature",
        "local_replays_independently_verified_by_coordinator":False,
        "actual_clinical_comparability_verified":False,
        "cross_site_patient_independence_verified":False,
        "pooled_patient_or_episode_denominator":None,
        "pooled_risk_estimate":None,"cross_site_statistical_inference":False,
        "public_release":False,"differential_privacy":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    audit._require(len(audit._canonical(out))<=MAX_BYTES,"federation report exceeds byte limit")
    return out


def verify_report(plan,expected_plan,receipts,independent_pins,keys,result,expected_result):
    audit._open(result,REPORT,expected_result)
    audit._require(audit._canonical(aggregate(plan,expected_plan,receipts,independent_pins,keys))==audit._canonical(result),
                   "federation report does not reproduce")
    return True
