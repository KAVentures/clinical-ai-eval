"""Portable restricted source-delivery evidence beside the canonical audit dossier.

The existing protected study ledger remains the scientific authority.
This envelope binds the unchanged finalized canonical dossier, exact
native source roster and the first-release audit chronology. Verification
reuses the same timeline checker used by native backup/retention. The
envelope does not contain source text, independent patient identities,
keys, verified clinical credentials or a historical signature. Native
audit order is not a trusted external clock. Keep all independent pins.
"""
from . import institution_access as access
from . import oversight_audit as audit
from . import oversight_native_audit as native
from . import oversight_native_source as source
from . import oversight_source_projection as projection
from . import oversight_study_ledger as ledger

SCHEMA="protected-native-source-dossier/1"
VERIFICATION_SCHEMA="protected-native-source-dossier-verification/1"
MAX_BYTES=64*1024*1024


def _native_dossier(state,events):
    report,evaluators=state.reports()
    return audit._seal(ledger.DOSSIER_SCHEMA,{
        "checkpoint":state.checkpoint(),"events":events,"audit_report":report,
        "evaluator_reports":evaluators,"restricted_operator_only":True,
        "actor_authenticity_verified":False,"decision_grade":False,"deployment_authorized":False})


def _material(binding,roster,dossier,mutations,deliveries,*,expected_study,
              expected_binding,expected_roster,expected_dossier,expected_head):
    b=audit._open(binding,native.BINDING_SCHEMA,expected_binding)
    audit._require(b.get("source_delivery_mode")==source.MODE and
                   b["source_delivery_basis_sha256"]==audit._digest(expected_roster),
                   "source dossier requires exact immutable native source mode")
    audit._require(native._id(binding)==audit._digest(expected_study),
                   "native source dossier study identity mismatch")
    ledger.verify_dossier(dossier,expected_dossier,expected_head)
    events=dossier["payload"]["events"]
    state=ledger.replay(events,expected_head)
    audit._require(state.phase=="finalized","finalized original audit dossier required")
    rebuilt=native._binding(state.plan,state.plan["sha256"],state.custodian,expected_roster,source.MODE)
    audit._require(rebuilt==binding,"native source study binding does not reproduce")
    indexed=projection.verify(state.plan,state.plan["sha256"],roster,expected_roster)
    reviewers={r["reviewer_id"] for r in b["reviewer_roster"]}
    report=source.verify_timeline(expected_study,expected_head,indexed,reviewers,events,
                                  mutations,deliveries)
    result=audit._seal(SCHEMA,{
        "native_study_id":expected_study,"native_binding":binding,
        "source_roster":roster,"canonical_ledger_dossier":dossier,
        "native_mutation_audit_index":mutations,"first_release_audit_index":deliveries,
        "timeline_report":report,
        "raw_source_text_included":False,"original_native_manifest_included":False,
        "source_keys_included":False,"external_source_bytes_checked":False,
        "source_origin_independently_authenticated":False,
        "historical_actor_authenticity_verified":False,"trusted_timestamp_verified":False,
        "restricted_custodian_only":True,"publication_safe":False,
        "clinical_validation":False,"decision_grade":False,"deployment_authorized":False})
    audit._require(len(audit._canonical(result))<=MAX_BYTES,"native source evidence dossier exceeds byte limit")
    return result


def build(binding,roster,dossier,mutations,deliveries,*,expected_study,
          expected_binding,expected_roster,expected_dossier,expected_head):
    """Build from exact pinned canonical source/ledger materials."""
    return _material(binding,roster,dossier,mutations,deliveries,
        expected_study=expected_study,expected_binding=expected_binding,
        expected_roster=expected_roster,expected_dossier=expected_dossier,
        expected_head=expected_head)


def verify(package,expected_package,*,expected_study,expected_binding,expected_roster,
           expected_dossier,expected_head):
    """Recompute every claimed field under independently retained pins."""
    audit._require(len(audit._canonical(package))<=MAX_BYTES,"native source evidence dossier exceeds byte limit")
    p=audit._open(package,SCHEMA,expected_package)
    audit._fields(p,("native_study_id","native_binding","source_roster","canonical_ledger_dossier",
        "native_mutation_audit_index","first_release_audit_index","timeline_report",
        "raw_source_text_included","original_native_manifest_included","source_keys_included",
        "external_source_bytes_checked","source_origin_independently_authenticated",
        "historical_actor_authenticity_verified","trusted_timestamp_verified","restricted_custodian_only",
        "publication_safe","clinical_validation","decision_grade","deployment_authorized"),
        "invalid portable native source evidence fields")
    rebuilt=build(p["native_binding"],p["source_roster"],p["canonical_ledger_dossier"],
                  p["native_mutation_audit_index"],p["first_release_audit_index"],
                  expected_study=expected_study,expected_binding=expected_binding,
                  expected_roster=expected_roster,expected_dossier=expected_dossier,
                  expected_head=expected_head)
    audit._require(audit._canonical(rebuilt)==audit._canonical(package),
                   "portable native source evidence does not reproduce")
    return audit._seal(VERIFICATION_SCHEMA,{
        "source_dossier_sha256":expected_package,"native_study_id":expected_study,
        "native_binding_sha256":expected_binding,"source_roster_sha256":expected_roster,
        "canonical_ledger_dossier_sha256":expected_dossier,"ledger_head_sha256":expected_head,
        "timeline_report":p["timeline_report"],"exact_portable_replay_verified":True,
        "external_source_bytes_checked":False,"historical_actor_authenticity_verified":False,
        "trusted_timestamp_verified":False,"clinical_validation":False,
        "decision_grade":False,"deployment_authorized":False})


def export(directory,actor,identifier,expected_binding,expected_roster,expected_dossier,expected_head):
    """Export exact finalized native study only to its authorized manager.

    The canonical dossier digest should be retained separately from the
    original native dossier export. Recheck the entire source inventory
    under the same native transaction, then reproduce the exact selected
    study. This does not read external source text or change a study.
    """
    with access.db(directory) as conn:
        native._schema(conn)
        conn.execute("BEGIN IMMEDIATE")
        row=native._row(conn,identifier)
        native._manager(conn,actor,row)
        binding,state,events=native._load(conn,row)
        audit._require(state.head==audit._digest(expected_head) and
                       binding["sha256"]==audit._digest(expected_binding),
                       "native source dossier study pin changed")
        indexed=source.roster_for(conn,row,state,binding)
        audit._require(indexed is not None,"native study is not source-bound")
        source.inspect_connection(conn)
        raw=conn.execute("SELECT payload,digest FROM protected_native_source_rosters WHERE study=?",
                         (identifier,)).fetchone()
        audit._require(raw["digest"]==audit._digest(expected_roster),"source roster pin differs")
        roster=ledger._load(raw["payload"])
        original=_native_dossier(state,events)
        audit._require(original["sha256"]==audit._digest(expected_dossier),"original ledger dossier pin differs")
        mutations,deliveries=source._timeline_rows(conn,row,indexed,events)
        result=build(binding,roster,original,mutations,deliveries,
            expected_study=identifier,expected_binding=expected_binding,
            expected_roster=expected_roster,expected_dossier=expected_dossier,
            expected_head=expected_head)
        access._audit(conn,actor["user_id"],"protected-native-source-dossier-exported",identifier)
        return result
