"""Asymmetric receipt verification for a frozen shadow federation.

Uses the maintained cryptography Ed25519 implementation; no custom
signature primitive. Site signing seeds stay local. The coordinator
does not need the legacy site MAC key. Public keys must be independently
provisioned, approved and pinned before accrual; a valid signature does
not prove a key belongs to a hospital, that a clinical claim is correct,
or that a historical record was created at the claimed time.
"""
import re
import hashlib

from . import oversight_audit as audit
from . import oversight_change_identity as identity
from . import oversight_shadow_federation as fed

PLAN="protected-shadow-federation-signing-plan/1"
SIGNED="protected-shadow-federation-signed-site-receipt/1"
REPORT="protected-shadow-federation-signature-report/1"
DOMAIN=b"protected-shadow-federation-ed25519/1\x00"
SIGNATURE=re.compile(r"[0-9a-f]{128}\Z")
ALGORITHM="Ed25519"


def _backend():
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PrivateKey,Ed25519PublicKey)
        from cryptography.hazmat.primitives import serialization
        from cryptography.exceptions import InvalidSignature
    except ImportError as exc:
        raise audit.AuditError("optional federation-signing cryptography backend is required") from exc
    return Ed25519PrivateKey,Ed25519PublicKey,serialization,InvalidSignature


def public_key(seed_hex):
    """Derive a public key from a privately generated 32-byte signing seed."""
    private,_,serialization,_=_backend()
    key=private.from_private_bytes(bytes.fromhex(audit._digest(seed_hex)))
    return key.public_key().public_bytes(serialization.Encoding.Raw,
                                         serialization.PublicFormat.Raw).hex()


def key_id(public_hex):
    return hashlib.sha256(b"protected-shadow-federation-ed25519-key/1\x00"+
                          bytes.fromhex(audit._digest(public_hex))).hexdigest()


