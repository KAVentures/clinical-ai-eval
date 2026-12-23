"""Public-key-only terminal shadow federation coordinator.

The common restricted SQLite journal handles transactionality, hash
chains, exact external head pins and new-path recovery. Signed receipts
are authenticated during every replay, not merely when admitted. No
private signing seed or site MAC key is accepted by the coordinator.
The journal binds both prospectively pinned protocols, preventing the
shared-key and asymmetric modes from silently substituting for each other.
"""
from pathlib import Path

from . import oversight_audit as audit
from . import oversight_shadow_federation as fed
from . import oversight_shadow_federation_signatures as signing
from . import oversight_shadow_federation_store as shared
from . import oversight_shadow_store as private
from . import oversight_replay_io as io

CHECKPOINT="protected-shadow-federation-signed-checkpoint/1"
EXPORT="protected-shadow-federation-signed-export/1"
BACKUP="protected-shadow-federation-signed-recovery/1"
PUBLICATION="protected-shadow-federation-signed-publication/1"


def binding(expected_plan,expected_signing):
    return audit._hash("protected-shadow-federation-signed-journal-binding/1",{
        "federation_plan_sha256":audit._digest(expected_plan),
        "signing_plan_sha256":audit._digest(expected_signing)})


def _pin_pair(pins):
    audit._fields(pins,("signed_sha256","receipt_sha256"),
                  "independent signed and underlying receipt pins required")
    return {k:audit._digest(v) for k,v in pins.items()}


class _State(shared._State):
    """Reuse the original event-chain transitions, with signature replay."""

    def __init__(self,plan,expected_plan,roster,expected_roster):
        super().__init__(plan,expected_plan)
        self.roster=roster
        self.sp=signing.verify_plan(plan,expected_plan,roster,expected_roster)
        self.expected_plan=expected_plan
        self.expected_roster=expected_roster
        # The shared SQLite schema stores the combined binding digest as
        # its plan pin, while the public checkpoint identifies both inputs.
        self.expected=binding(expected_plan,expected_roster)
        self.head=shared.genesis(self.expected)

    def _apply_admit(self,data):
        audit._fields(data,("site","signed_receipt","pins"),
                      "invalid signed federation admission")
        site=audit._token(data["site"])
        audit._require(site in self.sites and site not in self.receipts,
                       "unknown or already admitted signed federation site")
        pins=_pin_pair(data["pins"])
        envelope=data["signed_receipt"]
        signing._verify(self.p,self.expected_plan,self.sp,self.expected_roster,
                        site,envelope,pins["signed_sha256"],pins["receipt_sha256"])
        self.receipts[site]=envelope
        self.pins[site]=pins

    def aggregate(self,pins):
        audit._fields(pins,self.sites,"complete final federation pin inventory required")
        audit._require(audit._canonical(pins)==audit._canonical(
            {s:self.pins.get(s) for s in self.sites}),
            "final signed receipt pins differ from admitted roster")
        return signing.aggregate(self.plan,self.expected_plan,self.roster,self.expected_roster,
                                 self.receipts,pins)

    def _apply_final(self,data):
        audit._fields(data,("independent_pins","report","report_sha256"),
                      "invalid signed federation finalization")
        audit._open(data["report"],signing.REPORT,data["report_sha256"])
        rebuilt=self.aggregate(data["independent_pins"])
        audit._require(audit._canonical(rebuilt)==audit._canonical(data["report"]),
                       "stored signed federation report differs from admissions")
        self.final=data

    def checkpoint(self):
        return audit._seal(CHECKPOINT,{
            "journal_binding_sha256":self.expected,
            "federation_plan_sha256":self.expected_plan,"signing_plan_sha256":self.expected_roster,
            "head_sha256":self.head,"event_count":self.count,
            "phase":"finalized" if self.final else "collecting",
            "site_count":len(self.sites),"admitted_site_count":len(self.receipts),
            "admitted_site_receipt_pins":{s:self.pins.get(s) for s in sorted(self.sites)},
            "final_report_sha256":self.final["report_sha256"] if self.final else None,
            "admitted_signatures_reverified":True,
            "numeric_site_results_included":False,"site_keys_stored":False,
            "external_checkpoint_updated":False,"clinical_validation":False,
            "decision_grade":False,"deployment_authorized":False})


def initialize(path,plan,expected_plan,roster,expected_roster):
    return shared._initialize_state(path,_State(plan,expected_plan,roster,expected_roster))


def _load(conn,plan,expected_plan,roster,expected_roster,expected_head):
    return shared._load_state(conn,_State(plan,expected_plan,roster,expected_roster),expected_head)


def admit(path,plan,expected_plan,roster,expected_roster,expected_head,
          site,signed_receipt,expected_signed,expected_receipt,*,confirmed=False):
    """Admit one independently pinned signed receipt transactionally."""
    audit._require(confirmed is True,"explicit signed receipt admission required")
    with private._connect(path,write=True) as conn:
        state,_,used=_load(conn,plan,expected_plan,roster,expected_roster,expected_head)
        audit._require(state.final is None,"signed federation journal already finalized")
        return shared._append(conn,state,used,"admit",{
            "site":site,"signed_receipt":signed_receipt,
            "pins":{"signed_sha256":expected_signed,"receipt_sha256":expected_receipt}})


def status(path,plan,expected_plan,roster,expected_roster,expected_head):
    """No interim counts; every admitted signature is reverified."""
    with private._connect(path) as conn:
        state,_,_=_load(conn,plan,expected_plan,roster,expected_roster,expected_head)
        return state.checkpoint()


def _export(state,result):
    return audit._seal(EXPORT,{"checkpoint":state.checkpoint(),"report":result,
        "site_keys_stored":False,"publication_safe":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False})


def finalize(path,plan,expected_plan,roster,expected_roster,expected_head,
             independent_pins,*,confirmed=False):
    """Terminal release under the exact full received/missing site inventory."""
    audit._require(confirmed is True,"explicit terminal signed federation release required")
    with private._connect(path,write=True) as conn:
        state,_,used=_load(conn,plan,expected_plan,roster,expected_roster,expected_head)
        audit._require(state.final is None,"signed federation journal already finalized")
        result=state.aggregate(independent_pins)
        shared._append(conn,state,used,"finalize",{"independent_pins":independent_pins,
            "report":result,"report_sha256":result["sha256"]})
        return _export(state,result)


def _final_result(state,independent_pins):
    audit._require(state.final is not None,"signed federation journal not finalized")
    audit._require(audit._canonical(independent_pins)==
                   audit._canonical(state.final["independent_pins"]),
                   "independent signed pins differ from terminal release")
    result=state.aggregate(independent_pins)
    audit._require(audit._canonical(result)==audit._canonical(state.final["report"]),
                   "terminal signature report does not reauthenticate")
    return result


def export(path,plan,expected_plan,roster,expected_roster,expected_head,independent_pins):
    with private._connect(path) as conn:
        state,_,_=_load(conn,plan,expected_plan,roster,expected_roster,expected_head)
        return _export(state,_final_result(state,independent_pins))


def backup(path,plan,expected_plan,roster,expected_roster,expected_head,independent_pins):
    with private._connect(path) as conn:
        state,events,_=_load(conn,plan,expected_plan,roster,expected_roster,expected_head)
        _final_result(state,independent_pins)
        return _backup(state,events)


def _backup(state,events):
    return audit._seal(BACKUP,{"journal_binding_sha256":state.expected,
        "federation_plan_sha256":state.expected_plan,"signing_plan_sha256":state.expected_roster,
        "checkpoint":state.checkpoint(),"events":events,"site_keys_included":False,
        "publication_safe":False,"clinical_validation":False,"decision_grade":False,
        "deployment_authorized":False})


def verify_backup(plan,expected_plan,roster,expected_roster,expected_head,
                  independent_pins,package,expected_package):
    """Reconstruct terminal signed history without site secrets."""
    audit._require(len(audit._canonical(package))<=shared.MAX_JOURNAL_BYTES,
                   "signed federation recovery package exceeds byte limit")
    p=audit._open(package,BACKUP,expected_package)
    audit._fields(p,("journal_binding_sha256","federation_plan_sha256","signing_plan_sha256",
        "checkpoint","events","site_keys_included","publication_safe","clinical_validation",
        "decision_grade","deployment_authorized"),"invalid signed federation recovery fields")
    state=_State(plan,expected_plan,roster,expected_roster)
    total=0
    for event in audit._array(p["events"],shared.MAX_EVENTS,1):
        total+=len(shared._encode(event))
        audit._require(total<=shared.MAX_JOURNAL_BYTES,"signed recovery event byte limit exceeded")
        state.apply(event)
    audit._require(state.head==audit._digest(expected_head),"signed recovery independent head mismatch")
    _final_result(state,independent_pins)
    audit._require(audit._canonical(_backup(state,p["events"]))==audit._canonical(package),
                   "signed federation recovery package does not reproduce")
    return state


def restore_new(path,plan,expected_plan,roster,expected_roster,expected_head,
                independent_pins,package,expected_package):
    state=verify_backup(plan,expected_plan,roster,expected_roster,expected_head,
                        independent_pins,package,expected_package)
    shared._restore_state(path,state,package["payload"]["events"],
        lambda:_State(plan,expected_plan,roster,expected_roster))
    return export(path,plan,expected_plan,roster,expected_roster,expected_head,independent_pins)


def publish_site_once(directory,plan,expected_plan,roster,expected_roster,site,
                      snapshot,expected_snapshot,locked,expected_protocol,
                      package,expected_package,expected_head,mac_key_hex,seed_hex,*,confirmed=False):
    """One deterministic filename per federation plan/site in approved directory.

    Use the same filename domain as the shared-key release, so the two
    authentication paths cannot each publish for the same site in that
    directory. This is a local exclusive write, not a global privacy
    enforcement mechanism.
    """
    signed=signing.prepare(plan,expected_plan,roster,expected_roster,site,
        snapshot,expected_snapshot,locked,expected_protocol,package,expected_package,
        expected_head,mac_key_hex,seed_hex,confirmed=confirmed)
    name=audit._hash("protected-shadow-federation-site-file/1",{
        "plan_sha256":expected_plan,"site":site})+".json"
    io.write(Path(directory)/name,signed)
    return audit._seal(PUBLICATION,{
        "federation_plan_sha256":expected_plan,"signing_plan_sha256":expected_roster,
        "site":site,"signed_sha256":signed["sha256"],
        "receipt_sha256":signed["payload"]["statement"]["site_receipt_sha256"],
        "receipt_filename":name,"external_checkpoint_updated":False,
        "public_release":False,"clinical_validation":False,"decision_grade":False,
        "deployment_authorized":False})