def freeze(plan,expected_plan,spec):
    """Bind the entire public-key roster prospectively, not at receipt arrival."""
    p=fed.verify_plan(plan,expected_plan)
    audit._fields(spec,("frozen_at","key_governance_sha256","site_public_keys"),
                  "invalid federation signing protocol")
    timestamp=identity.timestamp(spec["frozen_at"])
    audit._require(timestamp>=identity.timestamp(p["frozen_at"]),
                   "signing roster predates federation freeze")
    sites=fed._sites(p)
    audit._require(all(timestamp<=identity.timestamp(
        s["enrolment"]["payload"]["start_at"]) for s in sites.values()),
        "signing roster must precede all site accrual")
    audit._fields(spec["site_public_keys"],sites,"public key required for every planned site")
    entries=[]
    _,public,_,_=_backend()
    for site,key in sorted(spec["site_public_keys"].items()):
        audit._digest(key)
        public.from_public_bytes(bytes.fromhex(key))
        entries.append({"federation_site":site,"public_key_hex":key,"key_id":key_id(key)})
    audit._require(len({r["key_id"] for r in entries})==len(entries),
                   "distinct site signing keys required")
    return audit._seal(PLAN,{"federation_plan_sha256":expected_plan,
        "frozen_at":spec["frozen_at"],"key_governance_sha256":audit._digest(spec["key_governance_sha256"]),
        "algorithm":ALGORITHM,"site_public_keys":entries,
        "trusted_external_time_verified":False,"key_ownership_independently_verified":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def verify_plan(plan,expected_plan,signing,expected_signing):
    p=audit._open(signing,PLAN,expected_signing)
    entries=audit._array(p["site_public_keys"],fed.MAX_SITES,2)
    for row in entries:
        audit._fields(row,("federation_site","public_key_hex","key_id"),"invalid signing roster row")
    keys={r["federation_site"]:r["public_key_hex"] for r in entries}
    audit._require(len(keys)==len(entries),"duplicate signing roster site")
    rebuilt=freeze(plan,expected_plan,{"frozen_at":p["frozen_at"],
        "key_governance_sha256":p["key_governance_sha256"],"site_public_keys":keys})
    audit._require(audit._canonical(rebuilt)==audit._canonical(signing),
                   "signing roster does not reproduce")
    return p


def _roster(p):
    return {r["federation_site"]:r for r in p["site_public_keys"]}


def _statement(expected_plan,expected_signing,site,key,receipt):
    return {"federation_plan_sha256":audit._digest(expected_plan),
            "signing_plan_sha256":audit._digest(expected_signing),
            "federation_site":audit._token(site),"key_id":audit._digest(key),
            "algorithm":ALGORITHM,"site_receipt_sha256":receipt["sha256"],
            "site_receipt":receipt,"key_ownership_independently_verified":False,
            "trusted_timestamp_verified":False,"clinical_validation":False,
            "decision_grade":False,"deployment_authorized":False}


def prepare(plan,expected_plan,signing,expected_signing,site,
            snapshot,expected_snapshot,locked,expected_protocol,
            package,expected_package,expected_head,mac_key_hex,signing_seed_hex,*,confirmed=False):
    """Recompute original site receipt locally, then sign the exact envelope.

    No endpoint for signing arbitrary supplied summary data. The original
    MAC key is kept local in asymmetric mode and is not included in the
    signed statement. A separate signing seed is required.
    """
    audit._require(confirmed is True,"explicit signed site release approval required")
    p=verify_plan(plan,expected_plan,signing,expected_signing)
    roster=_roster(p)
    audit._require(audit._token(site) in roster,"unknown signing site")
    audit._require(audit._digest(signing_seed_hex)!=audit._digest(mac_key_hex),
                   "signing seed must differ from local MAC key")
    row=roster[site]
    audit._require(public_key(signing_seed_hex)==row["public_key_hex"],
                   "local signing seed differs from frozen public key")
    receipt=fed.prepare(plan,expected_plan,site,snapshot,expected_snapshot,
        locked,expected_protocol,package,expected_package,expected_head,mac_key_hex,confirmed=True)
    statement=_statement(expected_plan,expected_signing,site,row["key_id"],receipt)
    private,_,_,_=_backend()
    key=private.from_private_bytes(bytes.fromhex(signing_seed_hex))
    signature=key.sign(DOMAIN+audit._canonical(statement)).hex()
    return audit._seal(SIGNED,{"statement":statement,"signature_hex":signature})


def _verify(p,expected_plan,sp,expected_signing,site,signed,expected_signed,expected_receipt):
    row=_roster(sp)[site]
    outer=audit._open(signed,SIGNED,audit._digest(expected_signed))
    audit._fields(outer,("statement","signature_hex"),"invalid signed federation receipt")
    sig=outer["signature_hex"]
    audit._require(isinstance(sig,str) and SIGNATURE.fullmatch(sig),"invalid Ed25519 signature encoding")
    statement=outer["statement"]
    receipt=statement["site_receipt"]
    rp=audit._open(receipt,fed.RECEIPT,audit._digest(expected_receipt))
    rebuilt=_statement(expected_plan,expected_signing,site,row["key_id"],receipt)
    audit._require(audit._canonical(rebuilt)==audit._canonical(statement),
                   "signed statement differs from frozen site or receipt pin")
    _,public,_,invalid=_backend()
    key=public.from_public_bytes(bytes.fromhex(row["public_key_hex"]))
    try:
        key.verify(bytes.fromhex(sig),DOMAIN+audit._canonical(statement))
    except invalid as exc:
        raise audit.AuditError("invalid federation site signature") from exc
    return fed.validate_receipt_body(p,expected_plan,site,rp)


def verify_local(plan,expected_plan,signing,expected_signing,site,
                snapshot,expected_snapshot,locked,expected_protocol,
                package,expected_package,expected_head,mac_key_hex,
                signed,expected_signed,expected_receipt):
    """Local independent replay without access to the private signing seed."""
    p=fed.verify_plan(plan,expected_plan)
    sp=verify_plan(plan,expected_plan,signing,expected_signing)
    audit._require(audit._token(site) in _roster(sp),"unknown signing site")
    _verify(p,expected_plan,sp,expected_signing,site,signed,expected_signed,expected_receipt)
    receipt=signed["payload"]["statement"]["site_receipt"]
    return fed.verify_local(plan,expected_plan,site,snapshot,expected_snapshot,
        locked,expected_protocol,package,expected_package,expected_head,mac_key_hex,
        receipt,expected_receipt)


def aggregate(plan,expected_plan,signing,expected_signing,signed_receipts,independent_pins):
    """Verify signatures using only public keys and separately retained pins.

    Every site must have an explicit null or exact pair of independent
    signed-envelope and underlying site receipt digests. No secret keys
    are accepted by this API. A nonreceived site cannot contribute counts.
    """
    p=fed.verify_plan(plan,expected_plan)
    sp=verify_plan(plan,expected_plan,signing,expected_signing)
    sites=_roster(sp)
    audit._fields(independent_pins,sites,"one independent signed receipt pin pair or null per site")
    received={s for s,pin in independent_pins.items() if pin is not None}
    audit._fields(signed_receipts,received,"signed receipt roster differs from independent pins")
    audit._require(len(audit._canonical(signed_receipts))<=fed.MAX_BYTES,
                   "signed federation receipt inventory exceeds byte limit")
    verified={}
    underlying={}
    for site in sorted(sites):
        pins=independent_pins[site]
        if pins is None:
            underlying[site]=None
            continue
        audit._fields(pins,("signed_sha256","receipt_sha256"),"independent signature pin pair required")
        verified[site]=_verify(p,expected_plan,sp,expected_signing,site,
            signed_receipts[site],pins["signed_sha256"],pins["receipt_sha256"])
        underlying[site]=pins["receipt_sha256"]
    projection=fed._project_verified(p,expected_plan,verified,underlying,authentication="signature")
    return audit._seal(REPORT,{
        "federation_plan_sha256":expected_plan,"signing_plan_sha256":expected_signing,
        "independent_signed_receipt_pins":independent_pins,"aggregate":projection,
        "algorithm":ALGORITHM,"received_site_signatures_verified":True,
        "site_mac_keys_required":False,"site_signing_seeds_required":False,
        "key_ownership_independently_verified":False,"trusted_timestamp_verified":False,
        "source_replay_independently_verified_by_coordinator":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})


def verify_report(plan,expected_plan,signing,expected_signing,signed_receipts,
                  independent_pins,result,expected_result):
    audit._open(result,REPORT,expected_result)
    rebuilt=aggregate(plan,expected_plan,signing,expected_signing,signed_receipts,independent_pins)
    audit._require(audit._canonical(rebuilt)==audit._canonical(result),
                   "signed federation report does not reproduce")
    return True
